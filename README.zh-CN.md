# 收工 · Afterwork

[English](README.md) · [现有手记](docs/library.md) · [项目评语](docs/notebook.md) · [文件恢复](docs/use.md) · [接入助手](docs/agents.md)

**AI 干完活，把能核实的副本收起来，给下一位留个能用的项目。**

为了验收，助手把发布包解压了两次。看着一模一样，可其中一份多了张手写评语，启动脚本还在读另一份里的图。哪份能收走？先让 Afterwork 把差异找出来。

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

省略 `--against` 时，只接受有有效 `CACHEDIR.TAG` 的目录。标记不能保证离线时还能重建。程序也可能漏掉动态路径、二进制内容或项目外的引用。先确认用途，拿不准就留下。详见[检查范围与恢复条件](docs/cli.md#existing-projects)。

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
