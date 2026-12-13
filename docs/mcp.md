# 在支持本地 MCP 的助手里用收工

只希望查现有 Markdown 和插图时，用[只读资料库](library.md)的 `library --mcp`。以下是能开工、写入和收工的任务服务。

本地 stdio 服务默认提供四个工具。项目由你在启动参数里指定。收工默认不注册服务、不自动启动，也不监听网络端口。

## 接入一份项目

在客户端的本地 MCP 设置里填写可执行文件的绝对路径，参数依次为 `mcp`、`--project`、项目的绝对路径。如果客户端接受 JSON 形式的单个服务配置，可参考下例。使用源码包时，命令填包内 `aw` 的绝对路径。

```json
{
  "command": "/工具目录/afterwork",
  "args": ["mcp", "--project", "/作品目录/末班船"]
}
```

客户端负责拉起进程。直接在终端敲 `afterwork mcp --project /作品目录/末班船` 会等待协议消息。只需从命令行启动助手时，可用[临时目录接入](agents.md)。

## 和助手试一次

> 请用 Afterwork 开个任务，给渡口做一张纯文字时刻表。试排版用的说明放临时区，20:30 那版留给我对照，21:00 那版单独交付。先给我看预演，等我确认再收工。

每条连接同时只有一个活动任务。收工后再次开工会得到新的独立空间。助手按顺序调用以下工具，示例给出工具参数。

| 工具 | 参数示例 | 发生什么 |
| --- | --- | --- |
| `afterwork_start` | `{}` | 第一次调用创建任务。收工前再次调用返回同一个任务的位置。 |
| `afterwork_write` | `{"role":"scratch","name":"试排.txt","text":"单行居中"}` | 登记中间文件。 |
| `afterwork_write` | `{"role":"draft","name":"旧时刻表.txt","text":"末班船 20:30","purpose":"时间调整前的版本"}` | 保存可单独取回的对照稿。 |
| `afterwork_write` | `{"role":"deliver","name":"时刻表.txt","text":"末班船 21:00"}` | 保存交付文件。 |
| `afterwork_preview` | `{}` | 列出拟回收、归档、保留的文件和发现的问题，文件不变。 |
| `afterwork_finish` | `{}` | 核对最新预演后执行收工。临时文件移出工作区，压缩进独立回收包 `recycle.zip`。旧稿进入长期档案 `archive.zip`，交付文件原样留在 `out/`。 |

未登记或登记后改过的文件留在原处。回收包不会自动清空，你可以另行按期限清理。要取回文件时，在本机用 `afterwork restore 任务编号 tmp/试排.txt --to ./取回的试排.txt`。命令会按相对路径选择回收包或长期档案。`afterwork verify 任务编号` 可核验两种包。MCP 未提供读档、取回或清空回收包的工具。

预演后再次写入、预演结果改变或存在阻碍时，需要处理后重做预演。工具能检查预演是否有效。是否逐次征得人同意取决于客户端的工具审批设置，建议保留对 `afterwork_finish` 的确认。静态检查会漏掉动态拼出的路径，用户原件、长期素材和运行依赖都不能当作 `scratch`。

关闭连接不会触发收工。断线前记下任务编号，稍后可以用 `afterwork list` 找到任务，再用 `afterwork preview 任务编号` 检查现场。新连接不会接管旧任务。

## 文件和隐私边界

- 写入只接受新文件的相对路径及完整文本。拒绝覆盖、路径穿越、额外参数和含空字符的正文。可选 `purpose` 限单行 240 个字符。
- 这四个工具不提供任意路径读取、删除或命令执行。预演和收工会在本地检查选定项目中的引用。客户端能看到写入的正文、任务路径和检查结果，它可能把这些内容传给模型。
- MCP 只管通过工具创建的任务。它不会替客户端改 `TMPDIR`，也不会接管助手在别处写的文件。

## 给客户端开发者

遵循 [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) 的 UTF-8 JSON-RPC 换行协议。先发送 `initialize`，核对协商版本后发送 `notifications/initialized`。支持 `ping`、`tools/list` 和 `tools/call`。[初始化与版本协商](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)和[工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)以 2025-11-25 为主。每个请求使用新的字符串或整数 ID。

- 2025-11-25 和 2025-06-18 的成功结果同时提供 `structuredContent` 和 JSON 文本。2025-03-26 和 2024-11-05 只返回文本内容。仅 [2025-03-26](https://modelcontextprotocol.io/specification/2025-03-26/basic#batching) 支持批量消息，每批最多 64 条。
- 每行输入含换行最多 1 MiB，每连接每秒最多调用 60 次工具。请求按顺序处理。未知工具或请求结构错误返回 JSON-RPC 错误。参数值、任务条件或执行错误返回 `isError: true`，客户端还应查看预演的 `problems` 和收工的 `state`。
- 本地测试覆盖模拟调度和真实进程的标准输入输出，未连接模型。协议实现限于上述工具和基础消息。


## 同时启用项目手记

只有需要给客户端读写手记时，才在参数末尾加入 `--notes`。这会让客户端能读取指定项目已经记录的历史原话和文本快照；首次连接前，请考虑客户端模型的外发范围。服务不读取其他项目文件来创建手记。

| 附加工具 | 参数示例 | 用途 |
| --- | --- | --- |
| afterwork_browse | `{"query":"雨","limit":20}` | 浏览目录，另可选 offset、history、titles |
| afterwork_fetch | `{"keys":["手记编号"]}` | 一次调取选中的原件和原话，默认不含旧决定，可加 history |
| afterwork_recall | `{}` 或 `{"scope":"乘客海报","history":true}` | 列范围或查该范围的评语，可在开工前读取 |
| afterwork_handoff | `{"scopes":["乘客海报","夜班调度"]}` | 取有效原话、编号和小型原件 |
| afterwork_read | `{"key":"记录编号"}` | 校验快照，查看原话、独立解读和小型文本 |
| afterwork_note | `{"scope":"乘客海报","kind":"try","quote":"试一张再选","file":"drafts/试排.txt"}` | 开工后对这次已登记的文件记评语，完成后需重新预演 |
| afterwork_check | `{"scope":"乘客海报","text":"待审文字"}` | 复查反例的确切原文，查看 matches |

先用 afterwork_write 写一个 draft，保存时采用登记结果中 drafts/ 开头的相对路径。评语必须来自明确反馈，推测放在 reading。其余可选字段有 at、watch 和 replaces。状态、限制和撤回规则见[项目手记](notebook.md)。客户端断开后，重新启动同一项目与任务库的服务仍能读取已记录的内容。新增工具不能恢复任意文件或永久删除档案。

afterwork_note 支持可选的 hint（一句导读）和 via（实际借用的记录编号数组）。启用 --notes 共 11 个工具，未启用还是原来的 4 个。详见[自主调阅](shelf.md)。

### 反例只留评语

在已开工且启用手记的连接中，可以向 `afterwork_note` 传入 `{"scope":"收尾","kind":"avoid","quote":"唱完就收。"}`，无需先写稿或发送文件路径。记录不会保存原件。反例及其他不供参考的记录经单读、批读、交接均会省去原稿。即使请求历史记录，也不会恢复附件。详见[参考范围](cli.md#reference-rules)。
