"""Read-only, bounded checks for obvious dependencies of a finished task.

Static resources in out/ must be ordinary files in out/. In the original
project and retained work we look for references to retiring files. Archived
drafts may depend on one another, but never on discarded scratch files.
This is not a build or a proof of independence. Computed paths, databases,
binary formats, other encodings and excluded project trees are out of scope.
"""

import os
import posixpath
import re
import stat
import sys
import unicodedata
from bisect import bisect_left
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote

from .links import references

_STATIC = set(".html .htm .xhtml .svg .css .js .mjs .cjs .jsx .ts .mts .cts .tsx".split())
_TEXT = _STATIC | set(
    """
    .py .pyw .ipynb .rb .php .pl .lua .r .go .rs .swift .java .kt .c .cpp .h .hpp
    .sh .bash .zsh .fish .ps1 .vue .svelte .astro .scss .less .json .jsonc .yaml
    .yml .toml .ini .conf .cfg .xml .plist .sql .md .mdx .txt .rst .csv .tsv .tex
""".split()
)
_SKIP = set(
    """
    .git .hg .svn node_modules .venv venv __pycache__ .tox .mypy_cache .pytest_cache
    .ssh .gnupg .aws .env .netrc .npmrc .pypirc credentials credentials.json
    id_dsa id_ecdsa id_rsa id_ed25519 secrets.json package-lock.json pnpm-lock.yaml
""".split()
)
_MAX_ENTRIES = 60000
_MAX_BYTES = 128 * 1024 * 1024
_MAX_FILE = 4 * 1024 * 1024
_MAX_STATIC = 1024 * 1024
_MAX_LINKS = 30000
_MAX_ISSUES = 20


def _label(name):
    name = "".join(c if c.isprintable() else "?" for c in name)
    return name if len(name) <= 160 else name[:77] + "…" + name[-80:]


# Require an actual variable expression and a concrete candidate. In particular,
# a project-relative "tmp/foo" or a mention of TMPDIR alone is not evidence.
_ENV = re.compile(
    r"""(?:\$\{?(?:process\.env\.)?|%|\b(?:process\.)?env\.|"""
    r"""\b(?:environ\[|environ\.get\(|getenv\()["'])"""
    r"""(AFTERWORK_(?:TMP|DRAFTS|JOB)|TMPDIR|TMP|TEMP)"""
    r"""(?:[}%]|["']\]?)?\){0,2}(?:\s*[,/+]\s*["'`]/?|/)"""
)
_TOKEN = re.compile(r"""[^\s"'\x60<>?#,;()\[\]{}=]+""")
_QUOTED = re.compile(r"""[^\r\n"'\x60<>]+""")
_LITERAL = re.compile(r"""(["'\x60])([^\r\n"'\x60]{1,4096})\1""")


def _key(name):
    # Conservatively account for macOS path aliases without opening a target.
    if sys.platform == "darwin":
        return unicodedata.normalize("NFC", name).casefold()
    return name


