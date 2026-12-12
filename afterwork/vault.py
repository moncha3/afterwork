"""Private, append-once ZIP snapshots for a local Afterwork job.

SHA-256 checks for corruption and for changes since registration. The manifest
is in the ZIP, so this is not authentication of untrusted third-party archives.
"""

import hashlib
import json
import os
import re
import stat
import struct
import sys
import tempfile
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path

_MANIFEST = "manifest.json"
_MANIFEST_LIMIT = 8 * 1024 * 1024
_CHUNK = 1024 * 1024


def _kind(recycle):
    if type(recycle) is not bool:
        raise ValueError("请明确指定是否使用回收区")
    return "recycle" if recycle else "archive"


def _name(name, *, recycle):
    if not isinstance(name, str):
        raise ValueError("归档路径应为字符串")
    parts = name.split("/")
    if (
        len(parts) < 2
        or parts[0] not in {"tmp", "drafts", "out"}
        or any(p in ("", ".", "..") for p in parts)
        or re.search(r"[\\\x00-\x1f\x7f]", name)
        or len(name.encode("utf-8")) > 65535
    ):
        raise ValueError(f"无效的归档路径 {name!r}")
    if recycle and parts[0] != "tmp":
        raise ValueError("回收区只接受 tmp/ 下的文件")


def _entries(entries, *, recycle):
    if not isinstance(entries, dict):
        raise ValueError("归档清单格式错误")
    for name, digest in entries.items():
        _name(name, recycle=recycle)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"无效的 SHA-256 · {name}")


def _directory(path, *, outside=None):
    """Check every component, including aliases of the job on case-folding FS."""
    if ".." in path.parts:
        raise ValueError(f"目录路径中不能有 .. · {path}")
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        # macOS puts its system temporary directory under /var -> /private/var.
        if (
            sys.platform == "darwin"
            and str(part) in ("/var", "/tmp", "/etc")
            and stat.S_ISLNK(info.st_mode)
            and part.resolve() == Path("/private") / part.name
        ):
            info = part.stat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"需要真实目录 · {part}")
        if outside is not None and os.path.samestat(info, outside):
            raise ValueError("请恢复到任务目录以外")


def _stamp(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("只处理没有其他硬链接的普通文件")
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _check(path, expected):
    _directory(path.parent)
    if _stamp(path.lstat()) != _stamp(expected):
        raise ValueError(f"操作期间文件有变化 · {path}")


@contextmanager
def _reader(path):
    _directory(path.parent)
    original = path.lstat()
    signature = _stamp(original)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if _stamp(os.fstat(fd)) != signature:
            raise ValueError(f"打开时文件有变化 · {path}")
        yield stream, original
        if _stamp(os.fstat(fd)) != signature:
            raise ValueError(f"读取期间文件有变化 · {path}")
    _check(path, original)


@contextmanager
def _stage(target):
    """Publish only a complete file. link(2) fails if any destination exists."""
    if os.path.lexists(target):
        raise FileExistsError(f"不会覆盖已有路径 · {target}")
    parent = target.parent.stat()
    temp = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".afterwork-", delete=False)
    path = Path(temp.name)
    original = os.fstat(temp.fileno())
    try:
        with temp:
            yield temp, path
        _directory(target.parent)
        current = path.lstat()
        _stamp(current)
        if not os.path.samestat(parent, target.parent.stat()) or not os.path.samestat(
            current, original
        ):
            raise ValueError(f"写入期间路径有变化 · {target}")
        os.link(path, target, follow_symlinks=False)
    finally:
        # A replacement at the same path belongs to someone else.
        try:
            if os.path.samestat(path.lstat(), original):
                path.unlink()
        except FileNotFoundError:
            pass


def _copy(source, dest, size, digest, name):
    hasher = hashlib.sha256()
    count = 0
    while block := source.read(_CHUNK):
        count += len(block)
        if count > size:
            raise ValueError(f"文件长度有变化 · {name}")
        if dest is not None:
            dest.write(block)
        hasher.update(block)
    if count != size or hasher.hexdigest() != digest:
        raise ValueError(f"文件内容与清单不符 · {name}")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("归档清单有重复字段")
        result[key] = value
    return result


