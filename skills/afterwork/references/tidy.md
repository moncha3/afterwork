# Verify, park and undo

Contents: [Scan](#scan) · [Preview](#preview) · [Tagged caches](#tagged-caches) ·
[Apply](#apply) · [Recovery](#recovery) · [Limits](#limits) · [Messages](#messages)

Run every command from the project root, or pass `--project DIR` to each one. In a Git
project, the root is the repository root and Git must be installed.

## Scan

```sh
python3 -I -B "$AW" tidy          # top 12 duplicate groups
python3 -I -B "$AW" tidy --all    # every group
```

```json
{
  "state": "inspection",
  "tagged_caches": [".cache/render"],
  "duplicate_groups": 1,
  "duplicates": [
    {"sha256": "3fb0…", "paths": ["delivery/schedule.txt", "test-export/schedule.txt"], "bytes_each": 12}
  ],
  "skipped_entries": 1
}
```

Groups hold nonempty regular files with the same size, executable bit and SHA-256,
ranked by duplicated bytes. The scan skips links, nested checkouts, selected private
names, dependency trees and the contents of marked caches. Tracked files can appear in
a group. Nothing here says which copy to keep. `skipped_entries` counts what the scan
did not look into, such as `.git`. The entries are not listed.

## Preview

```sh
python3 -I -B "$AW" tidy CANDIDATE --against KEEPER
```

- `CANDIDATE` is one file or one directory, relative to the project root, spelled with
  its real path and case. It cannot be a link, the current working directory, a nested
  repository or anything Git tracks.
- `KEEPER` is resolved from the shell's working directory and may live outside the
  project. It may contain extra files. It cannot overlap the candidate.
- Every candidate entry needs a counterpart: same relative path, same SHA-256, same
  executable bit. A mismatch, special file, hard link or detected incoming reference
  stops the preview.

A passing preview ends with `"state": "preview"` and a `token`. `snapshot.files` and
`snapshot.bytes` describe what would move. Two optional lists are leads for you to
read, never clearance:

- `packaging_exclusions`: the candidate's name appears inside
  `shutil.copytree(..., ignore=shutil.ignore_patterns(...))` in a Python file. Only
  that argument is set aside. A read elsewhere in the same file still blocks.
- `document_mentions`: an isolated backticked name in a Markdown table, or a quoted
  entry in Python distribution metadata, that does not resolve to the candidate.

The comparison covers file contents and executable bits. It does not establish equal
ownership, ACLs, extended attributes or purpose.

## Tagged caches

```sh
python3 -I -B "$AW" tidy path/to/cache
```

Without `--against`, the directory must carry a valid `CACHEDIR.TAG` signature. The
shortcut refuses a cache that contains a document (`.md`, `.mdx`, `.rst`, `.org`,
`.txt`, `.rtf`, `.doc`, `.docx`, `.odt`, `.pages`, `.pdf`) or a file whose recorded
origin is not a cache. Verify such a tree with `--against` or leave it. Before
applying, confirm with the user that the cache can be rebuilt, including offline. A
cache marker or an ignore rule does not make a directory disposable.

## Apply

```sh
python3 -I -B "$AW" tidy CANDIDATE --against KEEPER --apply TOKEN
```

Apply repeats the whole review and compares it with the token. Any change since the
preview is refused. A receipt is written first, then the original is moved with an
exclusive same-volume rename into the private store. If a check after the move fails,
Afterwork tries to move the original back without overwriting a newer file.

```json
{"state": "parked", "path": "test-export", "undo": "73ecc76641927ab3ad0c", "receipt": "/…/tidy/73ecc76641927ab3ad0c/receipt.json"}
```

Give the user the `undo` key. Then run the project's normal checks.

## Recovery

```sh
python3 -I -B "$AW" tidy --parked   # undo keys for this project
python3 -I -B "$AW" undo KEY
```

`undo` restores to the original path when the project directory is unchanged, the path
is free and its parent exists. It never overwrites. A changed original or a replaced
project stops automatic recovery. After an interrupted command, read `tidy --parked`,
then inspect `tidy/KEY/original` and `receipt.json` in the store before anything else.

Parked originals never expire. `gc` does not remove them. There is no permanent delete
in this workflow.

## Limits

- 60,000 entries, 4 GiB of candidate content, 128 MiB of reference text and 16 MiB per
  text file. Past a limit, the command stops and leaves everything in place.
- The private store defaults to `~/Library/Application Support/Afterwork` on macOS and
  `~/.local/share/Afterwork` on Linux. It must be on the same volume as the project.
  For another volume, put `--home /private/dir/on/that/volume` before the command,
  including `undo`, or set `AFTERWORK_HOME` for the session. Keep it outside the
  project.
- Reference checks find symlinks and common literal paths, including short sums of
  Python string literals and prefixes such as `$ROOT/assets/.cache/index`. They cannot
  resolve arbitrary expressions or know the runtime environment.

## Messages

Stderr lines start with `Afterwork ·`. Several append `· file:line` or a file name.

| Message | Meaning | What to do |
| --- | --- | --- |
| `仍有同名引用，请核对` | A project file still refers to the candidate. | Report the file and line. Leave the candidate. |
| `保留件里缺少` | The candidate has an entry the keeper lacks. | Open it read-only and tell the user what it is. It may be the only copy. |
| `无法匹配 … 内容或执行位不同` | An entry differs from the keeper in content or executable bit. | Report the entry. The copy is not a duplicate. |
| `包含链接或特殊文件` | The candidate holds a symlink, hard link or special file. | Leave it. Only a tagged cache may contain symlinks. |
| `链接仍指向所选路径` | A symlink elsewhere in the project points into the candidate. | Report the link. Leave the candidate. |
| `缓存内有其他用途或标记已失效` | A cache file is labelled for another role, or its label is stale. | Keep it or verify with a keeper. |
| `Git 已跟踪所选文件或其中部分内容` | Git tracks the candidate. | Leave it. Tracked paths are changed through Git. |
| `请从所属 Git 仓库根目录检查引用` | The project root is inside a larger repository. | Rerun from the repository root. |
| `请提供 --against 保留件` | A keeper is required. | Name the copy that stays. |
| `没有有效缓存标记，请提供 --against 保留件` | No valid `CACHEDIR.TAG`. | Verify against a keeper or leave it. |
| `缓存中有疑似文稿 … 请保留或用 --against 核对副本` | The cache holds a document. | Keep it or verify with a keeper. |
| `预演已变化，请重新核对` | The token is stale. | Preview again and show the new result. |
| `检查期间原件变动` / `文件变动，请重试` | Something wrote to the project during the check. | Wait for writers to finish, then retry. |
| `恢复区与所选路径不在同一卷` | Store and project are on different volumes. | Use `--home` on the project's volume. |
| `原位置已占用，未覆盖` | The original path is occupied. | Move the new item aside with the user's consent, then `undo`. |
| `暂存原件已变化，未自动恢复` | The parked copy no longer matches its receipt. | Stop. Show the user the store path and receipt. |
| `条目过多` / `所选内容过大` | A limit was reached. | Choose a smaller candidate. |
