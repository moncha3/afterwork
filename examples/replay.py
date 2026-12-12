"""Exercise reversible filing mistakes using invented materials."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "misfiled.json").read_text("utf-8"))["cases"]
ROLES = {"scratch": "tmp", "draft": "drafts", "deliver": "out"}


def rows():
    for case in CASES:
        for i, (_, name, text, expected) in enumerate(case["items"]):
            role = case["assigned"][i]
            assert role in ROLES and Path(name).name == name
            addition = case["edit_after"][1] if case["edit_after"][0] == i else ""
            yield role, name, text.encode(), addition.encode(), expected


def write():
    for role, name, body, extra, _ in rows():
        file = subprocess.check_output([os.environ["AFTERWORK_BIN"], role, name], input=body)
        if extra:
            with Path(file.decode().strip()).open("ab") as out:
                out.write(extra)


def replay(base):
    exe = Path(os.environ.get("TEST_AFTERWORK", HERE.parent / "aw")).resolve()
    cwd = base / "project"
    cwd.mkdir()
    env = dict(os.environ, AFTERWORK_HOME=str(base / "store"))

    def cli(*args):
        return subprocess.check_output([exe, *args], env=env, cwd=cwd)

    cli("run", "--plain", "--", sys.executable, "-I", "-B", __file__, "--write")
    (task,) = json.loads(cli("list"))
    job = base / "store" / task["id"]
    archived = json.loads(cli("verify", job.name))
    hit = ok = total = 0
    for role, name, body, extra, expected in rows():
        rel = ROLES[role] + "/" + name
        if rel in archived:
            path = base / name
            cli("restore", job.name, rel, "--to", str(path))
        else:
            path = job / rel
        intact = path.read_bytes() == body + extra
        print(f"{name:16}  {expected:8} → {role:8}   {'OK' if intact else 'FAIL'}")
        total += 1
        hit += role == expected
        ok += intact
    print(f"按预期分类 {hit}/{total}。内容与后加批注核对一致 {ok}/{total}。")
    return int(ok != total)


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        write()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            sys.exit(replay(Path(tmp).resolve()))
