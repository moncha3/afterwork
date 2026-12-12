import hashlib
import json
import os
import stat
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest import mock

from afterwork import vault


def sha(data):
    return hashlib.sha256(data).hexdigest()


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.job = self.root / "收工"
        for area in ("tmp", "drafts", "out"):
            (self.job / area).mkdir(parents=True)
        self.archive = self.job / "archive.zip"
        self.recycle = self.job / "recycle.zip"
        self.target = self.root / "取回的稿件"
        self.entries = {}

    def add(self, name="tmp/x", content=b"before"):
        path = self.job / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.entries[name] = sha(content)
        return path

    def tearDown(self):
        self.assertEqual(list(self.root.rglob(".afterwork-*")), [])

    def test_selected_files_round_trip_after_sources_disappear(self):
        files = {
            "tmp/.empty": b"",
            "drafts/乙 稿/横把手.svg": "横把手".encode(),
            "out/run": b"#!/bin/sh\n" + os.urandom(2 * 1024 * 1024 + 3),
        }
        for name, data in files.items():
            self.add(name, data)
        (self.job / "out/run").chmod(0o755)
        (self.job / "tmp/other").write_text("excluded")
        self.assertEqual(vault.pack(self.job, self.entries), self.archive)
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertEqual(set(archive.namelist()), set(files) | {"manifest.json"})
            self.assertEqual(json.loads(archive.read("manifest.json"))["entries"], self.entries)
        for name, data in files.items():
            self.assertEqual((self.job / name).read_bytes(), data)
            (self.job / name).unlink()
        self.assertEqual(vault.verify(self.job), self.entries)
        for name, data in files.items():
            target = self.root / Path(name).name
            self.assertEqual(vault.restore(self.job, name, target), sha(data))
            self.assertEqual(target.read_bytes(), data)
            expected = 0o700 if name == "out/run" else 0o600
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), expected)

    def test_empty_archive_and_missing_member(self):
        vault.pack(self.job, {})
        self.assertEqual(vault.verify(self.job), {})
        with self.assertRaises(ValueError):
            vault.restore(self.job, "tmp/absent", self.target)
        self.assertFalse(self.target.exists())

    def test_recycle_and_archive_can_be_recovered_independently(self):
        draft = self.add("drafts/乙.svg", b"draft")
        retained = dict(self.entries)
        vault.pack(self.job, retained)
        original = self.archive.read_bytes()
        scratch = self.add("tmp/notes/pi.txt", b"valuable")
        recycled = {"tmp/notes/pi.txt": sha(b"valuable")}
        self.assertEqual(vault.pack(self.job, recycled, recycle=True), self.recycle)
        self.assertEqual(vault.verify(self.job, recycle=True), recycled)
        self.assertEqual(vault.verify(self.job), retained)
        draft.unlink()
        scratch.unlink()
        with self.assertRaises(FileExistsError):
            vault.pack(self.job, {}, recycle=True)
        digest = vault.restore(self.job, "tmp/notes/pi.txt", self.target, recycle=True)
        self.assertEqual(digest, sha(b"valuable"))
        self.assertEqual(self.target.read_bytes(), b"valuable")
        self.assertEqual(self.archive.read_bytes(), original)
        self.recycle.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            vault.verify(self.job, recycle=True)
        target = self.root / "retained"
        vault.restore(self.job, "drafts/乙.svg", target)
        self.assertEqual(target.read_bytes(), b"draft")
        self.assertEqual(vault.verify(self.job), retained)

    def test_renamed_bundles_are_not_interchangeable_even_with_identical_entries(self):
        self.add()
        vault.pack(self.job, self.entries)
        vault.pack(self.job, self.entries, recycle=True)
        archive, recycle = self.archive.read_bytes(), self.recycle.read_bytes()
        self.recycle.write_bytes(archive)
        self.archive.write_bytes(recycle)
        for use_bin in (False, True):
            with self.subTest(recycle=use_bin), self.assertRaises(ValueError):
                vault.verify(self.job, recycle=use_bin)
            with self.assertRaises(ValueError):
                vault.restore(self.job, "tmp/x", self.target, recycle=use_bin)
        self.assertFalse(self.target.exists())

    def test_v1_manifest_always_belongs_to_long_term_archive(self):
        self.add()
        manifest = json.dumps({"version": 1, "entries": self.entries, "executable": []}).encode()
        with zipfile.ZipFile(self.archive, "w") as archive:
            archive.writestr(vault._member("manifest.json", len(manifest)), manifest)
            archive.writestr(vault._member("tmp/x", 6), b"before")
        self.assertEqual(vault.verify(self.job), self.entries)
        vault.restore(self.job, "tmp/x", self.target)
        self.assertEqual(self.target.read_bytes(), b"before")
        self.recycle.write_bytes(self.archive.read_bytes())
        with self.assertRaises(ValueError):
            vault.verify(self.job, recycle=True)

    def test_recycle_rejects_non_tmp_files_even_if_supplied_by_a_manifest(self):
        for name in ("drafts/x", "out/x", "tmp/../drafts/x"):
            entries = {name: sha(b"data")}
            with self.subTest(name=name), self.assertRaises(ValueError):
                vault.pack(self.job, entries, recycle=True)
            manifest = json.dumps(
                {
                    "version": 2,
                    "kind": "recycle",
                    "entries": entries,
                    "executable": [],
                }
            ).encode()
            with zipfile.ZipFile(self.recycle, "w") as archive:
                archive.writestr(vault._member("manifest.json", len(manifest)), manifest)
                archive.writestr(vault._member(name, 4), b"data")
            with self.assertRaises(ValueError):
                vault.verify(self.job, recycle=True)
            with self.assertRaises(ValueError):
                vault.restore(self.job, name, self.target, recycle=True)
            self.recycle.unlink()
        self.assertFalse(self.target.exists())

    def test_recycle_never_overwrites_a_link_to_an_archive(self):
        self.add()
        vault.pack(self.job, self.entries)
        original = self.archive.read_bytes()
        for link in (os.symlink, os.link):
            link(self.archive, self.recycle)
            with self.assertRaises(FileExistsError):
                vault.pack(self.job, self.entries, recycle=True)
            with self.assertRaises(ValueError):
                vault.verify(self.job, recycle=True)
            with self.assertRaises(ValueError):
                vault.restore(self.job, "tmp/x", self.target, recycle=True)
            self.recycle.unlink()
            self.assertEqual(self.archive.read_bytes(), original)
        self.assertFalse(self.target.exists())

    def test_recycle_path_replaced_by_symlink_mid_read(self):
        self.add()
        vault.pack(self.job, self.entries)
        vault.pack(self.job, self.entries, recycle=True)
        original = self.archive.read_bytes()
        copy = vault._copy

        def swap(*args):
            copy(*args)
            self.recycle.rename(self.root / "moved.zip")
            self.recycle.symlink_to(self.archive)

        with mock.patch.object(vault, "_copy", swap), self.assertRaises(ValueError):
            vault.restore(self.job, "tmp/x", self.target, recycle=True)
        self.assertFalse(self.target.exists())
        self.assertTrue(self.recycle.is_symlink())
        self.assertEqual(self.archive.read_bytes(), original)

    def test_zip64_with_lowered_threshold(self):
        data = bytes(range(256)) * 16
        self.add(content=data)
        with mock.patch.object(zipfile, "ZIP64_LIMIT", 512):
            vault.pack(self.job, self.entries)
        self.assertEqual(vault.verify(self.job), self.entries)
        vault.restore(self.job, "tmp/x", self.target)
        self.assertEqual(self.target.read_bytes(), data)

    def test_unsafe_names_and_bad_hashes(self):
        source = self.add()
        for name in (
            "tmp",
            "tmp/",
            "tmp//x",
            "tmp/./x",
            "tmp/../tmp/x",
            "./tmp/x",
            "/tmp/x",
            "outside/x",
            "out/x\\y",
            "tmp/x\x00y",
            "tmp/x\n",
            42,
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                vault.pack(self.job, {name: sha(b"before")})
            with self.assertRaises(ValueError):
                vault.restore(self.job, name, self.target)
        for digest in ("a", sha(b"before").upper(), None, "z" * 64):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                vault.pack(self.job, {"tmp/x": digest})
        self.assertFalse(self.archive.exists())
        self.assertTrue(source.exists())

    def test_wrong_digest_and_source_changed_during_verification(self):
        source = self.add()
        with self.assertRaises(ValueError):
            vault.pack(self.job, {"tmp/x": sha(b"different")})
        self.assertFalse(self.archive.exists())
        original = vault._read

        def concurrent_edit(path, **options):
            result = original(path, **options)
            source.write_bytes(b"new content")
            return result

        with mock.patch.object(vault, "_read", concurrent_edit), self.assertRaises(ValueError):
            vault.pack(self.job, self.entries)
        self.assertFalse(self.archive.exists())
        self.assertEqual(source.read_bytes(), b"new content")

    def test_rechecks_the_written_archive_before_publication(self):
        source = self.add()
        original = vault._read

        def corrupt(path, **options):
            self.assertFalse(self.archive.exists())
            path.write_bytes(b"truncated")
            return original(path, **options)

        with mock.patch.object(vault, "_read", corrupt), self.assertRaises(ValueError):
            vault.pack(self.job, self.entries)
        self.assertFalse(self.archive.exists())
        self.assertEqual(source.read_bytes(), b"before")

    def test_symlinks_hard_links_non_regular_files_and_ancestors(self):
        external = self.root / "outside"
        external.write_bytes(b"private")
        tmp = self.job / "tmp"
        (tmp / "link").symlink_to(external)
        os.link(external, tmp / "hard")
        os.mkfifo(tmp / "fifo")
        (tmp / "directory").mkdir()
        (tmp / "alias").symlink_to(self.root)
        for name in ("link", "hard", "fifo", "directory", "alias/outside"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                vault.pack(self.job, {"tmp/" + name: sha(b"private")})
        alias = self.root / "alias"
        alias.symlink_to(self.job)
        with self.assertRaises(ValueError):
            vault.pack(alias, {})
        self.assertFalse(self.archive.exists())
        self.assertEqual(external.read_bytes(), b"private")

    def test_archive_symlinks_and_hard_links(self):
        self.add()
        external = self.root / "outside.zip"
        vault.pack(self.job, self.entries).rename(external)
        for method in (os.link, os.symlink):
            method(external, self.archive)
            with self.assertRaises(ValueError):
                vault.verify(self.job)
            with self.assertRaises(ValueError):
                vault.restore(self.job, "tmp/x", self.target)
            self.archive.unlink()
        self.assertFalse(self.target.exists())

    def test_preserves_existing_archive_and_targets(self):
        self.add()
        vault.pack(self.job, self.entries)
        original = self.archive.read_bytes()
        with self.assertRaises(FileExistsError):
            vault.pack(self.job, {})
        self.assertEqual(self.archive.read_bytes(), original)
        self.target.write_bytes(b"mine")
        alias = self.root / "alias"
        alias.symlink_to(self.job)
        dangling = self.root / "dangling"
        dangling.symlink_to(self.root / "absent")
        for path in (
            self.target,
            self.job / "new",
            self.job / "out/new",
            alias / "new",
            self.job / "../new",
            self.root / "missing/new",
            dangling,
        ):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                vault.restore(self.job, "tmp/x", path)
        self.assertEqual(self.target.read_bytes(), b"mine")
        self.assertTrue(dangling.is_symlink())
        self.assertFalse((self.root / "absent").exists())
        self.assertEqual(list(self.root.rglob("new")), [])

    def test_new_target_created_during_restore_wins(self):
        self.add()
        vault.pack(self.job, self.entries)
        original = os.link

        def simultaneous_write(src, dst, **kwargs):
            Path(dst).write_bytes(b"other")
            original(src, dst, **kwargs)

        with (
            mock.patch.object(os, "link", simultaneous_write),
            self.assertRaises(FileExistsError),
        ):
            vault.restore(self.job, "tmp/x", self.target)
        self.assertEqual(self.target.read_bytes(), b"other")

    def test_replaced_staging_path_is_neither_published_nor_deleted(self):
        self.add()
        vault.pack(self.job, self.entries)
        original = vault._read

        def replace_temp(path, name, stream, **options):
            result = original(path, name, stream, **options)
            Path(stream.name).unlink()
            Path(stream.name).write_bytes(b"another file")
            return result

        with mock.patch.object(vault, "_read", replace_temp), self.assertRaises(ValueError):
            vault.restore(self.job, "tmp/x", self.target)
        self.assertFalse(self.target.exists())
        (replacement,) = self.root.glob(".afterwork-*")
        self.assertEqual(replacement.read_bytes(), b"another file")
        replacement.unlink()

    def test_recomputed_crc_does_not_hide_wrong_content(self):
        self.add()
        self.add("drafts/y", b"still good")
        vault.pack(self.job, self.entries)
        with zipfile.ZipFile(self.archive) as archive:
            members = [(item, archive.read(item)) for item in archive.infolist()]
        with zipfile.ZipFile(self.archive, "w") as archive:
            for item, data in members:
                archive.writestr(item, b"forged" if item.filename == "tmp/x" else data)
        with self.assertRaises(ValueError):
            vault.verify(self.job)
        with self.assertRaises(ValueError):
            vault.restore(self.job, "tmp/x", self.target)
        self.assertFalse(self.target.exists())
        vault.restore(self.job, "drafts/y", self.target)
        self.assertEqual(self.target.read_bytes(), b"still good")

    def test_rejects_extra_members_duplicates_and_malformed_manifests(self):
        self.add()
        vault.pack(self.job, self.entries)
        original = self.archive.read_bytes()
        for name in ("tmp/x", "tmp/extra", "manifest.json", "tmp/../../x"):
            self.archive.write_bytes(original)
            with zipfile.ZipFile(self.archive, "a") as archive, warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr(vault._member(name, 1), b"x")
            with self.subTest(name=name), self.assertRaises(ValueError):
                vault.verify(self.job)
        for invalid in (
            b"{}",
            b"[]",
            b"not-json",
            b'{"version":1,"version":1,"entries":{},"executable":[]}',
        ):
            with zipfile.ZipFile(self.archive, "w") as archive:
                archive.writestr(vault._member("manifest.json", len(invalid)), invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                vault.verify(self.job)

    def test_truncated_zip_and_disk_write_failure(self):
        src = self.add()
        vault.pack(self.job, self.entries)
        with (
            mock.patch.object(os, "fsync", side_effect=OSError("full")),
            self.assertRaises(OSError),
        ):
            vault.restore(self.job, "tmp/x", self.target)
        self.assertFalse(self.target.exists())
        self.archive.write_bytes(self.archive.read_bytes()[:-10])
        with self.assertRaises(ValueError):
            vault.verify(self.job)
        with self.assertRaises(ValueError):
            vault.restore(self.job, "tmp/x", self.target)
        self.assertFalse(self.target.exists())
        self.assertEqual(src.read_bytes(), b"before")


if __name__ == "__main__":
    unittest.main()
