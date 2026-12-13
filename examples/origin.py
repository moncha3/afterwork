"""Exercise an unmodified child and a cooperating producer in a temporary project."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from afterwork.producer import mark


def demo(tool):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d).resolve()
        project = root / "project"
        project.mkdir()
        aw = [sys.executable, "-B", str(tool), "--home", str(root / "private")]

        def lookup(name):
            return json.loads(subprocess.check_output([*aw, "origin", name], cwd=project))

        child = subprocess.run(
            [*aw, "run", "--quiet", "--", "/bin/sh", "-ec", "echo 'test' > sample.txt"],
            cwd=project,
            capture_output=True,
            check=True,
        )
        assert not child.stdout and not child.stderr
        result = lookup("sample.txt")
        assert result["state"] == "observed" and result["during"] == "sh"
        print("Ordinary shell command:", result)
        file = project / "proof.txt"
        file.write_text("initial version")
        if mark(file, "printer", "print", "preview"):
            report = lookup(file.name)
            assert report["state"] == "declared" and report["role"] == "preview"
            print("Cooperating program:", report)
            file.write_text("second draft with changes")
            assert lookup(file.name)["state"] == "stale"
            print("Edited output: stale")
        else:
            print("Metadata disabled or unsupported. No extra project files created.")


if __name__ == "__main__":
    program = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[1] / "aw"
    demo(program.resolve(strict=True))
