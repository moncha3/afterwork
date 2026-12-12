import hashlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, retention, vault
from afterwork.finish import finish

_DAY = 86400 * 10**9
_NOW = 1768003200 * 10**9  # 2026-01-10 00:00:00 UTC


class RetentionTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.home = self.root / "jobs"
        self.project = self.root / "project"
        self.project.mkdir()

    def task(self, finished="2026-01-01T00:00:00Z", age=9 * _DAY):
        job = jobs.create(self.home, self.project, "test")
        for role, name in (("scratch", "a/data"), ("draft", "乙稿.txt"), ("deliver", "成品.txt")):
            jobs.write(job, role, name, io.BytesIO(role.encode()))
        self.assertEqual(finish(job)["state"], "closed")
        data = jobs.load(job)
        data["result"]["finished"] = finished
        jobs.save(job, data)
        os.utime(job / "recycle.zip", ns=(_NOW - age, _NOW - age))
        return job

    def collect(self, days=7, **kwargs):
        with patch.object(retention.time, "time_ns", return_value=_NOW):
            return retention.collect(self.home, days, **kwargs)

    def test_preview_then_explicit_apply_only_disposes_of_recycle(self):
        job = self.task()
        (job / "tmp/unknown").write_bytes(b"not ours")
        (self.project / "recycle.zip").write_bytes(b"unrelated")
        before = jobs.load(job)

        def snapshot():
            return {
                p: (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.root.rglob("*")
                if p.is_file()
            }

        initial = snapshot()
        report = {
            "applied": False,
            "days": 7,
            "jobs": [job.name],
            "bytes": (job / "recycle.zip").stat().st_size,
            "skipped": {},
        }
        self.assertEqual(self.collect(), report)
        self.assertEqual(snapshot(), initial)
        self.assertEqual(self.collect(apply=True), dict(report, applied=True))
        after = jobs.load(job)
        self.assertTrue(after.pop("purged"))
        self.assertEqual(before, after)
        initial.pop(job / "recycle.zip")
        initial.pop(job / "job.json")
        actual = snapshot()
        actual.pop(job / "job.json")
        self.assertEqual(actual, initial)
        self.assertEqual(self.collect(apply=True), dict(report, jobs=[], bytes=0, applied=True))

    def test_strict_age_of_both_clocks_and_jobs_without_packages(self):
        jobs.create(self.home, self.project, "no package")
        self.task("2026-01-03T00:00:00+00:00")
        self.task("2026-01-09T00:00:00Z")
        self.task(age=7 * _DAY)
        self.task(age=_DAY)
        due = self.task("2026-01-02T23:59:59+00:00", 7 * _DAY + 1000000)
        preview = self.collect()
        self.assertEqual(preview["jobs"], [due.name])
        self.assertEqual(preview["skipped"], {})

    def test_never_allow_zero_negative_non_integer_or_implicit_apply(self):
        self.assertEqual(self.collect()["jobs"], [])
        self.assertFalse(self.home.exists())
        for days in (0, -2, True, False, 1.5, "7"):
            with self.assertRaises(ValueError):
                self.collect(days)
        for apply in (1, "yes", None):
            with self.assertRaises(ValueError):
                self.collect(apply=apply)

    def test_invalid_receipts_are_skipped(self):
        job = self.task()
        original = jobs.load(job)
        for key, value in (
            ("state", "paused"),
            ("clean", ["tmp/../out/成品.txt"]),
            ("clean", ["tmp/a/data"] * 2),
            ("clean", ["drafts/乙稿.txt"]),
            ("recycle_sha256", "0" * 64),
            ("finished", "2026-01-01T00:00:00"),
        ):
            data = dict(original, result=dict(original["result"], **{key: value}))
            jobs.save(job, data)
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        for data in (
            dict(original, state="open"),
            dict(original, purged="earlier"),
            dict(original, holds=["tmp/a/data"]),
        ):
            jobs.save(job, data)
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        original["files"]["tmp/a/data"]["sha256"] = "0" * 64
        jobs.save(job, original)
        self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertTrue((job / "recycle.zip").exists())

    def test_archive_substitution_fails_even_with_matching_outer_hash(self):
        job = self.task()
        replacement = (job / "archive.zip").read_bytes()
        package = job / "recycle.zip"
        package.write_bytes(replacement)
        os.utime(package, (0, 0))
        data = jobs.load(job)
        data["result"]["recycle_sha256"] = hashlib.sha256(replacement).hexdigest()
        jobs.save(job, data)
        self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertEqual(package.read_bytes(), replacement)

    def test_linked_packages_and_task_aliases_are_untouched(self):
        job = self.task()
        package = job / "recycle.zip"
        saved = package.rename(self.root / "saved")
        package.symlink_to(saved)
        self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertTrue(package.is_symlink())
        package.unlink()
        os.link(saved, package)
        self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertTrue(saved.samefile(package))
        package.unlink()
        saved.rename(package)
        external = job.rename(self.root / "external")
        job.symlink_to(external)
        self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertTrue((external / "recycle.zip").exists())

    def test_busy_or_changed_job_keeps_package(self):
        job = self.task()
        with jobs.lock(job):
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        verify = vault.verify

        def change_record(*args, **kwargs):
            entries = verify(*args, **kwargs)
            jobs.save(job, dict(jobs.load(job), state="open"))
            return entries

        with patch.object(vault, "verify", side_effect=change_record):
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertTrue((job / "recycle.zip").exists())
        self.assertEqual(jobs.load(job)["state"], "open")

    def test_race_at_rename_rolls_replacement_back_without_deleting_it(self):
        job = self.task()
        package = job / "recycle.zip"
        original = package.read_bytes()
        saved = self.root / "old"
        rename = os.rename

        def replace_first(*args, **kwargs):
            rename(package, saved)
            package.write_bytes(b"someone else's file")
            rename(*args, **kwargs)

        with patch.object(retention.os, "rename", side_effect=replace_first):
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertEqual(saved.read_bytes(), original)
        self.assertEqual(package.read_bytes(), b"someone else's file")
        self.assertNotIn("purged", jobs.load(job))

    def test_receipt_write_failure_leaves_recoverable_package(self):
        job = self.task()
        original = (job / "recycle.zip").read_bytes()
        with patch.object(jobs, "save", side_effect=OSError("disk full")):
            self.assertIn(job.name, self.collect(apply=True)["skipped"])
        self.assertEqual((job / "recycle.zip").read_bytes(), original)
        self.assertNotIn("purged", jobs.load(job))
        self.assertEqual(self.collect()["jobs"], [job.name])

    def test_new_arrival_during_receipt_never_gets_overwritten(self):
        job = self.task()
        package = job / "recycle.zip"
        original = package.read_bytes()
        save = jobs.save

        def new_arrival(path, data):
            save(path, data)
            if data.get("purged"):
                package.write_bytes(b"new arrival")

        with patch.object(jobs, "save", side_effect=new_arrival):
            report = self.collect(apply=True)
        self.assertIn(job.name, report["skipped"])
        self.assertEqual(package.read_bytes(), b"new arrival")
        (retained,) = job.glob(".purge-*/recycle.zip")
        self.assertEqual(retained.read_bytes(), original)
        self.assertNotIn("purged", jobs.load(job))
        self.assertIn(job.name, self.collect()["skipped"])


if __name__ == "__main__":
    unittest.main()
