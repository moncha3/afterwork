"""Silent local comparisons. Only a standalone closing prompt can receive a short review."""

import hashlib
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

from . import changes, jobs, stages, vault
from .run import executable

EVENTS = ("UserPromptSubmit", "Stop", "Interrupt")
WINDOW = 24 * 3600
PENDING = re.compile(r"[0-9a-f]{64}\.pending")


def config(home, project, install=False, cache=None):
    project = jobs.project_dir(project, home)
    program = executable().resolve(strict=True)
    command = shlex.join(
        [
            sys.executable,
            "-I",
            "-B",
            str(program),
            "--home",
            str(home),
            "codex-hooks",
            "--event",
            "--project",
            str(project),
        ]
    )
    if cache is not None:
        if not jobs.valid(cache):
            raise jobs.Problem("缓存必须是项目中的相对路径")
        command += " " + shlex.join(["--park-cache=" + cache])
    if not command.isprintable():
        raise jobs.Problem("启动路径中含有控制字符")
    handler = {"type": "command", "command": command, "timeout": 3}
    body = {"hooks": {event: [{"hooks": [dict(handler)]}] for event in EVENTS}}
    if cache:
        for event_name in ("UserPromptSubmit", "Stop"):
            body["hooks"][event_name][0]["hooks"][0]["timeout"] = 30
    if not install:
        return body
    dest = project / ".codex" / "hooks.json"
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    vault._directory(dest.parent)
    with vault._stage(dest) as (stream, _):
        stream.write((json.dumps(body, ensure_ascii=False, indent=2) + "\n").encode())
    return {"created": str(dest), "notice": "需要在 Codex 中检查并信任钩子后才会运行。"}


def event(home, project, payload, cache=None):
    name = payload.get("hook_event_name")
    session, turn = payload.get("session_id"), payload.get("turn_id")
    if (
        name not in EVENTS
        or payload.get("agent_id")
        or not all(isinstance(s, str) and 0 < len(s) <= 256 for s in (session, turn))
    ):
        return
    project = jobs.project_dir(project, home)
    cwd = Path(payload["cwd"]).resolve(strict=True)
    if cwd != Path.cwd().resolve() or (cwd != project and project not in cwd.parents):
        return
    directory = changes.folder(home, project, create=True)
    key = hashlib.sha256(json.dumps([session, turn]).encode()).hexdigest()
    path = directory / (key + ".pending")
    session_file = stages.session_path(directory, session)
    if name == "UserPromptSubmit":
        # Limit interrupted runs without keeping a daemon or a history of prompts.
        pending = 0
        for entry in directory.iterdir():
            if PENDING.fullmatch(entry.name):
                if time.time() - entry.lstat().st_mtime > WINDOW:
                    entry.unlink()
                else:
                    pending += 1
        if pending >= 8 or os.path.lexists(path):
            return
        before = changes.snapshot(project)
        if cache and jobs.valid(cache) and not os.path.lexists(project / cache):
            before["_cache_absent"] = cache
        report = None
        if stages.closing(payload.get("prompt")):
            report = stages.prepare(home, project, session_file, before, cache)
            if report is not None:
                before["_close"] = report
        encoded = json.dumps(before, ensure_ascii=False, separators=(",", ":")).encode()
        if len(encoded) > changes.LIMIT:
            report = None
            encoded = b'{"unavailable":"budget"}'
        with vault._stage(path) as (stream, _):
            stream.write(encoded)
        if report:
            return stages.notice(report)
    elif os.path.lexists(path):
        try:
            if time.time() - path.lstat().st_mtime <= WINDOW:
                before = changes.read(path)
                report = before.pop("_close", None) if name == "Stop" else None
                after = changes.finish_snapshot(project, before)
                changes.publish(home, project, before, name, after=after)
                stages.finish(home, project, session_file, before, after, report, cache)
        finally:
            path.unlink(missing_ok=True)


def handle(home, project, cache=None):
    # No continuation prompts, raw model text, filenames or user input in hook output.
    try:
        raw = sys.stdin.buffer.read(2 * 1024 * 1024 + 1)
        if len(raw) <= 2 * 1024 * 1024:
            context = event(home, project, json.loads(raw), cache)
            if context:
                print(
                    json.dumps(
                        {
                            "hookSpecificOutput": {
                                "hookEventName": "UserPromptSubmit",
                                "additionalContext": context,
                            }
                        },
                        ensure_ascii=False,
                    )
                )
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RuntimeError):
        pass
    return 0
