"""Review one existing duplicate or marked cache, park it intact, undo without clobbering."""

import ctypes
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

from . import guard, jobs, vault
from .jobs import Problem

TAG = b"Signature: 8a477f597d28d172789f06886806bc55"
VCS = {".git", ".hg", ".svn", ".jj"}
PRIVATE = {
    ".ssh",
    ".gnupg",
    ".aws",
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "secrets.json",
    "credentials",
    "id_dsa",
    "id_ecdsa",
    "credentials.json",
    "id_ed25519",
    "id_rsa",
    ".afterwork",
    ".codex",
    ".claude",
}
TEXT = guard._TEXT | {".command", ".ipynb", ".jsonl", ".lock", ".ini", ".tpl", ".zsh", ".rb"}
MAX_FILES = 60000
MAX_CONTENT = 4 * 1024**3
MAX_TEXT = 128 * 1024**2


def _uid(st):
    return (st.st_dev, st.st_ino)


def _hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _private(name):
    name = name.casefold()
    return name in VCS | PRIVATE or name.startswith(".env.")


def _walk(path, root_device, cache, prefix=""):
    # Never follow directory symlinks. An entry is a unit, including hidden files.
    st = path.lstat()
    if st.st_dev != root_device or st.st_uid != os.getuid():
        raise Problem(f"跨设备或其他所有者 · {prefix or path.name}")
    # Some cache managers use an empty .git file as a discovery boundary.
    sentinel = cache and path.name == ".git" and stat.S_ISREG(st.st_mode) and st.st_size == 0
    if _private(path.name) and not sentinel:
        raise Problem(f"包含独立仓库或私密路径 · {prefix or path.name}")
    yield prefix, st
    if stat.S_ISDIR(st.st_mode):
        if prefix.count("/") > 48:
            raise Problem("目录层级超过检查范围")
        with guard._directory(path) as fd:
            names = sorted(os.listdir(fd))
        if {"HEAD", "objects", "refs"}.issubset(names):
            raise Problem(f"包含版本库数据 · {prefix or path.name}")
        for name in names:
            sub = (prefix + "/" if prefix else "") + name
            if not name.isprintable():
                raise Problem("文件名含控制字符")
            yield from _walk(path / name, root_device, cache, sub)
        if _stat(path.lstat()) != _stat(st):
            raise Problem(f"目录在检查时变化 · {prefix or path.name}")


