"""Metadata observations, separate from a producer's claims and any cleanup decision."""

import fcntl
import hashlib
import json
import os
import stat
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import changes, jobs, producer, vault

CAP = 512
MAX_WATCH = 128
INTERVAL = 0.65


def _key(name):
    return hashlib.sha256(os.fsencode(name)).hexdigest()


def _token(root, stamp):
    return hashlib.sha256(str([*root, *stamp]).encode()).hexdigest()


def _entries(directory):
    try:
        data = changes.read(directory / "seen.json")
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or len(data) > CAP:
        raise jobs.Problem("invalid observation index")
    return data


def remember(home, project, before, after, source, tool=None):
    """Save new paths only. Exclude existing inodes, even if the name has changed."""
    if (
        not before.get("root")
        or before["root"] != after.get("root")
        or os.environ.get("AFTERWORK_NO_ORIGIN") == "1"
    ):
        return
    old, new = before["files"], after["files"]
    added = new.keys() - old.keys()
    if not added:
        return
    known = {item[0] for item in old.values()}
    now = int(time.time())
    tool = tool if isinstance(tool, str) and producer.LABEL.fullmatch(tool) else None
    updates = {}
    for name in sorted(added):
        stamp = new[name]
        if stamp[-1] == 1 and stamp[0] not in known:
            updates[_key(name)] = [_token(after["root"], stamp), source, now, tool]
        if len(updates) == CAP:
            break
    if not updates:
        return
    # Short lock, no open database or unbounded history. Failure never stops a job.
    try:
        directory = changes.folder(home, project, True)
        fd = os.open(directory / ".seen.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            rows = _entries(directory)
            changed = False
            for key, item in updates.items():
                if key in rows and rows[key][0] == item[0]:
                    continue
                rows.pop(key, None)
                rows[key] = item
                changed = True
            if not changed:
                return
            pending = tempfile.NamedTemporaryFile(dir=directory, delete=False)
            try:
                with pending:
                    pending.write(
                        json.dumps(dict(list(rows.items())[-CAP:]), separators=(",", ":")).encode()
                    )
                os.replace(pending.name, directory / "seen.json")
            finally:
                Path(pending.name).unlink(missing_ok=True)
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        pass


def lookup(home, project, name):
    path = Path(name).expanduser().absolute()
    vault._directory(path.parent)
    path = path.parent.resolve(strict=True) / path.name
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
        raise jobs.Problem("请选择独立的普通文件")
    result = producer.declared(path)
    if result:
        return result
    try:
        root = jobs.project_dir(project, home)
        relative = path.relative_to(root)
        rows = _entries(changes.folder(home, root))
        token, source, at, tool = rows[_key(str(relative))]
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return {"state": "unknown"}
    if token != _token(changes.os_identity(root), changes.stamp(st)):
        return {"state": "stale"}
    if source not in ("live", "run", "Stop", "Interrupt") or type(at) is not int:
        return {"state": "unknown"}
    result = {"state": "observed", "phase": source, "at": at}
    if isinstance(tool, str) and producer.LABEL.fullmatch(tool):
        result["during"] = tool
    return result


@contextmanager
def observing(home, project, before, directories, tool):
    """One temporary sampler per small wrapped command. No idle process or file reads."""
    if (
        not directories
        or len(directories) > MAX_WATCH
        or len(before.get("files", {})) > 2048
        or "root" not in before
        or os.environ.get("AFTERWORK_NO_ORIGIN") == "1"
    ):
        yield
        return
    stop = threading.Event()

    def loop():
        previous = before
        while not stop.wait(INTERVAL):
            try:
                if all(path.lstat().st_mtime_ns == mtime for path, mtime in directories.items()):
                    continue
            except OSError:
                pass
            directories.clear()
            current = changes.snapshot(project, directories)
            if (
                stop.is_set()
                or current.get("root") != before["root"]
                or len(directories) > MAX_WATCH
                or len(current["files"]) > 2048
            ):
                break
            remember(home, project, previous, current, "live", tool)
            previous = current

    worker = threading.Thread(target=loop, daemon=True, name="afterwork-observe")
    try:
        worker.start()
    except RuntimeError:
        yield
        return
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=0.6)
