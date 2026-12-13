"""One input path for shells, scripts and editors."""

import argparse
import io
import json
import os
import sys
from pathlib import Path

from . import __version__, desk, jobs, library, vault
from .finish import finish, preview, verify_all
from .run import run


def parser():
    p = argparse.ArgumentParser(
        prog="afterwork", description="收工时核对项目副本、暂存可恢复的原件，或管理独立任务。"
    )
    p.add_argument("--home", type=Path, help="项目之外的私有任务库，也可设 AFTERWORK_HOME")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="op", required=True)
    for op, help_text in (("run", "带上临时空间启动程序"), ("resume", "在原任务中继续执行")):
        s = sub.add_parser(op, help=help_text)
        if op == "resume":
            s.add_argument("id")
        else:
            s.add_argument("--project", type=Path, default=Path.cwd())
        s.add_argument("--quiet", action="store_true", help="不追加助手提示，成功时不显示收工摘要")
        s.add_argument("--plain", action="store_true", help="不追加助手指令")
        s.add_argument("--no-changes", action="store_true", help="本次不对比项目文件")
        s.add_argument("--hold", action="store_true", help="正常退出也保留现场，稍后自行 finish")
        s.add_argument("command", nargs=argparse.REMAINDER)
    for op, help_text in (("start", "创建空任务"), ("mcp", "提供本地 MCP 工具")):
        s = sub.add_parser(op, help=help_text)
        s.add_argument("--project", type=Path, required=op == "mcp", default=Path.cwd())
        if op == "mcp":
            s.add_argument("--notes", action="store_true", help="允许接入此项目的手记和证据")
    sub.add_parser("menu", help="本机启动菜单")
    sub.add_parser("list", help="列出本机任务")
    for op, desc in (("scratch", "临时产物"), ("draft", "对照稿"), ("deliver", "成品")):
        s = sub.add_parser(op, help="从标准输入独占写入" + desc)
        s.add_argument("--job", dest="id", default=os.environ.get("AFTERWORK_ID"))
        s.add_argument("--purpose", default="")
        s.add_argument("name", help="相对文件名")
    for op, desc in (
        ("status", "查看登记和处理结果"),
        ("preview", "核对收工前提"),
        ("finish", "完成任务"),
        ("keep", "保留一份中间文件"),
        ("verify", "校验归档"),
        ("restore", "取回一份对照稿"),
    ):
        s = sub.add_parser(op, help=desc)
        s.add_argument("id")
        if op in ("keep", "restore"):
            s.add_argument("name", help="带 tmp/ 或 drafts/ 的相对路径")
        if op == "restore":
            s.add_argument("--to", type=Path, required=True, help="任务外的新文件")
    s = sub.add_parser("gc", help="预览到期回收包，显式 --apply 才清除")
    s.add_argument("--days", type=int, default=7)
    s.add_argument("--apply", action="store_true")
    s = sub.add_parser("report", help="生成任务回执")
    s.add_argument("id")
    s.add_argument("--open", action="store_true")
    s = sub.add_parser("demo", help="实际运行离线样例")
    s.add_argument("--open", action="store_true", help="打开本次收工结果")
    c = sub.add_parser("origin", help="只查一份文件的来源线索")
    c.add_argument("path", type=Path)
    c.add_argument("--project", type=Path, default=Path.cwd())
    c = sub.add_parser("changes", help="查看本项目最近一次开工前后的文件变化")
    c.add_argument("--project", type=Path, default=Path.cwd())
    c = sub.add_parser("review", help="查看最近一次明确收工的本地清单")
    c.add_argument("--project", type=Path, default=Path.cwd())
    c = sub.add_parser("codex-hooks", help="生成可选的项目级 Codex 钩子")
    c.add_argument("--project", type=Path, default=Path.cwd())
    c.add_argument("--park-cache", metavar="DIR", help="仅在明确收工时可撤销地收起指定的新缓存")
    group = c.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true", help="新建 .codex/hooks.json，拒绝覆盖")
    group.add_argument("--event", action="store_true", help=argparse.SUPPRESS)
    t = sub.add_parser("tidy", help="核对已有副本或带标记缓存，默认只预演")
    t.add_argument("path", nargs="?", help="项目内一份文件或目录的相对路径")
    t.add_argument("--project", type=Path, default=Path.cwd())
    t.add_argument("--all", action="store_true", help="扫描时显示全部重复组，默认显示前 12 组")
    t.add_argument("--parked", action="store_true", help="列出本项目仍可恢复的暂存项")
    t.add_argument("--against", type=Path, help="核对用的保留文件或原版目录")
    t.add_argument("--apply", metavar="TOKEN", help="仅执行同一预演")
    sub.add_parser("undo", help="按编号原位恢复，不覆盖新文件").add_argument("key")
    library.options(sub)
    desk.register(sub)
    return p


