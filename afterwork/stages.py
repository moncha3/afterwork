"""A stage spans turns of one session. Closing it never ends the conversation."""

import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import changes, guard, jobs, producer, tidy, vault
from .references import archived

MAX_NEW = 256
MAX_SESSIONS = 32
LIFETIME = 30 * 86400
SIGNAL = re.compile(
    r"(?:好(?:啦|了|的)?[，, ]*)?(?:宝宝[，, ]*)?(?:今天)?(?:就|先)?收工[啦了吧咯]?[。！!~～.]*"
)
KINDS = {
    "音频": {".wav", ".flac", ".mp3", ".aac", ".m4a", ".ogg"},
    "视频": {".mov", ".mp4", ".mkv", ".webm"},
    "图片": {".jpg", ".jpeg", ".webp", ".png", ".gif", ".svg"},
    "临时文件": {".tmp", ".temp", ".bak", ".part"},
}


def closing(text):
    if not isinstance(text, str) or len(text) > 64:
        return False
    text = text.strip()
    return bool(SIGNAL.fullmatch(text)) or text.casefold() == "afterwork close"


def session_path(directory, session):
    return directory / (hashlib.sha256(session.encode()).hexdigest() + ".stage")


@contextmanager
def lock(directory):
    fd = os.open(directory / ".stage.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _paths(directory):
    return [p for p in directory.glob("*.stage") if re.fullmatch(r"[0-9a-f]{64}\.stage", p.name)]


def _load(path, root):
    if os.path.lexists(path) and time.time() - path.lstat().st_mtime <= LIFETIME:
        state = changes.read(path)
        if state["root"] == root:
            return state
    return {"root": root, "files": {}, "complete": True}


def _save(path, state):
    pending = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with pending:
            pending.write(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode())
        os.replace(pending.name, path)
    finally:
        Path(pending.name).unlink(missing_ok=True)


def _category(name):
    suffix = Path(name).suffix.lower()
    return next((kind for kind, suffixes in KINDS.items() if suffix in suffixes), "其他")


def _review(project, state, now):
    rows = []
    for name, stamp in sorted(state["files"].items()):
        if now["files"].get(name) != stamp or not jobs.valid(name) or archived(name):
            continue
        if Path(name).name == "CACHEDIR.TAG":
            continue
        path = project / name
        vault._directory(path.parent)
        tag = producer.declared(path) or {}
        role = tag.get("role")
        if role in {"project", "source", "asset", "receipt", "export", "cache"}:
            continue
        if role in {"preview", "review"} and path.suffix.lower() in {".srt", ".ass"}:
            continue
        rows.append(dict(path=name, kind=_category(name), role=role or "unknown", bytes=stamp[1]))
    return rows


def notice(report):
    """Emit only fixed vocabulary and counts, never filenames into developer context."""
    if not report["items"] and report["complete"]:
        return None
    counts = {}
    for item in report["items"]:
        prefix = {"preview": "预览", "review": "复看"}.get(item["role"], "未标记")
        label = prefix + item["kind"]
        counts[label] = counts.get(label, 0) + 1
    brief = "、".join(f"{k}{v}份" for k, v in counts.items())
    if len(counts) > 4:
        brief = f"{len(report['items'])}份新增文件"
    # Include at most three rounded sizes. Neither a file name nor any free text
    # from a directory entry can become instructions for the model.
    if 0 < len(report["items"]) <= 3:
        sizes = "、".join(f"{(item['bytes'] + 1023) // 1024}KiB" for item in report["items"])
        brief += f"（约{sizes}）"
    partial = "" if report["complete"] else "对比不完整。"
    if not brief:
        return "本阶段对比不完整，文件保持原位，不另调工具。"
    return f"{partial}本阶段有{brief}待核对。保留原件，必要时随本条回复合并询问，不另调工具。"


def _new_cache_matches(state, project, cache):
    if not cache or not jobs.valid(cache) or "cache_dir" not in state:
        return False
    try:
        return state["cache_dir"] == list(changes.os_identity(project / cache))
    except OSError:
        return False


def _cache_plan(home, project, rel, files):
    """Optional, preconfigured single cache. Never derive a target from model text."""
    path = project / rel
    if not jobs.valid(rel) or not os.path.lexists(path):
        return None
    if rel + "/CACHEDIR.TAG" not in files:
        return None
    try:
        # First bind the existing tidy token, then inspect every member of that exact tree.
        plan = tidy.plan(home, project, rel)
        if plan["snapshot"]["links"] or plan["snapshot"]["files"] < 2:
            return None
        members = 0
        with guard._directory(path) as fd, os.scandir(fd) as entries:
            for entry in entries:
                stamp = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(stamp.st_mode) or files.get(
                    rel + "/" + entry.name
                ) != changes.stamp(stamp):
                    return None
                if (
                    entry.name != "CACHEDIR.TAG"
                    and (producer.declared(path / entry.name) or {}).get("role") != "cache"
                ):
                    return None
                members += 1
        if members == plan["snapshot"]["files"]:
            return plan["token"]
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def prepare(home, project, path, before, cache):
    """Build a bounded review in the user's existing closing request."""
    if "files" not in before:
        return {"complete": False, "items": [], "id": None}
    with lock(path.parent):
        state = _load(path, before["root"])
        if not state.get("id"):
            return None
        report = {
            "id": state["id"],
            "revision": state["revision"],
            "complete": state["complete"],
            "items": _review(project, state, before),
        }
        if state["complete"] and _new_cache_matches(state, project, cache):
            token = _cache_plan(home, project, cache, state["files"])
            if token:
                report["cache"] = {"path": cache, "token": token}
        return report


def finish(home, project, path, before, after, report, cache):
    """Commit only on the matching Stop. Interrupt retains the open stage."""
    root = before.get("root") or after.get("root")
    if not root or after.get("root", root) != root:
        return
    with lock(path.parent):
        state = _load(path, root)
        if (
            report
            and report.get("id")
            and report["id"] == state.get("id")
            and report.get("revision") == state.get("revision")
            and "files" in after
        ):
            report.pop("revision", None)
            action = report.pop("cache", None)
            if (
                action
                and cache == action["path"]
                and state["complete"]
                and _new_cache_matches(state, project, cache)
            ):
                try:
                    parked = tidy.tidy(home, project, cache, apply=action["token"])
                    report["undo"] = parked["undo"]
                except (OSError, ValueError, RuntimeError):
                    report["skipped_cache"] = True
            report.update(closed=jobs.stamp(), closed_ns=time.time_ns())
            state = {"root": root, "files": {}, "complete": True, "last": report}
        # Changes made during the close itself belong to the following stage.
        if "files" not in before or "files" not in after:
            state["complete"] = False
        else:
            old, new = before["files"], after["files"]
            tracked = state["files"]
            for name, stamp in list(tracked.items()):
                if old.get(name) != stamp or new.get(name) != stamp:
                    del tracked[name]
            known = {item[0] for item in old.values()}
            for name in sorted(new.keys() - old.keys()):
                stamp = new[name]
                if stamp[0] in known or stamp[-1] != 1 or archived(name):
                    continue
                if len(tracked) >= MAX_NEW:
                    state["complete"] = False
                    break
                tracked[name] = stamp
            if (
                cache
                and before.get("_cache_absent") == cache
                and jobs.valid(cache)
                and cache + "/CACHEDIR.TAG" in tracked
                and os.path.lexists(project / cache)
            ):
                state["cache_dir"] = list(changes.os_identity(project / cache))
        if state["files"] or not state["complete"]:
            state.setdefault("id", secrets.token_hex(6))
        if state.get("id"):
            state["revision"] = state.get("revision", 0) + 1
        if not state.get("id") and not state.get("last"):
            return
        paths = _paths(path.parent)
        for entry in paths:
            if time.time() - entry.lstat().st_mtime > LIFETIME:
                entry.unlink()
        if not os.path.lexists(path) and len(_paths(path.parent)) >= MAX_SESSIONS:
            return
        _save(path, state)


def review(home, project):
    project = jobs.project_dir(project, home)
    try:
        directory = changes.folder(home, project)
    except FileNotFoundError:
        return {"state": "no-review"}
    root = list(changes.os_identity(project))
    newest = {"state": "no-review"}
    with lock(directory):
        for path in _paths(directory):
            state = _load(path, root)
            if state.get("last", {}).get("closed_ns", 0) > newest.get("closed_ns", 0):
                newest = state["last"]
    newest.pop("closed_ns", None)
    return newest
