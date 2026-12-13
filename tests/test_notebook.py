import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, mcp
from afterwork.__main__ import dispatch_mcp
from afterwork.book import render
from afterwork.crossing import seed
from afterwork.notebook import MAX_TEXT, Notebook
from afterwork.retention import collect


class NotebookTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.project = self.root / "站点"
        self.project.mkdir()
        self.home = self.root / "私库"
        self.book = Notebook(self.home, self.project)
        self.file = self.project / "v1.txt"
        self.file.write_text("雨停了")

    def note(self, kind="use", **kwargs):
        return self.book.note("封面", kind, "把这行留下", file=self.file.name, **kwargs)["id"]

    def test_no_store_for_empty_lookup(self):
        self.assertEqual(self.book.recall()["scopes"], {})
        self.assertFalse(self.home.exists())

    def test_project_isolation_and_read_stored_bytes(self):
        key = self.note(reading="猜测", at="下边")
        self.file.write_text("新版本")
        self.assertEqual(Notebook(self.home, self.project).read(key)["text"], "雨停了")
        other = self.root / "别处"
        other.mkdir()
        self.assertRaises(jobs.Problem, Notebook(self.home, other).read, key)
        self.assertNotIn("reading", self.book.recall("封面")["records"][0])
        self.assertEqual(self.book.read(key)["record"]["reading"], "猜测")

    def test_replacement_not_global(self):
        old = self.note()
        self.assertRaises(
            jobs.Problem, self.book.note, "封底", "avoid", "这里不要", self.file.name, replaces=old
        )
        self.assertRaises(jobs.Problem, self.note, "try", replaces=old)
        new = self.note("avoid", replaces=old, watch="样稿字样")
        self.assertEqual(self.book.read(old)["record"]["replaced_by"], new)
        self.assertRaises(jobs.Problem, self.note, replaces=old)
        self.assertEqual(self.book.recall("封面")["records"][0]["id"], new)
        self.assertEqual(len(self.book.entries(history=True)), 2)
        self.assertEqual(self.book.check("封面", "x\n样稿字样")["matches"][0]["line"], 2)
        self.assertFalse(self.book.check("封底", "样稿字样")["matches"])
        self.book.note("封面", "retire", "这次撤销限制", replaces=new)
        self.assertFalse(self.book.entries())
        self.assertFalse(self.book.check("封面", "样稿字样")["matches"])
        self.assertIsNone(self.book.read(new)["text"])
        self.book.take(new, self.root / "recovered")
        self.assertEqual((self.root / "recovered").read_text(), "雨停了")

    def test_duplicate_evidence_and_bounded_scope(self):
        k = self.note()
        self.note("try")
        self.assertEqual(len(list(self.book.folder.glob("*.blob"))), 1)
        pack = self.book.handoff(["封面", "缺项"], 9)
        self.assertEqual(pack["missing_scopes"], ["缺项"])
        self.assertEqual(pack["originals"], {k: "雨停了"})
        self.assertEqual(len(pack["deferred"]), 1)
        self.assertRaises(jobs.Problem, self.book.handoff, [], 20)
        self.assertRaises(jobs.Problem, self.book.handoff, ["封面"], True)
        self.assertRaises(jobs.Problem, self.book.handoff, ["封面"], 9999999)

    def test_traversal_link_and_external_targets(self):
        (self.project / "link").symlink_to(self.file)
        (self.project / "parent").symlink_to(self.project)
        for p in ["link", "parent/v1.txt", "../站点/v1.txt", str(self.file)]:
            with self.subTest(p=p), self.assertRaises((OSError, ValueError)):
                self.book.note("标题", "use", "好", p)
        k = self.note()
        self.assertRaises(FileExistsError, self.book.take, k, self.file)
        self.assertRaises(ValueError, self.book.take, k, self.book.folder / "copy")

    def test_modified_after_registration_rejected(self):
        job = jobs.create(self.home, self.project, "test")
        p = Path(jobs.write(job, "draft", "copy", io.BytesIO(b"v1")))
        p.write_bytes(b"v2")
        self.assertRaises(jobs.Problem, self.book.note, "题", "use", "留", "drafts/copy", job=job)
        p.rename(p.parent / "moved")
        self.assertRaises(jobs.Problem, self.book.note, "题", "use", "留", "drafts/moved", job=job)

    def test_other_job_not_allowed(self):
        outside = self.root / "另一个项目"
        outside.mkdir()
        job = jobs.create(self.home, outside, "test")
        jobs.write(job, "draft", "secret.txt", io.BytesIO(b"secret"))
        self.assertRaises(
            jobs.Problem, self.book.note, "域", "use", "留", "drafts/secret.txt", job=job
        )

    def test_evidence_survives_actual_gc(self):
        b, ids = seed(self.root)
        key = b.recall("乘客海报")["records"][0]["id"]
        self.assertEqual(b.read(key)["record"]["kind"], "avoid")
        self.assertIsNone(b.read(key)["text"])
        b.take(key, self.root / "before")
        original = (self.root / "before").read_text()
        path = b.home / ids[0] / "recycle.zip"
        self.assertTrue(path.exists())
        with patch(
            "afterwork.retention.time.time_ns", return_value=time.time_ns() + 12 * 86400 * 10**9
        ):
            collect(b.home, 7, apply=True)
        self.assertFalse(path.exists())
        b.take(key, self.root / "取回")
        self.assertEqual((self.root / "取回").read_text(), original)
        self.assertTrue(b.check("乘客海报", original)["matches"])
        self.assertFalse(b.check("值班室", original)["matches"])

    def test_damage_stops_restore(self):
        k = self.note()
        next(self.book.folder.glob("*.blob")).write_bytes(b"bad")
        self.assertRaises(jobs.Problem, self.book.read, k)
        out = self.root / "never"
        self.assertRaises(jobs.Problem, self.book.take, k, out)
        self.assertFalse(out.exists())
        self.assertRaises(jobs.Problem, render, self.book)
        self.assertRaises(jobs.Problem, self.note)

    def test_metadata_damage(self):
        self.note()
        p = self.book.folder / "00001.json"
        p.write_text(p.read_text().replace("这行", "那行"))
        self.assertRaises(jobs.Problem, self.book.recall)

    def test_binary_and_big(self):
        for payload in (b"\xff\x00", b"X" * (MAX_TEXT + 2)):
            self.file.write_bytes(payload)
            key = self.note()
            self.assertIsNone(self.book.read(key)["text"])
            self.assertIn(key, self.book.handoff(["封面"])["deferred"])
            out = self.root / key
            self.book.take(key, out)
            self.assertEqual(out.read_bytes(), payload)

    def test_export_stays_inert(self):
        danger = "</script><script>alert(1)</script>"
        self.file.write_text(danger)
        self.book.note("页", "try", danger, self.file.name)
        out = render(self.book, self.root / "例.html")
        contents = out.read_text()
        self.assertNotIn(danger, contents)
        self.assertNotIn(str(self.project), contents)
        self.assertRaises(FileExistsError, render, self.book, out)

    def test_project_replaced(self):
        self.note()
        self.project.rename(self.root / "old")
        self.project.mkdir()
        self.assertRaises(jobs.Problem, self.book.recall)
        self.assertFalse(Notebook(self.home, self.project).entries())

    def test_mcp_notes_opt_in_and_two_sessions(self):
        with self.assertRaises(jobs.Problem):
            dispatch_mcp(self.home, self.project)("afterwork_recall", {})
        fn = dispatch_mcp(self.home, self.project, True)
        fn("afterwork_start", {})
        fn("afterwork_write", {"role": "draft", "name": "v.txt", "text": "原件"})
        fn("afterwork_preview", {})
        answer = fn(
            "afterwork_note", {"scope": "s", "kind": "try", "quote": "试", "file": "drafts/v.txt"}
        )
        self.assertRaises(jobs.Problem, fn, "afterwork_finish", {})
        fn("afterwork_preview", {})
        fn("afterwork_finish", {})
        new = dispatch_mcp(self.home, self.project, True)
        self.assertEqual(new("afterwork_recall", {})["scopes"], {"s": 1})
        self.assertEqual(new("afterwork_read", {"key": answer["id"]})["text"], "原件")
        self.assertEqual(
            new("afterwork_handoff", {"scopes": ["s"]})["originals"][answer["id"]], "原件"
        )
        self.assertEqual(len(mcp._tools("2025-06-18", True)), 11)
        self.assertRaises(
            jobs.Problem,
            mcp._validate,
            "afterwork_note",
            {"scope": "s", "kind": "try", "quote": "试"},
        )
        self.assertRaises(jobs.Problem, mcp._validate, "afterwork_handoff", {"scopes": "not-list"})

    def test_cli_from_project(self):
        app = Path(__file__).resolve().parents[1] / "aw"

        def call(*args, body="", status=0):
            p = subprocess.run(
                [sys.executable, "-B", str(app), "--home", str(self.home), *args],
                cwd=self.project,
                text=True,
                input=body,
                check=False,
                capture_output=True,
            )
            self.assertEqual(p.returncode, status, p.stderr)
            return json.loads(p.stdout)

        ans = call(
            "note",
            "路牌",
            "avoid",
            "--file",
            "v1.txt",
            "--quote",
            "-",
            "--watch",
            "倒计时",
            body="不要倒计时",
        )
        self.assertIsNone(call("read", ans["id"])["text"])
        package = call("handoff", "路牌")
        self.assertEqual(package["source_bytes"], 0)
        self.assertEqual(package["records"][0]["quote"], "不要倒计时")
        self.assertEqual(package["records"][0]["withheld"], "rejected")
        self.assertNotIn("雨停了", str(package))
        self.assertEqual(
            call("check", "路牌", body="倒计时", status=2)["matches"][0]["id"], ans["id"]
        )
        self.assertEqual(call("check", "外牌", body="倒计时")["rules"], 0)
        self.assertTrue(Path(call("book")["book"]).is_file())

    def test_manual_menu_uses_project_relative_file(self):
        from afterwork.menu import record_review

        with (
            patch("builtins.input", side_effect=["v1.txt", "封面", "3", "试做", "", ""]),
            patch("afterwork.menu.sys.platform", "linux"),
            patch("webbrowser.open"),
            patch("builtins.print"),
        ):
            record_review(self.home, self.project)
        self.assertEqual(self.book.entries()[0]["kind"], "try")

    def test_mock_mac_selection(self):
        from afterwork.menu import record_review

        result = subprocess.CompletedProcess([], 0, str(self.file) + "\n", "")
        with (
            patch("afterwork.menu.sys.platform", "darwin"),
            patch("afterwork.menu.subprocess.run", return_value=result) as launch,
            patch("builtins.input", side_effect=["屏幕", "2", "不喜欢", "", ""]),
            patch("webbrowser.open"),
            patch("builtins.print"),
        ):
            record_review(self.home, self.project)
        self.assertEqual(launch.call_args[0][0][-1], str(self.project))
        self.assertEqual(self.book.entries()[0]["kind"], "avoid")
