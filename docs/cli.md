# Local CLI and file ownership

Run `./aw` in a source checkout, or use the absolute path to the standalone Python executable from a release. Use a trusted macOS or Linux filesystem that supports hard links and file locks.

## Task files

From a real project directory, launch a tool with `afterwork run --plain -- your-command`. It sees its ordinary working directory, a per-job TMPDIR and AFTERWORK_* variables. The wrapper is not a sandbox. It cannot force a child to use these paths. Plain mode only sets the environment. The bare `pi` and `claude` commands without `--plain` can receive an additional prompt. Codex CLI and other clients get the environment only.

Inside that job, a cooperating tool can use these commands.

```sh
printf 'estimated width 96' | "$AFTERWORK_BIN" scratch width.txt
printf 'old copy' | "$AFTERWORK_BIN" draft early.txt
printf 'final copy' | "$AFTERWORK_BIN" deliver current.txt
```

Registered and unchanged scratch files move to a verified recycle.zip on successful completion. Drafts go to archive.zip. The out/ directory stays in place. A new file cannot overwrite an existing name. A change to the registered file's identity or bytes ends Afterwork's claim to remove it. Obvious static references can stop closure. Dynamically computed paths, databases, other directories and non-text references can escape those checks. Keep durable inputs out of scratch.

Use `run --hold` to pause on success. Use `list`, `preview ID`, `resume ID -- command`, `finish ID` and `verify ID` for a deferred job. Restore a single draft to a new external path with `restore ID drafts/early.txt --to ./recovered.txt`. Use `gc` for a review of eligible recycle packages. `gc --apply` permanently removes eligible packages across that store, with a default minimum age of seven days. There is no automatic purge. Long-term snapshots are separate.

Store locations default to ~/Library/Application Support/Afterwork on macOS and ~/.local/share/Afterwork on Linux. Set AFTERWORK_HOME or pass `--home PATH` before a command for a private alternative outside the project. Never put the private store in version control.

## Project reviews

From the project directory, capture a review tied to an existing version. Try this in a disposable copy of examples/studio. For a shell example use `AW=/absolute/path/to/afterwork/aw`.

```sh
printf '%s' 'Try a tide line on one proof.' | "$AW" note poster try --file notes/clock.md --quote - --hint 'Open when reviewing the tagline'
"$AW" browse
"$AW" recall poster
"$AW" handoff poster
"$AW" book --open
```

Use `fetch ID [ID ...]` for several records or `read ID` for one. `take ID --to PATH` recovers a verified original. Transactions never rewrite earlier notes. Use `--replaces ID` on a new decision in the same scope to supersede it, or `note SCOPE retire --quote - --replaces ID` to withdraw it. Withdrawal keeps history. The file blob store is long-lived and has no per-record erasure interface.

A note can describe an adopted choice (`use`), rejected treatment (`avoid`), undecided trial (`try`) or partial reuse (`borrow`). Optional `--reading` keeps the assistant's interpretation separate. `--via ID` links an actual reuse to earlier material. If you specify a watch phrase for an avoid note, `check SCOPE < proposed.txt` can flag the literal text. A clean check is no guarantee of semantic agreement.

This notebook is keyed to the project path and directory identity on one machine. It is separate from the portable [Markdown library](library.md). Use the task server `mcp --project DIR` for job operations and opt in to sharing notebook tools with `--notes`. The read-only library server uses `library --project DIR --mcp`.
