"""A producer can describe its own files. Observing an ordinary command proves less."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import changes, jobs, origin, producer, tidy

AW = Path(os.environ.get("TEST_AFTERWORK", Path(__file__).resolve().parents[1] / "aw")).resolve()


class OriginTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "quiet project"
        self.project.mkdir()
        self.home = self.base / "store"
        self.out = self.project / "artifact.dat"

    def call(self, *args):
        return subprocess.run(
            [sys.executable, "-B", AW, "--home", self.home, *args],
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=12,
        )

    def tag(self, path):
        if not producer.mark(path, "sample", "collect", "asset", "12ef"):
            self.skipTest("filesystem does not support user attributes")

    def test_created_renamed_copied_edited(self):
        self.out.write_bytes(b"original")
        self.tag(self.out)
        new = self.out.rename(self.project / "renamed")
        result = json.loads(self.call("origin", new).stdout)
        self.assertEqual((result["role"], result["batch"]), ("asset", "12ef"))
        self.assertNotIn(str(self.base), str(result))
        self.assertEqual(new.read_bytes(), b"original")
        shutil.copy2(new, self.out)
        self.assertNotEqual(json.loads(self.call("origin", self.out).stdout)["state"], "declared")
        new.write_bytes(b"edited")
        self.assertEqual(json.loads(self.call("origin", new).stdout)["state"], "stale")
        self.assertFalse(self.home.exists())

    def test_unknown_and_unavailable(self):
        self.out.touch()
        with patch.object(producer, "_attribute", side_effect=OSError):
            self.assertFalse(producer.mark(self.out, "build", "emit", "cache"))
            self.assertIsNone(producer.declared(self.out))
        self.assertFalse(producer.mark(self.out, "x", "write", "delete"))
        self.assertFalse(producer.mark(self.out, "/private/name", "write", "cache"))
        self.assertFalse(producer.mark(self.out, "x", "write", "cache", "sensitive"))
        with patch.dict(os.environ, AFTERWORK_NO_ORIGIN="1"):
            self.assertFalse(producer.mark(self.out, "x", "write", "cache"))
        self.assertEqual(json.loads(self.call("origin", self.out).stdout), {"state": "unknown"})

    def test_links_are_not_producers(self):
        self.out.touch()
        link = self.project / "symlink"
        link.symlink_to(self.out)
        self.assertFalse(producer.mark(link, "x", "make", "cache"))
        os.link(self.out, self.project / "duplicate")
        self.assertFalse(producer.mark(self.out, "x", "make", "cache"))
        self.assertRaises(jobs.Problem, origin.lookup, self.home, self.project, link)

    def test_misplaced_input_vetoes_cache_move(self):
        cache = self.project / "build-cache"
        cache.mkdir()
        (cache / "CACHEDIR.TAG").write_bytes(tidy.TAG)
        asset = cache / "source.wav"
        asset.write_bytes(b"asset")
        self.tag(asset)
        with self.assertRaisesRegex(jobs.Problem, "source.wav"):
            tidy.plan(self.home, self.project, cache.name)
        asset.write_bytes(b"other")
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, cache.name)

    def test_self_declaration_never_grants_permission(self):
        self.out.touch()
        producer.mark(self.out, "sample", "write", "cache")
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, self.out.name)

    def test_short_run_no_context_and_changed_files_unclaimed(self):
        old = self.project / "old"
        old.write_text("existing")
        cmd = "printf OK; mv old renamed; echo changed >> renamed; echo data > artifact.dat; echo secret > .env"
        r = self.call("run", "--quiet", "--", "/bin/sh", "-ec", cmd)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "OK", ""))
        seen = json.loads(self.call("origin", self.out.name).stdout)
        self.assertEqual((seen["state"], seen["during"]), ("observed", "sh"))
        self.assertEqual(json.loads(self.call("origin", "renamed").stdout)["state"], "unknown")
        self.assertEqual(json.loads(self.call("origin", ".env").stdout)["state"], "unknown")
        self.assertNotIn(self.out.name, next(self.home.rglob("seen.json")).read_text())
        self.out.write_text("another version")
        self.assertEqual(json.loads(self.call("origin", self.out.name).stdout)["state"], "stale")

    def test_live_before_child_exits(self):
        p = subprocess.Popen(
            [
                sys.executable,
                "-B",
                AW,
                "--home",
                self.home,
                "run",
                "--quiet",
                "--",
                sys.executable,
                "-c",
                "import time,pathlib;pathlib.Path('artifact.dat').touch();time.sleep(15)",
            ],
            cwd=self.project,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 7
            while not list(self.home.rglob("seen.json")) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertIsNone(p.poll())
            data = json.loads(self.call("origin", self.out.name).stdout)
            self.assertEqual(data["phase"], "live")
        finally:
            if p.poll() is None:
                p.terminate()
            p.communicate(timeout=5)

    def test_index_is_bounded_and_project_specific(self):
        before = changes.snapshot(self.project)
        self.out.touch()
        (self.project / "second").touch()
        with patch.object(origin, "CAP", 1):
            origin.remember(
                self.home, self.project, before, changes.snapshot(self.project), "Stop"
            )
        self.assertEqual(len(json.loads(next(self.home.rglob("seen.json")).read_text())), 1)
        self.project.rename(self.base / "previous")
        self.project.mkdir()
        self.out.touch()
        self.assertNotEqual(origin.lookup(self.home, self.project, self.out)["state"], "observed")

    def test_disabled_and_quiet_preserves_child_streams(self):
        p = self.call(
            "run",
            "--no-changes",
            "--quiet",
            "--",
            "sh",
            "-c",
            "touch artifact.dat; echo hello; echo note >&2",
        )
        self.assertEqual((p.stdout, p.stderr, p.returncode), ("hello\n", "note\n", 0))
        self.assertFalse((self.home / "changes").exists())
        self.assertEqual(self.call("run", "--quiet", "--", "sh", "-c", "exit 13").returncode, 13)
