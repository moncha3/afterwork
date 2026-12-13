"""Bounded metadata comparisons. A new path is evidence of a change, never of ownership."""

import hashlib
import json
import os
import stat
import tempfile
import time

from . import guard, jobs, vault
from .tidy import _private

MAX_ENTRIES = 20000
MAX_SECONDS = 0.5
EXAMPLES = 30
SKIP = {"node_modules", ".venv", "venv", ".tox", "__pycache__", ".next", ".ds_store"}
LIMIT = 8 * 1024 * 1024


class Incomplete(Exception):
    pass


def stamp(st):
    return [st.st_ino, st.st_size, st.st_mode, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink]


def snapshot(project, directories=None):
    """Visit files with lstat only. Never descend through a link or use a partial scan."""
    deadline = time.monotonic() + MAX_SECONDS
    files = {}
    visited = skipped = 0

    def visit(fd, prefix, device):
        nonlocal visited, skipped
        start = os.fstat(fd)
        if directories is not None and len(directories) <= 128:
            directories[project / prefix] = start.st_mtime_ns
        with os.scandir(fd) as entries:
            for entry in entries:
                visited += 1
                if visited > MAX_ENTRIES or (visited % 64 == 0 and time.monotonic() > deadline):
                    raise Incomplete("budget")
                name = entry.name
                if (
                    _private(name)
                    or name.casefold() in SKIP
                    or name.lower().endswith((".key", ".pem"))
                ):
                    skipped += 1
                    continue
                rel = prefix + name
                if not jobs.valid(rel):
                    skipped += 1
                    continue
                st = entry.stat(follow_symlinks=False)
                if st.st_dev != device:
                    skipped += 1
                elif stat.S_ISDIR(st.st_mode):
                    with guard._directory(name, fd) as child:
                        if not os.path.samestat(os.fstat(child), st):
                            raise Incomplete("unstable")
                        visit(child, rel + "/", device)
                elif stat.S_ISREG(st.st_mode):
                    files[rel] = stamp(st)
                else:
                    skipped += 1
        if start.st_mtime_ns != os.fstat(fd).st_mtime_ns:
            raise Incomplete("unstable")

    try:
        with guard._directory(project) as fd:
            root = os.fstat(fd)
            visit(fd, "", root.st_dev)
            if time.monotonic() > deadline:
                raise Incomplete("budget")
            if not os.path.samestat(project.lstat(), root):
                raise Incomplete("unstable")
        return {"root": [root.st_dev, root.st_ino], "files": files, "excluded": skipped}
    except Incomplete as e:
        return {"unavailable": str(e)}
    except (OSError, ValueError):
        return {"unavailable": "unreadable"}


def compare(before, after):
    for observation in (before, after):
        if "unavailable" in observation:
            return {"state": "unavailable", "reason": observation["unavailable"]}
    if before["root"] != after["root"]:
        return {"state": "unavailable", "reason": "project-replaced"}
    old, new = before["files"], after["files"]
    removed = old.keys() - new.keys()
    added = new.keys() - old.keys()
    moves = []
    # Even an exact metadata match is only a possible rename. Inodes can be reused.
    by_inode = {old[p][0]: p for p in removed if old[p][-1] == 1}
    for name in list(added):
        prior = by_inode.pop(new[name][0], None)
        if prior and new[name][-1] == 1 and old[prior][:4] == new[name][:4]:
            moves.append({"from": prior, "to": name})
            removed.remove(prior)
            added.remove(name)
    modified, replaced = [], []
    for path in old.keys() & new.keys():
        if old[path] != new[path]:
            (modified if old[path][0] == new[path][0] else replaced).append(path)
    groups = {
        "added": sorted(added),
        "modified": sorted(modified),
        "replaced": sorted(replaced),
        "missing": sorted(removed),
        "possible_moves": sorted(moves, key=lambda p: p["from"]),
    }
    return {
        "state": "compared",
        "files": [len(old), len(new)],
        "excluded": [before["excluded"], after["excluded"]],
        "counts": {key: len(value) for key, value in groups.items()},
        "paths": {key: value[:EXAMPLES] for key, value in groups.items() if value},
        "truncated": any(len(value) > EXAMPLES for value in groups.values()),
    }


def folder(home, project, create=False):
    key = hashlib.sha256(os.fsencode(project)).hexdigest()
    for path in (home, home / "changes", home / "changes" / key):
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        jobs.private_dir(path)
    return path


def read(path):
    with vault._reader(path) as (stream, info):
        if info.st_size > LIMIT:
            raise jobs.Problem("对比记录过大")
        return json.load(stream)


def latest(home, project):
    project = jobs.project_dir(project, home)
    try:
        result = read(folder(home, project) / "latest.json")
    except FileNotFoundError:
        return {"state": "no-comparison"}
    if not isinstance(result, dict):
        raise jobs.Problem("对比记录无效")
    if result.get("root") is not None and result["root"] != list(os_identity(project)):
        return {"state": "unavailable", "reason": "project-replaced"}
    return result


def os_identity(project):
    st = project.lstat()
    return st.st_dev, st.st_ino


def finish_snapshot(project, before):
    try:
        same = before.get("root") == list(os_identity(project))
    except OSError:
        same = False
    return snapshot(project) if same else {"unavailable": "project-replaced"}


def publish(home, project, before, source, tool=None, *, after=None):
    if after is None:
        after = finish_snapshot(project, before)
    result = compare(before, after)
    if result.get("counts", {}).get("added"):
        from .origin import remember

        remember(home, project, before, after, source, tool)
    result.update(source=source, finished=jobs.stamp(), root=before.get("root"))
    try:
        directory = folder(home, project, True)
        pending = tempfile.NamedTemporaryFile(dir=directory, delete=False)
        try:
            with pending:
                pending.write(json.dumps(result, ensure_ascii=False).encode())
            os.replace(pending.name, directory / "latest.json")
        finally:
            if os.path.lexists(pending.name):
                os.unlink(pending.name)
    except (ValueError, OSError):
        result["saved"] = False
    return result
