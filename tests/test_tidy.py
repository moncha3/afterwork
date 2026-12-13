"""The object left behind must still work, and undo may never overwrite later work."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, tidy


class TidyTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name).resolve()
        self.home = self.base / "store"
        self.project = self.base / "project"
        self.project.mkdir()
        self.copy = self.project / "old"
        self.ref = self.base / "keep"
        for folder in [self.copy, self.ref]:
            folder.mkdir()
            (folder / "sub").mkdir()
            (folder / "sub" / "log.txt").write_bytes(b"data")
        self.file = self.copy / "sub" / "log.txt"

    def run_tidy(self, token=None):
        return tidy.tidy(self.home, self.project, "old", self.ref, token)

    def test_dry_then_apply_then_undo(self):
        plan = self.run_tidy()
        self.assertEqual(plan["snapshot"]["files"], 1)
        self.assertFalse(self.home.exists())
        receipt = self.run_tidy(plan["token"])
        self.assertFalse(self.copy.exists())
        self.assertEqual((self.ref / "sub/log.txt").read_bytes(), b"data")
        shutil.rmtree(self.ref)
        tidy.undo(self.home, receipt["undo"])
        self.assertEqual(self.file.read_bytes(), b"data")
        self.assertRaises(jobs.Problem, tidy.undo, self.home, receipt["undo"])

    def test_overwrite_blocked_at_os_level(self):
        for item in [self.copy, self.file]:
            other = self.base / item.name
            if item.is_dir():
                other.mkdir()
            else:
                other.write_text("new")
            with self.assertRaises(FileExistsError):
                tidy._exclusive(item, other, list(tidy._uid(item.stat())))
            self.assertTrue(item.exists())
            self.assertTrue(other.exists())
        self.assertEqual(other.read_text(), "new")

    def test_missing_unique_hidden_and_edited(self):
        for name in ["personal.txt", ".notes"]:
            extra = self.copy / name
            extra.write_text("one line")
            self.assertRaises(jobs.Problem, self.run_tidy)
            extra.unlink()
        self.file.write_text("more")
        self.assertRaises(jobs.Problem, self.run_tidy)

    def test_execute_bit_and_empty_dirs(self):
        self.file.chmod(0o700)
        self.assertRaises(jobs.Problem, self.run_tidy)
        self.file.chmod(0o600)
        (self.copy / "empty").mkdir()
        self.assertRaises(jobs.Problem, self.run_tidy)

    def test_changed_keeper_and_same_bytes_replaced(self):
        plan = self.run_tidy()
        ref = self.ref / "sub/log.txt"
        ref.write_bytes(b"gone")
        self.assertRaises(jobs.Problem, self.run_tidy, plan["token"])
        ref.write_bytes(b"data")
        plan = self.run_tidy()
        self.file.rename(self.base / "removed")
        self.file.write_bytes(b"data")
        self.assertRaises(jobs.Problem, self.run_tidy, plan["token"])
        self.assertTrue(self.file.exists())

    def test_links_and_private_paths(self):
        symlink = self.copy / "pointer"
        symlink.symlink_to(self.base)
        self.assertRaises(jobs.Problem, self.run_tidy)
        symlink.unlink()
        os.link(self.file, symlink)
        self.assertRaises(ValueError, self.run_tidy)
        symlink.unlink()
        for n in [".git", ".ssh", ".env", ".env.local"]:
            folder = self.copy / n
            folder.mkdir()
            self.assertRaises(jobs.Problem, self.run_tidy)
            folder.rmdir()
        for n in ["..", ".", "../project", "/tmp", "old/sub/../sub", ""]:
            self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, n, self.ref)

    def test_inbound_link(self):
        (self.project / "needs").symlink_to(self.file)
        self.assertRaises(jobs.Problem, self.run_tidy)

    def test_script_incoming_references(self):
        (self.project / "live").mkdir()
        for text in [
            "load('old/sub/log.txt')",
            "../old/sub/log.txt",
            "../%6Fld/sub/log.txt",
            "cd ../../old && test -d sub",
            "cd old && ls",
            'Path("here") / "old" / "sub"',
            "url(../old/sub/log.txt)",
        ]:
            with self.subTest(text=text):
                (self.project / "live" / "active.command").write_text(text)
                self.assertRaises(jobs.Problem, self.run_tidy)
        (self.project / "live" / "active.command").write_text("let old = true;")
        self.assertTrue(self.run_tidy()["token"])

    def test_same_path_is_not_a_keeper(self):
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, "old", self.copy)

    def test_unquoted_shell_path(self):
        active = self.project / "inspect.sh"
        active.write_text("cat report.txt")
        report = self.project / "report.txt"
        report.write_bytes(b"data")
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, report.name, self.file)

    def test_git_history_inside_marked_cache(self):
        (self.copy / "CACHEDIR.TAG").write_bytes(tidy.TAG)
        for name in ["objects", "refs"]:
            (self.copy / name).mkdir()
        (self.copy / "HEAD").touch()
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, self.copy.name)

    def test_runtime_marker_referenced(self):
        marker = self.project / "last-export.sha256"
        ref = self.base / "digest"
        marker.write_text("abc")
        ref.write_text("abc")
        (self.project / "launch.command").write_text('stamp = cache / "last-export.sha256"')
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, marker.name, ref)

    def test_late_reference_and_conflicting_restore(self):
        plan = self.run_tidy()
        link = self.project / "index.html"
        link.write_text('<a href="old/sub/">')
        self.assertRaises(jobs.Problem, self.run_tidy, plan["token"])
        link.unlink()
        receipt = self.run_tidy(plan["token"])
        self.copy.mkdir()
        self.assertRaises(jobs.Problem, tidy.undo, self.home, receipt["undo"])
        self.copy.rmdir()
        tidy.undo(self.home, receipt["undo"])
        self.assertEqual(self.file.read_bytes(), b"data")

    def test_parked_edit_never_implicitly_restored(self):
        receipt = self.run_tidy(self.run_tidy()["token"])
        copy = Path(receipt["receipt"]).parent / "original" / "sub/log.txt"
        copy.write_text("added")
        self.assertRaises(jobs.Problem, tidy.undo, self.home, receipt["undo"])
        self.assertEqual(copy.read_text(), "added")

    def test_single_file_and_tampered_receipt(self):
        args = (self.home, self.project, "old/sub/log.txt", self.ref / "sub/log.txt")
        result = tidy.tidy(*args, apply=tidy.tidy(*args)["token"])
        path = Path(result["receipt"])
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b"log.txt", b"new.txt"))
        self.assertRaises(jobs.Problem, tidy.undo, self.home, result["undo"])
        self.assertFalse((self.copy / "sub/new.txt").exists())
        path.write_bytes(raw)
        tidy.undo(self.home, result["undo"])
        self.assertEqual(self.file.read_bytes(), b"data")

    def test_marked_cache_links_stay_links(self):
        self.file.rename(self.file.with_suffix(".log"))
        tag = self.copy / "CACHEDIR.TAG"
        tag.write_bytes(b"wrong")
        args = self.home, self.project, "old"
        self.assertRaises(jobs.Problem, tidy.tidy, *args)
        tag.write_bytes(tidy.TAG + b"\n# generated\n")
        (self.copy / "tool").symlink_to(self.ref)
        (self.copy / "sub/.git").touch()
        result = tidy.tidy(*args, apply=tidy.tidy(*args)["token"])
        self.assertTrue(self.ref.is_dir())
        tidy.undo(self.home, result["undo"])
        self.assertTrue((self.copy / "tool").is_symlink())
        (self.copy / "sub/.git").write_text("gitdir: another")
        self.assertRaises(jobs.Problem, tidy.tidy, *args)

    @unittest.skipUnless(shutil.which("git"), "git is unavailable")
    def test_tracked_and_staged(self):
        def git(*args):
            subprocess.run(
                ["git", "-C", str(self.project), *args], capture_output=True, check=True
            )

        git("init", "-q")
        (self.project / ".gitignore").write_text("old/\n")
        prior = self.run_tidy()
        git("add", "-f", "--", "old/sub/log.txt")
        self.assertRaises(jobs.Problem, self.run_tidy, prior["token"])
        self.assertTrue(self.file.exists())

    def test_late_edit_restores_tree(self):
        prev = self.run_tidy()
        original = tidy._exclusive

        def rival(a, b, stamp):
            original(a, b, stamp)
            if a == self.copy:
                (b / "sub/log.txt").write_text("changed")

        with patch.object(tidy, "_exclusive", side_effect=rival):
            self.assertRaises(jobs.Problem, self.run_tidy, prev["token"])
        self.assertEqual(self.file.read_text(), "changed")

    def test_read_only_scan(self):
        (self.project / "same.md").write_bytes(b"data")
        (self.project / ".env").write_bytes(b"data")
        (self.project / "cache").mkdir()
        (self.project / "cache/CACHEDIR.TAG").write_bytes(tidy.TAG)
        result = tidy.inspect_project(self.home, self.project)
        self.assertEqual(result["duplicates"][0]["paths"], ["old/sub/log.txt", "same.md"])
        self.assertEqual(result["tagged_caches"], ["cache"])
        self.assertFalse(self.home.exists())

    def test_late_keeper_change_rolls_back(self):
        copied = self.run_tidy()
        action = tidy._exclusive

        def race(src, dst, ident):
            action(src, dst, ident)
            if src == self.copy:
                (self.ref / "sub/log.txt").write_bytes(b"revised")

        with patch.object(tidy, "_exclusive", side_effect=race):
            self.assertRaises(jobs.Problem, self.run_tidy, copied["token"])
        self.assertEqual(self.file.read_bytes(), b"data")

    def test_cli_and_listing(self):
        tool = Path(__file__).resolve().parents[1] / "aw"

        def call(*args):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-B", str(tool), "--home", str(self.home), *args],
                    cwd=self.project,
                )
            )

        self.assertFalse(call("tidy", "--parked")["parked"])
        for n in range(13):
            for tag in "ab":
                (self.project / f"{tag}{n}.txt").write_text(str(n))
        self.assertEqual(call("tidy")["state"], "inspection")
        self.assertEqual(len(call("tidy")["duplicates"]), 12)
        self.assertEqual(len(call("tidy", "--all")["duplicates"]), 13)
        args = ("tidy", "old", "--against", str(self.ref))
        token = call(*args)["token"]
        receipt = call(*args, "--apply", token)
        self.assertEqual(call("tidy", "--parked")["parked"][0]["undo"], receipt["undo"])
        self.assertEqual(call("undo", receipt["undo"])["state"], "restored")
        self.assertEqual(call("tidy", "--parked")["parked"], [])

    def test_refuse_moved_project(self):
        r = self.run_tidy(self.run_tidy()["token"])
        self.project.rename(self.base / "original")
        self.project.mkdir()
        self.assertFalse(tidy.parked(self.home, self.project)["parked"][0]["same_project"])
        self.assertRaises(jobs.Problem, tidy.undo, self.home, r["undo"])

    def test_excluded_gitignore_does_not_grant_permission(self):
        (self.project / ".gitignore").write_text("old/")
        self.assertRaises(jobs.Problem, tidy.plan, self.home, self.project, "old")
