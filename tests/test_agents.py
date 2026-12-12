import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afterwork.agents import adapt


class AgentTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.home)
        self.env = {"HOME": str(self.home), "TMPDIR": str(self.home / "tmp")}
        for name in ("TMP", "BIN", "OUT", "DRAFTS"):
            self.env["AFTERWORK_" + name] = str(self.home / name.lower())

    def assert_passthrough(self, argv, mode="auto"):
        original = list(argv)
        value = adapt(argv, self.env, mode)
        self.assertIsNot(value, argv)
        self.assertEqual(value, original)
        self.assertEqual(argv, original)

    def test_plain_does_not_probe_or_change_arguments(self):
        with patch.object(Path, "lstat", side_effect=AssertionError):
            for argv in ([], ["pi"], ["claude"], ["claude", "quoted ' text"], ["other"]):
                self.assert_passthrough(argv, "plain")

    def test_only_exact_names_and_no_extra_arguments(self):
        for argv in (
            [],
            ["pi/"],
            ["Pi"],
            ["claude-code"],
            ["pi.exe"],
            ["copilot"],
            ["codex"],
            ["gemini"],
            ["env", "pi"],
            ["sh", "-c", "claude"],
            ["claude", "update"],
            ["claude", "--resume"],
            ["claude", "-p", "query"],
            ["pi", "install", "x"],
            ["pi", "--mode", "rpc"],
            ["pi", "--offline"],
            ["pi", "--", "prompt"],
            ["pi", "a multi-line\nquestion"],
        ):
            with self.subTest(argv=argv):
                self.assert_passthrough(argv)
        for name in ("pi", "claude"):
            for flag in (
                "--help",
                "--version",
                "--system-prompt",
                "--append-system-prompt",
                "--append-system-prompt-file",
                "--append-system-prompt=mine",
            ):
                self.assert_passthrough([name, flag])

    def test_fixed_instruction_does_not_embed_paths(self):
        self.env["AFTERWORK_BIN"] = "/some path/$(touch BAD)\nother"
        original = self.env.copy()
        for name in ("./pi", "/a path/claude", "pi", "claude"):
            with self.subTest(name=name):
                argv = [name]
                program, flag, note = adapt(argv, self.env)
                self.assertEqual((program, flag), (name, "--append-system-prompt"))
                self.assertEqual(argv, [name])
                self.assertEqual(self.env, original)
                self.assertNotIn("BAD", note)
                self.assertNotIn(str(self.home), note)
                for verb in ("scratch", "draft", "deliver"):
                    self.assertIn('"$AFTERWORK_BIN" ' + verb + " ", note)
                for key in ("TMP", "DRAFTS", "OUT"):
                    self.assertIn("$AFTERWORK_" + key, note)
                self.assertIn("recycle.zip", note)
                self.assertIn("archive.zip", note)
                self.assert_passthrough([program, flag, note])

    def test_incomplete_environment(self):
        del self.env["AFTERWORK_BIN"]
        self.assert_passthrough(["pi"])
        self.env["AFTERWORK_BIN"] = "relative"
        self.assert_passthrough(["claude"])

    def test_existing_pi_append_file_at_each_location(self):
        for root in (Path(".pi"), self.home / ".pi/agent", self.home / "custom agent"):
            with self.subTest(root=root):
                if root.name == "custom agent":
                    self.env["PI_CODING_AGENT_DIR"] = str(root)
                root.mkdir(parents=True, exist_ok=True)
                path = root / "APPEND_SYSTEM.md"
                path.write_text("private instructions", encoding="utf-8")
                with patch.object(Path, "open", side_effect=AssertionError):
                    self.assert_passthrough(["pi"])
                    self.assertEqual(len(adapt(["claude"], self.env)), 3)
                path.unlink()
                self.assertEqual(len(adapt(["pi"], self.env)), 3)

    def test_unresolved_pi_configuration(self):
        with patch.object(Path, "lstat", side_effect=PermissionError):
            self.assert_passthrough(["pi"])
        self.env["PI_CODING_AGENT_DIR"] = "~/custom"
        self.assert_passthrough(["pi"])
        del self.env["PI_CODING_AGENT_DIR"]
        self.env["PI_PACKAGE_DIR"] = str(self.home / "other")
        self.assert_passthrough(["pi"])

    def test_resumed_job_checks_the_child_working_directory(self):
        project = self.home / "other project"
        (project / ".pi").mkdir(parents=True)
        (project / ".pi" / "APPEND_SYSTEM.md").touch()
        self.env["AFTERWORK_PROJECT"] = str(project)
        self.assert_passthrough(["pi"])

    def test_fake_executable_receives_one_literal_argument_for_the_note(self):
        for name in ("pi", "claude"):
            program = self.home / name
            program.write_text('#!/bin/sh\nprintf "%s\\0" "$@"\n', encoding="ascii")
            program.chmod(0o700)
            args = adapt([str(program)], self.env)
            output = subprocess.check_output(args, env=self.env, stdin=subprocess.DEVNULL)
            self.assertEqual(output.decode().split("\0"), ["--append-system-prompt", args[2], ""])
