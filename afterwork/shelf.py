"""Optional discovery and batched reading. No scoring, mandatory order, or access history."""

from .jobs import Problem
from .notebook import ID, MAX_TEXT, _field


def browse(book, query="", history=False, offset=0, limit=60, titles=False):
    _field(query, "query", 120)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise Problem("offset 不能为负，limit 应在 1 到 100 之间")
    if type(titles) is not bool or type(history) is not bool:
        raise Problem("titles 和 history 应为布尔值")
    rows = []
    term = query.strip().casefold()
    all_entries = book.context(history=True)
    citations = {}
    for item in all_entries:
        if item["replaced_by"] or item["kind"] == "retire":
            continue
        for k in item.get("via", []):
            citations[k] = citations.get(k, 0) + 1
    for r in all_entries:
        if not history and (r["replaced_by"] or r["kind"] == "retire"):
            continue
        # A note may have no authored guide. Keep any fallback explicitly attributable.
        card = {k: r[k] for k in ("id", "file", "scope", "kind", "size")}
        if "withheld" in r:
            card["withheld"] = r["withheld"]
        hint = r.get("hint", "")
        if citations.get(r["id"]):
            card["cited_by_active"] = citations[r["id"]]
        if hint and not titles:
            card["hint"] = hint
        elif not titles:
            quote = " ".join(r["quote"].split())
            card["quote_excerpt"] = quote[:60] + ("…" if len(quote) > 60 else "")
        if r["replaced_by"]:
            card["replaced_by"] = r["replaced_by"]
        if term and not any(term in str(v).casefold() for v in card.values()):
            continue
        rows.append(card)
    end = offset + limit
    return {
        "total": len(rows),
        "next_offset": end if end < len(rows) else None,
        "cards": rows[offset:end],
    }


def fetch(book, keys, history=False):
    if (
        not isinstance(keys, list)
        or not 1 <= len(keys) <= 64
        or not all(isinstance(k, str) and ID.fullmatch(k) for k in keys)
    ):
        raise Problem("请给出 1 到 64 个本项目的完整手记编号")
    before = {row["id"]: row for row in book.context(history=history)}
    wanted = list(dict.fromkeys(keys))
    if any(k not in before for k in wanted):
        raise Problem("记录不存在或已经变更，请刷新目录。查旧记录需指定 history")
    sources = []
    used = 0
    for k in wanted:
        r = before[k]
        item = {
            m: r[m]
            for m in (
                "id",
                "file",
                "scope",
                "kind",
                "quote",
                "sha256",
                "size",
                "at",
                "replaced_by",
            )
            if r[m] is not None and r[m] != ""
        }
        if r.get("via"):
            item["via"] = r["via"]
        if "withheld" in r:
            item["withheld"] = r["withheld"]
        elif r["size"] > MAX_TEXT:
            item["deferred"] = "large"
        elif used + r["size"] > MAX_TEXT:
            item["deferred"] = "budget"
        else:
            result = book._evidence(r)
            if result["text"] is None:
                item["deferred"] = "binary"
            else:
                item["text"] = result["text"]
                used += r["size"]
        sources.append(item)
    current = {row["id"]: row for row in book.context(history=history)}
    if any(current.get(k) != before[k] for k in wanted):
        raise Problem("调阅期间手记有变，请重新选择")
    return {"sources": sources, "source_bytes": used}
