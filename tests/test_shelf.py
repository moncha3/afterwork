import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import mcp
from afterwork.__main__ import dispatch_mcp
from afterwork.book import render
from afterwork.jobs import Problem
from afterwork.notebook import Notebook
from afterwork.shelf import browse, fetch


class ShelfTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.p = self.root / "项目"
        self.p.mkdir()
        self.home = self.root / "store"
        self.book = Notebook(self.home, self.p)

    def save(self, name="档案", data=b"hello", **args):
        (self.p / name).write_bytes(data)
        return self.book.note("一处", "try", "先看一眼", name, **args)["id"]

    def test_empty_does_not_create_store(self):
        self.assertEqual(browse(self.book)["cards"], [])
        self.assertFalse(self.home.exists())
        self.assertRaises(Problem, fetch, self.book, [])

    def test_hint_excerpt_titles_and_no_read(self):
        self.save(hint="听雨", reading="一个假设")
        self.save("图")
        with patch.object(self.book, "_copy", side_effect=AssertionError):
            cards = browse(self.book)["cards"]
            self.assertEqual(cards[0]["hint"], "听雨")
            self.assertNotIn("quote_excerpt", cards[0])
            self.assertEqual(cards[1]["quote_excerpt"], "先看一眼")
            titles = str(browse(self.book, titles=True))
            self.assertTrue(all(s not in titles for s in ("听雨", "先看", "一个假设")))
            self.assertEqual(browse(self.book, "听雨")["total"], 1)
            self.assertEqual(browse(self.book, "听雨", titles=True)["total"], 0)
            self.assertEqual(browse(self.book, "hello")["total"], 0)

    def test_order_and_paging(self):
        ids = [self.save(str(i)) for i in range(3)]
        a = browse(self.book, limit=2)
        b = browse(self.book, offset=a["next_offset"], limit=2)
        self.assertEqual([x["id"] for x in a["cards"] + b["cards"]], ids)
        self.assertIsNone(b["next_offset"])
        for bad in [True, 0, -1, 101]:
            self.assertRaises(Problem, browse, self.book, limit=bad)
        got = fetch(self.book, [ids[2], ids[0], ids[2]])
        self.assertEqual([x["id"] for x in got["sources"]], [ids[2], ids[0]])
        self.assertEqual(got["source_bytes"], 10)

    def test_withdrawn_files_not_in_active_catalog(self):
        k = self.save()
        new = self.save("替代", replaces=k)
        self.assertEqual(browse(self.book)["total"], 1)
        self.assertRaises(Problem, fetch, self.book, [k])
        self.assertEqual(fetch(self.book, [k], True)["sources"][0]["replaced_by"], new)
        self.book.note("一处", "retire", "撤回", replaces=new)
        self.assertEqual(browse(self.book)["total"], 0)
        self.assertEqual(browse(self.book, history=True)["total"], 3)

    def test_reuse_not_accesses(self):
        k = self.save()
        before = dict((f.name, f.read_bytes()) for f in self.book.folder.iterdir())
        fetch(self.book, [k])
        fetch(self.book, [k])
        self.assertEqual(
            before, dict((f.name, f.read_bytes()) for f in self.book.folder.iterdir())
        )
        cited = self.save("借用", via=[k, k])
        self.assertEqual(fetch(self.book, [cited])["sources"][0]["via"], [k])
        self.assertEqual(browse(self.book)["cards"][0]["cited_by_active"], 1)
        self.book.note("一处", "retire", "撤回", replaces=cited)
        self.assertNotIn("cited_by_active", browse(self.book)["cards"][0])

    def test_invalid_links_and_budget(self):
        k = self.save("小", b"X")
        for bad in [["../"], [None], ["f" * 16], k, [k] * 65]:
            self.assertRaises(Problem, self.save, via=bad)
            self.assertRaises(Problem, fetch, self.book, bad)
        self.assertRaises(Problem, self.save, hint="换\n行")
        self.assertRaises(Problem, self.save, hint="A" * 121)
        a = self.save("整份", b"c" * 65536)
        b = self.save("太大", b"c" * 65537)
        c = self.save("二进制", b"\xff")
        result = fetch(self.book, [c, a, b, k])
        self.assertEqual(result["source_bytes"], 65536)
        self.assertEqual(
            [r.get("deferred") for r in result["sources"]], ["binary", None, "large", "budget"]
        )

    def test_damaged_blob_or_changed_state(self):
        k = self.save()
        orig = self.book._evidence

        def replace(row):
            self.save("覆盖", replaces=k)
            return orig(row)

        with patch.object(self.book, "_evidence", side_effect=replace):
            self.assertRaises(Problem, fetch, self.book, [k])
        next(self.book.folder.glob("*.blob")).write_text("damage")
        # Old decisions are quote-only. Damaged bytes still block explicit recovery
        # and any attempt to read the current entry with that same blob.
        self.assertEqual(fetch(self.book, [k], history=True)["sources"][0]["withheld"], "history")
        self.assertRaises(Problem, self.book.take, k, self.root / "copy")
        current = self.book.entries()[0]["id"]
        self.assertRaises(Problem, fetch, self.book, [current], history=True)

    def test_mcp_scoped_tools(self):
        k = self.save(hint="看看")
        for key, args in [
            ("afterwork_browse", {"limit": True}),
            ("afterwork_browse", {"history": 1}),
            ("afterwork_fetch", {"keys": []}),
            ("afterwork_fetch", {"keys": [k] * 65}),
        ]:
            self.assertRaises(Problem, mcp._validate, key, args)
        api = dispatch_mcp(self.home, self.p, True)
        self.assertEqual(api("afterwork_browse", {"query": "看"})["total"], 1)
        self.assertEqual(api("afterwork_fetch", {"keys": [k]})["sources"][0]["text"], "hello")
        self.assertRaises(
            Problem, dispatch_mcp(self.home, self.p), "afterwork_fetch", {"keys": [k]}
        )

    def test_html_escapes_hints(self):
        self.save(hint="</script><script>throw 2</script>")
        self.assertNotIn("<script>throw", render(self.book).read_text())

    def test_cli_feedback_loop(self):
        app = Path(__file__).resolve().parents[1] / "aw"

        def call(*args):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-B", str(app), "--home", str(self.home), *args], cwd=self.p
                )
            )

        first = self.save(hint="写雨的时候")
        key = call("browse", "写雨")["cards"][0]["id"]
        self.assertEqual(key, first)
        follow = call(
            "note",
            "诗句",
            "borrow",
            "--via",
            key,
            "--hint",
            "旧句",
            "--quote",
            "留这行",
            "--file",
            "档案",
        )
        self.assertEqual(call("fetch", follow["id"])["sources"][0]["via"], [first])
