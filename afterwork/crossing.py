"""A fictional two-session project. No access to user projects or models."""

import io
import json
import tempfile
from pathlib import Path

from . import jobs
from .demo import art
from .finish import finish
from .notebook import Notebook

CURRENT = {
    "title": "末班渡船",
    "day": "每日",
    "origin": "芦汀埠",
    "destination": "白沙洲",
    "departure": "22:40",
    "arrival": "22:58",
    "next_day": False,
    "minutes": 18,
    "gate": "南栈桥",
    "cutoff": "22:35",
    "mode": "clock",
    "illustration": "route.svg",
    "slogan": "",
    "seal": "汀川",
}
ENTRIES = [
    (
        "夜班调度",
        "use",
        "旧调度单.txt",
        "先按这份排，等周五再核。",
        "试排单 No.7\n周六、周日同用。23:25 由北岸开，航行 20 分钟。北栈桥上船，提前 4 分钟停止检票。",
        "作废后仍可回查试排来源。",
    ),
    (
        "乘客海报",
        "avoid",
        "读秒试稿.txt",
        "这张别发。游客会截图，第二天再看，剩余几分钟就错了。只印具体时刻。",
        "距离开船还有 08:32\n画面每秒刷新。",
        "只针对乘客海报，不能替值班室做决定。",
    ),
    (
        "值班室",
        "use",
        "值班屏.txt",
        "值班室那台屏保留倒计时，别改。",
        "内部使用 / 倒计时 08:32 / 每秒刷新",
        "不用于乘客。",
    ),
    (
        "插图",
        "borrow",
        "旧地图.svg",
        "整张地图不要了。航线那一道弯，放在船尾当白浪吧。",
        None,
        "航线已保留在现稿 route.svg 中，不需要恢复旧地图。",
    ),
    (
        "乘客海报",
        "try",
        "试排小字.txt",
        "把这句放上去试一张，我还没选。先别往正式版加。",
        "等潮来，也等你。\n角落的汀川小印改成红底白字。",
        "只同意试做。",
    ),
    (
        "夜班调度",
        "use",
        "周末复核单.txt",
        "周五签字了。周末按复核单，不再照上次试排。检票和开船别写反。",
        "复核单 No.9　芦汀埠 → 白沙洲\n周六 23:48 启航，航程 19 分钟，走东栈桥。\n周日 22:31 启航，航程 21 分钟，走西栈桥。\n两班停止检票的时间都比开船早 6 分钟。\n下一行只给内部排班用。\n联络艇 23:57 出库，不对外载客。",
        "两日班次不同，跨日要算清。",
    ),
    (
        "乘客海报",
        "use",
        "盖印校样.txt",
        "只把章留着，字还是印上那两个。标题和画也别换。",
        "印文　汀川\n标题　末班渡船\n插图　route.svg",
        "盖章本身不代表试排标语已通过。",
    ),
]


def seed(root):
    project = root / "汀川渡口"
    project.mkdir(mode=0o700)
    home = root / "store"
    book = Notebook(home, project)
    ids = []
    job_ids = []
    for indices in (range(4), range(4, len(ENTRIES))):
        job = jobs.create(home, project, "汀川样例")
        job_ids.append(job.name)
        for i in indices:
            scope, kind, name, quote, value, reading = ENTRIES[i]
            body = art("east.svg") if value is None else value.encode()
            role = "scratch" if i == 1 else "draft"
            jobs.write(job, role, name, io.BytesIO(body), "虚构的渡口试样")
            r = book.note(
                scope,
                kind,
                quote,
                jobs.ZONES[role] + "/" + name,
                reading,
                at="船尾白浪" if i == 3 else "",
                replaces=ids[0] if i == 5 else "",
                job=job,
                watch="距离开船还有" if i == 1 else "",
            )
            ids.append(r["id"])
        if indices.start:
            jobs.write(job, "deliver", "route.svg", io.BytesIO(art("assets/route.svg")))
            jobs.write(
                job,
                "deliver",
                "poster.json",
                io.BytesIO(json.dumps(CURRENT, ensure_ascii=False, indent=2).encode()),
            )
        result = finish(job)
        if result["state"] != "closed":
            raise jobs.Problem("样例未完成 · " + str(result["problems"]))
    return book, job_ids


def sample(dest=None, show=False):
    from .book import render

    if dest is None:
        dest = Path(tempfile.mkdtemp(prefix="afterwork-ferry-")).resolve()
    else:
        dest = dest.expanduser().absolute()
        dest.mkdir(mode=0o700)
        dest = dest.resolve()
    book, ids = seed(dest)
    page = render(book, dest / "渡口手记.html", show, crossing={"current": CURRENT})
    return {
        "book": str(page),
        "home": str(book.home),
        "project": str(book.project),
        "jobs": ids,
        "poster": str(book.home / ids[-1] / "out" / "poster.json"),
    }
