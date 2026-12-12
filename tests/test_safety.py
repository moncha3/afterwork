"""Exercise the user-facing CLI against disposable workspaces, without a model."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AW = Path(__file__).resolve().parents[1] / "aw"


class SafetyTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.project = self.root / "用户 项目"
        self.project.mkdir()
        self.env = dict(
            PATH=os.pathsep.join([str(Path(sys.executable).parent), os.defpath]),
            HOME=str(self.root),
            TMPDIR=str(self.root),
            TEMP=str(self.root),
            TMP=str(self.root),
            AFTERWORK_HOME=str(self.root / "任务库"),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONNOUSERSITE="1",
            PYTHONUTF8="1",
        )

    def cli(self, *args, data=b"", code=0):
        proc = subprocess.run(
            [sys.executable, "-B", AW, *args],
            cwd=self.project,
            env=self.env,
            input=data,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, code, (args, proc.stdout, proc.stderr))
        return proc.stdout.decode("utf-8")

    def info(self, *args, code=0):
        return json.loads(self.cli(*args, code=code))

    def start(self):
        task = self.info("start")
        self.job = Path(task["workspace"])
        self.key = task["id"]

    def write(self, role, name, text="original"):
        return Path(self.cli(role, "--job", self.key, name, data=text.encode()).strip())

    def test_unregistered_and_project_files_never_become_ours(self):
        (self.project / ".gitignore").write_text("tmp/\n")
        (self.project / "tmp").mkdir()
        original = self.project / "tmp/data.txt"
        original.write_bytes(b"only local copy")
        self.start()
        ours = self.write("scratch", "data.txt", "only local copy")
        unknown = self.job / "tmp/unknown.txt"
        unknown.write_bytes(original.read_bytes())
        self.cli("scratch", "--job", self.key, "unknown.txt", data=b"claimed", code=1)
        result = self.info("finish", self.key)
        self.assertEqual(result["clean"], ["tmp/data.txt"])
        self.assertIn("tmp/unknown.txt", result["kept"])
        self.assertFalse(ours.exists())
        for file in (unknown, original):
            self.assertEqual(file.read_bytes(), b"only local copy")

    def test_replacement_even_with_same_bytes_and_mtime_is_retained(self):
        self.start()
        path = self.write("scratch", "image.png")
        original = path.stat()
        temp = path.with_name("new.png")
        temp.write_bytes(path.read_bytes())
        os.utime(temp, ns=(original.st_atime_ns, original.st_mtime_ns))
        temp.replace(path)
        self.assertNotEqual(path.stat().st_ino, original.st_ino)
        draft = self.write("draft", "乙稿.txt")
        draft.write_bytes(b"my edits")
        result = self.info("finish", self.key)
        self.assertCountEqual(result["kept"], ["tmp/image.png", "drafts/乙稿.txt"])
        self.assertEqual(path.read_bytes(), b"original")
        self.assertEqual(draft.read_bytes(), b"my edits")
        self.assertFalse((self.job / "archive.zip").exists())

    def test_links_cannot_redirect_removal(self):
        self.start()
        old = self.project / "private.txt"
        old.write_bytes(b"private copy")
        link = self.write("scratch", "link.txt")
        link.unlink()
        link.symlink_to(old)
        shared = self.write("scratch", "shared.dat")
        os.link(shared, self.project / "new-copy.dat")
        result = self.info("finish", self.key)
        self.assertCountEqual(result["kept"], ["tmp/link.txt", "tmp/shared.dat"])
        self.assertTrue(link.is_symlink())
        self.assertTrue(shared.samefile(self.project / "new-copy.dat"))
        self.assertEqual(old.read_bytes(), b"private copy")

    def test_name_and_directory_escapes_are_rejected(self):
        self.start()
        ours = self.write("scratch", "still-here")
        (self.job / "tmp/alias").symlink_to(self.project)
        for name in ("../out/hidden", str(self.project / "hidden"), "alias/hidden"):
            self.cli("scratch", "--job", self.key, name, data=b"bad", code=1)
        self.assertFalse((self.job / "out/hidden").exists())
        (self.job / "tmp").rename(self.job / "saved")
        (self.job / "tmp").symlink_to(self.project)
        self.cli("scratch", "--job", self.key, "hidden", data=b"bad", code=1)
        self.cli("finish", self.key, code=1)
        self.assertFalse((self.project / "hidden").exists())
        self.assertEqual((self.job / "saved" / ours.name).read_bytes(), b"original")

    def test_held_run_preview_keep_and_finish(self):
        child = """
