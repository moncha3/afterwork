"""Run the real CLI on two fictional exports in a disposable project."""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def demo(tool):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        project = root / "poster"
        project.mkdir()
        keep = project / "delivery"
        keep.mkdir()
        content = b"Last crossing at sunset.\n"
        (keep / "schedule.txt").write_bytes(content)
        proof = project / "test-export"
        shutil.copytree(keep, proof)
        original = (proof / "schedule.txt").stat().st_ino

        def run(*args, blocked=None):
            result = subprocess.run(
                [sys.executable, "-B", str(tool), "--home", str(root / "store"), *args],
                cwd=project,
                capture_output=True,
                text=True,
            )
            if blocked:
                if result.returncode != 1 or blocked not in result.stderr:
                    raise RuntimeError(f"Expected a block at {blocked}", result.stderr)
                return
            result.check_returncode()
            return json.loads(result.stdout)

        print("1. Inspect", run("tidy")["duplicates"][0]["paths"])
        args = ("tidy", proof.name, "--against", keep.name)
        plan = run(*args)
        note = proof / ".review.md"
        note.write_text("The shoreline is wrong. Keep this version for comparison.")
        run(*args, "--apply", plan["token"], blocked=".review.md")
        assert note.is_file() and (proof / "schedule.txt").read_bytes() == content
        print("2. Blocked the move. A reviewer added a hidden note after preview.")

        note.rename(project / "review.md")
        script = project / "build.py"
        exclusion = (
            "import shutil\n"
            'shutil.copytree(".", "../package", ignore=shutil.ignore_patterns("test-export"))\n'
        )
        script.write_text(exclusion)
        preview = run(*args)
        assert preview["packaging_exclusions"] == [{"source": "build.py", "line": 2}]
        script.write_text(exclusion + 'open("test-export/schedule.txt")\n')
        run(*args, "--apply", preview["token"], blocked="build.py:3")
        assert proof.is_dir() and not (root / "package").exists()
        print("3. Line 2 excludes the folder. A new read on line 3 still blocks the move.")

        script.write_text(exclusion)
        fresh = run(*args)
        parked = run(*args, "--apply", fresh["token"])
        assert not proof.exists() and (keep / "schedule.txt").read_bytes() == content
        assert (project / "review.md").is_file()
        print("4. Removed the sample read, reviewed again and parked the verified copy.")
        receipt = run("tidy", "--parked")["parked"][0]
        assert receipt["undo"] == parked["undo"]
        run("undo", receipt["undo"])
        restored = proof / "schedule.txt"
        assert restored.read_bytes() == content and restored.stat().st_ino == original
        print("5. Restored the original file and checked its identity and contents.")


if __name__ == "__main__":
    program = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[1] / "aw"
    demo(program.resolve(strict=True))
