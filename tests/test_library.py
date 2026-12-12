"""The public fixture has the same graph shapes as a working linked notebook."""

import base64
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from afterwork import jobs, mcp
from afterwork.library import Library, Reader, verify

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "studio"


class LibraryTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.base = Path(holder.name).resolve()
        self.project = self.base / "project"
        self.project.mkdir()
        self.out = self.base / "moved"

    def put(self, name, text):
        dest = self.project / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_text(text, encoding="utf8")
        return dest

    def test_portable_copy_and_backlinks(self):
        shutil.copytree(SAMPLE, self.project, dirs_exist_ok=True)
        self.put("not-shared.md", "unrelated")
        store = Library(self.project)
        self.assertEqual(store.index()["documents"], 3)
        self.assertEqual(store.index()["images"], 2)
        self.assertIn("notes/clock.md", store.parents("notes/line.md"))
        self.assertEqual(store.index()["problems"], [])
        store.export(self.out)
        self.project.rename(self.base / "original")
        self.out.rename(self.project)
        self.assertTrue(verify(self.project)["verified"])
        repeated = Library(self.project / "files")
        self.assertEqual(store.content, repeated.content)
        self.assertNotIn("not-shared.md", repeated.content)
        self.assertNotIn(str(self.base).encode(), (self.project / "index.html").read_bytes())

    def test_quotes_in_order_and_two_pictures(self):
        self.put(
            "README.md",
            "# Tide\n\n> First view\n\nA working guess\n\n> Correction\n\n| ![a](x.png) | ![b](y.png) |",
        )
        for path in ("x.png", "y.png"):
            shutil.copyfile(SAMPLE / "prints" / "map.png", self.project / path)
        library = Library(self.project)
        self.assertEqual(library.index()["quote_lines"], 2)
        self.assertEqual(library.query("Correction")["matches"][0]["line"], 7)
        self.assertEqual(library.query("working")["matches"][0]["type"], "text")
        self.assertEqual(len(library.query(read="README.md")["links"]), 2)

    def test_cycles_nested_anchors_and_cjk(self):
        self.put(
            "README.md", "[note](chapters/a%20b.md#光--水)\n[again](chapters/a%20b.md#光--水-1)"
        )
        self.put("chapters/a b.md", "## 光 · 水\n[home](../README.md)\n## 光 · 水\n> 试一下")
        lib = Library(self.project)
        self.assertFalse(lib.issues)
        self.assertEqual(lib.index()["documents"], 2)
        self.assertEqual(len(lib.query("试")["matches"]), 1)

    def test_broken_fragment_and_missing_blocks_export(self):
        self.put("README.md", "[lost](lost.md) [bad](#section)")
        lib = Library(self.project)
        self.assertGreaterEqual(len(lib.issues), 2)
        self.assertRaises(jobs.Problem, lib.export, self.out)
        self.assertFalse(self.out.exists())

    def test_skip_code_and_remote(self):
        self.put(
            "README.md",
            "[site](https://example.org/a)\n~~~md\n[ignored](temp.md)\n~~~\n`[skip](wrong.md)`\n    [skip](wrong.md)",
        )
        lib = Library(self.project)
        self.assertFalse(lib.issues)
        self.assertEqual(lib.index()["links"], 0)

    def test_traversal_dotfiles_and_root(self):
        for desc in (
            "/tmp/a.md",
            "..%2Fa.md",
            "%2Ehidden.md",
            "a/../../private.md",
            "a%5Cb.md",
            "x%00.md",
            "a.zip",
        ):
            with self.subTest(desc=desc), self.assertRaises(jobs.Problem):
                self.put("README.md", f"[x]({desc})")
                Library(self.project)
        self.assertRaises(jobs.Problem, Library, self.project, "../bad.md")

    def test_block_link_escapes_and_bad_image(self):
        self.put("README.md", "[a](link.md) [b](alias/page.md) ![c](x.jpg)")
        target = self.base / "page.md"
        target.write_text("should stay private")
        (self.project / "link.md").symlink_to(target)
        (self.project / "alias").symlink_to(self.base, target_is_directory=True)
        self.put("x.jpg", "no jpg")
        data = Library(self.project)
        self.assertEqual(list(data.content), ["README.md"])
        self.assertRaises(jobs.Problem, Reader, data)

    def test_no_overwrite_no_source_export(self):
        self.put("README.md", "v1")
        lib = Library(self.project)
        self.assertRaises(jobs.Problem, lib.export, self.project / "inside")
        self.out.mkdir()
        self.assertRaises(FileExistsError, lib.export, self.out)
        self.put("README.md", "v2")
        self.assertRaises(jobs.Problem, lib.export, self.base / "after-change")

    def test_corrupt_snapshot_and_reader(self):
        self.put("README.md", "example")
        Library(self.project).export(self.out)
        f = self.out / "files" / "README.md"
        f.write_text("edited")
        self.assertRaises(jobs.Problem, verify, self.out)
        f.write_text("example")
        (self.out / "index.html").write_text("different")
        self.assertRaises(jobs.Problem, verify, self.out)

    def test_escaping_and_no_unlinked_reads(self):
        self.put("README.md", "</script><script>throw 1</script>")
        self.put("else.md", "unrelated writing")
        lib = Library(self.project)
        self.assertNotIn(b"<script>throw", lib.html())
        self.assertNotIn(b"unrelated writing", lib.html())
        self.assertRaises(jobs.Problem, lib.query, read="else.md")
        self.assertRaises(jobs.Problem, lib.query, find="x", read="README.md")

    def test_read_only_protocol(self):
        reader = Reader(Library(SAMPLE))
        conn = mcp._Connection(None, library=reader)
        conn.ready = True
        conn.version = "2025-11-25"

        def call(op, **params):
            return conn.request(dict(jsonrpc="2.0", id=len(conn.seen), method=op, params=params))

        tools = call("tools/list")["result"]["tools"]
        self.assertEqual({x["name"] for x in tools}, reader.names)
        self.assertTrue(all(x["annotations"]["readOnlyHint"] for x in tools))
        for op in ("afterwork_start", "afterwork_finish", "afterwork_write", "afterwork_fetch"):
            self.assertEqual(call("tools/call", name=op)["error"]["code"], -32602)
        for args in ({"read": "../README.md"}, {"read": "missing.md"}, {"bogus": True}):
            self.assertTrue(
                call("tools/call", name="afterwork_library", arguments=args)["result"]["isError"]
            )
        response = call(
            "tools/call", name="afterwork_image", arguments={"path": "prints/map.png"}
        )["result"]
        self.assertEqual(
            base64.b64decode(response["content"][0]["data"]),
            (SAMPLE / "prints" / "map.png").read_bytes(),
        )

    def test_cli_no_private_store_and_link_exit(self):
        def run(*args):
            return subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "aw"),
                    "--home",
                    str(self.base / "store"),
                    "library",
                    "--project",
                    str(self.project),
                    *args,
                ],
                capture_output=True,
                text=True,
                check=False,
            )

        self.put("README.md", "> approved")
        found = run("--find", "approved")
        self.assertEqual(json.loads(found.stdout)["matches"][0]["type"], "quote")
        self.assertFalse((self.base / "store").exists())
        self.put("README.md", "[oops](x.md)")
        self.assertEqual(run().returncode, 2)