import os, subprocess
from pathlib import Path
env = os.environ
assert Path.cwd() == Path(env["AFTERWORK_PROJECT"])
assert env["AFTERWORK_TMP"] == env["TMPDIR"] == env["TEMP"] == env["TMP"]
for name in ("keep.txt", "work.txt"):
    subprocess.run([env["AFTERWORK_BIN"], "scratch", name], input=b"generated", check=True)
Path(env["TMPDIR"], "direct.txt").write_bytes(b"unregistered")
"""
        self.cli("run", "--hold", "--plain", "--", sys.executable, "-B", "-c", child)
        (task,) = self.info("list")
        self.assertEqual(task["state"], "paused")
        key = task["id"]
        job = Path(self.info("status", key)["workspace"])
        self.info("keep", key, "tmp/keep.txt")

        def snapshot():
            return {
                p.relative_to(job): (p.stat().st_mtime_ns, p.read_bytes())
                for p in job.rglob("*")
                if p.is_file()
            }

        before = snapshot()
        plan = self.info("preview", key)
        self.assertEqual(before, snapshot())
        self.assertEqual(plan["clean"], ["tmp/work.txt"])
        self.assertCountEqual(plan["kept"], ["tmp/keep.txt", "tmp/direct.txt"])
        result = self.info("finish", key)
        self.assertEqual(result["state"], "closed")
        self.assertFalse((job / "tmp/work.txt").exists())
        self.assertEqual((job / "tmp/keep.txt").read_bytes(), b"generated")
        self.assertEqual((job / "tmp/direct.txt").read_bytes(), b"unregistered")
        self.assertEqual(result, self.info("finish", key))

    def test_new_reference_after_preview_blocks_all_work_until_fixed(self):
        self.start()
        asset = self.write("scratch", "hero.jpg")
        draft = self.write("draft", "乙稿.txt")
        self.assertFalse(self.info("preview", self.key)["problems"])
        page = self.write("deliver", "index.html", "<img src='../tmp/hero.jpg'>")
        blocked = self.info("finish", self.key, code=2)
        self.assertEqual(blocked["state"], "blocked")
        self.assertIn("out/index.html", str(blocked["problems"]))
        self.assertTrue(asset.exists() and draft.exists())
        self.assertFalse((self.job / "archive.zip").exists())
        page.write_text("<img src='hero.jpg'>")
        self.write("deliver", "hero.jpg")
        self.assertEqual(self.info("finish", self.key)["state"], "closed")
        self.assertFalse(asset.exists() or draft.exists())
        self.assertEqual((page.parent / "hero.jpg").read_bytes(), b"original")
        restored = self.project / "取回.txt"
        self.info("restore", self.key, "drafts/乙稿.txt", "--to", restored)
        self.assertEqual(restored.read_bytes(), b"original")

    def test_archive_cannot_lose_a_scratch_resource(self):
        self.start()
        image = self.write("scratch", "handle.png")
        draft = self.write("draft", "乙稿.svg", "<image href='../tmp/handle.png'/>")
        blocked = self.info("finish", self.key, code=2)
        self.assertIn("drafts/乙稿.svg", str(blocked["problems"]))
        self.assertTrue(image.exists() and draft.exists())
        self.info("keep", self.key, "tmp/handle.png")
        self.assertEqual(self.info("finish", self.key)["archive"], ["drafts/乙稿.svg"])
        self.assertTrue(image.exists())

    def test_replaced_project_is_not_a_valid_target(self):
        self.start()
        image = self.write("scratch", "keep.png")
        self.project.rename(self.root / "original")
        self.project.mkdir()
        self.cli("finish", self.key, code=1)
        self.assertEqual(image.read_bytes(), b"original")
        self.assertEqual(list(self.project.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
