"""Plan from receipts, protect new edits, then commit one bounded handoff."""

import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import guard, vault
from .jobs import (
    LIMIT,
    ZONES,
    Problem,
    fingerprint,
    identity,
    load,
    lock,
    parent_fd,
    project_dir,
    save,
    stamp,
    sync_dir,
)


def _inventory(job):
    count = 0
    paths = set()
    warnings = []
    for zone in ZONES.values():
        area = job / zone
        if not stat.S_ISDIR(area.lstat().st_mode):
            raise Problem("工作空间被替换，请检查 " + zone)

        def error(exc):
            raise exc

        for folder, dirs, files in os.walk(area, onerror=error, followlinks=False):
            count += len(dirs) + len(files)
            if count > LIMIT:
                raise Problem("任务内条目过多，已保留现场")
            here = Path(folder)
            for d in dirs[:]:
                if (here / d).is_symlink():
                    dirs.remove(d)
                    files.append(d)
            for f in files:
                rel = (here / f).relative_to(job).as_posix()
                if not rel.isprintable():
                    warnings.append("文件名含异常字符，未收工")
                else:
                    paths.add(rel)
    return paths, warnings


def _match(job, path, record):
    try:
        with parent_fd(job, path) as (fd, leaf):
            if identity(os.stat(leaf, dir_fd=fd, follow_symlinks=False)) != record["id"]:
                return False
            return fingerprint(fd, leaf) == (record["id"], record["sha256"])
    except (OSError, Problem):
        return False


def _project(job, data):
    p = project_dir(data["project"], job.parent)
    st = p.stat()
    if [st.st_dev, st.st_ino] != data["project_id"]:
        raise Problem("项目已移动或替换，原任务保持不动")
    return p


def _plan(job, data):
    project = _project(job, data)
    paths, problems = _inventory(job)
    kept, clean, archive, out = {}, [], [], []
    for name in sorted(paths):
        record = data["files"].get(name)
        if name.startswith("out/"):
            out.append(name)
        elif record is None:
            kept[name] = "未登记，留在原处"
        elif name in data["holds"]:
            kept[name] = "已要求保留"
        elif not _match(job, name, record):
            kept[name] = "写入后有变化或无法核对"
        elif name.startswith("tmp/") and record["role"] == "scratch":
            clean.append(name)
        elif name.startswith("drafts/") and record["role"] == "draft":
            archive.append(name)
        else:
            raise Problem("登记类别与路径不相符，停止收工")
    missing = sorted(set(data["files"]) - paths)
    for name in missing:
        if name.startswith("out/"):
            problems.append("登记的成品缺失 · " + name)
    problems += guard.blockers(job, project, clean + archive)
    return {
        "id": job.name,
        "workspace": str(job),
        "out": out,
        "clean": clean,
        "archive": archive,
        "kept": kept,
        "missing": missing,
        "problems": problems,
        "scratch_bytes": sum(data["files"][p]["id"][2] for p in clean),
    }


def _retire(job, name, record):
    """Remove only bytes we wrote. Recheck the moved inode before unlinking it.

    If a writer wins the race, give its file back without overwriting a newer
    name. An interruption inside this window leaves the file in .rescue-*.
    """
    with parent_fd(job, name) as (fd, leaf):
        if fingerprint(fd, leaf) != (record["id"], record["sha256"]):
            raise Problem("文件已变更，保留现场 · " + name)
        parking = Path(tempfile.mkdtemp(dir=job, prefix=".rescue-"))
        parked = parking / leaf
        try:
            os.rename(leaf, parked, src_dir_fd=fd)
            with parent_fd_for_rescue(parking) as check_fd:
                current, digest = fingerprint(check_fd, leaf)
            # A rename is itself a ctime change.
            if current[:-1] != record["id"][:-1] or digest != record["sha256"]:
                raise Problem("文件正在被编辑 · " + name)
            parked.unlink()
        except BaseException:
            if os.path.lexists(parked):
                try:
                    os.link(parked, leaf, dst_dir_fd=fd, follow_symlinks=False)
                    parked.unlink()
                except OSError as exc:
                    raise Problem(f"请取回竞态中保留的文件 · {parked}") from exc
            raise
        finally:
            try:
                parking.rmdir()
            except OSError:
                pass


@contextmanager
def parent_fd_for_rescue(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


def preview(job):
    with lock(job):
        data = load(job)
        if data["state"] == "closed":
            return data["result"]
        return dict(_plan(job, data), state="preview")


def checked_zip(job, data, group, keys):
    recycle = group == "clean"
    path = job / ("recycle.zip" if recycle else "archive.zip")
    entries = {n: data["files"][n]["sha256"] for n in keys}
    if not os.path.lexists(path):
        vault.pack(job, entries, recycle=recycle)
        sync_dir(job)
    if vault.verify(job, recycle=recycle) != entries:
        raise Problem("归档和任务不一致，保留现场")
    return fingerprint_at(path)


def fingerprint_at(path):
    with parent_fd_for_rescue(path.parent) as fd:
        return fingerprint(fd, path.name)


def verify_all(job):
    with lock(job):
        data = load(job)
        if data["state"] != "closed":
            raise Problem("任务还未封存")
        result = data["result"]
        verified = {}
        for group in ("archive", "clean"):
            keys = result[group]
            if not keys or (group == "clean" and data.get("purged")):
                continue
            entries = vault.verify(job, recycle=group == "clean")
            if entries != {name: data["files"][name]["sha256"] for name in keys}:
                raise Problem("档案和任务清单不一致")
            verified.update(entries)
        return verified


def finish(job, expected=None):
    with lock(job, "run", wait=False), lock(job):
        data = load(job)
        if data["state"] == "closed":
            return data["result"]
        plan = _plan(job, data)
        if expected is not None and dict(plan, state="preview") != expected:
            raise Problem("预演内容已变化，请重新预演")
        if any(job.glob(".rescue-*")):
            plan["problems"].append("存在中断时暂存的文件，请检查任务内 .rescue-* 目录")
        if plan["problems"]:
            if data["state"] != "sealing":
                data["state"] = "blocked"
            save(job, data)
            return dict(plan, state="blocked")
        if data["state"] != "sealing":
            data.update(state="sealing", selection=plan)
            save(job, data)
        first = data["selection"]
        backups = {}
        for key, filename in (("archive", "archive.zip"), ("clean", "recycle.zip")):
            if first[key]:
                backups[filename] = checked_zip(job, data, key, first[key])
        # The project and selected files might change during a large archive.
        revised = _plan(job, data)
        if revised != plan:
            raise Problem("收工期间发生变化，请重新核对")
        for filename, mark in backups.items():
            if fingerprint_at(job / filename) != mark:
                raise Problem("收存包发生了变化，停止移出文件")
        for key in ("archive", "clean"):
            if not set(plan[key]) <= set(first[key]):
                raise Problem("不处理上一次封存开始后新增的文件")
            for name in plan[key]:
                _retire(job, name, data["files"][name])
        # The two lists describe the snapshot. An edited copy appearing during a
        # retry is reported separately and is never removed.
        for key in ("archive", "clean"):
            plan[key] = first[key]
        plan["missing"] = first["missing"]
        plan["scratch_bytes"] = sum(data["files"][n]["id"][2] for n in plan["clean"])
        data.pop("selection")
        plan.update(state="closed", finished=stamp())
        if "recycle.zip" in backups:
            plan["recycle_sha256"] = backups["recycle.zip"][1]
        data.update(state="closed", result=plan)
        save(job, data)
        return plan
