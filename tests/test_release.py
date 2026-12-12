import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, vault
from afterwork.finish import finish
from afterwork.receipt import report
from tools.build import build


class TestRelease(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.home = self.root / "store"
        self.source = self.root / "project"
        self.source.mkdir()

    def test_real_misclassification_can_be_reversed(self):
        job = jobs.create(self.home, self.source, "test")
        body = "An unused design contributed a curve.".encode()
        path = Path(jobs.write(job, "scratch", "important.txt", io.BytesIO(body)))
        done = finish(job)
        self.assertFalse(path.exists())
        self.assertEqual(done["clean"], ["tmp/important.txt"])
        to = self.source / "rescued.txt"
        vault.restore(job, "tmp/important.txt", to, recycle=True)
        self.assertEqual(to.read_bytes(), body)

    def test_neither_zone_retired_if_recycle_pack_fails(self):
        job = jobs.create(self.home, self.source, "test")
        items = [
            Path(jobs.write(job, r, "file", io.BytesIO(r.encode()))) for r in ("draft", "scratch")
        ]
        real = vault.pack

        def fail_once(*args, **kwargs):
            if kwargs.get("recycle"):
                raise OSError("simulated disk full")
            return real(*args, **kwargs)

        with patch.object(vault, "pack", side_effect=fail_once), self.assertRaises(OSError):
            finish(job)
        self.assertTrue(all(p.is_file() for p in items))
        self.assertEqual(finish(job)["state"], "closed")
        self.assertTrue(all(not p.exists() for p in items))

    def test_standalone_demo_and_nested_helper(self):
        app = self.root / "aw portable"
        build(app)
        env = {**os.environ, "AFTERWORK_HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"}

        def invoke(*args):
            return subprocess.check_output(
                [sys.executable, "-I", "-B", app, *args],
                cwd=self.source,
                env=env,
                stderr=subprocess.PIPE,
                timeout=25,
                text=True,
            )

        demo = json.loads(invoke("demo"))
        html = Path(demo["report"]).read_text(encoding="utf-8")
        self.assertIn("改过的看样", html)
        self.assertNotIn(str(self.root), html)
        self.assertEqual(len(demo["kept"]), 2)
        self.assertEqual(len(json.loads(invoke("verify", demo["id"]))), 3)
        invoke("run", "--", "sh", "-ec", 'echo foo | "$AFTERWORK_BIN" scratch f.txt')
        (other,) = [j for j in json.loads(invoke("list")) if j["id"] != demo["id"]]
        self.assertEqual(other["state"], "closed")
        invoke("restore", other["id"], "tmp/f.txt", "--to", "copy")
        self.assertEqual((self.source / "copy").read_text(), "foo\n")

    def test_free_text_does_not_become_html(self):
        job = jobs.create(self.home, self.source, "test")
        jobs.write(job, "deliver", "<kbd>.txt", io.BytesIO(b"x"), "<script>alert(1)</script>")
        finish(job)
        page = report(job).read_text(encoding="utf-8")
        self.assertIn("&lt;kbd&gt;", page)
        self.assertNotIn("<script>alert", page)

    def test_two_consecutive_tasks_one_editor(self):
        from afterwork.__main__ import dispatch_mcp

        api = dispatch_mcp(self.home, self.source)
        first = api("afterwork_start", {})
        self.assertEqual(first, api("afterwork_start", {}))
        api("afterwork_write", {"name": "example", "text": "note", "role": "scratch"})
        with self.assertRaises(jobs.Problem):
            api("afterwork_finish", {})
        api("afterwork_preview", {})
        api("afterwork_finish", {})
        second = api("afterwork_start", {})
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(api("afterwork_preview", {})["clean"], [])
