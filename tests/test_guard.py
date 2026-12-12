import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from afterwork import guard


class GuardTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.project = self.root / "项目"
        self.job = self.root / "jobs" / "一 号"
        for directory in (self.project, *(self.job / area for area in ("tmp", "drafts", "out"))):
            directory.mkdir(parents=True)
        self.files = ["tmp/hero.jpg", "drafts/乙稿.html", "tmp/图/横 把手.png"]
        for name in self.files:
            self.write(self.job / name, "")

    def write(self, path, text):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")

    def scan(self):
        result = guard.blockers(self.job, self.project, self.files)
        self.assertNotIn(str(self.root), str(result))
        return result

    def test_out_static_graph_and_project_missing_resources(self):
        self.write(
            self.job / "out/index.html",
            """
            <link href='styles/site.css' rel='stylesheet'>
            <img src='https://host/a.jpg'><img src='data:abc,def'>
            <script src='app.mjs'></script>
        """,
        )
        self.write(self.job / "out/styles/site.css", "a {background:url(../a.jpg?x=1)}")
        self.write(self.job / "out/app.mjs", "import './b.js'")
        self.write(self.job / "out/b.js", "// ok")
        self.write(self.job / "out/a.jpg", "")
        self.write(self.project / "page.html", "<img src='missing.jpg'>")
        self.assertEqual(self.scan(), [])
        self.write(self.job / "out/b.js", "import './missing.js'")
        self.assertEqual(self.scan(), ["out/b.js 缺少本地资源 out/missing.js"])

    def test_crossing_out_and_missing_paths_redacts_queries(self):
        self.write(
            self.job / "out/index.html",
            """
            <img src='../tmp/hero.jpg?token=private'>
            <img src='../drafts/missing.png'>
            <img src='../../private.jpg'><img src='/private.jpg'>
            <img src='x.png?token=private'>
        """,
        )
        result = self.scan()
        for part in ("tmp/hero.jpg", "drafts/missing.png", "越出", "out/x.png"):
            self.assertIn(part, str(result))
        self.assertNotIn("private", str(result))
        self.assertTrue(all("out/index.html" in item for item in result))

    def test_still_check_out_with_no_retirements(self):
        self.write(self.job / "out/page.html", "<base href='file:///bad'>")
        self.assertTrue(guard.blockers(self.job, self.project, []))

    def test_literals_in_original_project_and_out(self):
        image = self.job / self.files[2]
        script = self.project / "src/解说.py"
        for literal in (
            str(image),
            image.as_uri(),
            os.path.relpath(image, self.project),
            quote(os.path.relpath(image, script.parent)),
        ):
            with self.subTest(literal=literal):
                self.write(script, f"load('{literal}')")
                self.assertEqual(self.scan(), ["项目/src/解说.py 依赖 tmp/图/横 把手.png"])
        self.write(script, "")
        self.write(self.job / "out/run.sh", 'cat "../drafts/乙稿.html"')
        self.assertEqual(self.scan(), ["out/run.sh 依赖 drafts/乙稿.html"])

    def test_environment_variables_require_a_concrete_retiring_file(self):
        script = self.project / "build.sh"
        for literal in (
            '"$AFTERWORK_TMP/hero.jpg"',
            '"${AFTERWORK_DRAFTS}/乙稿.html"',
            '"${AFTERWORK_JOB}/tmp/hero.jpg"',
            '"$TMPDIR/hero.jpg"',
            'Path(os.environ["TMPDIR"]) / "hero.jpg"',
            'os.path.join(os.getenv("TMP"), "hero.jpg")',
            'path.join(process.env.TEMP, "hero.jpg")',
            "`${process.env.AFTERWORK_TMP}/hero.jpg`",
        ):
            with self.subTest(literal=literal):
                self.write(script, literal)
                self.assertTrue(self.scan())
        self.write(
            script,
            """
            echo "$TMPDIR" "${AFTERWORK_TMP}/other.jpg" "$OTHER_TMP/hero.jpg"
            cat "tmp/hero.jpg" "drafts/乙稿.html" "TMP/hero.jpg"
        """,
        )
        self.write(self.project / "tmp/hero.jpg", "")
        self.write(self.project / "code.py", 'open("../tmp/hero.jpg")')
        self.assertEqual(self.scan(), [])

    def test_candidate_edges_and_retained_files(self):
        self.write(self.job / "drafts/乙稿.html", "<img src='../tmp/hero.jpg'>")
        self.assertEqual(self.scan(), ["drafts/乙稿.html 依赖 tmp/hero.jpg"])
        self.files.remove("drafts/乙稿.html")
        self.assertEqual(self.scan(), ["drafts/乙稿.html 依赖 tmp/hero.jpg"])
        self.write(self.job / "drafts/乙稿.html", "")
        self.write(self.job / "tmp/script.py", 'open("./hero.jpg")')
        self.assertEqual(self.scan(), ["tmp/script.py 依赖 tmp/hero.jpg"])

    def test_archived_drafts_keep_their_dependencies(self):
        self.files += ["drafts/x.svg", "drafts/css/x.css", "tmp/test.html"]
        self.write(self.job / "drafts/乙稿.html", "<img src='x.svg'>")
        self.write(self.job / "drafts/x.svg", "<image href='css/x.css'/>")
        self.write(self.job / "drafts/css/x.css", "a {background:url(../x.svg)}")
        self.write(self.job / "tmp/test.html", "<img src='hero.jpg'>")
        self.assertEqual(self.scan(), [])
        self.write(self.job / "drafts/x.svg", "<image href='&#46;./tmp/hero.jpg'/>")
        self.write(
            self.job / "drafts/css/x.css", r"a {background:url(../../tmp/图/横\ 把手.png)}"
        )
        self.assertCountEqual(
            self.scan(),
            [
                "drafts/x.svg 依赖 tmp/hero.jpg",
                "drafts/css/x.css 依赖 tmp/图/横 把手.png",
            ],
        )

    def test_quoted_hash_and_spaces_are_retained(self):
        name = "tmp/横把手 #1.png"
        self.files.append(name)
        self.write(self.job / name, "")
        self.write(self.project / "make.py", f'load("{(self.job / name).as_uri()}")')
        self.assertEqual(self.scan(), ["项目/make.py 依赖 " + name])

    @unittest.skipUnless(sys.platform == "darwin", "macOS path aliases")
    def test_mac_alias_and_case(self):
        self.write(self.project / "make.py", f'load("{self.job}/TMP/HERO.JPG")')
        self.assertEqual(self.scan(), ["项目/make.py 依赖 tmp/hero.jpg"])

    def test_ignored_trees_and_unrelated_project_symlinks_are_not_read(self):
        self.files.remove("drafts/乙稿.html")
        (self.job / "drafts/乙稿.html").unlink()
        marker = '"$AFTERWORK_TMP/hero.jpg"'
        for name in (
            ".git/hook.sh",
            "node_modules/setup.js",
            ".ssh/install",
            ".env",
            "credentials.json",
            "id_rsa",
            "cert.pem",
        ):
            self.write(self.project / name, marker)
        self.write(self.root / "external/peek.py", marker)
        (self.project / "external").symlink_to(self.root / "external")
        (self.project / "peek.py").symlink_to(self.root / "external/peek.py")
        with patch.object(guard, "_read", side_effect=AssertionError("unexpected read")):
            self.assertEqual(self.scan(), [])
        (self.project / "hero").symlink_to(self.job / "tmp/hero.jpg")
        (self.project / "assets").symlink_to(os.path.relpath(self.job / "tmp", self.project))
        self.assertEqual(len(self.scan()), 2)

    def test_out_symlinks_and_fifo_are_unsafe(self):
        (self.job / "out/ref.txt").symlink_to(self.root / "external")
        os.mkfifo(self.job / "out/pipe")
        self.assertEqual(len(self.scan()), 2)

    def test_bounds_and_unsafe_content_block(self):
        self.write(self.project / "app.py", "x" * 1024)
        for key in ("_MAX_FILE", "_MAX_BYTES", "_MAX_ENTRIES"):
            with self.subTest(key=key), patch.object(guard, key, 1):
                self.assertTrue(self.scan())
        (self.job / "out/page.html").write_bytes(b"\x80")
        self.assertTrue(self.scan())


if __name__ == "__main__":
    unittest.main()
