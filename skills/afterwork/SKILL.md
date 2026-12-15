---
name: afterwork
description: Clean up after AI-assisted work without losing anything. Compares a project before and after a command, traces where a file came from, verifies a duplicate folder or tagged cache against the copy being kept, checks the project for references to it, then parks it in a private store with an undo key. Never deletes. Use when the user says to wrap up, tidy or clean a workspace ("收工", "clean up after yourself"), asks whether a test export, scratch folder, duplicate or cache is safe to remove, or asks what a task changed or where a file came from.
license: MIT. Complete terms in LICENSE.txt
compatibility: Requires Python 3.9+ on macOS or Linux and a local filesystem. No network access, account or third-party packages.
metadata:
  author: moncha3
  version: "0.11.0"
---

# Afterwork

Afterwork answers one question with evidence: *can this leftover go?* It checks a
candidate byte for byte against the copy being kept, searches the project for anything
that still refers to it, and moves it to a private store on the same volume. Every move
returns an undo key. The workflows below never delete a file.

Use it instead of `rm`, `git clean` or a guess based on a folder name.

## Setup

The program is bundled with this skill and needs only the Python standard library.
Resolve its absolute path once, then run every command from the project root.

```sh
AW="<absolute path to this skill>/scripts/afterwork.pyz"
python3 -I -B "$AW" --version
```

Commands print JSON on stdout. Exit status `0` means the step completed. Status `1`
means it stopped, with one line on stderr starting `Afterwork ·`. The `notice` field and
stderr messages are written in Chinese. Relay them in the user's language and see
[references/tidy.md](references/tidy.md#messages) for the common ones.

## Choose a workflow

| The user wants | Start with | Details |
| --- | --- | --- |
| To wrap up a session or tidy a project | [Wrap up](#wrap-up) | [references/tidy.md](references/tidy.md) |
| To know whether one folder, file or cache can go | Step 2 of [Wrap up](#wrap-up) | [references/tidy.md](references/tidy.md) |
| To see what a command changed | [See what changed](#see-what-changed) | [references/changes.md](references/changes.md) |
| To know where a file came from | [Trace one file](#trace-one-file) | [references/origin.md](references/origin.md) |
| To put something back | `undo KEY` | [references/tidy.md](references/tidy.md#recovery) |

## Wrap up

1. **Scan.** Read-only. Lists groups of identical files and directories marked as
   caches. These are leads, never verdicts.

   ```sh
   python3 -I -B "$AW" tidy
   ```

   Alongside the scan, gather what you already know: the files you created this
   session, and `git status --short` when the project is a Git repository.

2. **Name a candidate and a keeper.** The candidate is one file or directory inside the
   project. The keeper is the copy that stays. Afterwork never chooses which is which.
   If the task does not make it obvious, ask the user.

   ```sh
   python3 -I -B "$AW" tidy test-export --against delivery
   ```

   This is a preview. It passes only when every entry in the candidate, hidden files
   and empty directories included, has a counterpart in the keeper with the same
   relative path, SHA-256 and executable bit, the candidate is not tracked by Git, and
   no remaining project file refers to it. A directory with a valid `CACHEDIR.TAG` can
   be previewed without `--against`.

3. **Stop when it stops.** A status of `1` names the file, and usually the line, that
   blocked the move. Leave that candidate in place. Open the named file read-only and
   tell the user what the line or the unmatched entry contains. An extra file in a
   "duplicate" may be the only copy of something a person wrote. Do not edit project
   files, rename things or retry with a different keeper to get past a check. A stop
   applies to one candidate, so continue with the next.

4. **Apply only what the user asked for.** If the user already named this path as
   something to clear away, a passing preview is enough to continue, and the path, file
   count and bytes go in your report. If you proposed the candidate yourself, show
   those figures and wait for a yes. Then repeat the same command with the token.

   ```sh
   python3 -I -B "$AW" tidy test-export --against delivery --apply TOKEN
   ```

   The token proves the evidence has not changed since the preview. It is not
   permission. A stale token is refused, and the answer is a new preview.

5. **Report and verify.** After a successful apply, give the user the `undo` key and
   run the project's normal build or tests. If anything fails, restore immediately. If
   the project has no checks, or its only check changes files, say so and let the user
   decide instead of running it.

   ```sh
   python3 -I -B "$AW" undo KEY
   python3 -I -B "$AW" tidy --parked
   ```

Handle one candidate at a time. Parked originals keep their bytes on disk, so this
frees a working tree, not disk space.

## See what changed

Wrap any command to compare the project's file metadata before and after it runs.

```sh
python3 -I -B "$AW" run --quiet -- your-command --with args
python3 -I -B "$AW" changes
```

`changes` reports `added`, `modified`, `replaced`, `missing` and `possible_moves` for
the most recent run. Check its `finished` timestamp before relying on it. A new path is
evidence that something changed during the run. It is not evidence of who wrote the
file or that it is disposable.

## Trace one file

```sh
python3 -I -B "$AW" origin relative/path/to/file
```

| `state` | Meaning |
| --- | --- |
| `declared` | A program recorded that it produced this file, and the file is unchanged since. |
| `observed` | The path appeared during a wrapped run. Another writer may have created it. |
| `stale` | The file changed after the record was made. Ignore the earlier attribution. |
| `unknown` | No usable record. Leave ownership open. |

No state grants permission to move or remove a file.

## Rules

- Never delete, overwrite or empty anything as part of cleanup. Park it or leave it.
- Never treat a name, an ignore rule, a `cache` or `tmp` label, or a passing preview as
  proof that a path is disposable.
- When evidence is missing or disagrees, leave the file where it is and say why.
- Do not run cleanup while another process or agent is writing to the project.
- Keep the private store out of the project and out of version control. Do not read,
  edit or delete its contents by hand.
- Tell the user what was parked, where the receipt is and how to undo it, every time.

## Limits to state plainly

Reference checks read literal paths in text files. They can miss computed paths, binary
formats, databases and anything outside the project, and they can block on an unrelated
mention. A clean preview lowers the risk of a move. It does not prove the project still
works, which is why step 5 follows every apply. See
[references/safety.md](references/safety.md) for the full list of guarantees and blind
spots.