class _Targets:
    def __init__(self, job, project, candidates):
        self.names = set(candidates)
        self.lookup = {_key(c): c for c in candidates}
        self.sorted_names = sorted(self.lookup)
        self.leaves = {posixpath.basename(c) for c in self.lookup}
        self.jobs = {_key(str(job.absolute()))}
        if sys.platform == "darwin":
            path = _key(str(job.absolute()))
            if path.startswith(("/private/var/", "/private/tmp/", "/private/etc/")):
                self.jobs.add(path[len("/private") :])
            elif path.startswith(("/var/", "/tmp/", "/etc/")):
                self.jobs.add("/private" + path)
        self.project = _key(str(project.absolute()))

    def symlink(self, source, link):
        target = posixpath.normpath(posixpath.join(posixpath.dirname(source), link))
        for job in self.jobs:
            name = posixpath.relpath(_key(target), job)
            if name == "." or name in self.lookup:
                return name
            i = bisect_left(self.sorted_names, name + "/")
            if i < len(self.sorted_names) and self.sorted_names[i].startswith(name + "/"):
                return name

    def _match(self, value):
        name = self.lookup.get(posixpath.normpath(value))
        if not name and ("?" in value or "#" in value):
            name = self.lookup.get(posixpath.normpath(value.split("?", 1)[0].split("#", 1)[0]))
        return name

    def _tail(self, text, start, directory=""):
        # A quoted filename may include spaces. Keep both attempts bounded.
        for pattern in (_QUOTED, _TOKEN):
            match = pattern.match(text, start, start + 4096)
            if match:
                name = self._match(_key(directory + match[0]))
                if name:
                    return name

    def find(self, text, source, path):
        if not self.names:
            return
        text = text.replace("\\/", "/")
        folded = _key(text)
        if len(self.leaves) <= 8 and not any(leaf in folded for leaf in self.leaves):
            return
        if "TMP" in text or "TEMP" in text or "AFTERWORK_" in text:
            for match in _ENV.finditer(text):
                key = match[1]
                directory = {"AFTERWORK_JOB": "", "AFTERWORK_DRAFTS": "drafts/"}.get(key, "tmp/")
                name = self._tail(text, match.end(), directory)
                if name:
                    return name

        # Scripts may resolve a relative path against the project working
        # directory, whereas a stylesheet normally uses its own directory.
        text = folded
        bases = {self.project, _key(posixpath.dirname(source))}
        prefixes = self.jobs | {posixpath.relpath(j, b) for j in self.jobs for b in bases}
        for prefix in sorted(prefixes, key=lambda p: (-len(p), p)):
            needle = prefix + "/"
            pos = 0
            while True:
                start = text.find(needle, pos)
                if start < 0:
                    break
                pos = start + len(needle)
                if start and (text[start - 1].isalnum() or text[start - 1] in "._-"):
                    continue
                if start and text[start - 1] == "/" and not prefix.startswith("/"):
                    continue
                name = self._tail(text, pos)
                if name:
                    return name
        # A retained draft may import a sibling directly, even without ../.
        if path.startswith(("tmp/", "drafts/")):
            folder = _key(posixpath.dirname(path))
            for pattern, group in ((_LITERAL, 2), (_TOKEN, 0)):
                for match in pattern.finditer(text):
                    token = match[group]
                    if (
                        "?" not in token
                        and "#" not in token
                        and posixpath.basename(token) not in self.leaves
                    ):
                        continue
                    name = self._match(posixpath.join(folder, token))
                    if name:
                        return name


class _Stop(Exception):
    """No more evidence needed to block this close."""


