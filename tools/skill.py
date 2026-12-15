"""Keep the skill's bundled program identical to the source tree.

    python3 -B tools/skill.py            report whether the bundle is current
    python3 -B tools/skill.py --write    rebuild it when the contents differ
"""

import argparse
import hashlib
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.build import build  # noqa: E402

SKILL = ROOT / "skills" / "afterwork"
BUNDLE = SKILL / "scripts" / "afterwork.pyz"


def members(archive):
    """Member names and content hashes. Zip timestamps and compression are ignored."""
    with zipfile.ZipFile(archive) as z:
        return {
            info.filename: hashlib.sha256(z.read(info)).hexdigest()
            for info in z.infolist()
            if not info.is_dir()
        }


def fresh(directory):
    target = Path(directory) / "afterwork.pyz"
    build(target)
    return target


def stale():
    """Names that differ between the bundle and a build of the current source."""
    with tempfile.TemporaryDirectory() as d:
        want = members(fresh(d))
    have = members(BUNDLE) if BUNDLE.is_file() else {}
    return sorted(name for name in want.keys() | have.keys() if want.get(name) != have.get(name))


def write():
    if not stale():
        return False
    BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUNDLE.parent) as d:
        os.replace(fresh(d), BUNDLE)
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--write", action="store_true", help="rebuild the bundle if it is out of date")
    if p.parse_args().write:
        print("rebuilt" if write() else "current", BUNDLE.relative_to(ROOT))
        sys.exit(0)
    changed = stale()
    for name in changed:
        print("differs:", name)
    print("stale" if changed else "current", BUNDLE.relative_to(ROOT))
    sys.exit(1 if changed else 0)
