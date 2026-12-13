"""Notebook CLI, independent of any AI account."""

import os
import sys
from pathlib import Path

from . import jobs, shelf
from .notebook import KINDS, Notebook

COMMANDS = {
    "browse": "浏览文件名和导读，按需检索",
    "fetch": "按编号调阅评语和可供参考的原件",
    "handoff": "读取指定范围的当前原话和小型原件",
    "note": "记下评语，反例可不附原稿",
    "recall": "列出范围或查该范围原话",
    "read": "查看评语及可供参考的原件",
    "take": "把原件恢复到新文件",
    "check": "从标准输入复查反例原文",
    "book": "查看离线项目手记",
    "sample": "运行两次收工的渡口样例",
}


def register(sub):
    for name, title in COMMANDS.items():
        s = sub.add_parser(name, help=title)
        if name != "sample":
            s.add_argument(
                "--project", type=Path, default=os.environ.get("AFTERWORK_PROJECT", Path.cwd())
            )
        if name in ("note", "check"):
            s.add_argument("scope", help="只约束这个范围，例如 乘客海报")
        if name in ("browse", "fetch"):
            s.add_argument("--history", action="store_true")
        if name == "browse":
            s.add_argument("query", nargs="?", default="")
            s.add_argument("--offset", type=int, default=0)
            s.add_argument("--limit", type=int, default=60)
            s.add_argument("--titles", action="store_true", help="不返回导读和原话摘录")
        if name == "fetch":
            s.add_argument("keys", nargs="+")
        if name == "handoff":
            s.add_argument("scopes", nargs="+")
            s.add_argument("--budget", type=int, default=16384)
        if name == "note":
            s.add_argument("kind", choices=KINDS)
            s.add_argument("--hint", default="", help="什么时候值得翻这份原件，可留空")
            s.add_argument(
                "--via", action="append", default=[], help="实际借用的记录编号，可重复指定"
            )
            s.add_argument("--quote", required=True, help="评审原话，- 表示从标准输入读取")
            s.add_argument("--file", help="项目内文件；配合 --job 时填已登记的路径。反例可省略")
            s.add_argument("--at", default="", help="局部位置或时间点")
            s.add_argument("--reading", default="", help="可选，助手的理解")
            s.add_argument("--replaces", default="", help="明确取代的同范围记录编号")
            s.add_argument("--watch", default="", help="反例独有的一段文字，用于复查")
            s.add_argument("--job", help="从收工前的任务取原件")
        if name == "recall":
            s.add_argument("scope", nargs="?")
            s.add_argument("--history", action="store_true")
        if name in ("take", "read"):
            s.add_argument("key")
        if name in ("take", "book", "sample"):
            s.add_argument("--to", type=Path, required=name == "take")
        if name in ("book", "sample"):
            s.add_argument("--open", action="store_true")


def run(home, o):
    if o.op == "sample":
        from .crossing import sample

        return sample(o.to, o.open)
    b = Notebook(home, o.project)
    if o.op == "browse":
        return shelf.browse(b, o.query, o.history, o.offset, o.limit, o.titles)
    if o.op == "fetch":
        return shelf.fetch(b, o.keys, o.history)
    if o.op == "handoff":
        return b.handoff(o.scopes, o.budget)
    if o.op == "note":
        return b.note(
            o.scope,
            o.kind,
            sys.stdin.read(2049) if o.quote == "-" else o.quote,
            o.file,
            o.reading,
            o.at,
            o.replaces,
            jobs.find(home, o.job) if o.job else None,
            o.watch,
            hint=o.hint,
            via=o.via,
        )
    if o.op == "recall":
        return b.recall(o.scope, o.history)
    if o.op == "read":
        return b.read(o.key)
    if o.op == "take":
        return b.take(o.key, o.to)
    if o.op == "check":
        result = b.check(o.scope, sys.stdin.buffer.read(1024**2 + 1).decode("utf-8"))
        if result["matches"]:
            result["problems"] = ["有反例文字命中，请核对语境"]
        return result
    if o.op == "book":
        from .book import render

        return {"book": str(render(b, o.to, o.open))}
    raise jobs.Problem("未知操作")
