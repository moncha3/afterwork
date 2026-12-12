"""Find literal local resources without reading files or executing project code.

Paths are relative to the referring file. We do not model <base>, bundler
aliases, computed URLs or ordinary hyperlink navigation. A missing edge is
never proof that a file is unused.
"""

import posixpath
import re
from html.parser import HTMLParser
from typing import Iterator
from urllib.parse import unquote

_QUOTED = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
_COMMENT = r"/\*(?:[^*]|\*(?!/))*\*/"
_CSS_TOKEN = re.compile(
    rf"/\*.*?(?:\*/|\Z)|{_QUOTED}"  # Skip comments and unrelated strings.
    rf"|@import(?:\s|{_COMMENT})*(?P<sheet>{_QUOTED})"
    rf"""|(?<![\w-])url\(\s*(?P<url>{_QUOTED}|(?:\\.|[^\\()'"\s])+)\s*\)""",
    re.IGNORECASE | re.DOTALL,
)


def _css(text: str) -> Iterator[str]:
    for match in _CSS_TOKEN.finditer(text):
        value = match["sheet"] or match["url"]
        if value:
            if value[0] in "'\"":
                value = value[1:-1]
            yield re.sub(r"""\\([\\()'"\s])""", r"\1", value)


_JS_TOKEN = re.compile(
    rf"//[^\r\n]*|/\*.*?(?:\*/|\Z)|{_QUOTED}|`(?:\\.|[^`\\])*`|[\w$]+|\S",
    re.DOTALL,
)


def _javascript(text: str) -> Iterator[str]:
    # Look at the tokens around each string, so comments, example strings and
    # template interpolations don't turn into files. This is not a JS parser.
    tokens = [m[0] for m in _JS_TOKEN.finditer(text) if not m[0].startswith(("//", "/*"))]
    for i, token in enumerate(tokens):
        if len(token) < 2 or token[0] not in "'\"`" or (token[0] == "`" and "${" in token):
            continue
        value = re.sub(r"""\\([\\/'"`])""", r"\1", token[1:-1])
        before = tokens[max(0, i - 3) : i]
        after = tokens[i + 1 : i + 8]
        if (
            before == ["new", "URL", "("]
            and after[:6] == [",", "import", ".", "meta", ".", "url"]
            and len(after) == 7
            and after[6] in {")", ","}
        ):
            yield value
        elif value.startswith(("./", "../", "/")):
            # import/export ... from "x", import "x", or import("x").
            if before and before[-1] in {"from", "import"}:
                yield value
            elif (
                before[-2:] == ["import", "("]
                and before[0] != "."
                and after
                and after[0] in {")", ","}
            ):
                yield value


_CANDIDATE = re.compile(r"[^,\s]\S*")


def _srcset(value: str) -> Iterator[str]:
    # Commas inside a URL (notably data: URLs) are part of the URL. After
    # whitespace, skip the width/density descriptors to the next separator.
    pos = 0
    while candidate := _CANDIDATE.search(value, pos):
        yield candidate[0].rstrip(",")
        pos = candidate.end()
        if not candidate[0].endswith(","):
            comma = value.find(",", pos)
            if comma == -1:
                break
            pos = comma + 1


_CSS_ATTRS = {
    "style",
    "fill",
    "stroke",
    "filter",
    "mask",
    "clip-path",
    "cursor",
    "marker-start",
    "marker-mid",
    "marker-end",
}


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.inline = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "base" and attrs.get("href"):
            raise ValueError("请先核对 <base> 改写的资源路径")
        if tag == "style":
            self.inline = _css
        elif tag == "script" and "src" not in attrs:
            if (attrs.get("type") or "").strip().lower() == "module":
                self.inline = _javascript

        for key, value in attrs.items():
            if not value:
                continue
            if key in {"src", "poster"} or (tag == "object" and key == "data"):
                self.urls.append(value)
            elif key in {"href", "xlink:href"} and tag not in {"a", "area", "base"}:
                self.urls.append(value)
            elif key in {"srcset", "imagesrcset"}:
                self.urls.extend(_srcset(value))
            elif key in _CSS_ATTRS:
                self.urls.extend(_css(value))

    def handle_data(self, data):
        if self.inline:
            self.urls.extend(self.inline(data))

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.inline = None


def references(path: str, content: str) -> list[str]:
    """Return project-relative paths in first-use order, including unsafe paths.

    The caller must reject absolute paths, escapes and unsafe symlinks.
    Raises ValueError for invalid markup declarations or embedded NULs.
    """
    ext = posixpath.splitext(path)[1].lower()
    if ext in {".html", ".htm", ".xhtml", ".svg"}:
        parser = _Markup()
        try:
            parser.feed(content)
            parser.close()
        except (AssertionError, NotImplementedError) as error:
            raise ValueError("Unsupported markup declaration") from error
        urls = parser.urls
    elif ext == ".css":
        urls = _css(content)
    elif ext in {".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx"}:
        urls = _javascript(content)
    else:
        return []

    found = {}
    directory = posixpath.dirname(path)
    for url in urls:
        raw = url.strip().split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
        if raw.lower().startswith("file:"):
            raise ValueError("请将 file: 资源改用项目内的相对路径")
        if not raw or raw.startswith("//") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", raw):
            continue
        # Decode once, *after* removing URL delimiters. %23 is a filename '#'.
        decoded = unquote(raw)
        if "\0" in decoded:
            raise ValueError("NUL in local resource path")
        resolved = posixpath.normpath(posixpath.join(directory, decoded))
        found[resolved] = None
    return list(found)
