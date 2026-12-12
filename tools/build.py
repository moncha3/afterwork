"""Create an executable, dependency-free zipapp. The source tree is not modified."""

import argparse
import os
import shutil
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(target):
    with tempfile.TemporaryDirectory() as d:
        stage = Path(d)
        shutil.copytree(
            ROOT / "afterwork",
            stage / "afterwork",
            ignore=shutil.ignore_patterns("__pycache__", ".DS_Store", "*.pyc"),
        )
        shutil.copyfile(ROOT / "LICENSE", stage / "LICENSE")
        (stage / "__main__.py").write_text(
            "from afterwork.__main__ import main\nraise SystemExit(main())\n"
        )
        with open(target, "xb") as dest:
            zipapp.create_archive(
                stage, dest, interpreter="/usr/bin/env python3", compressed=True
            )
        os.chmod(target, 0o755)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    build(p.parse_args().output)
