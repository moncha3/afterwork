# 收工 · Afterwork

[English](README.md) · [现有手记](docs/library.md) · [项目评语](docs/notebook.md) · [文件恢复](docs/use.md) · [接入助手](docs/agents.md)

让下一位助手接得上手，也找得到当时那一版。

一张乘客会截图的船期表，不能写「还有八分钟开船」。值班室里的实时屏幕却正需要倒计时。旧地图整张落选，航线的一段弯成了船尾的白浪。怎样留下这些决定和它们的来历，同时收拾好测量、导出时产生的临时文件？

## 先试一个真实的交接过程

装有 Python 3.9 以上的 macOS 或 Linux 即可。无需账号和网络。进入源码目录执行下面三行，最后打开「渡口交接」里的 index.html。示例资料为虚构。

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

## 哪些东西会离开工作区

只处理助手通过工具新建、登记且复核后未变的文件。临时中间文件进入独立回收包，对照稿单独长期存档，交付物留在 out/。未登记、被改动或来源不明的材料原地保留。项目内现有文件不参与清理。静态检查不能识别所有运行时依赖。清空旧回收包需另行显式操作，详见[命令和恢复](docs/use.md)。

手记和 HTML 可能包含旧稿、评语与图片，不加密。接入的 AI 客户端可能把工具结果发给模型提供方。公开反馈时请只使用虚构样例。

[参与维护](CONTRIBUTING.md) · [复现一次误分](docs/checks.md) · [MIT](LICENSE)
