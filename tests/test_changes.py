"""Black-box checks with ordinary processes and synthetic lifecycle events."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork import changes

AW = Path(os.environ.get("TEST_AFTERWORK", Path(__file__).resolve().parents[1] / "aw")).resolve()


class ObservationTests(unittest.TestCase):
    def setUp(self):
        space = tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        root = Path(space.name).resolve()
        self.project = root / "project's 文件"
        self.project.mkdir()
        self.store = root / "private store"

    def run_aw(self, *args, code=0):
        result = subprocess.run(
            [sys.executable, "-B", str(AW), "--home", str(self.store), *args],
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return result.stdout

    def test_unaware_process(self):
        for name in ["edit", "delete", "rename", "swap"]:
            (self.project / name).write_text("old")
        # Create the replacement before deleting anything, avoiding inode reuse.
        stdout = self.run_aw(
            "run",
            "--plain",
            "--",
            "/bin/sh",
            "-ec",
            """
        printf other > stage
        mv stage swap
        printf NEW > edit
        mv rename renamed
        printf new > '新增.tmp'
        rm delete
        printf 'untouched output'
        """,
        )
        self.assertEqual(stdout, "untouched output")
        result = json.loads(self.run_aw("changes"))
        self.assertEqual(
            result["paths"],
            dict(
                added=["新增.tmp"],
                modified=["edit"],
                replaced=["swap"],
                missing=["delete"],
                possible_moves=[{"from": "rename", "to": "renamed"}],
            ),
        )
        self.assertEqual(
            {p.name for p in self.project.iterdir()}, {"edit", "renamed", "swap", "新增.tmp"}
        )
        self.assertEqual((self.project / "新增.tmp").read_text(), "new")
        task = json.loads(self.run_aw("list"))[0]
        self.assertEqual(json.loads(self.run_aw("status", task["id"]))["changes"], result)
        self.assertEqual(json.loads(self.run_aw("finish", task["id"]))["clean"], [])

    def test_no_comparison_until_first_run_and_opt_out(self):
        self.assertEqual(json.loads(self.run_aw("changes"))["state"], "no-comparison")
        self.assertFalse(self.store.exists())
        self.run_aw("run", "--no-changes", "--", "/bin/sh", "-c", "touch hello")
        self.assertFalse((self.store / "changes").exists())

    def test_error_exit_and_resume_get_distinct_baselines(self):
        self.run_aw("run", "--", "/bin/sh", "-c", "touch fail; exit 23", code=23)
        self.assertEqual(json.loads(self.run_aw("changes"))["paths"], {"added": ["fail"]})
        task = json.loads(self.run_aw("list"))[0]
        self.assertEqual(task["state"], "paused")
        self.run_aw("resume", "--hold", task["id"], "--", "/bin/sh", "-c", "touch next")
        self.assertEqual(json.loads(self.run_aw("changes"))["paths"], {"added": ["next"]})
        self.assertTrue((self.project / "fail").exists())

    def test_scan_reads_no_contents_and_excludes_private_or_linked_paths(self):
        outside = self.project.parent / "outside"
        outside.mkdir()
        (outside / "private").touch()
        (self.project / "link").symlink_to(outside)
        (self.project / "password.pem").touch()
        (self.project / ".env.production").touch()
        for name in (".git", ".codex", "node_modules", ".ssh", ".venv"):
            (self.project / name).mkdir()
            (self.project / name / "secret").touch()
        (self.project / "a.png").write_bytes(b"secret material")
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("io.open", side_effect=AssertionError),
        ):
            result = changes.snapshot(self.project)
        self.assertEqual(list(result["files"]), ["a.png"])
        self.assertNotIn("secret", str(result))
        self.assertFalse(self.store.exists())

    def test_limits_and_different_project_never_look_like_removals(self):
        for n in range(64):
            (self.project / str(n)).touch()
        old = changes.snapshot(self.project)
        for key in ["MAX_ENTRIES", "MAX_SECONDS"]:
            with patch.object(changes, key, 0):
                short = changes.snapshot(self.project)
            self.assertEqual(short, {"unavailable": "budget"})
            self.assertNotIn("paths", changes.compare(old, short))
            self.assertNotIn("paths", changes.compare(short, old))
        self.project.rename(self.project.parent / "moved")
        self.project.mkdir()
        self.assertEqual(
            changes.compare(old, changes.snapshot(self.project))["reason"], "project-replaced"
        )

    def test_new_project_is_not_scanned_after_replacement(self):
        before = changes.snapshot(self.project)
        self.project.rename(self.project.parent / "old")
        self.project.mkdir()
        with patch.object(changes, "snapshot", side_effect=AssertionError):
            result = changes.publish(self.store, self.project, before, "run")
        self.assertEqual(result["state"], "unavailable")
        self.assertNotIn("paths", result)

    def test_examples_bounded_counts_exact(self):
        old = changes.snapshot(self.project)
        for n in range(changes.EXAMPLES + 1):
            (self.project / str(n)).touch()
        result = changes.compare(old, changes.snapshot(self.project))
        self.assertTrue(result["truncated"])
        self.assertEqual(result["counts"]["added"], changes.EXAMPLES + 1)
        self.assertEqual(len(result["paths"]["added"]), changes.EXAMPLES)

    def hooks(self):
        body = json.loads(self.run_aw("codex-hooks"))
        self.assertFalse((self.project / ".codex").exists())
        self.assertEqual(set(body["hooks"]), {"UserPromptSubmit", "Stop", "Interrupt"})
        return {k: v[0]["hooks"][0]["command"] for k, v in body["hooks"].items()}

    def event(self, name, turn="a", session="one", **more):
        payload = dict(
            hook_event_name=name,
            session_id=session,
            turn_id=turn,
            cwd=str(self.project),
            prompt="never store the prompt",
            last_assistant_message="no reply text either",
        )
        payload.update(more)
        result = subprocess.run(
            ["/bin/sh", "-c", self.commands[name]],
            cwd=self.project,
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_codex_silent_private_and_idempotent(self):
        self.commands = self.hooks()
        self.event("Stop")
        self.event("UserPromptSubmit")
        (self.project / "one").write_text("never store the data")
        self.event("UserPromptSubmit")
        self.assertEqual(len(list(self.store.rglob("*.pending"))), 1)
        self.event("Stop")
        self.event("Stop")
        self.assertEqual(json.loads(self.run_aw("changes"))["paths"], {"added": ["one"]})
        self.assertEqual(list(self.store.rglob("*.pending")), [])
        for f in self.store.rglob("*"):
            if f.is_file():
                for word in (b"never store", b"reply text"):
                    self.assertNotIn(word, f.read_bytes())

    def test_codex_interleaving_and_interrupt(self):
        self.commands = self.hooks()
        self.event("UserPromptSubmit")
        (self.project / "first").touch()
        self.event("UserPromptSubmit", session="two")
        (self.project / "second").touch()
        self.event("Interrupt", session="two")
        self.assertEqual(json.loads(self.run_aw("changes"))["paths"], {"added": ["second"]})
        self.event("Stop")
        self.assertEqual(
            json.loads(self.run_aw("changes"))["paths"], {"added": ["first", "second"]}
        )
        self.assertEqual(list(self.store.rglob("*.pending")), [])

    def test_codex_no_wrong_scope_or_stale_baseline(self):
        self.commands = self.hooks()
        self.event("UserPromptSubmit", cwd=str(self.project.parent))
        self.event("UserPromptSubmit", turn="")
        self.event("UserPromptSubmit", agent_id="child")
        self.assertFalse(self.store.exists())
        self.event("UserPromptSubmit")
        pending = next(self.store.rglob("*.pending"))
        old = time.time() - 2 * 86400
        os.utime(pending, (old, old))
        self.event("UserPromptSubmit", turn="next")
        self.assertFalse(pending.exists())
        self.event("Stop")
        self.assertEqual(json.loads(self.run_aw("changes"))["state"], "no-comparison")

    def test_install_create_only_and_never_follow_links(self):
        target = self.project / ".codex"
        config = json.loads(self.run_aw("codex-hooks"))
        outside = self.project.parent / "directory"
        outside.mkdir()
        target.symlink_to(outside)
        self.run_aw("codex-hooks", "--install", code=1)
        self.assertFalse((outside / "hooks.json").exists())
        target.unlink()
        self.run_aw("codex-hooks", "--install")
        self.assertEqual(json.loads((target / "hooks.json").read_text()), config)
        (target / "hooks.json").write_text("user data")
        self.run_aw("codex-hooks", "--install", code=1)
        self.assertEqual((target / "hooks.json").read_text(), "user data")
