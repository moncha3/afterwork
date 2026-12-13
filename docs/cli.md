# Local CLI and file ownership

Run `./aw` in a source checkout, or use the absolute path to the standalone Python executable from a release. Use a trusted macOS or Linux filesystem that supports hard links and file locks.

## Automatic comparison

`run` and `resume` compare project metadata around each command. Use `changes` in the project root or `changes --project DIR` to read the most recent result. See [comparison scope, opt-out and optional Codex hooks](changes.md).

See [file origins](origin.md) for `origin FILE`, quiet runs, the observation index and optional producer metadata.

See [stages](stages.md) for explicit close prompts and the latest local `review`.

## Existing projects

Use a quiet, trusted local project. Start at its root, or pass `--project DIR` to each `tidy` command. The candidate is relative to this root. A relative keeper (`--against`) is resolved from your shell's working directory and can be outside the project. If you set `--home`, place it before each command, including `undo`. Use a private directory outside the project on the same volume.

```sh
AW=/absolute/path/to/afterwork/aw
"$AW" tidy
"$AW" tidy test-export --against delivery
# Read the preview and replace TOKEN with its token before continuing.
"$AW" tidy test-export --against delivery --apply TOKEN
"$AW" tidy --parked
# Replace KEY with the undo field from the receipt.
"$AW" undo KEY
```

- **Discovery** groups nonempty regular files by size, execution bits and SHA-256. It lists up to 12 groups ranked by duplicate bytes. Use `tidy --all` for the rest. It skips links, nested checkouts, selected private paths, dependency trees and the contents of marked caches. Tracked duplicates can appear here.
- **Preview** requires one file or a whole directory. The keeper can have extra files. Each candidate entry, including hidden files and empty directories, needs a counterpart. A mismatch, special file, hard link, nested repository, tracked path or detected incoming reference stops the operation. Git projects need Git installed. The comparison checks file contents and executable bits. It does not establish equal ownership metadata, ACLs, extended attributes or purpose.
- **Cache exception** uses `"$AW" tidy path/to/cache` without a keeper. A directory must have the CACHEDIR.TAG signature. A cache may contain symlinks, which move with it without dereferencing. A file or symlink ending in .md, .mdx, .rst, .org, .txt, .rtf, .doc, .docx, .odt, .pages or .pdf blocks this shortcut. Keep it or verify the tree separately with `--against`. This suffix check can block generated documents and miss personal files in other formats. Earlier receipts remain restorable. Confirm that you can rebuild the cache, especially offline. Never assume a cache name or an ignore rule makes it disposable.
- **Limits** include 60,000 entries, 4 GiB of candidate content, 128 MiB of reference text and 16 MiB per text file. Reference checks look for symlinks and common literal paths in the remaining project. They can both miss dependencies and block unrelated mentions. Computed paths, binary data, external users, excluded directories, private files and unrecognized formats can escape inspection. Stop concurrent writers first. Then run your normal build or open the deliverable after each move.
- **Apply** repeats the review and checks the token. The token detects stale evidence and confers no permission. A receipt is written first. Moving requires an exclusive same-volume rename on macOS or Linux. If a post-move check fails, Afterwork attempts to move the original back without overwriting a new file.
- **Recovery** uses the original project directory and an unoccupied path with an existing parent. A changed original or a replaced project stops automatic recovery. If a command was interrupted, check `tidy --parked` and the private store's `tidy/KEY/original` and `receipt.json` before doing anything else. Receipts are local and unencrypted. `gc` does not purge parked originals. There is no automatic expiration or permanent delete in this workflow.

### Reading the reference check

A blocking match reports a file and line for review. The preview can also show up to five examples per category, without copying the source text into the receipt.

- `packaging_exclusions` identifies an exact quoted name inside `shutil.copytree(..., ignore=shutil.ignore_patterns(...))` with a direct Python import. Only that argument is set aside. A read even on the same line can still block the move. Afterwork parses small Python files (up to 262,144 characters) without importing or executing them. Aliases, parse errors, evident rebinding and larger files retain ordinary text checks.
- `document_mentions` flags an isolated backticked name in a Markdown table or a standalone quoted list entry in Python distribution metadata. This applies only when resolving the name from both the document directory and the project root misses the candidate. Explicit paths and linked images are still checked.

Neither category makes a path eligible by itself. The checks also recognize short sums of Python string literals, bounded literal string joins over lists or tuples, and some variable prefixes such as `$ROOT/assets/.cache/index`. They cannot resolve arbitrary expressions or know the runtime environment. Try `python3 -B examples/tidy.py` for a mixed-use script and see the [regression cases](../tests/test_tidy_references.py) for examples.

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

Use `fetch ID [ID ...]` for several records or `read ID` for one. `take ID --to PATH` recovers a verified original if one was saved. Transactions never rewrite earlier notes. Use `--replaces ID` on a new decision in the same scope to supersede it, or `note SCOPE retire --quote - --replaces ID` to withdraw it. Withdrawal keeps history. The file blob store is long-lived and has no per-record erasure interface.

A note can describe an adopted choice (`use`), rejected treatment (`avoid`), undecided trial (`try`) or partial reuse (`borrow`). Optional `--reading` keeps the assistant's interpretation separate. `--via ID` links an actual reuse to earlier material. If you specify a watch phrase for an avoid note, `check SCOPE < proposed.txt` can flag the literal text. A clean check is no guarantee of semantic agreement.

This notebook is keyed to the project path and directory identity on one machine. It is separate from the portable [Markdown library](library.md). Use the task server `mcp --project DIR` for job operations and opt in to sharing notebook tools with `--notes`. The read-only library server uses `library --project DIR --mcp`.

## Reference rules

From version 0.8, omit `--file` on an `avoid` note to save the feedback without capturing a file. Source bytes are zero. There is no snapshot for `take` to recover. A file given explicitly at note creation still creates a local snapshot. Previously stored files and existing exports are unchanged.

In `handoff`, `read`, `fetch`, the notebook reader and associated MCP tools, the following records show review information without embedding the source. The `withheld` field distinguishes these cases from a `deferred` large or binary attachment.

| Reason | What the record represents |
| --- | --- |
| `quote-only` | No original was attached. |
| `rejected` | An explicit rejection. |
| `archive` | A file recorded under an [archive directory](library.md#archive-folders). |
| `history` | A superseded decision or its withdrawal. |
| `same-content` | A recorded file identical to an active rejection or archived source in this notebook, even in a different scope. |

Quotes retain their individual scopes. A byte match withholds the original without overriding another review. A replacement or withdrawal can change eligibility for future handoffs. The filter does not infer similarity from a rewrite or a new encoding. A quote is shown verbatim, so keep unwanted passages out of it. The notebook and Markdown library are separate collections with separate filters.

For deliberate local recovery of previously saved evidence, `take` still validates and writes the selected bytes to a fresh path. MCP does not expose this operation. These filters do not erase existing data or limit a client with independent shell or filesystem access.
