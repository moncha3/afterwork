<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <img src="docs/assets/banner-light.svg" alt="Afterwork 收工：AI 干完活，核对过的副本才收起来，随时能撤销，从不删除。" width="100%">
  </picture>
</p>

# 收工 · Afterwork

[English](README.md) · [安装技能](#装进助手) · [现有手记](docs/library.md) · [项目评语](docs/notebook.md) · [文件恢复](docs/use.md) · [接入助手](docs/agents.md)

**AI 干完活，把能核实的副本收起来，给下一位留个能用的项目。**

## 装进助手

```sh
npx skills add moncha3/afterwork
```

[skills 命令行](https://skills.sh)会把技能装进 Claude Code、Codex、Cursor、Gemini CLI 等支持 [Agent Skills](https://agentskills.io) 格式的助手。装好以后对助手说一句「收工」。它先只读扫描，列出内容重复的文件和带缓存标记的目录，问你留哪一份。逐个文件核对、查过引用之后，才把通过的那份收进私有区，并把撤销编号交给你。整套流程不删除文件。

- **Claude Code 插件。** 依次输入 `/plugin marketplace add moncha3/afterwork` 和 `/plugin install afterwork@afterwork`。
- **手动安装。** 把仓库里的 `skills/afterwork` 整个目录复制到助手的技能目录，例如 `~/.claude/skills/afterwork` 或 `~/.codex/skills/afterwork`。
- **只用命令行。** 克隆仓库后直接运行 `./aw`，下文每一节都可以照着试。

技能自带主程序，只需要 Python 3.9 及以上，不联网、不调用模型。助手照着[技能说明](skills/afterwork/SKILL.md)和[保证与盲区](skills/afterwork/references/safety.md)做事，这两份目前是英文。

为了验收，助手把发布包解压了两次。看着一模一样，可其中一份多了张手写评语，启动脚本还在读另一份里的图。哪份能收走？先让 Afterwork 把差异找出来。

## 开工前后自动对比

在源码目录运行 `python3 -B examples/changes.py`。普通脚本会改名一张图、修改一份评语、留下一个临时文件。整个过程不用它主动登记。对比结果不会触发删除。

平时有两种用法，选一种就够了。

- **跟随程序。** 在自己的项目目录中，用 `/实际路径/aw run --plain -- codex` 启动 Codex CLI，也可以换成其他命令。退出时自动对比，失败也会记录。想看上一次的变化，用 `/实际路径/aw changes`。本次不想对比，在 `--` 前加 `--no-changes`。
- **跟随 Codex 的每一轮。** 在目标项目根目录运行 `/实际路径/aw codex-hooks` 预览配置，添上 `--install` 才会新建 `.codex/hooks.json`，已有配置不会被覆盖。只在可信项目使用。按 [Codex 的要求](https://learn.chatgpt.com/docs/hooks)先信任项目，再在 Codex CLI 的 `/hooks` 中审核三个钩子。通过后，发消息时记录起点，结束或中断时对比。正常使用时无需在对话里提醒 AI。

对比只查看文件名和文件属性。记录保存在项目外的本机私有目录，未加密。项目钩子会收到包括消息在内的事件输入，程序只使用事件标识和工作目录等字段，不保存提示词或回复。没有常驻进程。多人同时工作时，看到的是这段时间内的项目变化，无法据此认定是谁写的。详见[范围、限制与退出方法](docs/changes.md)。

## 先试一次收工

macOS 或 Linux，Python 3.9 及以上。只用标准库，在本机运行，无需接入模型。在源码目录执行下面的样例。

```sh
python3 -B examples/tidy.py
```

样例会建一个临时项目。预演后添进来的隐藏评语，能让旧的整理命令停下。接着看一份打包脚本，第 2 行写着跳过验收目录，第 3 行却还在读里面的文件。Afterwork 会指出第 3 行，整个检查过程都不用运行项目脚本。样例最后会演示重新核对、暂存和恢复。

在自己的项目根目录里，用实际的 `aw` 路径执行下面的命令。前两行都只读。

```sh
AW=/path/to/afterwork/aw
"$AW" tidy
"$AW" tidy test-export --against delivery
```

1. 扫描列出内容重复的文件和带缓存标记的目录，默认最多显示前 12 组重复项。`--all` 可展开全部。哪份该留由你指定。
2. 第二条命令逐个核对 `test-export` 里的文件在 `delivery` 下有没有对应版本。相对路径、内容摘要、执行位都要对上。多出一份隐藏文件、Git 已跟踪或查到引用，都会停下。
3. 确认以后，在同一条预演命令末尾加 `--apply TOKEN`，把 TOKEN 换成刚才返回的 `token`。原件会移到同一卷的私有目录。接着跑一次平常的构建或打开成品。
4. `"$AW" tidy --parked` 查看本项目已收起的原件。`"$AW" undo KEY` 用回执中的 `undo` 编号恢复，遇到同名新文件会停下。暂存保留全部原件，仍然占用磁盘空间。

预演中的 `packaging_exclusions` 列出识别出的 Python 打包排除项，`document_mentions` 列出文档中同名但没有指向候选路径的条目。每类最多显示五处。两者都只是供你核对的线索。

省略 `--against` 时，只接受有有效 `CACHEDIR.TAG` 的目录。即使带了标记，目录中出现 Markdown、TXT、PDF 等常见文稿时也会停下，需另用 `--against` 核实副本。这是按扩展名做的保守检查，自动生成的文本也可能被拦下，其他格式的手写材料可能漏掉。标记不能保证离线时还能重建。程序也可能漏掉动态路径、二进制内容或项目外的引用。先确认用途，拿不准就留下。详见[检查范围与恢复条件](docs/cli.md#existing-projects)。

## 说「收工」才一起看疑点

同一段对话可以收工多次。接入并信任项目级 Codex 钩子后，改稿、验收、讨论「收工」都不会附加提醒。单独发「收工」「收工啦！」或「今天先收工吧」时，如果本阶段有待判断项，就把类型、数量和少量大小信息附在你这次消息里。文件名留在本机。Afterwork 不额外请求模型，不把助手的回复当作操作指令。

正常结束回复后，用 `aw review` 查看本项目最近完成的清单。中断保留阶段，继续工作时重新记录新增文件。默认只列清单，全部原件留在原位。预先明确指定的单个新缓存目录可选用[可撤销暂存](docs/stages.md#optional-reversible-cache-move)。单独使用 `run` 不会识别对话里的「收工」。

在源码目录运行 `python3 -B examples/stages.py --interactive`，用临时工程试一遍。输入 1 增加试音，输入 2 模拟中断，直接回车退出。实验不接模型。

## 只查一个文件的来历

在普通项目里可直接使用下面两条命令。第一条跟随程序运行，不用改项目代码。第二条按需查询，平时可以不调用。

```sh
AW=/path/to/afterwork/aw
"$AW" run --quiet -- your-command
"$AW" origin relative/path/to/file
```

- `declared` 表示生成工具在写完文件后留下了用途和批次等标记。生成工具可选用单文件 [producer.py](afterwork/producer.py)，无需调用模型。
- `observed` 表示文件在任务期间出现，同期的其他程序也可能是作者。小项目运行中约每 650 毫秒检查一次目录变化，退出时再核对。较大项目和 Codex 钩子仅做前后对比。
- `stale` 表示旧标记已失效，`unknown` 表示没有可靠线索。以上任何状态都不能自动授权清理。

静默模式不追加助手提示词，成功时不打印收工摘要。子程序自己的输出照常保留。来源标记是文件扩展属性，随文件分享时可能被一并带走。设置 `AFTERWORK_NO_ORIGIN=1` 可停用新标记和观察索引。用 `python3 -B examples/origin.py` 本机试跑，详见[文件来源与限制](docs/origin.md)。

## 反例可以只留一句话

在项目根目录执行下面的命令。第一条评语不带文件，因此不会创建原稿副本。

```sh
printf '%s' '最后一个音落下就收，别再空等两秒。' | "$AW" note 收尾 avoid --quote -
"$AW" handoff 收尾
```

交接会带上原话，原稿字节数为零。即使以前已保存过反例快照，常规调阅也会省去原稿。在同一本手记里给仍被否决的内容换个文件名，程序会按相同的 SHA-256 识别它。详见[只交接评语](docs/notebook.md)。

Markdown 查阅默认跳过 archive、旧作区、废稿等[归档目录](docs/library.md#archive-folders)。这只约束 Afterwork 自己的查阅渠道。能直接操作磁盘的助手仍可自行读取留存的文件。

## 已经在用手记的项目

进入源码目录执行下面三行，最后打开「渡口交接」里的 index.html。示例资料为虚构。

```sh
./aw library --project examples/studio --find countdown
./aw library --project examples/studio --to 渡口交接 --open
./aw library --verify 渡口交接
```

网页版右上角可切换语言。把整个目录复制到别处，原文和配图仍然在 files/ 里。用新路径再执行最后一行，检查已登记的文件和阅读页有没有改变。

- **本来就有 Markdown 手记。** 选一页入口，程序顺着正文中的本地链接找到相关文章和配图。平时照常修改原稿，按需再导出。查资料的助手也能通过 `library --mcp` 只读查询。见[链接范围与限制](docs/library.md)。
- **想开始记录取舍。** 用 `./aw sample --open` 看两次任务留下的 [手记](docs/notebook.md)。先区分采用、反例、允许试做和借用局部。可以翻[目录和原件](docs/shelf.md)，也可以直接工作。单纯调阅不会自动写成偏好。
- **要给工作目录收尾。** 用 `./aw demo --open` 看一份后来加了两只鸥的临时看样怎样被保留。也可以用 [MCP 任务工具](docs/mcp.md) 写入和收工。这是另一种服务，和只读查阅分开。

Mac 上也可双击「打开收工.command」，用菜单 1 或 4 试离线样例。主程序为 Python 标准库实现。用 `python3 -B tools/build.py ./afterwork.pyz` 可生成能单独带走的命令，仍需 Python。

## 独立任务的自动收尾

通过 `run` 启动的任务只处理助手通过工具新建、登记且复核后未变的文件。临时中间文件进入独立回收包，对照稿单独长期存档，交付物留在 out/。未登记、被改动或来源不明的材料原地保留。这种自动收尾不会触碰项目内的现有文件。已有副本需要单独运行 `tidy`，两个 MCP 服务都不能执行这一步。静态检查不能识别所有运行时依赖。清空旧回收包需另行显式操作，详见[命令和恢复](docs/use.md)。

手记和 HTML 可能包含旧稿、评语与图片，不加密。接入的 AI 客户端可能把工具结果发给模型提供方。公开反馈时请只使用虚构样例。

[参与维护](CONTRIBUTING.md) · [复现一次误分](docs/checks.md) · [MIT](LICENSE)
