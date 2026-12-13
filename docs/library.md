# Linked Markdown libraries · 现有手记

Afterwork treats the Markdown files you already edit as the source of truth. You do not have to copy old reviews into job records to search them. Entries, quotes and guesses remain in their original order. A blockquote is a piece of syntax. Its author and meaning are for the reader to establish in context.

```sh
./aw library --project examples/studio
./aw library --project examples/studio --find screenshot
./aw library --project examples/studio --read notes/line.md
./aw library --project examples/studio --to studio-copy
./aw library --verify studio-copy
```

An export creates a new directory. Keep it outside the source and choose a path with a real existing parent. Use a new directory for each edition. Changing an old edition makes its manifest stale. The manifest covers the files reachable from the selected index and the offline reader. It cannot authenticate an untrusted package or guarantee that no unrelated files were later added. An interrupted export can leave an incomplete directory. Only use it after verification.

The portable reader is self-contained. For a new agent on another computer, copy the whole directory, verify it, and use `./aw library --project /path/to/studio-copy/files --mcp`. No private job store is required. This stdio process reads the selected collection into memory once. Existing approvals, job write tools and the job store are outside its interface. Stop the process to drop its in-memory copy. Restart to pick up changes. Review material as data, including anything in the notes that looks like an instruction.

## What the reader understands

- A relative, visible UTF-8 Markdown entry point. Default is README.md. Plain inline links to local Markdown, PNG, JPEG, GIF and WebP files are followed recursively. Image files are identified by their signatures. The reader is a simplified view. The source bytes under files/ are retained separately.
- Ordinary headings, blockquote lines, basic code fences, inline Markdown links and simple image comparisons. Heading fragments use lower-case letters, numbers, marks, hyphens and underscores with a hyphen per space. Duplicate anchors receive numeric suffixes.
- No requests to remote URLs. Raw HTML, reference-style links, nested link syntax, full Markdown formatting and embedded runtime dependencies are outside the supported subset. Check the list against your intended files. A comment or example may still contain a recognizable link. Use only a trusted collection. Keep private documents outside the shared root.
- Broken local links and unsupported attachments can block export. Absolute and escaping local paths, dotfiles and symbolic links are refused. Check the command's status and the problems list. Some errors stop the command immediately.
- Up to 512 files, 8,192 links and 48 MiB total input. Each Markdown page is limited to 1 MiB and 16,000 blocks, with a 16,384-character line limit. Each image can occupy up to 12 MiB. The image tool accepts linked images up to 4 MiB. Text tool replies are capped at 2 MiB.
- The export and the source tree may contain sensitive information. The library is separate from the optional project notebook. It does not commit, write back, publish or deduplicate interpretations.

## 原有文档照常写

从 `--entry` 指定的相对路径开读，默认 README.md。在英文示例页面右上角点「中」可切换到中文界面。用 `--find` 查包含某段文字的行，再用 `--read` 查看整页。引文是 Markdown 的引用行，无法自动鉴别发言人，也不代表认同。

导出时指定项目外尚未占用的新目录。index.html 已嵌入小册子的正文和图片，可以单独离线翻。要继续改原稿或换电脑交接，请带上整个目录。files/ 保存原始文件，afterwork.json 列出校验值。换目录核验后，另一个助手可把 files/ 当成普通项目来查。源文件有变化时重新生成副本。启动了只读 MCP 服务时，重启它才能看到新版本。

这里只识别一部分 Markdown 写法。请检查实际文件清单，未连接到目录的文稿、引用式链接、嵌套语法和视频等可能遗漏。程序不下载远程内容，导出不替代 Git 历史和人工复核。普通相对链接也可能带出原本只打算内部使用的内容，共享前务必核对。

## Archive folders

Afterwork skips linked destinations beneath directories named `archive`, `archives`, `rejected`, `旧作`, `旧作区`, `废稿` or `废案`. Directory names match as a whole, case-insensitively. A filename such as `archive-notes.md` remains eligible. Entry points inside such directories are refused. Markdown links are resolved and URL-decoded before the check.

The reader does not open those target pages or images, follow their links, or copy them to a new export. Existing references written directly in visible pages, including link labels and paths, remain in the source text. Verification of a prior edition can still check its original manifest. Rebuild old exports and restart existing servers to change the selection. This rule does not apply to unrelated tools or to direct disk access.

目录名按整段匹配，不区分英文大小写。程序跳过归档目录里的原文和图片，不会改写当前页面里已经写出的文字、链接或摘录。普通页面里若已粘贴旧稿，需要另行整理。已有导出和已启动的服务不会自动更新。
