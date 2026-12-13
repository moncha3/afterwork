"""Rejected content stays out of reference channels, including under a different name."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, mcp, shelf
from afterwork.__main__ import dispatch_mcp
from afterwork.book import render
from afterwork.library import Library, Reader, verify
from afterwork.notebook import Notebook


class ReferenceBoundaryTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name).resolve()
        self.home = self.base / "private"
        self.project = self.base / "project"
        self.project.mkdir()
        self.book = Notebook(self.home, self.project)
        self.api = dispatch_mcp(self.home, self.project, True)
        self.bad = "the-unwanted-original-line"
        self.quote = "The pause lasts too long."

    def note(self, name, kind, scope="timing", text=None, **kwargs):
        path = self.project / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text or self.bad)
        return self.book.note(scope, kind, self.quote, file=name, **kwargs)["id"]

    def test_quote_only_keeps_no_original(self):
        with patch.object(self.book, "_capture", side_effect=AssertionError):
            record = self.book.note("timing", "avoid", self.quote)
        self.assertIsNone(record["sha256"])
        self.assertFalse(list(self.book.folder.glob("*.blob")))
        pack = self.book.handoff(["timing"])
        self.assertEqual(pack["records"][0]["withheld"], "quote-only")
        self.assertEqual(pack["records"][0]["quote"], self.quote)
        self.assertEqual(pack["source_bytes"], 0)
        self.assertFalse(pack["deferred"])
        self.assertFalse(pack["originals"])
        self.assertRaises(jobs.Problem, self.book.take, record["id"], self.base / "file")
        self.assertFalse((self.base / "file").exists())
        self.assertTrue(render(self.book, self.base / "book.html").exists())
        self.book.note("timing", "retire", "withdraw", replaces=record["id"])
        self.assertEqual(self.book.handoff(["timing"])["records"], [])

    def test_cli_and_mcp_no_file(self):
        tool = Path(__file__).resolve().parents[1] / "aw"
        result = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    str(tool),
                    "--home",
                    str(self.home),
                    "note",
                    "spacing",
                    "avoid",
                    "--quote",
                    self.quote,
                ],
                cwd=self.project,
            )
        )
        self.assertIsNone(result["sha256"])
        self.api("afterwork_start", {})
        args = {"scope": "timing", "kind": "avoid", "quote": self.quote}
        mcp._validate("afterwork_note", args)
        self.api("afterwork_note", args)
        self.assertFalse(list(self.book.folder.glob("*.blob")))
        for kind in ("use", "borrow", "try"):
            self.assertRaises(jobs.Problem, self.book.note, "scope", kind, self.quote)
            self.assertRaises(jobs.Problem, mcp._validate, "afterwork_note", dict(args, kind=kind))

    def test_renamed_duplicate_and_history_do_not_reveal_text(self):
        renamed = self.note("different.txt", "use", "second")
        denied = self.note("draft.txt", "avoid", reading=self.bad, hint=self.bad)
        with patch.object(Notebook, "_copy", side_effect=AssertionError):
            for name, args in [
                ("afterwork_handoff", {"scopes": ["second"]}),
                ("afterwork_handoff", {"scopes": ["timing"]}),
                ("afterwork_recall", {"scope": "timing", "history": True}),
                ("afterwork_read", {"key": denied}),
                ("afterwork_read", {"key": renamed}),
                ("afterwork_fetch", {"keys": [denied, renamed], "history": True}),
                ("afterwork_browse", {"history": True}),
            ]:
                with self.subTest(name=name):
                    answer = self.api(name, args)
                    self.assertNotIn(self.bad, str(answer))
                    self.assertNotIn("draft.txt", str(answer))
            self.assertNotIn(self.bad, render(self.book, self.base / "offline.html").read_text())
        self.assertEqual(self.book.read(renamed)["record"]["withheld"], "same-content")
        self.assertEqual(self.book.read(denied)["record"]["quote"], self.quote)
        self.book.take(denied, self.base / "explicit")
        self.assertEqual((self.base / "explicit").read_text(), self.bad)

    def test_active_approval_and_new_revision_still_available(self):
        old = self.note("v.txt", "avoid")
        new = self.note("better.txt", "use", text="new", replaces=old)
        pack = self.book.handoff(["timing"], 3)
        self.assertEqual(pack["originals"], {new: "new"})
        self.assertEqual(shelf.fetch(self.book, [old], True)["source_bytes"], 0)
        self.assertEqual(self.book.read(new)["text"], "new")

    def test_budget_and_no_implicit_fetch(self):
        self.note("bad.txt", "avoid", text="x")
        wanted = self.note("good.txt", "use", text="abc")
        pack = self.book.handoff(["timing"], 3)
        self.assertEqual(pack["originals"], {wanted: "abc"})
        self.assertFalse(pack["deferred"])

    def test_archive_source_not_in_notebook_context(self):
        key = self.note("ARCHIVE/manual.md", "use")
        self.assertIsNone(self.book.read(key)["text"])
        self.assertEqual(self.book.handoff(["timing"])["originals"], {})

    def test_rejection_arriving_during_read(self):
        key = self.note("file", "use")
        real = self.book._evidence

        def changed(row):
            answer = real(row)
            self.note("copy", "avoid", scope="elsewhere")
            return answer

        with patch.object(self.book, "_evidence", side_effect=changed):
            self.assertRaises(jobs.Problem, self.book.read, key)

    def test_archive_links_are_not_opened_or_exported(self):
        from afterwork import library

        (self.project / "README.md").write_text(
            "[notes](current.md) [other](%41rchive/bad.md) ![old](旧作区/art.png)"
        )
        (self.project / "current.md").write_text("good [more](deep/rejected/item.md)")
        (self.project / "Archive").mkdir()
        (self.project / "Archive/bad.md").write_text(self.bad)
        opened = []
        real = library._read

        def track(path, *args):
            opened.append(path.name)
            return real(path, *args)

        with patch.object(library, "_read", side_effect=track):
            lib = Library(self.project)
        self.assertEqual(opened, ["README.md", "current.md"])
        self.assertFalse(lib.query(find=self.bad)["matches"])
        self.assertEqual(len(lib.query(find="good")["matches"]), 1)
        reader = Reader(lib)
        self.assertRaises(
            jobs.Problem, reader.call, "afterwork_library", {"read": "Archive/bad.md"}
        )
        self.assertRaises(jobs.Problem, reader.call, "afterwork_image", {"path": "旧作区/art.png"})
        self.assertRaises(jobs.Problem, Library, self.project, "Archive/bad.md")
        self.assertRaises(jobs.Problem, Library, self.project / "Archive", "bad.md")
        out = self.base / "bundle"
        lib.export(out)
        self.assertTrue(verify(out)["verified"])
        self.assertFalse((out / "files/Archive").exists())
        self.assertNotIn(self.bad, (out / "index.html").read_text())

    def test_substrings_not_filtered(self):
        (self.project / "README.md").write_text("[page](archive-notes.md)")
        (self.project / "archive-notes.md").write_text("available")
        self.assertEqual(Library(self.project).query(read="archive-notes.md")["text"], "available")
