# A guided tour

[Back to the README](../README.md) · [简体中文](../README.zh-CN.md) · [Quick start](#try-a-cleanup) · [Read-only MCP](#give-an-agent-the-same-evidence)

Every command here runs from a source checkout of the repository. To let an agent drive the cleanup workflow for you, install the [skill](../skills/afterwork) instead.

An agent unpacked a release to test it. The test folder looks disposable. But someone left a review in a hidden file, or a launch script still reads one of its assets. Afterwork checks a folder against the copy you want to keep, looks for references, and stops when the evidence disagrees. You can undo a move even if the other copy disappears.

## See what changed during a task

Run `python3 -B examples/changes.py` from the checkout. A shell script renames an image, edits a review and leaves a temporary file. The comparison happens automatically, even when the script knows nothing about Afterwork. The new file stays where it was created.

From a real project, start your usual command through `/path/to/aw run --plain -- your-command`. Run `/path/to/aw changes` for the most recent comparison. An optional [project hook for Codex](changes.md#codex) performs the same check at turn boundaries. Both workflows can run without an agent prompt or persistent service. [Scope and privacy](changes.md)

## Close a stage when you choose

With trusted Codex hooks, send `afterwork close` or `收工` on its own to review the current stage. Ordinary turns stay quiet. Only unresolved items or incomplete checks add a short summary to the existing request. Keep chatting to start another stage. Files stay in place by default. Run `python3 -B examples/stages.py` offline or see [stage reviews and optional cache parking](stages.md).

## Ask about one file

`python3 -B examples/origin.py` shows an ordinary shell command and a program that identifies its output when it writes it. Use `aw run --quiet -- your-command` to avoid routine wrapper output and prompt injection, then `aw origin path/to/file` only when needed. The result distinguishes a producer declaration from an observation during a task. Neither grants permission to delete. See [timing, metadata and opt-out](origin.md).

## Try a cleanup

Use Python 3.9+ on macOS or Linux. The CLI runs locally using the standard library. No account, model or installation is required.

```sh
git clone https://github.com/moncha3/afterwork.git
cd afterwork
python3 -B examples/tidy.py
./aw tidy --project /path/to/project
```

The demo creates a temporary project. A hidden review blocks the first move. A packaging script excludes the test export on line 2 but reads from it on line 3. Afterwork identifies line 3 without running the script. The demo then shows a successful move and recovery. Replace the last path with your project to scan it read-only.

- **Inspect.** Duplicate groups and tagged caches are leads. Afterwork never chooses which copy to keep.
- **Review one path.** From your project root, use `/path/to/aw tidy test-export --against delivery`. Every file in the candidate must match by relative path, SHA-256 and executable bits. Tracked files and detected references stop the move.
- **Park and undo.** Review the result. Repeat the same command with `--apply TOKEN` to move the original into a private store on the same volume. Run your normal checks. Use `tidy --parked` to find its key and `undo KEY` to put it back. This keeps the original bytes on disk.

[Detailed commands, cache policy and blind spots](cli.md#existing-projects)

## Keep a lesson without keeping the draft

From the project root, use an Afterwork executable outside the project. The following records a review without opening or copying a source file.

```sh
AW=/absolute/path/to/afterwork/aw
printf '%s' 'Cut the extra pause after the last line.' | "$AW" note ending avoid --quote -
"$AW" handoff ending
```

The quote travels with the project review. Its original byte count is zero. Rejected drafts with snapshots are also withheld from ordinary reference tools, including identical copies recorded in the same notebook. Explicit local recovery of a saved snapshot is separate. See [reference rules](cli.md#reference-rules) and [Markdown archive folders](library.md#archive-folders).

## Try a handoff

Already using Markdown to explain why a version was kept? The optional offline reader bundles linked pages with their original images. In this fictional example, a dispatcher needs a live countdown but a printed poster would go stale. Run these commands from the checkout.

```sh
./aw library --project examples/studio --find countdown
./aw library --project examples/studio --to ferry-handoff
./aw library --verify ferry-handoff
```

Open `ferry-handoff/index.html`. Search for “countdown”, then follow the link to the illustration. The page works offline. Move the entire folder to another location, then run the last command with the new path. The sample includes three Markdown files, two images and a SHA-256 manifest. The original files under `files/` can be opened without Afterwork.

Try this against a directory of linked Markdown notes you already own. Start with `./aw library --project /path/to/notes` to inspect the selection. It starts at README.md by default. Use `--entry review/index.md` for a different entry point. Editing the source and running the command again picks up changes. An exported copy stays fixed.

![Offline reader showing the ferry design, review quote and original artwork](studio.png)

## Give an agent the same evidence

Ask “Where is the countdown still approved?” A client can look up one phrase, read a whole page or request a single reference image. It can also skip retrieval. The program never assigns a preference based on how often something was opened.

```sh
./aw library --project examples/studio --read notes/clock.md
./aw library --project examples/studio --mcp
```

The second command starts a read-only stdio server. A client launches it with a configuration like this one.

```json
{
  "command": "/absolute/path/to/afterwork/aw",
  "args": ["library", "--project", "/absolute/path/to/notes", "--mcp"]
}
```

| Tool | Example request | Result |
| --- | --- | --- |
| `afterwork_library` | `{}` | Linked pages and counts |
| `afterwork_library` | `{"find":"countdown"}` | Matching lines with page, type and line number |
| `afterwork_library` | `{"read":"notes/clock.md"}` | Source text, links, backlinks and hash |
| `afterwork_image` | `{"path":"prints/map.png"}` | One linked picture |

The server sees a snapshot of the linked collection at startup. Restart it to read edits. It exposes no job, write, shell or deletion tools. An attached AI client may send the results to its provider. [Scope and limitations](library.md)

## What happens while an agent works?

There are two optional workflows alongside the Markdown reader.

- **Record a decision.** `./aw sample --open` runs two local jobs with fictional materials and records the original versions behind review quotes. Use `note` to capture a file with its feedback, `browse` to inspect the catalog, `fetch` to retrieve selected originals and `book` to make an offline reader. A draft, a rejection and an adopted change have distinct states. [Notebook guide](notebook.md) · [CLI examples](cli.md)
- **Collect scratch files.** `./aw demo --open` creates and closes a sample job. Two temporary proofs start out identical. Somebody draws two gulls on one. The edited file stays where it is. The untouched registered copy moves to a recoverable archive. [File lifecycle](cli.md#task-files)

For a standalone script, build a Python zipapp into a fresh file with `python3 -B tools/build.py ./afterwork.pyz`. A Python interpreter is still required. The command-line help, job receipts and some detailed guides are in Chinese. The library reader supports English and Chinese.

## Boundaries

Use a trusted local filesystem with hard links and real directories. Automatic job cleanup applies only to registered task files. Moving an existing project path requires a separate, explicit `tidy` preview and apply. Neither MCP server exposes that operation. Static checks have limits, including dynamic resource paths. Snapshots and exports are unencrypted. Review the file list and contents before sharing. Never publish a private store.

This is an early release. [Run the tests](../CONTRIBUTING.md) or [report a reproducible handoff failure](https://github.com/moncha3/afterwork/issues/new/choose). [MIT license](../LICENSE).
