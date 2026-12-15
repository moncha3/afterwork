# What a command changed

Contents: [Run and read](#run-and-read) · [Fields](#fields) · [What is measured](#what-is-measured) ·
[Storage](#storage)

## Run and read

```sh
python3 -I -B "$AW" run --quiet -- your-command --with args
python3 -I -B "$AW" changes
```

`run` starts the command as a child process in the current directory, passes its
input and output through, and returns its exit status. It compares project metadata
immediately before and after, including when the command fails. `--quiet` suppresses
Afterwork's own output on success and never adds a prompt to an agent CLI.

| Option, before `--` | Effect |
| --- | --- |
| `--quiet` | No routine output, no prompt adaptation. Preferred inside an agent session. |
| `--plain` | No prompt adaptation. Prints a short summary on stderr. |
| `--no-changes` | Skip the comparison and live sampling for this run. |
| `--project DIR` | Compare a directory other than the current one. |

The wrapper is not a sandbox. The child keeps the user's normal permissions. A hard
kill can prevent the second scan.

## Fields

```json
{
  "state": "compared",
  "counts": {"added": 1, "modified": 0, "replaced": 0, "missing": 0, "possible_moves": 0},
  "paths": {"added": ["new.txt"]},
  "truncated": false,
  "source": "run",
  "finished": "2026-12-15T07:25:22+00:00"
}
```

| Field | Meaning |
| --- | --- |
| `added`, `missing` | The path appears in only one scan. A missing path may have moved out of the observed set. |
| `modified` | Same path and file identity, different metadata. A permission or timestamp change counts. |
| `replaced` | Same path, different file identity. Common when an editor saves atomically. |
| `possible_moves` | A single-link file with matching inode, size, mode and modification time under a new name. |
| `truncated` | More than 30 example paths existed in a category. Counts stay exact. |
| `finished` | When the comparison completed. Use it to tell a fresh result from an older one. |

Only the most recent completed comparison per project is kept. An unavailable result
means a scan was incomplete. It is never a partial diff.

## What is measured

Each pass reads directory entries and file metadata. File contents are not opened. A
pass is capped at 20,000 entries and a 0.5 second soft budget.

Skipped: symlinks, special files, other devices, selected private names such as `.env`
and `.codex`, repository metadata, and dependency directories such as `node_modules`.
Git ignore rules do not hide files from the comparison.

Blind spots: a file created and removed between the two scans, a content change that
preserves metadata, and changes made by other writers during the same window, which
are indistinguishable from the command's own. The result cannot identify an author or
establish that a file is disposable.

## Storage

Reports are stored unencrypted in the private store, outside the project, with counts
and up to 30 example paths per category. Paths can be sensitive. Do not copy a report
into a public issue or commit.