def dispatch_mcp(home, project, notes=False):
    from . import shelf
    from .notebook import Notebook

    book = Notebook(home, project) if notes else None
    job = last = None

    def dispatch(name, args):
        nonlocal job, last
        if name == "afterwork_start":
            if job is None or jobs.load(job)["state"] == "closed":
                last = None
                job = jobs.create(home, project, "mcp")
            return jobs.location(job)
        if book is not None:
            if name == "afterwork_browse":
                return shelf.browse(book, **args)
            if name == "afterwork_fetch":
                return shelf.fetch(book, **args)
            if name == "afterwork_handoff":
                return book.handoff(**args)
            if name == "afterwork_recall":
                return book.recall(**args)
            if name == "afterwork_read":
                return book.read(**args)
            if name == "afterwork_check":
                return book.check(**args)
            if name == "afterwork_note" and job is not None:
                last = None
                return book.note(**args, job=job)
        if job is None:
            raise jobs.Problem("请先用 afterwork_start 开工")
        if name == "afterwork_write":
            last = None
            stream = io.BytesIO(args["text"].encode())
            path = jobs.write(job, args["role"], args["name"], stream, args.get("purpose", ""))
            return {"path": path}
        if name == "afterwork_preview":
            last = preview(job)
            return last
        if name == "afterwork_finish":
            if last is None or last["problems"] or preview(job) != last:
                raise jobs.Problem("请先调用 afterwork_preview 并核对最新结果")
            result = finish(job, expected=last)
            last = result
            return result
        raise jobs.Problem("未知工具")

    return dispatch


def command(o):
    if o.op == "library":
        return library.run(o)
    home = jobs.home_dir(o.home)
    if o.op == "origin":
        from .origin import lookup

        result = lookup(home, o.project, o.project / o.path)
        print(json.dumps(result, separators=(",", ":")))
        return 0
    if o.op == "changes":
        from .changes import latest

        return latest(home, o.project)
    if o.op == "review":
        from .stages import review

        return review(home, o.project)
    if o.op == "codex-hooks":
        from . import codex_hooks

        if o.event:
            return codex_hooks.handle(home, o.project, o.park_cache)
        return codex_hooks.config(home, o.project, o.install, o.park_cache)
    if o.op in ("tidy", "undo"):
        from .tidy import inspect_project, parked, tidy, undo

        if o.op == "undo":
            return undo(home, o.key)
        if o.all and (o.path is not None or o.parked):
            raise jobs.Problem("--all 仅用于只读扫描")
        if o.parked:
            if o.path is not None or o.apply is not None or o.against is not None:
                raise jobs.Problem("--parked 只列暂存项")
            return parked(home, o.project)
        if o.path is None:
            if o.apply is not None or o.against is not None:
                raise jobs.Problem("请点名要整理的相对路径")
            scan = inspect_project(home, o.project)
            if not o.all and scan["duplicate_groups"] > 12:
                scan["duplicates"] = scan["duplicates"][:12]
                scan["notice"] += " 仅显示前 12 组，使用 --all 查看全部。"
            return scan
        return tidy(home, o.project, o.path, o.against, o.apply)
    if o.op in desk.COMMANDS:
        return desk.run(home, o)
    if o.op == "menu":
        from .menu import menu

        return menu(home)
    if o.op == "mcp":
        from .mcp import serve

        serve(dispatch_mcp(home, jobs.project_dir(o.project, home), o.notes), notes=o.notes)
        return 0
    if o.op == "gc":
        from .retention import collect

        return collect(home, o.days, apply=o.apply)
    if o.op == "demo":
        from .demo import demo

        return demo(home, o.open)
    if o.op == "list":
        if not home.exists():
            return []
        jobs.private_dir(home)
        result = []
        for folder in sorted(home.iterdir(), reverse=True):
            if jobs.JOB.fullmatch(folder.name):
                try:
                    job = jobs.find(home, folder.name)
                    data = jobs.load(job)
                    result.append(
                        {k: data[k] for k in ("id", "state", "tool", "project", "created")}
                    )
                except (ValueError, OSError, KeyError):
                    result.append({"id": folder.name, "state": "unreadable"})
        return result
    if o.op in ("run", "resume"):
        args = o.command
        if args[:1] == ["--"]:
            args = args[1:]
        if not args:
            raise jobs.Problem("请在 -- 后指定要启动的程序")
        job = (
            jobs.create(home, o.project, Path(args[0]).name)
            if o.op == "run"
            else jobs.find(home, o.id)
        )
        return run(job, args, plain=o.plain, pause=o.hold, observe=not o.no_changes, quiet=o.quiet)
    if o.op == "start":
        return jobs.location(jobs.create(home, o.project, "manual"))
    job = jobs.find(home, o.id)
    if o.op in jobs.ZONES:
        print(jobs.write(job, o.op, o.name, sys.stdin.buffer, o.purpose))
        return 0
    if o.op == "status":
        return {**jobs.location(job), **jobs.load(job)}
    if o.op == "keep":
        return jobs.hold(job, o.name)
    if o.op == "preview":
        return preview(job)
    if o.op == "finish":
        return finish(job)
    if o.op == "verify":
        return verify_all(job)
    if o.op == "restore":
        with jobs.lock(job):
            meta = jobs.load(job)
            if o.name not in meta["files"]:
                raise jobs.Problem("找不到这一份登记")
            digest = vault.restore(job, o.name, o.to, recycle=o.name.startswith("tmp/"))
            return {"path": str(o.to), "sha256": digest}
    if o.op == "report":
        from .receipt import report

        return {"report": str(report(job, o.open))}
    raise jobs.Problem("未知操作")


def main():
    try:
        result = command(parser().parse_args())
        if isinstance(result, int):
            return result
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if isinstance(result, dict) and result.get("problems") else 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError, RuntimeError, TypeError) as e:
        print("Afterwork · " + str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
