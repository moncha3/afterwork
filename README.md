<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img src="docs/assets/banner-light.svg" alt="Afterwork. Clean up after AI work. Verified, reversible, never deletes." width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/moncha3/afterwork/actions/workflows/checks.yml"><img src="https://github.com/moncha3/afterwork/actions/workflows/checks.yml/badge.svg" alt="Checks"></a>
  <a href="https://github.com/moncha3/afterwork/releases/latest"><img src="https://img.shields.io/github/v/release/moncha3/afterwork?label=release&color=101418" alt="Latest release"></a>
  <a href="https://agentskills.io"><img src="https://img.shields.io/badge/Agent%20Skills-compatible-FF6B35" alt="Agent Skills compatible"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-101418" alt="MIT license"></a>
</p>

<p align="center">
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="#install">Install</a> ·
  <a href="#what-the-skill-does">What it does</a> ·
  <a href="#how-it-stays-safe">Safety</a> ·
  <a href="docs/tour.md">Guided tour</a>
</p>

# Afterwork

An agent unpacks a release to test it. The test folder looks disposable. But someone
left a review in a hidden file, and a launch script still reads one of its assets.

Afterwork is an [Agent Skill](https://agentskills.io) and a local CLI that settles the
question with evidence. It checks a leftover byte for byte against the copy you are
keeping, searches the project for anything that still refers to it, and stops when the
evidence disagrees. What passes is parked, never deleted, and comes back with one
command.

## Install

```sh
npx skills add moncha3/afterwork
```

The [skills CLI](https://skills.sh) installs into Claude Code, Codex, Cursor, Gemini CLI
and other agents that read the Agent Skills format. Then ask your agent to wrap up:

> Wrap up. Check what this session left behind before anything is removed.

<details>
<summary><b>Claude Code plugin</b></summary>

```
/plugin marketplace add moncha3/afterwork
/plugin install afterwork@afterwork
```

</details>

<details>
<summary><b>Manual install</b></summary>

Copy the `skills/afterwork` folder into your agent's skills directory, for example
`~/.claude/skills/afterwork` or `~/.codex/skills/afterwork`.

```sh
git clone https://github.com/moncha3/afterwork.git
cp -R afterwork/skills/afterwork ~/.claude/skills/afterwork
```

</details>

<details>
<summary><b>CLI only</b></summary>

```sh
git clone https://github.com/moncha3/afterwork.git
cd afterwork
python3 -B examples/tidy.py              # offline demo in a temporary project
./aw tidy --project /path/to/project     # read-only scan of your own project
```

</details>

Afterwork needs Python 3.9+ on macOS or Linux. It uses only the standard library and
runs locally. There is no account, no network request and no model call.

## What the skill does

| You say | Your agent does |
| --- | --- |
| "Wrap up" · "收工" | Scans for identical files and tagged caches, lists them as leads, and asks which copy stays. |
| "Can `test-export` go?" | Verifies every file against the keeper, checks Git and searches for references. Reports the exact file and line when something blocks. |
| "Go ahead" | Parks the verified path in a private store and hands you an undo key. Runs your checks. |
| "Put it back" | Restores the original to its path. Never overwrites a newer file. |
| "What did that command change?" | Compares file metadata before and after: added, modified, replaced, missing, possibly moved. |
| "Where did this file come from?" | Reports whether a program declared it, a run observed it, or nothing is known. |

The whole exchange, in three commands:

```console
$ aw tidy test-export --against delivery
{ "state": "preview", "snapshot": { "files": 1, "bytes": 12 }, "token": "9f6838cb60bdae4539794df5" }

$ aw tidy test-export --against delivery --apply 9f6838cb60bdae4539794df5
{ "state": "parked", "undo": "73ecc76641927ab3ad0c" }

$ aw undo 73ecc76641927ab3ad0c
{ "state": "restored" }
```

And when the evidence disagrees:

```console
$ aw tidy test-export --against delivery
Afterwork · 仍有同名引用，请核对 · build.sh:1
```

`build.sh` line 1 still reads the folder. Nothing moves. Output above is abridged.
Messages are in Chinese and the skill teaches agents to relay them in your language.

## How it stays safe

| Guarantee | How it is enforced |
| --- | --- |
| **Nothing is deleted.** | A move is one same-volume rename into a private store. Parked originals never expire. |
| **A copy is proven, not assumed.** | Every entry must match the keeper by relative path, SHA-256 and executable bit, hidden files included. |
| **References stop the move.** | Remaining project text is searched for the path. Python is parsed, never imported or run. |
| **Tracked files are off limits.** | Anything Git tracks is refused. |
| **Stale evidence is refused.** | Apply repeats the full review and compares it with the preview token. |
| **Undo is exact.** | Recovery checks the receipt and never overwrites a file created since. |
| **Your choices stay yours.** | Afterwork never picks which copy to keep and never infers intent from a name. |

These are checked by [220+ tests](tests) on Python 3.9, 3.12 and 3.14 across macOS and
Linux on [every push](https://github.com/moncha3/afterwork/actions/workflows/checks.yml).
Static checks have blind spots, and the skill tells agents to say so. Read
[guarantees and blind spots](skills/afterwork/references/safety.md) before trusting it
with a project that matters.

## More in the box

The CLI does more than the skill exposes. Each piece is optional and local.

| Tool | Use it to | Guide |
| --- | --- | --- |
| `aw tidy` · `aw undo` | Verify, park and restore one path at a time | [CLI](docs/cli.md#existing-projects) |
| `aw run` · `aw changes` | Compare a project around any command | [Changes](docs/changes.md) |
| `aw origin` | Ask where one file came from | [Origins](docs/origin.md) |
| `aw review` | Close a stage of a long Codex conversation without ending it | [Stages](docs/stages.md) |
| `aw library` | Search linked Markdown notes, export an offline reader, serve them read-only over MCP | [Library](docs/library.md) |
| `aw note` · `aw handoff` | Keep a review quote without keeping the rejected draft | [Notebook](docs/notebook.md) |

New here? The [guided tour](docs/tour.md) walks through each one with runnable examples.

## Repository layout

```
skills/afterwork/     the Agent Skill: SKILL.md, references, bundled program
afterwork/            Python package, standard library only
docs/                 guides for each command
examples/             offline demos that run in temporary directories
tests/                unit and end-to-end tests
tools/                build the standalone program and sync the skill bundle
```

The program bundled in the skill is built from `afterwork/`. A test fails if the two
ever differ.

## Boundaries

Use a trusted local filesystem with hard links and real directories. Moving an
existing project path always requires an explicit preview and apply. No MCP server
exposes that operation. Reference checks cannot see computed paths, binary formats or
anything outside the project. Snapshots, receipts and exports are unencrypted. Review
them before sharing and never publish a private store.

This is an early release. The command-line help and some guides are in Chinese.

## Contributing

A useful first contribution is a small handoff that failed, reproduced with fictional
files. See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities through
[SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
