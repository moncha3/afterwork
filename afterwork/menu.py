"""Small, optional terminal launcher. No project index or persistent configuration."""

import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

from . import jobs, vault
from .demo import demo
from .finish import finish, preview
from .receipt import report
from .run import run


def choose(items):
    for i, (label, _) in enumerate(items, 1):
        print(f"  {i:>2}   {label}")
    while True:
        choice = input("\n输入编号，回车返回  ").strip()
        if not choice:
            return None
        if (
            choice.isascii()
            and choice.isdigit()
            and len(choice) < 6
            and 0 < int(choice) <= len(items)
        ):
            return items[int(choice) - 1][1]


def folder(prompt):
    if sys.platform == "darwin":
        r = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                'POSIX path of (choose folder with prompt "' + prompt + '")',
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if not r.returncode:
            return Path(r.stdout.rstrip("\n"))
        if "-128" in r.stderr:
            return None
    answer = input(prompt + "（输入路径，回车返回）  ").strip()
    if answer:
        return Path(answer).expanduser()


def start_interactive(home, previous=None):
    print("\n用哪个工具开工？")
    tools = [
        (name, name)
        for name in ("pi", "claude", "codex", "gemini", "opencode", "aider")
        if shutil.which(name)
    ]
    tools.append(
        ("普通终端 · 输入 exit 收工", "/bin/zsh" if Path("/bin/zsh").exists() else "/bin/sh")
    )
    agent = choose(tools)
    if agent is None:
        return
    if previous is None:
        project = folder("选择这次工作的项目文件夹")
        if not project:
            return
        job = jobs.create(home, project, agent)
    else:
        job = previous
    print("任务编号", job.name)
    code = run(job, [agent])
    if code == 0:
        inspect(job)
    else:
        print(f"工具退出码 {code}。保留本次任务。")


def inspect(job):
    data = jobs.load(job)
    print("\n" + job.name, "·", data["tool"], "·", data["state"])
    print("位置", job)
    if data["state"] != "closed":
        counts = preview(job)
        print(
            "拟移入回收包",
            len(counts["clean"]),
            "· 拟存档",
            len(counts["archive"]),
            "· 原处保留",
            len(counts["kept"]),
        )
        if counts["problems"]:
            print("\n".join(counts["problems"]))
        option = choose(
            [
                ("在浏览器打开预演", "see"),
                ("在同一个空间继续工作", "resume"),
                ("完成这次任务", "finish"),
            ]
        )
        if option == "see":
            report(job, True)
        elif option == "resume":
            start_interactive(job.parent, job)
        elif option == "finish":
            result = finish(job, expected=counts)
            if result["problems"]:
                print("\n".join(result["problems"]))
            else:
                inspect(job)
        else:
            if not counts["problems"]:
                print("现场已保留。")
        return
    r = data["result"]
    print("成品目录", job / "out")
    choices = [("打开成品目录", "out"), ("查看收工回执", "see")]
    names = r["archive"] + ([] if data.get("purged") else r["clean"])
    if names:
        choices.append(("单独取回文件", "recover"))
    action = choose(choices)
    if action == "out":
        webbrowser.open((job / "out").as_uri())
    elif action == "see":
        path = job / "receipt.html"
        if path.is_file() and not path.is_symlink() and data.get("tool") == "Afterwork demo":
            webbrowser.open(path.as_uri())
        else:
            report(job, True)
    elif action == "recover":
        name = choose([(n, n) for n in names])
        dest = folder("选择另存的位置") if name else None
        if dest:
            with jobs.lock(job):
                vault.restore(job, name, dest / Path(name).name, recycle=name.startswith("tmp/"))
            print("已取回", dest / Path(name).name)


def recent(home):
    if not home.exists():
        print("还没有任务。")
        return
    jobs.private_dir(home)
    items = []
    for p in home.iterdir():
        if jobs.JOB.fullmatch(p.name):
            try:
                data = jobs.load(jobs.find(home, p.name))
                items.append((data["created"], f"{p.name} · {data['tool']} · {data['state']}", p))
            except (OSError, KeyError, ValueError):
                continue
    if not items:
        print("还没有任务。")
        return
    pick = choose([(label, p) for _, label, p in sorted(items, reverse=True)[:30]])
    if pick:
        inspect(pick)


def record_review(home, project):
    """Manual option for people who are not using an integrated agent."""
    from .book import render
    from .notebook import KINDS, Notebook

    book = Notebook(home, project)
    if sys.platform == "darwin":
        r = subprocess.run(
            [
                "/usr/bin/osascript",
                "-e",
                (
                    "on run argv\nset here to POSIX file (item 1 of argv) as alias\n"
                    'return POSIX path of (choose file with prompt "选择当时评审的原件" default location here)\nend run'
                ),
                str(book.project),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if r.returncode:
            if "-128" in r.stderr:
                return
            raise jobs.Problem("无法打开文件选择器，可使用 note 命令")
        name = str(Path(r.stdout.rstrip("\n")).relative_to(book.project))
    else:
        name = input("项目里的相对文件名  ").strip()
    if not name:
        return
    existing = book.recall()["scopes"]
    if existing:
        print("已有范围", " · ".join(existing))
    scope = input("这句话说的是哪一处？　").strip()
    if not scope:
        return
    kind = choose([(v, k) for k, v in KINDS.items() if k != "retire"])
    if not kind:
        return
    quote = input("记下原话　")
    if not quote.strip():
        return
    reading = input("补充理解（可留空）　")
    hint = input("什么时候值得回来看？（可留空）　")
    replace = ""
    if kind in ("avoid", "use"):
        active = book.entries(scope)
        if active:
            print("如果这次明确改了主意，请选被替代的记录。回车只新增。")
            replace = (
                choose(
                    [
                        (KINDS[r["kind"]] + " · " + " ".join(r["quote"].split())[:80], r["id"])
                        for r in active
                    ]
                )
                or ""
            )
    result = book.note(scope, kind, quote, file=name, reading=reading, replaces=replace, hint=hint)
    print("已记入", result["id"])
    render(book, show=True)


def menu(home):
    while True:
        print("\n  收工   /   Afterwork\n")
        try:
            option = choose(
                [
                    ("末班渡船 · 离线试一次", "demo"),
                    ("在项目里启动助手或终端", "start"),
                    ("最近的任务和取回文件", "history"),
                    ("渡口手记 · 看两次交接留下了什么", "sample"),
                    ("翻看某个项目的手记", "book"),
                    ("给项目里的一个版本记下评语", "note"),
                ]
            )
            if option == "demo":
                print("已生成本机回执", demo(home, True)["report"])
            elif option == "start":
                start_interactive(home)
            elif option == "sample":
                from .crossing import sample

                print("已创建独立样例", sample(show=True)["book"])
            elif option == "note":
                directory = folder("选择作品所属的项目文件夹")
                if directory:
                    record_review(home, directory)
            elif option == "book":
                from .book import render
                from .notebook import Notebook

                directory = folder("选择做过手记的项目")
                if directory:
                    print("手记", render(Notebook(home, directory), show=True))
            elif option == "history":
                recent(home)
            else:
                return 0
        except EOFError:
            return 0
        except (ValueError, OSError) as exc:
            print("未完成 ·", exc)
