"""One cache name, different uses. Never run the project's scripts during review."""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import jobs, tidy

PACK = "import shutil\nshutil.copytree(src, dst, ignore=shutil.ignore_patterns('.proofs'))"
EXCLUDE = [
    PACK,
    "import os, shutil\nshutil.copytree(src,dst,\n ignore=shutil.ignore_patterns('*.pyc',\n '.proofs', 'extra'))",
    "import shutil\nshutil.copytree('原稿','副本', ignore=shutil.ignore_patterns(\".proofs\"))",
]
KEEP = [
    ("build.py", PACK + "; open('.proofs')"),
    ("build.py", PACK + "\nopen(root / '.proofs/index')"),
    ("build.py", PACK + "\nopen(root / ('.pro' 'ofs'))"),
    ("build.py", PACK + r"; open('\x2eproofs')"),
    ("build.py", PACK + "\nread(f'{base}/.proofs/data')"),
    ("build.py", PACK.replace("src,", "'.proofs',")),
    ("build.py", PACK.replace("src,", "'.proofs/index',")),
    ("build.py", PACK.replace("'.proofs'", "open('.proofs').read()")),
    ("build.py", PACK.replace("shutil.copytree", "custom.copytree")),
    ("build.py", PACK.replace("shutil.ignore_patterns", "custom.ignore_patterns")),
    ("build.py", PACK.replace("ignore=", "callback=")),
    ("build.py", PACK.replace("import shutil", "import custom as shutil")),
    ("build.py", PACK.replace("import shutil", "import shutil\nshutil = other")),
    ("build.py", PACK.replace("import shutil", "import shutil\nshutil.ignore_patterns = read")),
    ("build.py", PACK.replace("import shutil", "import shutil\ndef job(shutil):\n ")),
    ("build.py", PACK.replace("import shutil", "import shutil\nfrom custom import *")),
    ("build.py", PACK + "\nif ("),
    ("build.py", "import shutil\nprint(\"shutil.ignore_patterns('.proofs')\")"),
    ("build.py", "import shutil\npattern = shutil.ignore_patterns('.proofs')"),
    (
        "build.py",
        "import shutil\nshutil.copytree(src,dst, ignore=shutil.ignore_patterns(read('.proofs/index')))",
    ),
    ("run.sh", "cd ../../.proofs && pwd"),
    ("run.sh", 'cat "$ROOT/.proofs/index"'),
    ("run.sh", 'cat "${ROOT}/.proofs/index"'),
    ("run.js", "load(`${base}/.proofs/index`)"),
    ("run.js", PACK),
    ("README.md", "![preview](assets/.proofs/poster.png)"),
]


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.project = root / "project"
        self.cache = self.project / "assets" / ".proofs"
        self.cache.mkdir(parents=True)
        (self.cache / "CACHEDIR.TAG").write_bytes(tidy.TAG)
        (self.cache / "index").write_bytes(b"proof")
        self.build = self.project / "build.py"
        self.args = root / "home", self.project, "assets/.proofs"

    def test_exclusion_positions(self):
        for code, line in zip(EXCLUDE, [2, 4, 2]):
            with self.subTest(code=code):
                self.build.write_text(code)
                review = tidy.plan(*self.args)
                self.assertEqual(
                    review["packaging_exclusions"], [{"source": "build.py", "line": line}]
                )
                self.assertFalse(self.args[0].exists())

    def test_incoming_or_ambiguous(self):
        for name, code in KEEP:
            with self.subTest(name=name, code=code):
                script = self.project / name
                script.write_text(code)
                with self.assertRaisesRegex(jobs.Problem, name):
                    tidy.plan(*self.args)
                script.unlink()

    def test_unresolved_table_cell_and_real_link_on_same_line(self):
        note = self.project / "review.md"
        table = "| Item | Use |\n| --- | --- |\n| `.proofs` | old |\n"
        note.write_text(table)
        self.assertEqual(
            tidy.plan(*self.args)["document_mentions"], [{"source": "review.md", "line": 3}]
        )
        note.write_text(table.replace("old", "[preview](assets/.proofs/index)"))
        with self.assertRaisesRegex(jobs.Problem, "review.md:3"):
            tidy.plan(*self.args)
        note.write_text(table)
        note.rename(self.cache.parent / note.name)
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_metadata_only_as_a_list_entry(self):
        info = self.project / "helper.dist-info" / "METADATA"
        info.parent.mkdir()
        content = 'Metadata-Version: 2.4\nName: example\n\nexclude = [\n  ".proofs",\n]\n'
        info.write_text(content)
        review = tidy.plan(*self.args)
        self.assertEqual(review["document_mentions"][0]["line"], 5)
        info.write_text(content + "\nopen('.proofs')\n")
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)
        info.write_text(content)
        info.rename(self.project / "METADATA")
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_fenced_code_stays_visible(self):
        (self.project / "review.md").write_text("```sh\n| --- |\n| `.proofs` |\n```")
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_shadowing_module_and_rebinding(self):
        self.build.write_text(PACK)
        (self.project / "shutil.py").touch()
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)
        (self.project / "shutil.py").unlink()
        self.build.write_text(PACK.replace("import shutil", "import shutil, custom as shutil"))
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_two_identical_images_still_have_independent_readers(self):
        for folder in ("one", "two"):
            pkg = self.project / folder
            (pkg / "art").mkdir(parents=True)
            (pkg / "art/poster.png").write_bytes(b"same pixels")
            (pkg / "README.md").write_text("![poster](art/poster.png)")
        for folder, other in [("one", "two"), ("two", "one")]:
            with self.assertRaisesRegex(jobs.Problem, folder + "/README.md:1"):
                tidy.plan(
                    self.args[0],
                    self.project,
                    folder + "/art/poster.png",
                    self.project / other / "art/poster.png",
                )

    def test_variable_prefix_before_a_subdirectory(self):
        runner = self.project / "run.sh"
        runner.write_text('cat "$ROOT/assets/.proofs/index"')
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_module_passed_to_a_modifier(self):
        self.build.write_text(
            PACK.replace("import shutil", "import shutil\nsetattr(shutil,'ignore_patterns',read)")
        )
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)

    def test_standalone_dynamic_prefixes_and_python_literals(self):
        for command in [
            "open(root / '.proofs/index')",
            "open('.pro' 'ofs')",
            r"open('\x2eproofs')",
            "open(f'{root}/.proofs/index')",
        ]:
            self.build.write_text(command)
            with self.subTest(command=command), self.assertRaises(jobs.Problem):
                tidy.plan(*self.args)

    def test_literal_sum_without_execution(self):
        for expr in ["'.pro' + 'ofs'", "'.' + ('pro' + 'ofs')", "'.proof' + 's/index'"]:
            self.build.write_text(f"read(base / ({expr}))")
            with self.subTest(expr=expr), self.assertRaisesRegex(jobs.Problem, "build.py:1"):
                tidy.plan(*self.args)

    def test_nested_join_only_matches_the_resolved_path(self):
        candidate = self.project / "tmp" / "render.py"
        candidate.parent.mkdir()
        candidate.write_text("print(1)")
        keep = self.project / "tools" / "render.py"
        keep.parent.mkdir()
        keep.write_text(candidate.read_text())
        args = (self.args[0], self.project, "tmp/render.py", keep)
        self.build.write_text("run('/'.join(['tools', ''.join(['ren', 'der.py'])]))")
        token = tidy.plan(*args)["token"]
        self.build.write_text("run('/'.join(['tmp', ''.join(('ren', 'der.py'))]))")
        with self.assertRaisesRegex(jobs.Problem, "build.py:1"):
            tidy.tidy(*args, apply=token)
        self.assertTrue(candidate.exists())

    def test_literal_join_does_not_execute_expressions(self):
        import ast

        from afterwork.tidy_paths import _string

        def literal(code):
            return _string(ast.parse(code, mode="eval").body)

        self.assertIsNone(literal("user.join(['a', 'b'])"))
        self.assertIsNone(literal("''.join([open('secret').read()])"))
        self.assertIsNone(literal("''.join([" + "'x'," * 65 + "])"))
        self.assertIsNone(literal(repr("a" * 4097) + ".join(['x','y'])"))
        self.assertEqual(literal("'-'.join(('one', 'two'))"), "one-two")

    def test_document_in_cache_needs_a_keeper(self):
        sub = self.cache / "nested"
        sub.mkdir()
        for name in [".review.MD", "说明.txt", "draft.pdf", "work.docx"]:
            note = sub / name
            note.write_text("only copy")
            with self.subTest(name=name), self.assertRaisesRegex(jobs.Problem, "--against"):
                tidy.plan(*self.args)
            note.unlink()
        (sub / "note.md").write_text("review")
        keeper = self.project.parent / "saved"
        shutil.copytree(self.cache, keeper)
        self.assertEqual(tidy.plan(*self.args, against=keeper)["reason"], "verified-copy")
        (keeper / "nested/note.md").unlink()
        self.assertRaises(jobs.Problem, tidy.plan, *self.args, keeper)

    def test_restore_earlier_cache_receipt_with_document(self):
        note = self.cache / "note.md"
        note.write_text("keep me")
        with patch.object(tidy, "DOCUMENTS", ()):
            review = tidy.plan(*self.args)
            receipt = tidy.tidy(*self.args, apply=review["token"])
        tidy.undo(self.args[0], receipt["undo"])
        self.assertEqual(note.read_text(), "keep me")

    def test_read_added_after_preview(self):
        self.build.write_text(PACK)
        review = tidy.plan(*self.args)
        self.build.write_text(PACK + "\nopen('assets/.proofs/index')")
        with self.assertRaisesRegex(jobs.Problem, "build.py:3"):
            tidy.tidy(*self.args, apply=review["token"])
        self.assertTrue(self.cache.exists())
        self.assertFalse(self.args[0].exists())

    def test_late_read_rolls_back(self):
        self.build.write_text(PACK)
        review = tidy.plan(*self.args)
        move = tidy._exclusive

        def late_read(src, dst, ident):
            move(src, dst, ident)
            if src == self.cache:
                self.build.write_text(PACK + "\nread('.proofs')")

        with patch.object(tidy, "_exclusive", side_effect=late_read):
            with self.assertRaisesRegex(jobs.Problem, "build.py:3"):
                tidy.tidy(*self.args, apply=review["token"])
        self.assertEqual((self.cache / "index").read_bytes(), b"proof")

    def test_ignore_does_not_grant_ownership_or_run_code(self):
        marker = self.project / "called"
        self.build.write_text(f"open({str(marker)!r}, 'w')\n" + PACK)
        preview = tidy.plan(*self.args)
        receipt = tidy.tidy(*self.args, apply=preview["token"])
        self.assertFalse(marker.exists())
        tidy.undo(self.args[0], receipt["undo"])
        (self.cache / "CACHEDIR.TAG").unlink()
        self.assertRaises(jobs.Problem, tidy.plan, *self.args)
        self.assertFalse(marker.exists())
