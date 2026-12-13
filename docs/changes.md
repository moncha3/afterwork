# Changes during a task

A new file could be a test export, a deliverable, or a colleague's work. The comparison is read-only with respect to project files. The optional [cache action](stages.md#optional-reversible-cache-move) is a separate opt-in. It never registers, moves or deletes them. Existing rules for explicitly registered task files still apply.

## Any command

From the checkout, try `python3 -B examples/changes.py`. From your own project root, use a stable absolute path to the program.

```sh
AW=/absolute/path/to/afterwork/aw
"$AW" run --plain -- your-command
"$AW" changes
```

Each `run` or `resume` makes a fresh comparison around the child process, including on nonzero exit and hold. `--plain` disables prompt adaptation. Put `--no-changes` before the command or resume ID to skip comparison for that invocation. The wrapper also sets the task environment described in the [CLI guide](cli.md#task-files). A hard kill can prevent the second scan. `start`, `finish` and MCP calls do not bracket a process.

## Codex

Use this alternative when you want one comparison per turn. Use a stable, trusted executable. The generated command includes absolute paths to Python, Afterwork, the project and the private store. Keep machine-specific configuration out of public commits.

```sh
"$AW" codex-hooks
"$AW" codex-hooks --install
```

1. Run the first command in the project root to inspect the proposed JSON. The second creates `.codex/hooks.json` exclusively. If the file already exists, review and merge the event groups yourself. Avoid duplicate registrations.
2. Open the project in Codex. Follow the [official hook trust instructions](https://learn.chatgpt.com/docs/hooks). Codex must trust the project layer and you must review the individual handlers in `/hooks` in the CLI. Installation does not grant trust. Review again if the definitions change.
3. `UserPromptSubmit` records the starting metadata. `Stop` or `Interrupt` compares the matching session and turn. The handler checks the session directory against the configured project. It ignores incomplete or oversized event payloads. Ordinary turns emit no chat context. An explicit [stage close](stages.md) can add a short review to the current prompt. Run `"$AW" changes` to inspect the latest completed comparison. Use its timestamp to distinguish an older result from a missed event.
4. Disable the handlers in Codex or remove only the Afterwork entries. If you installed an exclusive hooks file, inspect it for later additions before removing it. This never requires a global hook, daemon or shell alias.

The host supplies JSON on stdin, which may include prompts and replies. Afterwork uses the event name, session and turn identifiers, subagent indicator and directory. On prompt submission it also checks whether the message is a standalone close request. It does not store message text, open the transcript, or send events elsewhere. A single event is limited to 2 MiB. A missing stop event can leave a pending baseline. At the next start, pending baselines older than 24 hours are discarded. At most eight active baselines per project are expected. A hook can be skipped if the store is unavailable, the project is untrusted, or the host does not support that event.

## What is measured

Each pass uses directory entries and file metadata, without reading file contents. This is separate from reference checks on registered scratch files and explicit `tidy` verification. Small wrapped jobs can sample directory metadata while running. See [file origins](origin.md). No process watches the filesystem between jobs.

| Field | Meaning |
| --- | --- |
| `added`, `missing` | Path appears in only one scan. A missing path may have moved outside the observed set. |
| `modified` | Same path and file identity, different metadata. A permission or timestamp change can count. |
| `replaced` | Same path, different file identity. Common when an editor saves atomically. |
| `possible_moves` | Unique single-link files with matching inode, size, mode and modification time, seen under different names. Inode reuse is possible. |

A command may create and remove a file between scans. Metadata can miss a content change, and overlapping tasks see other writers' changes. These results cannot identify the author or establish that a file is disposable.

Scans skip symlinks, special files, other devices, selected private names such as `.env` and `.codex`, repository metadata, dependency directories such as `node_modules`, and paths outside the supported name limits. Skip counts represent entries, including whole skipped directories. These filters do not identify every secret. Git ignore rules do not hide files from the comparison. Each pass has a 20,000-entry cap and a 0.5-second soft budget. Read failures, detected directory races and budget overruns produce an unavailable result instead of a partial diff.

## Local storage

The wrapper holds the starting metadata in memory. Hooks run separately, so the private store temporarily holds relative paths and metadata in a pending file named with a hash of the session and turn IDs, up to 8 MiB. A matching end event removes it. Only the most recent completed report per project is kept in the store's `changes` directory. A wrapped job also retains its last comparison in `status ID`. Reports keep counts and up to 30 example paths per category. Paths can be sensitive. Storage is local and unencrypted. Keep the store outside the project.