def _index(archive, *, recycle):
    members = {}
    for item in archive.infolist():
        name = item.filename
        if (
            name != item.orig_filename
            or name in members
            or item.compress_type != zipfile.ZIP_DEFLATED
            or item.flag_bits & ~0x800
            or item.external_attr >> 16 not in (stat.S_IFREG | 0o600, stat.S_IFREG | 0o700)
        ):
            raise ValueError(f"归档条目重复或格式错误 · {name!r}")
        members[name] = item
    manifest = members.pop(_MANIFEST, None)
    if manifest is None or manifest.file_size > _MANIFEST_LIMIT:
        raise ValueError("缺少归档清单或清单超过 8 MiB")
    data = json.loads(archive.read(manifest).decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        raise ValueError("不支持此归档清单")
    fields = {"version", "entries", "executable"}
    if data["version"] == 1 and set(data) == fields:
        # Archives made before recycle support were always long-term snapshots.
        kind = "archive"
    elif data["version"] == 2 and set(data) == fields | {"kind"}:
        kind = data["kind"]
    else:
        raise ValueError("不支持此归档清单")
    if kind != _kind(recycle):
        raise ValueError("归档与回收区用途不符，不能混用")
    entries = data["entries"]
    _entries(entries, recycle=recycle)
    executable = sorted(n for n, item in members.items() if item.external_attr >> 16 & 0o100)
    if entries.keys() != members.keys() or data["executable"] != executable:
        raise ValueError("归档内容与清单不符")
    return entries


def _read(path, selected=None, dest=None, *, recycle):
    try:
        with _reader(path) as (stream, _), zipfile.ZipFile(stream) as archive:
            entries = _index(archive, recycle=recycle)
            if selected is not None and selected not in entries:
                raise ValueError(f"归档中没有此文件 · {selected}")
            for name in entries if selected is None else (selected,):
                item = archive.getinfo(name)
                with archive.open(item) as source:
                    _copy(source, dest, item.file_size, entries[name], name)
                if dest is not None:
                    os.fchmod(dest.fileno(), (item.external_attr >> 16) & 0o700)
            return entries
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        EOFError,
        RuntimeError,
        zlib.error,
        struct.error,
        OverflowError,
    ) as exc:
        raise ValueError(f"归档损坏或格式不受支持 · {path}") from exc


def _member(name, size, executable=False):
    item = zipfile.ZipInfo(name)
    item.file_size = size
    item.compress_type = zipfile.ZIP_DEFLATED
    item.external_attr = (stat.S_IFREG | (0o700 if executable else 0o600)) << 16
    return item


def pack(job: Path, entries: dict[str, str], *, recycle: bool = False) -> Path:
    """Snapshot exactly the expected bytes, leaving all source files in place."""
    _directory(job)
    kind = _kind(recycle)
    _entries(entries, recycle=recycle)
    entries = entries.copy()
    target = job / (kind + ".zip")
    sources = {}
    identities = set()
    executable = []
    with _stage(target) as (temp, path):
        with zipfile.ZipFile(temp, "w", allowZip64=True) as archive:
            for name, digest in sorted(entries.items()):
                with _reader(job / name) as (source, info):
                    identity = (info.st_dev, info.st_ino)
                    if identity in identities:
                        raise ValueError(f"同一文件登记了多次 · {name}")
                    identities.add(identity)
                    sources[name] = info
                    runnable = bool(info.st_mode & stat.S_IXUSR)
                    if runnable:
                        executable.append(name)
                    item = _member(name, info.st_size, runnable)
                    with archive.open(item, "w") as dest:
                        _copy(source, dest, info.st_size, digest, name)
            manifest = json.dumps(
                {"version": 2, "kind": kind, "entries": entries, "executable": executable},
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
            if len(manifest) > _MANIFEST_LIMIT:
                raise ValueError("归档清单超过 8 MiB")
            archive.writestr(_member(_MANIFEST, len(manifest)), manifest)
        temp.flush()
        os.fsync(temp.fileno())
        temp.close()
        if _read(path, recycle=recycle) != entries:
            raise ValueError("归档复核失败")
        for name, info in sources.items():
            _check(job / name, info)
    return target


def verify(job: Path, *, recycle: bool = False) -> dict[str, str]:
    """Validate the inventory and every payload, independently of the sources."""
    return _read(job / (_kind(recycle) + ".zip"), recycle=recycle)


def restore(job: Path, name: str, target: Path, *, recycle: bool = False) -> str:
    """Recover one checked member even if a different payload has been damaged."""
    path = job / (_kind(recycle) + ".zip")
    _name(name, recycle=recycle)
    _directory(job)
    _directory(target.parent, outside=job.lstat())
    with _stage(target) as (temp, _):
        digest = _read(path, name, temp, recycle=recycle)[name]
        temp.flush()
        os.fsync(temp.fileno())
    return digest
