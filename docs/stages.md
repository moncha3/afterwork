# Close a stage and keep the conversation

A stage can span several Codex turns. It starts when a paired turn adds a file and ends on a matching, explicit close. A subsequent edit starts a fresh stage in the same conversation. No extra model call is made by Afterwork.

## Try it locally

```sh
python3 -B examples/stages.py
python3 -B examples/stages.py --interactive
```

The demo sends simulated lifecycle events through the real command handlers. It needs no sign-in, network or permission to run hooks in a host. Both the project and store are disposable. The interactive demo accepts a test phrase, `1` to create another audio sample, `2` to interrupt a close, or an empty line to exit. It does not send your input to a model.

## Using it in Codex

Use [project-level Codex hooks](changes.md#codex) from a stable installation. Review and trust the project and the new handlers using the [Codex hooks instructions](https://learn.chatgpt.com/docs/hooks). If using an older installation, compare its command paths with the new `codex-hooks` preview. Generating JSON or running the plain wrapper alone cannot read chat messages.

Send a standalone message such as `收工`, `收工啦！`, `今天先收工吧` or `afterwork close`. A discussion, a question, a quoted phrase or a longer request is left alone. Matching is deliberately narrow. Read [the signal and state transitions](../afterwork/stages.py) and [the executable tests](../tests/test_stages.py).

1. Ordinary starts, stops and interruptions add no model context. The project comparison counts only observed changes. An interruption preserves the stage. Files created between turns are outside that comparison.
2. On a close, `UserPromptSubmit` can add a short summary to that existing request. It includes categories, counts and up to three approximate sizes. No file names, file bodies or raw commands are placed in developer context. A clean stage needs no summary. Incomplete checks are flagged.
3. Afterwork never asks Codex to continue the turn. The model may ask the user about unresolved items in its ordinary response. It can still choose to run tools. No reply text is parsed as an action.
4. A matching `Stop` closes the stage. New files created during the closing turn belong to the next stage. An interrupted close or a concurrent turn invalidating the review leaves it open. Use `aw review --project DIR` to see the project's most recently closed review, including relative paths and any undo key. Check its time and ID. Empty requests do not replace that review.

## What stays in place

The default workflow **never moves project files**. The notice is for review. Existing, edited, missing, moved, multiply linked or excluded paths, known deliverables, sources and project files are not cleanup candidates. The local list focuses on unchanged new unmarked files, previews and review materials. A filename alone cannot tell who made a file or whether the project needs it. Overlapping tasks can see other writers.

The comparison has [scan limits](changes.md#what-is-measured). Each project can retain up to 32 recent session records. Each holds up to 256 active paths with metadata and its last closed review. These records are private, unencrypted and stored outside the project. Session keys are hashed. Old records expire after 30 days of inactivity and are swept on later stage writes. Interrupted pending turns expire after 24 hours. The hooks receive event JSON and check the user message in memory. No prompts, replies, transcripts or source bodies are saved. This is a review list, not a backup.

## Optional reversible cache move

If you have a dedicated regenerable cache, inspect this configuration instead of the defaults before installing it.

```sh
"$AW" codex-hooks --project /path/to/project --park-cache .cache/workbench-video
```

Adding `--install` creates a fresh hooks file only. Trusting this configuration enables a reversible move for **one specified relative path** on close. A chat message cannot choose or change that path. Use this only in trusted, quiet projects where you have verified regeneration.

- The directory must be observed as newly created in the stage, with a valid CACHEDIR.TAG and at least one cache file. Every member must be a newly observed unchanged regular file. Only the marker may lack a producer declaration with the cache role.
- Existing directories, other files, links, nested directories, incomplete stages, Git-tracked files, incoming references or changed evidence veto the move. The existing [tidy checks](cli.md#existing-projects) run before the reply and are revalidated after it. They can miss runtime dependencies. This option can read file contents and take longer than ordinary metadata checks.
- The matching stop can park that one directory in the private store. To recover it use `aw tidy --parked` and `aw undo KEY`. A new path is never overwritten. No automatic purge, trash operation or permanent deletion is performed. A failure or interruption can leave a receipt, so check the store before retrying.
