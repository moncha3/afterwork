"""Exercise the outer runner and nested calls as a real user would."""

import concurrent.futures
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

AW = Path(os.environ.get("TEST_AFTERWORK", Path(__file__).resolve().parents[1] / "aw")).resolve()
PY = sys.executable
EMIT = r"""
import os, subprocess, sys
from pathlib import Path
aw = os.environ["AFTERWORK_BIN"]
def emit(role, name, data):
    return Path(subprocess.check_output([aw,role,name],input=data).decode().strip())
"""


class ProcessTest(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name).resolve()
        self.space = self.root / "作业 与 归档"
        self.project = self.root / "sample project"
        self.project.mkdir()
        self.env = dict(os.environ, AFTERWORK_HOME=str(self.space), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("AFTERWORK_ID", None)

    def cmd(self, *args, code=0):
        p = subprocess.run(
            [AW, *args],
            cwd=self.project,
            env=self.env,
            capture_output=True,
            timeout=25,
            text=True,
        )
        self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
        return p.stdout

    def task(self):
        # The store can also contain per-project summaries, notebooks and parked files.
        (task,) = json.loads(self.cmd("list"))
        return self.space / task["id"]

    def test_passthrough_environment_and_new_file_ownership(self):
        output = self.cmd(
            "run",
            "--",
            PY,
            "-c",
            EMIT
            + r"""
import tempfile
job=Path(os.environ["AFTERWORK_JOB"])
assert Path.cwd()==Path(os.environ["AFTERWORK_PROJECT"])
assert Path(tempfile.gettempdir()).resolve()==job/"tmp"
print(sys.argv[1])
emit("scratch","clips/测试.tmp",b"discard")
emit("draft","layout.svg",b"blue ink")
emit("deliver","release.txt",b"selected")
(job/"tmp"/"hand.txt").write_bytes(b"not registered")
Path("source.txt").write_bytes(b"left in project")
""",
            "--literal=two words",
        )
        self.assertEqual(output, "--literal=two words\n")
        job = self.task()
        self.assertEqual((job / "tmp/hand.txt").read_bytes(), b"not registered")
        self.assertFalse((job / "tmp/clips/测试.tmp").exists())
        self.assertFalse((job / "drafts/layout.svg").exists())
        self.assertEqual((job / "out/release.txt").read_bytes(), b"selected")
        self.assertEqual((self.project / "source.txt").read_bytes(), b"left in project")
        self.cmd("restore", job.name, "drafts/layout.svg", "--to", "returned.svg")
        self.assertEqual((self.project / "returned.svg").read_bytes(), b"blue ink")
        first = self.cmd("finish", job.name)
        (job / "tmp/future").write_text("untouched")
        self.assertEqual(first, self.cmd("finish", job.name))
        self.assertTrue((job / "tmp/future").exists())
        self.assertNotIn("--literal", self.cmd("status", job.name))

    def test_exit_code_and_recovery(self):
        self.cmd(
            "run",
            "--",
            PY,
            "-c",
            EMIT
            + """
emit("scratch","incomplete",b"partial")
sys.exit(41)
""",
            code=41,
        )
        job = self.task()
        self.assertTrue((job / "tmp/incomplete").exists())
        self.assertEqual(json.loads(self.cmd("status", job.name))["state"], "paused")
        self.cmd(
            "resume",
            job.name,
            "--",
            PY,
            "-c",
            EMIT
            + """
emit("deliver","saved",Path(os.environ["TMPDIR"],"incomplete").read_bytes())
""",
        )
        self.assertEqual((job / "out/saved").read_bytes(), b"partial")
        self.assertFalse((job / "tmp/incomplete").exists())
        self.cmd("resume", job.name, "--", PY, "-V", code=1)

    def test_parallel(self):
        def worker(word):
            return self.cmd(
                "run",
                "--",
                PY,
                "-c",
                EMIT
                + """
emit("scratch","same.name",b"temporary")
print(emit("deliver","same.name",sys.argv[1].encode()))
""",
                word,
            ).strip()

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            a, b = map(Path, pool.map(worker, ("left", "right")))
        self.assertNotEqual(a.parent, b.parent)
        self.assertEqual((a.read_text(), b.read_text()), ("left", "right"))
        self.assertEqual(len(json.loads(self.cmd("list"))), 2)

    def test_interrupt_and_concurrent_finish(self):
        p = subprocess.Popen(
            [
                AW,
                "run",
                "--",
                PY,
                "-c",
                EMIT
                + """
import time
emit("scratch","waiting",b"x")
Path("ready").touch()
time.sleep(20)
""",
            ],
            cwd=self.project,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 12
            while not (self.project / "ready").exists() and time.monotonic() < deadline:
                if p.poll() is not None:
                    self.fail(str(p.communicate()))
                time.sleep(0.04)
            self.assertTrue((self.project / "ready").exists())
            job = self.task()
            self.cmd("finish", job.name, code=1)
            p.terminate()
            p.communicate(timeout=6)
            self.assertEqual(p.returncode, 128 + signal.SIGTERM)
            self.assertTrue((job / "tmp/waiting").exists())
            self.assertEqual(json.loads(self.cmd("list"))[0]["state"], "paused")
            self.cmd("finish", job.name)
            self.assertFalse((job / "tmp/waiting").exists())
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
            p.communicate(timeout=5)

    def test_hold_leaves_files_until_finish(self):
        self.cmd("run", "--hold", "--", PY, "-c", EMIT + 'emit("scratch","wait",b"x")')
        job = self.task()
        self.assertTrue((job / "tmp/wait").exists())
        self.assertEqual(json.loads(self.cmd("preview", job.name))["clean"], ["tmp/wait"])
        self.cmd("finish", job.name)
        self.assertFalse((job / "tmp/wait").exists())

    def test_command_not_found_does_not_commit(self):
        self.cmd("run", "--", "/no/such/afterwork/example", code=1)
        self.assertEqual(json.loads(self.cmd("list"))[0]["state"], "paused")
