"""Separate literal file mentions from explicit Python copy exclusions without running code."""

import ast
import os
import re
import sys
import warnings
from urllib.parse import unquote

from . import guard


def _shutil_import(tree):
    """Require one direct import and no evident rebinding, even in nested scopes."""
    imports = [
        (statement.lineno, name)
        for statement in tree.body
        if isinstance(statement, ast.Import)
        for name in statement.names
        if name.name == "shutil" and name.asname is None
    ]
    if len(imports) != 1:
        return None
    line, declared = imports[0]
    attributes = {n.value for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    for node in ast.walk(tree):
        if node is declared:
            continue
        if isinstance(node, ast.alias):
            if node.name == "*" or (node.asname or node.name.split(".")[0]) == "shutil":
                return None
        elif isinstance(node, ast.Name):
            if node.id == "shutil" and (
                not isinstance(node.ctx, ast.Load) or node not in attributes
            ):
                return None
        elif isinstance(node, ast.Attribute):
            if node.attr in ("copytree", "ignore_patterns") and not isinstance(node.ctx, ast.Load):
                return None
        elif getattr(node, "name", None) == "shutil" or getattr(node, "arg", None) == "shutil":
            return None
    return line


def _call(node, name):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == name
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "shutil"
    )


def _copy_exclusions(tree, leaf):
    imported = _shutil_import(tree)
    if imported is None:
        return
    for node in ast.walk(tree):
        if not _call(node, "copytree") or node.lineno <= imported:
            continue
        for keyword in node.keywords:
            if keyword.arg == "ignore" and _call(keyword.value, "ignore_patterns"):
                for arg in keyword.value.args:
                    if isinstance(arg, ast.Constant) and arg.value == leaf:
                        yield arg


def _string(node, depth=0):
    """Only join literal strings. Never resolve a name, call or user-defined operator."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if depth < 12 and isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _string(node.left, depth + 1)
        right = _string(node.right, depth + 1)
        if left is not None and right is not None:
            return left + right
    if (
        depth < 12
        and isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "join"
        and isinstance(node.func.value, ast.Constant)
        and isinstance(node.func.value.value, str)
        and len(node.args) == 1
        and not node.keywords
        and isinstance(node.args[0], (ast.List, ast.Tuple))
        and len(node.args[0].elts) <= 64
    ):
        # Reconstruct only bounded string literals. No project call is executed.
        separator = node.func.value.value
        parts = [_string(part, depth + 1) for part in node.args[0].elts]
        if (
            None not in parts
            and sum(map(len, parts)) + len(separator) * max(0, len(parts) - 1) <= 4096
        ):
            return separator.join(parts)
    return None


def _strings(tree, excluded):
    # Check a fully resolved join as a path. A nested join used only as its
    # basename must not block an unrelated file in a different directory.
    consumed = set()
    for node in ast.walk(tree):
        if node in excluded or not isinstance(node, (ast.Constant, ast.BinOp, ast.Call)):
            continue
        value = _string(node)
        if value is not None:
            if isinstance(node, ast.Call):
                consumed.update(part for part in node.args[0].elts if isinstance(part, ast.Call))
            if node not in consumed:
                yield node.lineno, value


def _python(text, source, project, leaf):
    # Large or unfamiliar programs retain the ordinary text checks.
    if len(text) > 256 * 1024 or not (
        "ignore_patterns" in text
        or "join" in text
        or "+" in text
        or "\\" in text
        or re.search(r"""['"]\s+['"]""", text)
    ):
        return text, [], []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return text, [], []

    lines = text.split("\n")
    excluded = set()
    if "ignore_patterns" in text and not any(
        os.path.lexists(folder / module)
        for folder in (source.parent, project)
        for module in ("shutil.py", "shutil")
    ):
        for arg in _copy_exclusions(tree, leaf):
            if arg.lineno != arg.end_lineno:
                continue
            # AST columns are byte offsets, including when a line starts with non-ASCII text.
            line = lines[arg.lineno - 1].encode()
            start, end = arg.col_offset, arg.end_col_offset
            if line[start:end] not in ((q + leaf + q).encode() for q in ("'", '"')):
                continue
            lines[arg.lineno - 1] = (line[:start] + b" " * (end - start) + line[end:]).decode()
            excluded.add(arg)

    # Check decoded strings as well, e.g. two adjacent literals or a hex escape.
    strings = _strings(tree, excluded)
    return "\n".join(lines), sorted(n.lineno for n in excluded), strings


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
        if (
            (quoted and token == leaf)
            or token.startswith(leaf + "/")
            or (token.startswith("../") and token.endswith("/" + leaf))
        ):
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

    # A variable prefix can resolve to a directory other than the source or project root.
    if re.search(
        r"(?:\$\w+|\{[^{}\r\n]+\})/(?:[\w.-]+/){0,32}"
        + re.escape(leaf)
        + r"""(?=$|[/\s"'\x60?#;,)])""",
        raw,
    ):
        return True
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


def _document(text, source, project, path):
    """Separate isolated name mentions from paths. Never mask a name that resolves here."""
    leaf = path.name
    if leaf not in text or path.parent in (source.parent, project):
        return text, []
    if source.suffix.lower() == ".md":
        # Only isolated cells in table rows. Ordinary prose, links and fences stay visible.
        pattern = re.compile(r"(?<=\|)[ \t]*\x60" + re.escape(leaf) + r"\x60[ \t]*(?=\|)")
    elif (
        source.name == "METADATA"
        and source.parent.name.endswith(".dist-info")
        and text.startswith("Metadata-Version:")
    ):
        # A standalone list entry in the description of a Python distribution.
        pattern = re.compile(r'^[ \t]*"' + re.escape(leaf) + r'",[ \t]*$')
    else:
        return text, []
    lines = text.split("\n")
    mentions = []
    table = False
    for i, line in enumerate(lines):
        if source.suffix.lower() == ".md":
            if line.lstrip().startswith(("\x60\x60\x60", "~~~")):
                # Do not try to pair arbitrary nested fences.
                break
            if not line.startswith("|"):
                table = False
                continue
            if re.fullmatch(r"\|(?:[ \t]*:?-+:?[ \t]*\|)+[ \t]*", line):
                table = True
            if not table:
                continue
        if leaf in line and pattern.search(line):
            lines[i] = pattern.sub(" ", line)
            mentions.append(i + 1)
    return "\n".join(lines), mentions


def check_paths(text, source, project, path):
    """Report a blocking line or return the locations of non-blocking mentions."""
    notes = {}
    if source.suffix.lower() in {".py", ".pyw"}:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text, ignored, strings = _python(text, source, project, path.name)
        if ignored:
            notes["packaging_exclusions"] = ignored
        for number, value in strings:
            if guard._key(value) == guard._key(path.name) or _points_to(
                value, source, project, path
            ):
                return number, notes
    else:
        text, mentions = _document(text, source, project, path)
        if mentions:
            notes["document_mentions"] = mentions
    if _points_to(text, source, project, path):
        for number, line in enumerate(text.splitlines(), 1):
            if _points_to(line, source, project, path):
                return number, notes
        # Conservative fallback for a match spanning several lines.
        return next(
            (
                i
                for i, s in enumerate(text.splitlines(), 1)
                if guard._key(path.name) in guard._key(unquote(s))
            ),
            1,
        ), notes
    return None, notes
