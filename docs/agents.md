# 让助手自己收拾中间文件

通过 `run` 或 `resume` 启动时，项目会自动做一次[开工前后对比](changes.md)，即使助手没有登记文件也能看见路径变化。也可以单独选择项目级 [Codex 钩子](changes.md#codex)。

在项目目录里启动平时用的命令。工作目录不变，Afterwork 为这次任务单独设置临时目录。下例使用单文件程序 `afterwork`。用源码包时，把它换成包内 `aw` 的绝对路径。

```sh
afterwork run -- pi
afterwork run -- claude
afterwork run -- codex
afterwork run -- gemini
```

只有单独启动 `pi` 或 `claude` 时才尝试追加一段收工约定。可执行文件可以带路径，名字必须完全一致。带参数、初始问题、子命令或包装器的调用一律原样转交。想明确禁用追加，可用 `afterwork run --plain -- claude`，临时目录照常生效。旧版本或同名的其他程序也请用 `--plain`。

| 工具 | 本次启动做什么 |
| --- | --- |
| [Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/cli.md#prompt-and-display-options) | 用 `--append-system-prompt`。Pi 的[加载逻辑](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/src/core/resource-loader.ts)会在收到这个参数时跳过自动发现的追加指令。只要当前项目的 `.pi/APPEND_SYSTEM.md` 或 [Pi 配置目录](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/configuration.md)中的 `APPEND_SYSTEM.md` 已存在，就保留原命令。只查文件是否存在，不读正文。位置或权限不确定时也保留原命令。 |
| [Claude Code](https://code.claude.com/docs/en/cli-reference#system-prompt-flags) | 用 `--append-system-prompt`。[更新记录](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md#1051)从 1.0.51 起支持交互启动时追加。Claude 可能在恢复会话时重用首轮系统提示，因此约定只引用环境变量名，要求变量在当前环境中有效。 |
| [Codex CLI](https://developers.openai.com/codex/cli/reference/) | 原命令。`-c` 会覆盖配置里已有的同名值，所以不设置 [`developer_instructions`](https://developers.openai.com/codex/config-reference/)。 |
| [Gemini CLI](https://geminicli.com/docs/cli/system-prompt/) | 原命令。`GEMINI_SYSTEM_MD` 会整体替换系统指令，收工不设置它。 |

通用模式下，遵守 `TMPDIR` 的工具可以直接受益。想让助手主动登记中间文件，也可把下面这句话和任务一起交给它。

> 照常改项目。只在当前环境提供收工变量时操作，临时脚本用 `"$AFTERWORK_BIN" scratch probe.py < 内容源`，旧稿用 `"$AFTERWORK_BIN" draft old.svg < 内容源`，单独交付的成品用 `"$AFTERWORK_BIN" deliver final.svg < 内容源`。按实际内容换文件名。保留原始材料和长期依赖，交付前检查成品脱离临时目录后还能用。

## 下一次接手

用 `"$AFTERWORK_BIN" recall` 获取范围，按任务选择 `"$AFTERWORK_BIN" handoff 乘客海报 夜班调度`。只有确实收到评语后，才把原话通过标准输入传给 `"$AFTERWORK_BIN" note 乘客海报 try --job "$AFTERWORK_ID" --file drafts/试样.txt --quote -`。该稿需要已经登记，尚未收工。参阅[手记使用说明](notebook.md)。

## 三种文件怎么放

下例在 **助手启动的同一个任务环境** 中执行。三个命令都从标准输入读取内容。先写个临时脚本，把两版结果分开保存。

```sh
"$AFTERWORK_BIN" scratch label.py <<'PY'
import sys
print("末班船 " + sys.argv[1])
PY
python3 "$AFTERWORK_TMP/label.py" 20:30 | "$AFTERWORK_BIN" draft earlier.txt
python3 "$AFTERWORK_TMP/label.py" 21:00 | "$AFTERWORK_BIN" deliver timetable.txt
```

- `AFTERWORK_TMP` 与 `TMPDIR` 指向本次临时目录。`scratch` 独占创建并登记临时文件。收工后，这些文件移出工作区，压缩进可取回的独立回收包 `recycle.zip`。
- `AFTERWORK_DRAFTS` 放给人回看的旧稿和对照。`draft` 写入的稿件在收工时进入长期档案 `archive.zip`。旧地图的航线用作船尾白浪，想看最初的构图还能取回地图。
- `AFTERWORK_OUT` 放单独交付的成品。`deliver` 写入的文件原样留在 `out/`。已有项目里的源代码照常在原处改。成品仍要带齐用到的素材。

未登记的文件、登记后改过的文件都留在原处。回收包不会自动清空，之后可由你另行按期限清理。想核验或取回上例中的文件，用 `run` 打印的任务编号替换下方的「任务编号」。`verify` 自动核验两种包，`restore` 按相对路径选包，目标填一个尚不存在的新文件名。

```sh
afterwork verify 任务编号
afterwork restore 任务编号 tmp/label.py --to ./取回的脚本.py
afterwork restore 任务编号 drafts/earlier.txt --to ./先前时刻表.txt
```

用 `run` 启动时，Afterwork 不安装技能、不改助手配置、不读取聊天记录。追加的约定随启动参数传给助手，助手可能把它发送给模型或记入自己的会话。临时目录不限制进程访问其他文件。助手可能忽略约定、过滤环境变量或重设 `TMPDIR`。遇到权限限制时，沿用原有权限。