def _stat(st):
    return (*_uid(st), st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _snapshot(path, cache=False):
    st = path.lstat()
    size = links = files = 0
    tree = {}
    marks = []
    for key, item in _walk(path, st.st_dev, cache):
        if len(tree) >= MAX_FILES:
            raise Problem("条目过多")
        p = path / key if key else path
        if stat.S_ISDIR(item.st_mode):
            value = ("dir",)
        elif stat.S_ISREG(item.st_mode):
            size += item.st_size
            if size > MAX_CONTENT:
                raise Problem("所选内容过大")
            with vault._reader(p) as (src, opened):
                if _stat(item) != _stat(opened):
                    raise Problem("检查期间原件变动")
                digest = jobs.hash_stream(src)
            files += 1
            value = ("file", digest, item.st_mode & 0o111)
        elif cache and key and stat.S_ISLNK(item.st_mode):
            # A link inside a tagged cache moves as a link; never read its target.
            links += 1
            value = ("link", os.readlink(p))
        else:
            raise Problem(f"包含链接或特殊文件 · {key or path.name}")
        tree[key] = value
        # A move changes only the ctime of the top-level object.
        marks.append((key, _stat(item) if key else _stat(item)[:-1]))
    if not files:
        raise Problem("没有可核对的普通文件")
    return dict(
        files=files,
        links=links,
        bytes=size,
        identity=list(_uid(st)),
        stamp=_hash(marks),
        content=_hash(tree),
    ), tree


def _same_copy(path, ref, tree):
    if path == ref or ref in path.parents or path in ref.parents:
        raise Problem("保留件与候选路径重叠")
    marks = []
    for key, wanted in tree.items():
        p = ref / key if key else ref
        try:
            vault._directory(p.parent)
            s = p.lstat()
            if wanted[0] == "dir":
                if not stat.S_ISDIR(s.st_mode):
                    raise Problem("目录类型不同")
            else:
                with vault._reader(p) as (f, st):
                    if wanted != ("file", jobs.hash_stream(f), st.st_mode & 0o111):
                        raise Problem("内容或执行位不同")
            marks.append((key, _stat(s)))
        except FileNotFoundError:
            raise Problem(f"保留件里缺少 · {key or p.name}") from None
        except ValueError as e:
            raise Problem(f"无法匹配 · {key or p.name} · {e}") from None
    return _hash(marks)


def _git(project, path):
    for base in [path.parent, *path.parent.parents]:
        if any(os.path.lexists(base / v) for v in VCS - {".git"}):
            raise Problem("暂不支持此版本库")
        if not os.path.lexists(base / ".git"):
            continue
        if shutil.which("git") is None:
            raise Problem("无法核对 Git 索引")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_OPTIONAL_LOCKS"] = "0"
        try:
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.fsmonitor=false",
                    "--literal-pathspecs",
                    "-C",
                    str(base),
                    "ls-files",
                    "-z",
                    "--cached",
                    "--",
                    str(path.relative_to(base)),
                ],
                capture_output=True,
                env=env,
                check=True,
                timeout=15,
            )
        except (subprocess.SubprocessError, OSError):
            raise Problem("无法核对 Git 索引") from None
        if result.stdout:
            raise Problem("Git 已跟踪所选文件或其中部分内容")
        if base != project and base in project.parents:
            raise Problem("请从所属 Git 仓库根目录检查引用")
        return


def _points_to(text, source, project, path):
    """Check literal paths from both the source directory and the project."""
    leaf = guard._key(path.name)
    raw = guard._key(text.replace("\\/", "/"))
    if "%" in raw:
        raw = guard._key(unquote(raw))
    if leaf not in raw:
        return False
    target = guard._key(str(path))
    starts = (guard._key(str(source.parent)), guard._key(str(project)))

    def points(token, quoted):
        token = token.split("#", 1)[0].split("?", 1)[0]
        if leaf not in token:
            return False
        if (quoted and token == leaf) or (token.startswith("../") and token.endswith("/" + leaf)):
            # A path variable or a prior chdir may supply the parent directory.
            return True
        if "/" not in token and not quoted and not path.suffix:
            return False
        if sys.platform == "darwin" and token.startswith(("/tmp/", "/var/", "/etc/")):
            token = "/private" + token
        for base in starts:
            name = os.path.normpath(os.path.join(base, token))
            if name == target or name.startswith(target + "/"):
                return True
        return False

    if any(line.strip() == leaf for line in raw.splitlines() if leaf in line):
        return True
    if re.search(
        r"(?:^|[;&|\s])(?:cd|pushd|source|cat|ls|test -d)\s+(?:--\s+)?"
        + re.escape(leaf)
        + r"(?=[\s;&|/]|$)",
        raw,
    ):
        return True
    for m in guard._LITERAL.finditer(raw):
        if points(m[2], True):
            return True
    # Literal names in paths constructed with single-quoted Python or JS parts.
    if any(mark + leaf + mark in raw for mark in ("'", '"', chr(96))):
        return True
    for m in guard._TOKEN.finditer(raw):
        token = m[0].strip("!*,;[]")
        if points(token, False):
            return True
    return False


