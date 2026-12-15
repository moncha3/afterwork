# Where a file came from

Contents: [Look up](#look-up) · [How observations are made](#how-observations-are-made) ·
[Programs that declare their output](#programs-that-declare-their-output) · [Limits](#limits)

## Look up

```sh
python3 -I -B "$AW" origin relative/path/to/file
```

```json
{"state":"observed","phase":"run","at":1797319522,"during":"sh"}
{"state":"declared","tool":"printer","action":"print","role":"preview","at":1797319502}
{"state":"unknown"}
```

| Field | Meaning |
| --- | --- |
| `state` | `declared`, `observed`, `stale` or `unknown`. A declaration takes precedence. |
| `at` | Unix time in seconds when the hint was recorded. |
| `during` | The wrapped executable, when known. |
| `tool`, `action`, `role`, `batch` | Labels supplied by the producing program. |

Pass `--project DIR` to look up a file from another directory. If a custom store was
used for the run, repeat the same `--home` before `origin`.

Ask only when the answer changes a decision. An `unknown` result is normal for files
that existed before Afterwork was used.

## How observations are made

A path is `observed` when it first appears during `run`. For projects with at most
2,048 observed files and 128 visited directories, a temporary thread checks directory
modification times every 650 ms while the command runs. Larger projects and short
commands rely on the comparison at exit. Nothing watches the filesystem between runs.

The private index keeps up to 512 recent observations per project as hashes of the
relative path and metadata, a timestamp, a phase and a restricted tool label. It holds
no command arguments and no file contents.

## Programs that declare their output

A program that writes its own files can label them. The helper is one standard-library
module, `afterwork/producer.py` in the source repository, and can be copied into an
application.

```python
from afterwork.producer import mark

mark(output, "printer", "render", "preview", batch="0de1")
```

Call it once, after closing a file the program itself just created. Never mark an
input, a user's file or an existing cache hit. Roles are `source`, `asset`, `project`,
`cache`, `preview`, `export`, `review` and `receipt`. Use short lowercase labels and
random batch identifiers, never personal data.

The label is stored in the `user.afterwork.origin` extended attribute with a
fingerprint of device, inode, size and modification time. Writing it changes the
file's metadata, not its contents. `mark` returns false on storage without extended
attributes. Set `AFTERWORK_NO_ORIGIN=1` to disable new labels and the observation
index for a process.

## Limits

A hint is not a signature and can be forged. A rename keeps a declaration. An edit
that preserves metadata can escape detection. Copies may drop the attribute or carry
it to a recipient. Roles never grant permission to move, archive or delete a file. In
a tagged cache, a file with a non-cache role or a stale declaration blocks the cache
shortcut.
