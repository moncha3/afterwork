"""Optional standalone producer helper. No Afterwork import, file contents or sidecars."""

import ctypes
import hashlib
import json
import os
import re
import stat
import sys
import time

NAME = b"user.afterwork.origin"
ROLES = frozenset("source asset project cache review preview export receipt".split())
LABEL = re.compile(r"[a-z][a-z0-9_-]{0,47}")


def _attribute(fd, value=None):
    if sys.platform != "darwin":
        if value is not None:
            return os.setxattr(fd, NAME, value)
        return os.getxattr(fd, NAME)
    # macOS has position and options arguments and lacks os.*xattr in system Python.
    libc = ctypes.CDLL(None, use_errno=True)
    if value is not None:
        result = libc.fsetxattr(fd, NAME, value, ctypes.c_size_t(len(value)), 0, 0)
    else:
        buf = ctypes.create_string_buffer(512)
        get = libc.fgetxattr
        get.restype = ctypes.c_ssize_t
        result = get(fd, NAME, buf, ctypes.c_size_t(len(buf)), 0, 0)
    if result < 0:
        raise OSError(ctypes.get_errno(), "attribute unavailable")
    return buf.raw[:result] if value is None else None


def _stamp(st):
    metadata = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    return hashlib.blake2s(repr(metadata).encode(), digest_size=12).hexdigest()


def _valid(data):
    return (
        isinstance(data, dict)
        and set(data) == {"v", "tool", "action", "role", "stamp", "at", "batch"}
        and data["v"] == 1
        and data["role"] in ROLES
        and all(LABEL.fullmatch(data[k]) for k in ("tool", "action"))
        and re.fullmatch("[a-f0-9]{0,32}", data["batch"])
        and type(data["at"]) is int
        and 0 < data["at"] < 10**11
    )


def _access(path, fields=None):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
            return None
        if fields is not None:
            data = dict(fields, v=1, stamp=_stamp(st), at=int(time.time()))
            if not _valid(data):
                return None
            _attribute(fd, json.dumps(data, separators=(",", ":")).encode())
        else:
            raw = _attribute(fd)
            if len(raw) > 512:
                return None
            data = json.loads(raw)
            if not _valid(data):
                return None
        if data["stamp"] != _stamp(os.fstat(fd)) or data["stamp"] != _stamp(os.lstat(path)):
            return {"state": "stale"}
        return dict(
            state="declared",
            **{k: data[k] for k in ("tool", "action", "role", "at", "batch") if data[k]},
        )
    finally:
        os.close(fd)


def mark(path, tool, action, role, batch=""):
    """Call after closing a new output you wrote. Never mark user inputs or cache hits."""
    if os.environ.get("AFTERWORK_NO_ORIGIN") == "1":
        return False
    try:
        result = _access(path, dict(tool=tool, action=action, role=role, batch=batch))
        return bool(result and result["state"] == "declared")
    except (AttributeError, OSError, ValueError, TypeError):
        return False


def declared(path):
    """Untrusted hints only. A copied or edited file cannot rely on its old stamp."""
    try:
        return _access(path)
    except (AttributeError, OSError, ValueError, TypeError, RecursionError):
        return None