def _references(project, path):
    """Check the rest of the tree for incoming paths and symlinks."""
    todo = [project]
    total = count = checked = skipped = 0
    while todo:
        folder = todo.pop()
        if len(folder.relative_to(project).parts) > 48:
            raise Problem("引用检查深度超限")
        with guard._directory(folder) as fd:
            for name in sorted(os.listdir(fd)):
                count += 1
                if count > MAX_FILES:
                    raise Problem("引用检查条目超限")
                p = folder / name
                if p == path:
                    continue
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                rel = p.relative_to(project)
                if stat.S_ISLNK(st.st_mode):
                    try:
                        dest = p.resolve(strict=False)
                    except RuntimeError:
                        raise Problem(f"循环链接 · {rel}") from None
                    if dest == path or path in dest.parents:
                        raise Problem(f"链接仍指向所选路径 · {rel}")
                elif (
                    name.lower() in guard._SKIP
                    or _private(name)
                    or name in {".gitignore", ".ignore", ".dockerignore", ".gitattributes"}
                ):
                    skipped += 1
                elif stat.S_ISDIR(st.st_mode):
                    todo.append(p)
                elif stat.S_ISREG(st.st_mode):
                    if p.suffix.lower() not in TEXT and p.suffix:
                        skipped += 1
                        continue
                    if not p.suffix:
                        with vault._reader(p) as (fp, _):
                            if b"\0" in fp.read(4096):
                                skipped += 1
                                continue
                    total += st.st_size
                    if st.st_size > 16 * 1024**2 or total > MAX_TEXT:
                        raise Problem(f"文本过大，未能核对 · {rel}")
                    try:
                        text = guard._read(fd, name, st)
                    except UnicodeError:
                        if p.suffix:
                            raise Problem(f"无法核对文本 · {rel}") from None
                        skipped += 1
                        continue
                    checked += 1
                    if _points_to(text, p, project, path):
                        raise Problem(f"仍有同名引用，请核对 · {rel}")
    return {"text_files_checked": checked, "excluded_entries": skipped}


def _path(project, name):
    if not jobs.valid(name) or any(_private(x) for x in name.split("/")):
        raise Problem("请指定项目内的普通相对路径")
    path = project / name
    vault._directory(path.parent)
    if any((part / ".git").exists() for part in path.parents if project in part.parents):
        raise Problem("所选路径属于嵌套仓库")
    if path.is_symlink():
        raise Problem("不整理链接路径")
    # Use the actual spelling even on a case-insensitive volume.
    current = project
    for s in name.split("/"):
        if s not in os.listdir(current):
            raise Problem("请使用实际路径及大小写")
        current = current / s
    if path.is_dir() and (path == Path.cwd() or path in Path.cwd().parents):
        raise Problem("不能收起当前工作目录")
    return path


def _cache(path):
    if not path.is_dir():
        raise Problem("请提供 --against 保留件")
    try:
        with vault._reader(path / "CACHEDIR.TAG") as (stream, _):
            if stream.read(len(TAG)) == TAG:
                return
    except FileNotFoundError:
        pass
    raise Problem("没有有效缓存标记，请提供 --against 保留件")


def plan(home, project, name, against=None):
    project = jobs.project_dir(project, home)
    path = _path(project, name)
    _git(project, path)
    cache = against is None
    if cache:
        _cache(path)
    snap, tree = _snapshot(path, cache)
    plan = {
        "project": str(project),
        "project_id": list(_uid(project.stat())),
        "path": name,
        "reason": "tagged-cache" if cache else "verified-copy",
        "snapshot": snap,
    }
    if not cache:
        given = Path(against).expanduser()
        ref = given.parent.resolve(strict=True) / given.name
        if ref == home or home in ref.parents:
            raise Problem("不能把恢复区当作保留件")
        vault._directory(ref.parent)
        if os.path.samestat(path.lstat(), ref.lstat()):
            raise Problem("保留件就是候选本身")
        plan.update(against=str(ref), reference_stamp=_same_copy(path, ref, tree))
    plan.update(_references(project, path))
    plan["token"] = _hash([str(home), plan])[:24]
    return plan


