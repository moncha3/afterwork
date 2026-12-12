"""Explicit, opt-in disposal of verified and expired scratch packages only."""

import os
import secrets
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import jobs, vault

_ZIP = "recycle.zip"
_DAY_NS = 86400 * 10**9
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class _Skip(Exception):
    """Only fixed, non-sensitive explanations belong in the resulting report."""


def _finished_ns(value):
    if not isinstance(value, str):
        raise _Skip("缺少收工时间")
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() != timedelta(0):
        raise _Skip("收工时间不是 UTC")
    delta = moment - _EPOCH
    return delta.days * _DAY_NS + delta.seconds * 10**9 + delta.microseconds * 1000


def _entries(data):
    names = data["result"]["clean"]
    if not isinstance(names, list) or not names or len(names) > jobs.LIMIT:
        raise _Skip("回收清单无效")
    expected = {}
    holds = set(data.get("holds", []))
    for name in names:
        if (
            not jobs.valid(name)
            or not name.startswith("tmp/")
            or name in expected
            or name in holds
            or name in data["result"].get("kept", {})
        ):
            raise _Skip("回收清单中有重复、保留或非临时文件")
        record = data["files"][name]
        if record.get("role") != "scratch":
            raise _Skip("登记类型与回收清单不符")
        expected[name] = record["sha256"]
    return expected


@contextmanager
def _directory(name, parent=None):
    fd = os.open(name, jobs.DIRECTORY, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _stat(fd, name):
    return os.stat(name, dir_fd=fd, follow_symlinks=False)


def _identity(fd, name):
    return jobs.identity(_stat(fd, name))


def _absent(fd):
    try:
        _stat(fd, _ZIP)
    except FileNotFoundError:
        return True
    return False


def _restore(fd, staged, label):
    # Never replace a new arrival at the original name, even on rollback.
    try:
        os.link(_ZIP, _ZIP, src_dir_fd=staged, dst_dir_fd=fd, follow_symlinks=False)
        if not os.path.samestat(_stat(staged, _ZIP), _stat(fd, _ZIP)):
            raise OSError("changed")
        os.unlink(_ZIP, dir_fd=staged)
    except OSError as exc:
        raise _Skip("发生竞争，已保留在 " + label + "/" + _ZIP) from exc


def _purge(job, fd, data, original, digest, check):
    # POSIX unlink has no expected-inode argument. Move into a new private
    # directory first, then check exactly what arrived. No recursive cleanup.
    label = ".purge-" + secrets.token_hex(12)
    updated = dict(data, purged=jobs.stamp())
    os.mkdir(label, 0o700, dir_fd=fd)
    with _directory(label, fd) as staged:
        try:
            check()
            if (
                not _absent(staged)
                or not os.path.samestat(os.fstat(staged), _stat(fd, label))
                or _identity(fd, _ZIP) != original
            ):
                raise _Skip("回收包已变化")
            os.rename(_ZIP, _ZIP, src_dir_fd=fd, dst_dir_fd=staged)
            try:
                current, checksum = jobs.fingerprint(staged, _ZIP)
                # The rename changes ctime, but not the inode, mtime or bytes.
                if current[:-1] != original[:-1] or checksum != digest or not _absent(fd):
                    raise _Skip("回收包已变化")
                check()
                # Persist the receipt before the irreversible step. If writing
                # fails, even a full disk must leave a copy of the package.
                jobs.save(job, updated)
                check(record=False)
                if (
                    jobs.load(job) != updated
                    or not _absent(fd)
                    or not os.path.samestat(os.fstat(staged), _stat(fd, label))
                    or _identity(staged, _ZIP) != current
                ):
                    raise _Skip("任务或回收包已变化")
                os.unlink(_ZIP, dir_fd=staged)
            except BaseException:
                try:
                    check(record=False)
                    if jobs.load(job) == updated:
                        jobs.save(job, data)
                finally:
                    _restore(fd, staged, label)
                raise
        finally:
            try:
                if os.path.samestat(os.fstat(staged), _stat(fd, label)):
                    os.rmdir(label, dir_fd=fd)
            except OSError:
                pass  # Keep nonempty or replaced directories intact.


def _inspect(home, key, cutoff, apply):
    job = jobs.find(home, key)
    with _directory(job) as fd:
        with os.scandir(fd) as contents:
            if any(n.name.startswith(".purge-") for n in contents):
                raise _Skip("上次清理有暂存文件，请先检查 .purge- 目录")
        try:
            package = _stat(fd, _ZIP)
        except FileNotFoundError:
            return
        original = jobs.identity(package)
        if package.st_mtime_ns >= cutoff:
            return
        with jobs.lock(job, "run", wait=False) as run, jobs.lock(job, wait=False) as state:
            receipt = _identity(fd, "job.json")

            def check(record=True):
                vault._directory(job)
                jobs.find(home, key)
                current = _identity(fd, "job.json")
                if (
                    not os.path.samestat(os.fstat(fd), job.lstat())
                    or _identity(fd, ".run.lock") != jobs.identity(os.fstat(run))
                    or _identity(fd, ".state.lock") != jobs.identity(os.fstat(state))
                    or (record and current != receipt)
                ):
                    raise _Skip("任务记录或目录已变化")

            check()
            data = jobs.load(job)
            if data["state"] != "closed" or "purged" in data:
                raise _Skip("任务尚未收工或已有清理记录")
            result = data["result"]
            if result.get("id") != key or result.get("state") != "closed":
                raise _Skip("收工记录与任务不符")
            if _finished_ns(result["finished"]) >= cutoff:
                return
            expected = _entries(data)
            mark, digest = jobs.fingerprint(fd, _ZIP)
            if mark != original or digest != result.get("recycle_sha256"):
                raise _Skip("回收包与收工时的校验值不符")
            if vault.verify(job, recycle=True) != expected:
                raise _Skip("回收包内容与登记不符")
            check()
            if _identity(fd, _ZIP) != original:
                raise _Skip("检查时回收包已变化")
            if apply:
                _purge(job, fd, data, original, digest, check)
            return package.st_size


def collect(home: Path, days: int, apply: bool = False) -> dict:
    """Both clocks must exceed N complete days. Count actual compressed bytes."""
    if type(days) is not int or days < 1 or type(apply) is not bool:
        raise jobs.Problem("保留期至少为 1 个整天，清理需显式启用")
    report = {"applied": apply, "days": days, "jobs": [], "bytes": 0, "skipped": {}}
    cutoff = time.time_ns() - days * _DAY_NS
    try:
        vault._directory(home)
    except FileNotFoundError:
        return report
    jobs.private_dir(home)
    for key in sorted(n for n in os.listdir(home) if jobs.JOB.fullmatch(n)):
        try:
            size = _inspect(home, key, cutoff, apply)
            if size is not None:
                report["jobs"].append(key)
                report["bytes"] += size
        except _Skip as exc:
            report["skipped"][key] = str(exc)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
        ):
            report["skipped"][key] = "任务正忙，或记录、文件、校验异常"
    return report