@contextmanager
def _directory(name, parent=None):
    parts = (name,)
    if parent is None:
        parts = Path(name).absolute().parts
        if ".." in parts:
            raise OSError("unsafe path")
        if sys.platform == "darwin" and parts[1:2] in (("tmp",), ("var",), ("etc",)):
            parts = ("/", "private", *parts[1:])
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(parts[0], flags, dir_fd=parent)
    try:
        for segment in parts[1:]:
            child = os.open(segment, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _read(parent, name, before):
    def check(stream):
        now = os.fstat(stream.fileno())
        if (
            not os.path.samestat(now, before)
            or now.st_size != before.st_size
            or now.st_ctime_ns != before.st_ctime_ns
            or not stat.S_ISREG(now.st_mode)
        ):
            raise OSError("changed")

    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as stream:
        check(stream)
        data = stream.read(before.st_size + 1)
        check(stream)
        if len(data) != before.st_size or not os.path.samestat(
            before, os.stat(name, dir_fd=parent, follow_symlinks=False)
        ):
            raise OSError("changed")
    return data.decode("utf-8-sig")


class _Scan:
    def __init__(self, job, project, candidates):
        self.targets = _Targets(job, project, candidates)
        self.discarded = _Targets(job, project, [c for c in candidates if c.startswith("tmp/")])
        self.problems = []
        self.files = set()
        self.required = {}
        self.entries = self.total = 0

    def report(self, path, message):
        problem = f"{_label(path)} {message}"
        if problem not in self.problems:
            self.problems.append(problem)
        if len(self.problems) >= _MAX_ISSUES:
            raise _Stop

    def check_page(self, path, content, targets, output):
        try:
            links = references(path, content)
        except (ValueError, RecursionError):
            self.report(path, "资源路径无法安全解析，请检查 base、file: 或异常网址")
            return
        for link in links:
            if not output:
                target = targets.lookup.get(_key(link))
                if target:
                    self.report(path, "依赖 " + _label(target))
            elif link.startswith("out/"):
                self.required.setdefault(link, path)
                if len(self.required) > _MAX_LINKS:
                    self.report(path, "本地资源引用过多，未能查完")
                    raise _Stop
            elif link.startswith(("tmp/", "drafts/")):
                self.report(path, "依赖 " + _label(link))
            else:
                self.report(path, "本地资源路径越出 out/")

    def check_file(self, parent, name, path, source, info, output):
        ext = posixpath.splitext(name)[1].lower()
        if ext not in _TEXT and "." in name and not name.lower().startswith("dockerfile"):
            return
        targets = self.discarded if path in self.targets.names else self.targets
        static = not path.startswith("项目/") and ext in _STATIC
        limit = _MAX_STATIC if static else _MAX_FILE
        if info.st_size > limit:
            self.report(path, f"超过 {limit // 1048576} MiB，未检查引用")
            return
        self.total += info.st_size
        if self.total > _MAX_BYTES:
            self.report(path, "文字总量超限，未能查完")
            raise _Stop
        try:
            content = _read(parent, name, info)
        except UnicodeError:
            if static or ext in _TEXT:
                self.report(path, "无法按 UTF-8 检查引用")
            return
        if static:
            self.check_page(path, content, targets, output)
        target = targets.find(content, source, path)
        if not target and re.search("%[0-9a-fA-F]{2}", content):
            target = targets.find(unquote(content), source, path)
        if target:
            self.report(path, "依赖 " + _label(target))

    def walk(self, fd, root, prefix, output, depth=0):
        if depth > 48:
            self.report(prefix, "目录层级超过 48 层，未能查完")
            raise _Stop
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                self.entries += 1
                if self.entries > _MAX_ENTRIES:
                    self.report(prefix, "目录项过多，未能查完")
                    raise _Stop
                names.append(entry.name)
        for name in sorted(names):
            path = prefix + name
            if path in self.targets.names and (
                path.startswith("tmp/") or not self.discarded.names
            ):
                continue
            source = posixpath.join(root, name)
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    if output:
                        self.report(path, "成品中含符号链接，未跟随")
                    else:
                        target = self.targets.symlink(source, os.readlink(name, dir_fd=fd))
                        if target == ".":
                            self.report(path, "链接指向任务根目录")
                        elif target:
                            self.report(path, "链接指向任务内的 " + _label(target))
                    continue
                if path.startswith("项目/") and (
                    name.lower() in _SKIP or name.lower().startswith(".env.")
                ):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    with _directory(name, fd) as child:
                        self.walk(child, source, path + "/", output, depth + 1)
                elif stat.S_ISREG(info.st_mode):
                    if output:
                        self.files.add(path)
                    self.check_file(fd, name, path, source, info, output)
                elif output:
                    self.report(path, "成品中含特殊文件，无法核对")
            except OSError:
                self.report(path, "无法读取或检查时已变化")


def blockers(job: Path, project: Path, candidates: list[str]) -> list[str]:
    """Return short, relative findings, never source lines or absolute paths."""
    scan = _Scan(job, project, candidates)
    scope = "out/"
    try:
        with _directory(job) as base:
            for area in ("out", "tmp", "drafts") if candidates else ("out",):
                scope = area + "/"
                with _directory(area, base) as folder:
                    scan.walk(folder, str(job.absolute() / area), scope, area == "out")
        for link, source in scan.required.items():
            if link not in scan.files:
                scan.report(source, "缺少本地资源 " + _label(link))
        if candidates:
            scope = "项目/"
            with _directory(project) as root:
                scan.walk(root, str(project.absolute()), scope, False)
    except _Stop:
        pass
    except OSError:
        scan.problems.append(scope + " 无法安全读取目录")
    return scan.problems
