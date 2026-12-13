# Where did this file come from?

Start in a trusted local project. Use the wrapper for any command. There is no project setup for these observations.

```sh
AW=/absolute/path/to/afterwork/aw
"$AW" run --quiet -- your-command
"$AW" origin relative/path/to/output
```

`--quiet` skips agent prompt adaptation and suppresses routine Afterwork output on success. The child's output, exit status and error reports still matter. No request is sent to a model. Only ask for a file if you need its provenance. To see both kinds of evidence in a disposable directory, run `python3 -B examples/origin.py` from a checkout.

| State | Meaning |
| --- | --- |
| `declared` | A producer recorded a tool, action and role after writing the file. The metadata still matches. |
| `observed` | A new path appeared during a wrapped command or a paired Codex turn. Another writer may have created it. |
| `stale` | The metadata has changed. Ignore the previous attribution. |
| `unknown` | No usable record was found. Leave ownership open. |

`at` is Unix time in seconds when the hint was recorded. `during` names a wrapped executable when available. `batch` is an optional producer identifier. A declaration takes precedence over an observation. Supply `--project DIR` to look up an observation from another directory. Include the same global `--home` if you used a custom store.

## Ordinary programs

A wrapped command starts with the normal [project comparison](changes.md). For projects with at most 2,048 observed files and 128 visited directories, a temporary thread checks directory modification times every 650 ms while the command is running. A change triggers a bounded metadata scan. Short commands and larger projects use the final comparison. Incomplete scans stop live sampling. Brief events may be missed. No sampler runs between tasks. Codex hooks only compare at the boundaries of a turn.

A private, per-project `seen.json` index retains up to 512 recent observations. It uses hashes of relative paths and metadata, a timestamp, sample phase and a restricted tool label. No command arguments or file bodies are stored there. The separate change report and job receipts may include paths. The index is local, unencrypted and best effort. A busy lock or unsupported filesystem can lose a sample. Use `--no-changes` to disable comparison and sampling on a run. No ordinary project files are modified by sampling.

## Producers that know more

The optional [producer helper](../afterwork/producer.py) is a single Python 3.9+ standard-library module. It also works when copied into an application. After closing a new file you created, call it once.

```python
from afterwork.producer import mark

mark(output, "printer", "render", "preview", batch="0de1")
```

Call it at the point where the program publishes a finished file. Never mark an input, a user file or an existing cache hit. Roles are `source`, `asset`, `project`, `cache`, `preview`, `export`, `review` and `receipt`. Labels are short lowercase identifiers. The optional batch is up to 32 lowercase hexadecimal characters. Use random IDs and generic labels, never personal data.

The helper stores a small `user.afterwork.origin` extended attribute with the supplied identifiers, recording time and a fingerprint of device, inode, size and modification time. It changes filesystem metadata, including change time, without rewriting the data stream. Copies may lose the attribute or retain the labels. Treat it as potentially visible to recipients. The helper returns false on unsupported storage. Set `AFTERWORK_NO_ORIGIN=1` for a process to disable new tags and the observation index. This does not strip existing metadata or turn off ordinary comparison reports.

A hint is not an authenticated signature or a content hash. It can be forged. A rename can preserve a declaration. Metadata-preserving edits can escape detection. Roles never grant permission to move, archive or delete files. A non-cache role or stale declaration inside a tagged cache blocks the cache shortcut. Explicit keeper verification and ordinary job ownership checks remain separate.
