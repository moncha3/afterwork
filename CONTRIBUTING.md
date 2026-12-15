# Contributing to Afterwork

A useful first contribution is a tiny handoff that failed. Can you reproduce it with a **fictional** folder? Include what the next person needed, what your client actually saw, and which original would have changed the result.

Use macOS or Linux and Python 3.9+. Run these commands from the repository root.

```sh
python3 -B -m unittest discover -s tests
python3 -B examples/replay.py
python3 -B examples/tidy.py
python3 -B tools/build.py ./afterwork.pyz
python3 -I -B ./afterwork.pyz library --project examples/studio --find countdown
```

After changing anything under `afterwork/`, run `python3 -B tools/skill.py --write` to rebuild the program bundled in `skills/afterwork/scripts`. A test fails when the bundle and the source differ. When you change a command's behaviour, update `skills/afterwork/SKILL.md` and its references in the same pull request.

Use a fresh output path for each build. Tests create isolated temporary directories. Avoid running examples against your personal store. For changes to file retirement, include a regression test for interrupted work or a late edit and compare bytes after recovery. For retrieval changes, include an unrelated file that should stay private. For documentation changes, try the exact commands in an empty directory or fresh checkout.

Please describe the failure, the fix, what you tested and what still needs checking. Use small pull requests. Do not attach private reviews, original customer files, local paths, credentials or an entire job store. Follow the [security guidance](SECURITY.md) for a sensitive report.

## 中文

最有帮助的贡献是一份可复现的失败样例。请用虚构材料说明下一位需要什么、实际拿到了什么、漏掉了哪份证据。涉及收工时，请测一次登记后被编辑或异常中断的情况，再逐字节核对恢复结果。涉及取材时，放一份不该带走的无关文件作为对照。提交前运行上面的测试。请不要附上真实会话、私人路径、原始作品或整份任务库。
