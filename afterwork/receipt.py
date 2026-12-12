"""Offline receipts contain filenames and outcomes, never the child's command line."""

import base64
import html
import os
import re
import secrets
import webbrowser
from importlib.resources import files
from pathlib import Path

from . import jobs
from .finish import preview


def _group(title, names, notes):
    lines = []
    for name in names:
        info = notes.get(name, "")
        lines.append(
            "<li><code>"
            + html.escape(name)
            + "</code><small>"
            + html.escape(info)
            + "</small></li>"
        )
    return (
        (
            f"<details><summary>{title}<b>{len(lines)}</b></summary><ul>"
            + "".join(lines)
            + "</ul></details>"
        )
        if lines
        else ""
    )


def _comparison(images):
    labels = ["船期表", "早先的地图", "改过的看样"]
    captions = [
        "船尾那道弯弯的白浪，借自旧地图上的航线。",
        "这条红线换了颜色，弯曲的地方一点没变。地图从长期档案中取回。",
        "有人在临时看样上添了两只鸥。这张留在原处。",
    ]
    parts = []
    for i, (image, title, caption) in enumerate(zip(images, labels, captions)):
        data = base64.b64encode(image).decode("ascii")
        parts.append(
            f'<figure id="p{i}"'
            + (" hidden" if i else "")
            + f'><img alt="{title}" src="data:image/svg+xml;base64,{data}"><figcaption>{caption}</figcaption></figure>'
        )
    buttons = "".join(
        f'<button aria-controls="p{i}" aria-pressed="{str(i == 0).lower()}">{title}</button>'
        for i, title in enumerate(labels)
    )
    return (
        '<section class="art"><nav aria-label="比较三份稿件">'
        + buttons
        + "</nav>"
        + "".join(parts)
        + """
    <a class="open" href="out/index.html" target="_blank" rel="noopener">打开完整船期表　↗</a>
    </section>"""
    )


def report(job: Path, show=False, *, images=()):
    result = preview(job)
    data = jobs.load(job)
    closed = result["state"] == "closed"
    notes = {n: r["purpose"] for n, r in data["files"].items()}
    groups = [
        _group("交付" if closed else "成品区", result["out"], notes),
        _group("已归档" if closed else "拟归档", result["archive"], notes),
        _group(
            ("回收包已清空" if data.get("purged") else "可从回收包取回")
            if closed
            else "拟移入回收包",
            result["clean"],
            notes,
        ),
        _group("原处保留", result["kept"], result["kept"]),
        _group("原路径已不在", result["missing"], {}),
    ]
    links = []
    if closed:
        if result["archive"]:
            links.append('<a href="archive.zip" download>长期档案 ↓</a>')
        if result["clean"] and not data.get("purged"):
            links.append('<a href="recycle.zip" download>回收包 ↓</a>')
    issues = "".join('<p class="issue">' + html.escape(s) + "</p>" for s in result["problems"])
    title = "末班渡船" if images else ("收工了" if closed else "收工预演")
    desc = (
        "两份一样的看样，后来有一份多了两笔。"
        if images
        else (
            "成品留在 out 里。展开每一行查看文件去向。"
            if closed
            else "这是当前预览。任务仍保留原状。"
        )
    )
    tmpl = files("afterwork").joinpath("receipt.html").read_text(encoding="utf-8")
    template_values = {
        "TITLE": title,
        "TEXT": desc,
        "ID": html.escape(job.name),
        "BADGE": "本机实跑 · 虚构样本" if images else "本机回执",
        "ART": _comparison(images) if images else "",
        "LINKS": "".join(links),
        "CLASS": "paired" if images else "single",
        "GROUPS": issues + ("".join(groups) or "<p>没有待处理的文件。</p>"),
    }
    output = re.sub(r"@@([A-Z]+)@@", lambda m: template_values[m[1]], tmpl)
    target = job / "receipt.html"
    if os.path.lexists(target):
        target = job / ("receipt-" + secrets.token_hex(4) + ".html")
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(output.encode())
    if show:
        webbrowser.open(target.as_uri())
    return target