def _exclusive(src, dest, stamp):
    """Move on a single volume, with an OS-enforced no-overwrite condition."""
    if sys.platform not in ("darwin", "linux"):
        raise Problem("此系统不支持独占移位")
    symbol, flag = ("renameatx_np", 4) if sys.platform == "darwin" else ("renameat2", 1)
    func = getattr(ctypes.CDLL(None, use_errno=True), symbol, None)
    if func is None:
        raise Problem("系统未提供独占改名；原件保持不动")
    func.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    func.restype = ctypes.c_int
    with guard._directory(src.parent) as a, guard._directory(dest.parent) as b:
        if list(_uid(os.stat(src.name, dir_fd=a, follow_symlinks=False))) != stamp:
            raise Problem("移位前原件已被替换")
        if func(a, os.fsencode(src.name), b, os.fsencode(dest.name), flag) != 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err), str(dest))
        os.fsync(b)
        os.fsync(a)


def _receipt(folder, body):
    with vault._stage(folder / "receipt.json") as (f, _):
        f.write(json.dumps(body, ensure_ascii=False, indent=2).encode())
        f.flush()
        os.fsync(f.fileno())
    jobs.sync_dir(folder)


def tidy(home, project, name, against=None, apply=None):
    review = plan(home, project, name, against)
    if apply is None:
        return dict(
            review,
            state="preview",
            notice="只预演。应用后原件原样移入私有区，磁盘占用不一定减少。",
        )
    if review["token"] != apply:
        raise Problem("预演已变化，请重新核对")
    path = Path(review["project"]) / name
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    jobs.private_dir(home)
    store = home / "tidy"
    store.mkdir(exist_ok=True, mode=0o700)
    jobs.private_dir(store)
    if store.stat().st_dev != path.lstat().st_dev:
        raise Problem("恢复区与所选路径不在同一卷")
    key = secrets.token_hex(10)
    folder = store / key
    folder.mkdir(mode=0o700)
    _receipt(folder, review)
    jobs.sync_dir(store)
    dest = folder / "original"
    try:
        _exclusive(path, dest, review["snapshot"]["identity"])
        parked_snapshot, parked_tree = _snapshot(dest, against is None)
        if parked_snapshot != review["snapshot"]:
            raise Problem("移位过程中内容有变化")
        _git(project=Path(review["project"]), path=path)
        if (
            against is not None
            and _same_copy(path, Path(review["against"]), parked_tree) != review["reference_stamp"]
        ):
            raise Problem("移位期间保留件发生变化")
        _references(Path(review["project"]), path)
    except BaseException:
        if os.path.lexists(dest):
            try:
                _exclusive(dest, path, review["snapshot"]["identity"])
            except (OSError, ValueError) as exc:
                raise Problem(f"未覆盖新文件，请检查恢复区 {folder}") from exc
        raise
    return dict(review, state="parked", undo=key, receipt=str(folder / "receipt.json"))


def _load(home, key):
    if not re.fullmatch("[0-9a-f]{20}", key):
        raise Problem("恢复编号无效")
    store = home / "tidy"
    folder = store / key
    for p in (home, store, folder):
        jobs.private_dir(p)
    with vault._reader(folder / "receipt.json") as (stream, info):
        if info.st_size > 65536:
            raise Problem("回执过大")
        data = json.load(stream)
    if not isinstance(data, dict):
        raise Problem("恢复回执格式错误")
    token = data.pop("token")
    if token != _hash([str(home), data])[:24]:
        raise Problem("回执校验失败")
    return folder, data


def parked(home, project):
    root = jobs.project_dir(project, home)
    store = home / "tidy"
    rows = []
    unreadable = 0
    if os.path.lexists(home):
        jobs.private_dir(home)
    if os.path.lexists(store):
        jobs.private_dir(store)
        for folder in store.iterdir():
            if not re.fullmatch("[0-9a-f]{20}", folder.name):
                continue
            try:
                folder, data = _load(home, folder.name)
                if data["project"] == str(root) and os.path.lexists(folder / "original"):
                    rows.append(
                        dict(
                            undo=folder.name,
                            path=data["path"],
                            against=data.get("against"),
                            files=data["snapshot"]["files"],
                            bytes=data["snapshot"]["bytes"],
                            same_project=data["project_id"] == list(_uid(root.stat())),
                        )
                    )
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                unreadable += 1
    return {
        "parked": sorted(rows, key=lambda r: r["path"]),
        "unreadable_receipts_in_store": unreadable,
    }


