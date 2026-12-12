# Afterwork

[简体中文](README.zh-CN.md) · [Quick start](#try-a-handoff) · [Read-only MCP](#give-an-agent-the-same-evidence) · [Contributing](CONTRIBUTING.md)

**Leave the next agent a working project, the decisions behind it, and a way to check the originals.**

A designer removed a countdown from a passenger poster. The dispatcher still needs one on the live board. A discarded route map contributed the curve of the boat's wake. A single “don't use countdowns” rule would lose the distinction. Deleting the map would erase the reference.

Afterwork gives humans an offline reader and agents a small CLI or MCP interface to the same material. It also manages the scratch files that cooperating tools create while working. Everything runs locally with the Python standard library.

![Afterwork's offline reader showing a fictional ferry design, an exact review quote, the original artwork and linked notes](docs/studio.png)

## Try a handoff

On macOS or Linux with Python 3.9 or newer, run these commands from a checkout. No API key, background service or package installation is needed.

```sh
git clone https://github.com/moncha3/afterwork.git
cd afterwork
./aw library --project examples/studio --find countdown
./aw library --project examples/studio --to ferry-handoff
./aw library --verify ferry-handoff
```

Open `ferry-handoff/index.html`. Search for “countdown”, then follow the link to the illustration. The page works offline. Move the entire folder to another location, then run the last command with the new path. The sample includes three Markdown files, two images and a SHA-256 manifest. The original files under `files/` can be opened without Afterwork.

Try this against a directory of linked Markdown notes you already own. Start with `./aw library --project /path/to/notes` to inspect the selection. It starts at README.md by default. Use `--entry review/index.md` for a different entry point. Editing the source and running the command again picks up changes. An exported copy stays fixed.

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

The server sees a snapshot of the linked collection at startup. Restart it to read edits. It exposes no job, write, shell or deletion tools. An attached AI client may send the results to its provider. [Scope and limitations](docs/library.md)

## What happens while an agent works?

There are two optional workflows alongside the Markdown reader.

- **Record a decision.** `./aw sample --open` runs two local jobs with fictional materials and records the original versions behind review quotes. Use `note` to capture a file with its feedback, `browse` to inspect the catalog, `fetch` to retrieve selected originals and `book` to make an offline reader. A draft, a rejection and an adopted change have distinct states. [Notebook guide](docs/notebook.md) · [CLI examples](docs/cli.md)
- **Collect scratch files.** `./aw demo --open` creates and closes a sample job. Two temporary proofs start out identical. Somebody draws two gulls on one. The edited file stays where it is. The untouched registered copy moves to a recoverable archive. [File lifecycle](docs/cli.md#task-files)

For a standalone script, build a Python zipapp into a fresh file with `python3 -B tools/build.py ./afterwork.pyz`. A Python interpreter is still required. The command-line help, job receipts and some detailed guides are in Chinese. The library reader supports English and Chinese.

## Boundaries

Use a trusted local filesystem with hard links and real directories. Cleanup applies only to registered files created inside the task workspace. Project files are outside cleanup. Static checks have limits, including dynamic resource paths. Snapshots and exports are unencrypted. Review the file list and contents before sharing. Never publish a private store.

This is an early release. [Run the tests](CONTRIBUTING.md) or [report a reproducible handoff failure](https://github.com/moncha3/afterwork/issues/new/choose). [MIT license](LICENSE).
