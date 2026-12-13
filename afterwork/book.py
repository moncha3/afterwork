"""Export an offline reader. Only explicitly recorded, verified sources can appear."""

import base64
import io
import json
import os
import secrets
import webbrowser
from importlib.resources import files
from pathlib import Path

from . import jobs, vault
from .notebook import KINDS, MAX_TEXT

LIMIT = 8 * 1024**2


def render(book, dest=None, show=False, *, crossing=None):
    entries = book.context(history=True)
    if not entries:
        raise jobs.Problem("这个项目还没有手记")
    remaining = LIMIT
    sources = {}
    for item in reversed(entries):
        if "withheld" in item:
            continue
        key = item["sha256"]
        if key in sources:
            continue
        buffer = io.BytesIO() if item["size"] <= min(remaining, MAX_TEXT) else None
        book._copy(item, buffer)
        sources[key] = None
        if buffer is not None:
            try:
                content = buffer.getvalue().decode("utf-8")
            except UnicodeError:
                continue
            if "\x00" not in content:
                remaining -= item["size"]
                sources[key] = content
    if entries != book.context(history=True):
        raise jobs.Problem("生成手记时取舍发生变化，请重新核对")
    payload = {
        "name": book.project.name,
        "records": entries,
        "kinds": KINDS,
        "texts": sources,
        "crossing": crossing,
    }
    if crossing is not None:
        from .demo import art

        payload["image"] = base64.b64encode(art("assets/route.svg")).decode("ascii")
        payload["map"] = base64.b64encode(art("east.svg")).decode("ascii")
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    html = (
        files("afterwork")
        .joinpath("book.html")
        .read_text(encoding="utf-8")
        .replace("@@DATA@@", data)
    )
    if dest is None:
        dest = book.folder / ("book-" + secrets.token_hex(5) + ".html")
    else:
        dest = Path(dest).expanduser().absolute()
        vault._directory(dest.parent, outside=book.home.lstat())
        if dest.suffix.lower() != ".html":
            raise jobs.Problem("请选择新的 .html 文件")
    with vault._stage(dest) as (f, _):
        f.write(html.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    if show:
        webbrowser.open(dest.as_uri())
    return dest
