"""Run an arbitrary child in its normal project. No shell, proxy or model calls."""

import os
import signal
import subprocess
import sys
from pathlib import Path

from . import agents
from .finish import _project, finish
from .jobs import Problem, load, lock, save, stamp


def executable():
    if not Path(__file__).is_file():  # single-file zipapp
        return Path(sys.argv[0]).resolve()
    return Path(__file__).resolve().parent.parent / "aw"


def environment(job, data):
    env = os.environ.copy()
    temp = str(job / "tmp")
    env.update(
        TMPDIR=temp,
        TEMP=temp,
        TMP=temp,
        AFTERWORK_TMP=temp,
        AFTERWORK_DRAFTS=str(job / "drafts"),
        AFTERWORK_OUT=str(job / "out"),
        AFTERWORK_HOME=str(job.parent),
        AFTERWORK_JOB=str(job),
        AFTERWORK_ID=job.name,
        AFTERWORK_PROJECT=data["project"],
        AFTERWORK_BIN=str(executable()),
    )
    return env


def run(job, argv, *, plain=False, pause=False, observe=True, quiet=False):
    if not argv or not argv[0]:
        raise Problem("请在 -- 后指定要启动的程序")
    with lock(job, "run", wait=False) as lifetime:
        with lock(job):
            data = load(job)
            if data["state"] in ("closed", "sealing"):
                raise Problem("任务已收工或已进入封存，请查看 status")
            project = _project(job, data)
            for d in ("tmp", "out", "drafts"):
                if (job / d).is_symlink() or not (job / d).is_dir():
                    raise Problem("任务目录发生变化，未启动")
            env = environment(job, data)
            command = agents.adapt(argv, env, "plain" if plain or quiet else "auto")
            data.update(
                state="running",
                runs=data["runs"] + 1,
                last_start=stamp(),
                adapted=command != argv,
                tool=Path(argv[0]).name,
            )
            save(job, data)
        if observe:
            from . import changes, origin

            directories = {}
            before = changes.snapshot(project, directories)
        if not quiet:
            print(f"Afterwork · {job.name}  {job}", file=sys.stderr, flush=True)
        code = 1
        interrupted = []
        child = None
        previous = {}

        def forward(sig, frame):
            interrupted.append(sig)
            if child and child.poll() is None:
                child.send_signal(sig)

        try:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                previous[sig] = signal.signal(sig, forward)
            child = subprocess.Popen(command, cwd=project, env=env, pass_fds=(lifetime,))
            if interrupted:
                forward(interrupted[-1], None)
            if observe:
                with origin.observing(job.parent, project, before, directories, data["tool"]):
                    code = child.wait()
            else:
                code = child.wait()
            if interrupted:
                code = 128 + interrupted[0]
            elif code < 0:
                code = 128 - code
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            comparison = (
                changes.publish(job.parent, project, before, "run", data["tool"])
                if observe
                else None
            )
            with lock(job):
                data = load(job)
                data.pop("changes", None)
                if comparison is not None:
                    data["changes"] = comparison
                data.update(
                    state="paused" if code or pause else "open", exit=code, last_end=stamp()
                )
                save(job, data)
    if comparison is not None and not quiet:
        if comparison.get("saved") is False:
            print("未更新项目对比记录，详情见本次任务 status。", file=sys.stderr)
        elif comparison["state"] != "compared":
            print("项目对比不完整，未据此处理文件。", file=sys.stderr)
        elif any(comparison["counts"].values()):
            n = comparison["counts"]
            print(
                f"项目 · 新增 {n['added']}，修改 {n['modified']}，替换 {n['replaced']}，"
                f"消失 {n['missing']}，疑似改名 {n['possible_moves']}。详见 changes。",
                file=sys.stderr,
            )
    if code or pause:
        print(f"现场已保留。继续任务请用 resume {job.name} -- 程序", file=sys.stderr)
        return code
    result = finish(job)
    if result["problems"]:
        print("\n".join(result["problems"]), file=sys.stderr)
        print(f"未清理。修好后可用 finish {job.name}", file=sys.stderr)
        return 2
    if quiet:
        return 0
    print(
        f"收工 · 交付 {len(result['out'])} 份，归档 {len(result['archive'])} 份，"
        f"移入回收包 {len(result['clean'])} 份，原处保留 {len(result['kept'])} 份",
        file=sys.stderr,
    )
    return 0