def undo(home, key):
    folder, data = _load(home, key)
    project = jobs.project_dir(data["project"], home)
    if list(_uid(project.stat())) != data["project_id"]:
        raise Problem("原项目位置已改变")
    name = data["path"]
    if not jobs.valid(name):
        raise Problem("无效的恢复路径")
    dest = project / name
    vault._directory(dest.parent)
    if os.path.lexists(dest):
        raise Problem("原位置已占用，未覆盖")
    src = folder / "original"
    if _snapshot(src, data["reason"] == "tagged-cache")[0] != data["snapshot"]:
        raise Problem("暂存原件已变化，未自动恢复")
    _exclusive(src, dest, data["snapshot"]["identity"])
    if _snapshot(dest, data["reason"] == "tagged-cache")[0] != data["snapshot"]:
        raise Problem(f"已经恢复，但内容发生了变化，请核对 {dest}")
    return {"state": "restored", "path": str(dest)}


def inspect_project(home, project):
    """Find leads only. Equal content doesn't tell us which path is expendable."""
    project = jobs.project_dir(project, home)
    sizes = {}
    caches = []
    todo = [project]
    root_dev = project.stat().st_dev
    seen = skipped = hashed = 0
    while todo:
        folder = todo.pop()
        if len(folder.relative_to(project).parts) > 48:
            raise Problem("项目层级过深")
        with guard._directory(folder) as fd:
            for name in sorted(os.listdir(fd)):
                seen += 1
                if seen > MAX_FILES:
                    raise Problem("项目条目超限")
                p = folder / name
                rel = p.relative_to(project).as_posix()
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if (
                    _private(name)
                    or not jobs.valid(rel)
                    or st.st_dev != root_dev
                    or st.st_uid != os.getuid()
                    or stat.S_ISLNK(st.st_mode)
                ):
                    skipped += 1
                    continue
                if stat.S_ISDIR(st.st_mode):
                    try:
                        _cache(p)
                    except (Problem, ValueError):
                        pass
                    else:
                        caches.append(rel)
                        continue
                    if name in (".venv", "node_modules") or any(
                        os.path.lexists(p / k) for k in VCS
                    ):
                        skipped += 1
                        continue
                    todo.append(p)
                elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size:
                    sizes.setdefault((st.st_size, st.st_mode & 0o111), []).append((rel, st))
                else:
                    skipped += 1
    groups = []
    for (size, _), bucket in sizes.items():
        if len(bucket) < 2:
            continue
        by_hash = {}
        for name, info in bucket:
            hashed += size
            if hashed > MAX_CONTENT:
                raise Problem("重复候选超过 4 GiB，请缩小扫描范围")
            with vault._reader(project / name) as (f, now):
                if _stat(info) != _stat(now):
                    raise Problem("文件变动，请重试")
                digest = jobs.hash_stream(f)
            by_hash.setdefault(digest, []).append(name)
        for digest, paths in by_hash.items():
            if len(paths) > 1:
                groups.append(dict(sha256=digest, paths=sorted(paths), bytes_each=size))
    groups.sort(key=lambda g: (-g["bytes_each"] * (len(g["paths"]) - 1), g["paths"][0]))
    return dict(
        state="inspection",
        tagged_caches=sorted(caches),
        duplicate_groups=len(groups),
        duplicates=groups,
        skipped_entries=skipped,
        notice="仅列线索，不判断可删。指定候选和保留件后才检查 Git、引用与目录完整性。",
    )
