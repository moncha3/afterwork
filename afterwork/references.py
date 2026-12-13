"""Decide which originals can be supplied as context. This is not a filesystem sandbox."""

from pathlib import PurePosixPath

ARCHIVES = frozenset({"archive", "archives", "rejected", "旧作", "旧作区", "废稿", "废案"})


def archived(name):
    return any(part.casefold() in ARCHIVES for part in PurePosixPath(name).parts[:-1])


def for_context(rows):
    """Use project-wide evidence before filtering by scope or record ID."""
    rejected = {
        r["sha256"]
        for r in rows
        if r["sha256"]
        and not r["replaced_by"]
        and r["kind"] != "retire"
        and (r["kind"] == "avoid" or archived(r["file"]))
    }
    for row in rows:
        reason = None
        if not row["sha256"]:
            reason = "quote-only"
        elif row["kind"] == "avoid":
            reason = "rejected"
        elif archived(row["file"]):
            reason = "archive"
        elif row["kind"] == "retire" or row["replaced_by"]:
            reason = "history"
        elif row["sha256"] in rejected:
            reason = "same-content"
        if reason:
            # Keep the decision, including its scope and exact quote. Do not advertise the
            # original file, its contents, or a guide that invites retrieval of the draft.
            row = dict(row, withheld=reason, file="", hint="", reading="", watch="")
        yield row
