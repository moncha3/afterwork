# 命令和恢复

## 普通任务

```sh
afterwork run -- 程序 参数
afterwork run --hold -- 程序 参数
afterwork list
afterwork status 任务编号
afterwork preview 任务编号
afterwork keep 任务编号 tmp/有用的看样.svg
afterwork resume 任务编号 -- 程序 参数
afterwork finish 任务编号
afterwork report 任务编号 --open
```

- `run` 以子进程方式启动程序，标准输入、输出和错误流直通。Afterwork 自己的提示与任务编号在标准错误上。子进程正常退出并通过检查时收工。一个进程算一个任务，长会话内部不会自动分轮。
- `--hold` 把正常结束也停在待处理状态，适合第一次试用。`--plain` 跳过对话提示适配。两个选项都放在 `--` 或 resume 的任务编号之前。继续时指定要执行的程序。恢复的是文件现场，不会自动恢复模型对话、内存或已经停止的进程。
- `keep` 让某份已登记文件留在原处。也可以先处理依赖问题，再运行 `finish`。同一任务收工两次只会取回已有结果。任务仍在运行时不能强行收工。
- 异常退出保留现场。子程序失败时返回它的退出码。引用检查阻止收工时返回 2，其他运行错误一般为 1。强行结束、磁盘写满等情况可能留下 open、running 或 sealing。确认原程序已停，再用 preview 和 finish 核对恢复。若有 `.rescue-*` 或 `.purge-*` 目录先查看其中的内容，程序不会自行抛弃这些文件。
- `report` 生成离线 HTML，记录当时的结果。任务记录有本机路径、文件名、可选用途和摘要，ZIP 未加密。分享前请自行核对范围。

## 不经过终端助手

```sh
afterwork start --project /作品绝对路径
printf "一份草稿" | afterwork draft --job 任务编号 old.txt
printf "印刷版本" | afterwork deliver --job 任务编号 sign.txt
printf "列宽" | afterwork scratch --job 任务编号 width.txt
afterwork preview 任务编号
afterwork finish 任务编号
```

`run` 启动的程序已经获得环境变量，不必自己传编号。

| 名称 | 用途 |
| --- | --- |
| AFTERWORK_PROJECT | 原项目绝对路径 |
| AFTERWORK_BIN | 当前可执行文件绝对路径 |
| AFTERWORK_ID、AFTERWORK_JOB | 本次编号与任务目录 |
| AFTERWORK_TMP、TMPDIR、TMP、TEMP | 此任务的临时区 |
| AFTERWORK_DRAFTS、AFTERWORK_OUT | 对照稿与独立成品 |
| AFTERWORK_HOME | 本机所有任务的存放区 |

从标准输入独占创建新路径时才登记，不能覆盖已有文件。支持相对路径与子目录，可用 `--purpose` 说明为什么创建它。若外部工具只接受输出文件名，建议在临时区生成，确认以后写到成品目录。未登记的直接输出会留在任务内。

## 取回

```sh
afterwork verify 任务编号
afterwork restore 任务编号 drafts/east.svg --to ./earlier.svg
afterwork restore 任务编号 tmp/preview.svg --to ./proof.svg
```

按完整相对名取回一份。目标要在任务外，父目录已经存在，不能覆盖同名文件。工具会核对 SHA-256。批量恢复时也可用系统工具在全新的目录展开可信的 ZIP，保留内部目录结构。单独取回一个页面不会自动带上它的所有素材。ZIP 保留文件内容和用户执行位，不保留其他权限、时间、扩展属性或空目录。

## 存放与清理

Mac 默认存放在 `~/Library/Application Support/Afterwork`，Linux 默认在 `~/.local/share/Afterwork`。可用环境变量 `AFTERWORK_HOME` 或全局选项 `afterwork --home /私有目录 命令` 选择项目外的独立目录。请使用不存在的新目录或当前用户独有的 0700 目录。同一次任务一直使用同一个存放区。

```sh
afterwork gc --days 30
afterwork gc --days 30 --apply
```

第一条只预览。第二条会重新计算并永久清除当前存放区中符合条件的回收包，范围包含不同项目。默认 7 天，最短 1 天。任务结束与包修改时间都需早于期限。忙碌、变更、损坏或校验异常时跳过。不会自动清掉任务目录、成品、长期档案和未登记文件。没有后台计时器。
