"""Task lifecycle and exclusive creation. Only these writers can claim ownership."""

import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ZONES = {"scratch": "tmp", "draft": "drafts", "deliver": "out"}
JOB = re.compile(r"[0-9]{8}-[0-9a-f]{12}")
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
LIMIT = 20000


class Problem(ValueError):
    """A precondition did not hold. Leave the task available for inspection."""


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def home_dir(value=None):
    location = value or os.environ.get("AFTERWORK_HOME")
    if not location:
        parent = "Library/Application Support" if sys.platform == "darwin" else ".local/share"
        location = Path.home() / parent / "Afterwork"
    path = Path(location).expanduser()
    if path.is_symlink():
        raise Problem("请用本机实际目录保存任务")
    return path.resolve()


def private_dir(folder):
    s = folder.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise Problem(f"任务目录需要仅本人可访问 · {folder}")


def project_dir(project, home):
    project = Path(project).expanduser().resolve(strict=True)
    if (
        not project.is_dir()
        or project == Path("/")
        or project == Path.home()
        or project == home
        or project in home.parents
        or home in project.parents
    ):
        raise Problem("请选择具体项目，任务存放区与项目应分开")
    return project


def find(home, key):
    if not isinstance(key, str) or not JOB.fullmatch(key):
        raise Problem("任务编号无效，请用 list 查看")
    private_dir(home)
    job = home / key
    private_dir(job)
    return job


def save(job, data):
    temp = tempfile.NamedTemporaryFile(dir=job, prefix=".record-", delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(path, job / "job.json")
        sync_dir(job)
    finally:
        path.unlink(missing_ok=True)


def sync_dir(path):
    fd = os.open(path, DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load(job):
    private_dir(job)
    fd = os.open(job / "job.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 32 * 1024**2:
            raise Problem("任务记录无效")
        data = json.load(f)
    if not isinstance(data, dict) or data.get("version") != 2 or data.get("id") != job.name:
        raise Problem("未找到有效的任务记录")
    return data


@contextmanager
def lock(job, role="state", wait=True):
    """Separate run and mutation locks let a child register files during a run."""
    private_dir(job)
    fd = os.open(job / ("." + role + ".lock"), os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
            raise Problem("任务锁异常")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            raise Problem("任务仍在运行，现场已保留") from None
        yield fd
    finally:
        # A running child can retain an inherited run lock if the parent stops.
        os.close(fd)


def create(home, project, tool):
    project = project_dir(project, home)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_dir(home)
    job = home / (datetime.now().strftime("%Y%m%d-") + secrets.token_hex(6))
    job.mkdir(mode=0o700)
    for zone in ZONES.values():
        (job / zone).mkdir(mode=0o700)
    for part in ("run", "state"):
        (job / f".{part}.lock").touch(mode=0o600, exist_ok=False)
    meta = {
        "version": 2,
        "id": job.name,
        "project": str(project),
        "project_id": [project.stat().st_dev, project.stat().st_ino],
        "created": stamp(),
        "tool": str(tool)[:100],
        "state": "open",
        "files": {},
        "holds": [],
        "runs": 0,
    }
    save(job, meta)
    return job


def valid(name):
    return (
        isinstance(name, str)
        and name.isprintable()
        and 0 < len(name.encode()) <= 2048
        and "\\" not in name
        and len(name.split("/")) <= 32
        and all(part not in ("", ".", "..") for part in name.split("/"))
    )


@contextmanager
def parent_fd(job, relative, create=False):
    parts = relative.split("/")
    if not valid(relative) or len(parts) < 2 or parts[0] not in ZONES.values():
        raise Problem("必须提供任务内的相对路径")
    fd = os.open(job, DIRECTORY)
    try:
        for part in parts[:-1]:
            if create:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            down = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = down
        yield fd, parts[-1]
    finally:
        os.close(fd)


def identity(s):
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.getuid():
        raise Problem("非独立普通文件")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mode, s.st_mtime_ns, s.st_ctime_ns]


def hash_stream(stream, dest=None):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
        if dest is not None:
            dest.write(block)
    return h.hexdigest()


def fingerprint(fd, name):
    """A byte-identical replacement or a permission change also ends our lease."""
    source = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    with os.fdopen(source, "rb") as f:
        before = identity(os.fstat(f.fileno()))
        sha = hash_stream(f)
        if (
            identity(os.fstat(f.fileno())) != before
            or identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != before
        ):
            raise Problem("读取期间文件变化")
    return before, sha


def write(job, role, name, source, purpose=""):
    """Stream new bytes only. There is deliberately no 'claim existing path' API."""
    if role not in ZONES or not valid(name):
        raise Problem("请用一个未占用的相对文件名")
    if (
        not isinstance(purpose, str)
        or len(purpose) > 240
        or (purpose and not purpose.isprintable())
    ):
        raise Problem("用途限单行 240 个字符")
    relative = ZONES[role] + "/" + name
    # Stage before grabbing the state lock, so a piped input cannot deadlock.
    temp = tempfile.NamedTemporaryFile(dir=job, prefix=".input-", delete=False)
    path = Path(temp.name)
    try:
        with temp:
            sha = hash_stream(source, temp)
            temp.flush()
            os.fsync(temp.fileno())
            original = os.fstat(temp.fileno())
        with lock(job):
            data = load(job)
            if data["state"] not in ("open", "running", "blocked", "paused"):
                raise Problem("任务已封存，不能继续写入")
            if relative in data["files"] or len(data["files"]) >= LIMIT:
                raise Problem("文件名已用过或超过登记数量上限")
            with parent_fd(job, relative, create=True) as (fd, leaf):
                # link fails atomically on any pre-existing destination.
                os.link(path, leaf, dst_dir_fd=fd, follow_symlinks=False)
                path.unlink()
                info = os.stat(leaf, dir_fd=fd, follow_symlinks=False)
                if not os.path.samestat(original, info) or info.st_size != original.st_size:
                    raise Problem("登记时发生变更，保留为未登记文件")
                record = {
                    "id": identity(info),
                    "sha256": sha,
                    "purpose": purpose,
                    "role": role,
                    "created": stamp(),
                }
                os.fsync(fd)
            data["files"][relative] = record
            save(job, data)
        return str(job / relative)
    finally:
        path.unlink(missing_ok=True)


def hold(job, name):
    with lock(job):
        data = load(job)
        if name not in data["files"] or data["state"] in ("closed", "sealing"):
            raise Problem("只能保留尚未收工的已登记文件")
        if name not in data["holds"]:
            data["holds"].append(name)
            save(job, data)
        return {"retained": name}


def location(job):
    data = load(job)
    return {
        "id": job.name,
        "state": data["state"],
        "project": data["project"],
        "workspace": str(job),
        **{z: str(job / z) for z in ZONES.values()},
    }
