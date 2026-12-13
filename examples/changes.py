"""Compare two project states around an ordinary shell command, entirely offline."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def demo(tool):
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        project = root / "work"
        project.mkdir()
        (project / "poster.svg").write_text("<svg/>")
        (project / "review.md").write_text("Keep the wake.")
        aw = [sys.executable, "-B", str(tool), "--home", str(root / "private")]
        # The child knows nothing about Afterwork. Nothing asks it to register a file.
        script = """
        mv poster.svg proof.svg
        printf ' Try another sky.' >> review.md
        printf 'test export' > preview.tmp
        """
        subprocess.run(
            [*aw, "run", "--plain", "--", "/bin/sh", "-ec", script], cwd=project, check=True
        )
        report = json.loads(subprocess.check_output([*aw, "changes"], cwd=project))
        print(json.dumps(report["paths"], indent=2))
        assert report["paths"] == {
            "added": ["preview.tmp"],
            "modified": ["review.md"],
            "possible_moves": [{"from": "poster.svg", "to": "proof.svg"}],
        }
        assert (project / "preview.tmp").read_text() == "test export"
        assert (project / "proof.svg").read_text() == "<svg/>"


if __name__ == "__main__":
    program = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[1] / "aw"
    demo(program.resolve(strict=True))
