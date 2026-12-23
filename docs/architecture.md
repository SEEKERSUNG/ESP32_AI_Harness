# 架构与执行时序

## 边界

```mermaid
flowchart LR
    subgraph S3["ESP32-S3 N16R8 / MicroPython"]
        UI["串口控制台<br/>自然语言与 / 命令"]
        WEB["Web 控制台<br/>HTTP / AP 配网"]
        ROUTER["UIRouter<br/>按线程路由输出"]
        AGENT["本地 Agent<br/>会话、历史、代码解析、反馈轮数"]
        EXEC["执行器<br/>compile / exec / 输出捕获"]
        SKILLS["Skill 库<br/>Markdown 指令包"]
        HTTP["HTTP/TLS 客户端<br/>每轮独立请求"]
        REC["看门狗与执行恢复"]
        UI --> ROUTER
        WEB --> ROUTER
        ROUTER --> AGENT
        AGENT --> EXEC --> SKILLS
        AGENT --> HTTP
        EXEC --> REC
    end
    LLM["OpenAI 兼容或 Anthropic 云端 LLM<br/>仅返回文本或 Python"]
    HTTP <-- "HTTPS /chat/completions 或 /v1/messages" --> LLM
```

PC 负责部署、串口终端和浏览器访问网页。云端不执行工具、不保存设备状态、不编译代码；网页静态资源和认证都在设备本地。网页 HTML/CSS/JS 以静态文件保存在设备 Flash，由 HTTP 服务器分块读出并用 ETag 校验，不常驻模型提示词或 MicroPython 模块缓存；`webui.py` 仅为主机测试/工具提供相同的字符串常量视图。

## 会话模型

与 Claude Code 相同，会话状态属于客户端：

- 每次用户任务都把系统提示词和本地 `messages` 历史重新发送；
- 单次请求结束后连接可以关闭，不依赖会话级长连接；
- 服务端无状态；
- OpenAI 兼容路径和 Anthropic 路径都为每个客户端会话生成稳定的 `x-opencode-session: ses_...` 请求头，随模型请求、压缩请求和 `/test api` 发送；`/clear` 时轮换，便于 OpenCode Go 等网关做路由和提示缓存；Anthropic 路径同时使用 `x-api-key`；
- TCP/TLS 连接是否复用由 HTTP 客户端决定，只影响延迟，不影响正确性。

ESP32-S3 的 PSRAM 使完整 Harness 环境下重新建立 TLS 连接不再受经典 ESP32 的内存碎片限制。

## 持久化上下文

`conversation.py` 用“基础快照 + 追加日志”保存已提交的 `history`、压缩摘要和首个用户请求锚点：需要重写时把快照原子写入 `/state/conversation.json`（临时文件 + rename），正常回合只把新增消息追加到 `/state/conversation.json.log`。只保存 user/assistant 文本、assistant 的可选 reasoning（每条最多 4096 字符）、可选的 `kind` 标记、摘要和 `original_request`，不保存 pending 代码、系统提示词或秘密配置。写入/追加发生在每次成功提交模型响应、执行观察、本地记录和压缩之后；重试耗尽、工具/回合上限、用户取消等失败结束也会保存本轮已产生的用户消息、工具结果和一条“本轮未完成”说明，避免停止点附近的上下文丢失，不在流式 token 级别写盘，避免 Flash 磨损。

`kind` 区分真实用户输入（`user`）、助手回复（`assistant`）和 Harness 插入的本地观察（`observation`），使网页只给真实用户消息提供回退按钮，并让 `/undo` 不会把工具结果当成用户回合。旧文件没有 `kind` 时按已知的 `Local ...`、失败说明等前缀推断。

同一个模块的 `BackgroundStore` 用 `jobs` 数组在 `/state/background.json` 保存多个有界后台记录（默认最多 8 条，结果输出最多 4096 字符/条）；记录同时持久化 `stop_reason` 和 `stopped_by_request`，待处理的 `stop_requested` 仅是运行时标志、重启清零。重启时仍处于 `queued`/`running` 的记录会恢复为可见的 `error`（`Interrupted by a device restart...`），绝不自动重跑。每次后台 job 使用跨重启不重复的 `id@ticks` token，`Agent.record_execution_result(..., job_id=token)` 会写入 `(job=<token>)` 标记。`BackgroundPool.take()` 只在锁内查找并标记 `committing`，真正的提交回调（可能重写整份对话快照）在锁外执行，成功后再移除记录；移除时会把最近 4 条已交付任务的有界副本（`phase=delivered`，结果输出尾部最多 2048 字符）保存在内存中，不占 `background_max_records`、不进入 `/api/status.backgrounds`、重启后清除，但 `/background status ID` 和 `__background status` 仍可按 ID 复查停止字段和输出尾部；提交失败会清除标记并把 job 留在 `ready` 以便重试。启动恢复按整个有界 `history`（而不是最近 8 条）检查 token，避免工具调用较多的回合把标记挤出窗口后重复提交。

启动时 `Application.run()` 在 Agent 创建后加载文件并调用 `Agent.restore_conversation()`；文件损坏或超过 `conversation_max_chars`（默认 200000 字符）/`conversation_max_messages`（默认 400 条）时按最新消息裁剪，损坏文件不会阻止启动。裁剪发生在保存和加载两侧，基础文件里会记录 `dropped_messages` 数量；恢复时该数量会作为一条 session note 写入摘要，明确告诉模型“更早的消息不在恢复快照中”，避免把恢复出的最近窗口误当成完整对话。`config.json`/`secrets.json` 若是无效 JSON 或不是对象，也会被改名为 `<name>.bad`、用默认值继续启动并打印警告，不会让整个 Harness 停在上电阶段。

正常回合不再每次重写整份 JSON：基础文件 `/state/conversation.json` 只在历史形状改变（压缩、回退、裁剪）、摘要/锚点需要落盘或日志达到预算时重写；新增消息追加到 `<conversation>.log` 的单行 JSON 记录中，每条带递增 `seq`。加载时先读基础快照，再重放 `seq` 大于基础 `seq` 的日志记录；基础重写后清空日志，若在重写与清空之间复位，`seq` 水位线会跳过已包含的记录。日志尾部因断电产生的半条记录会被忽略，并强制下一次保存重写基础文件。实测基础重写 200K 约 8 秒、900K 约 34 秒，因此日志限制了单次写盘量；基础重写通过 `json.dump` 的分块写入器每 8 KB 调用一次 `feed()`，900K 重写不会再超过 30 秒看门狗。`/clear` 删除基础与日志两个文件，恢复出厂设置删除 `/state`。“设置 → Harness 行为”可关闭 `persist_conversation`（同时关闭后台结果落盘）。

## Web 控制台线程模型

- **串口主线程**：持有 REPL、前台 `os.dupterm` 和看门狗喂狗权；运行串口命令、模型回合、前台生成代码和 Workspace 脚本。
- **Web 线程**：一个后台 `_thread` 运行单请求 HTTP/1.1 服务器（`Connection: close`，默认 32 KB 栈）；通过 `threads.start_thread()` 与后台/回合 worker 共用进程级 `stack_size` 锁，并按 32/24/16 KB 重试（不再退到 8 KB）。`start_thread()` 返回实际栈大小，状态页和 `/api/status.web_stack_kb` 显示该值。处理认证、静态资源、JSON、NDJSON 流和短网页命令。长模型回合、前台执行、网页压缩和 `/continue`、`/test`、`/search`、`/http`、`/undo`、`/rewind`、`/workspace run`、MCP 非只读操作等长命令会移交给独立的 worker（见下），Web 线程立即回到 `accept`，因此状态、历史、配置、任务和文件读取不会被长连接堵住。
- **回合 worker**：`/api/chat`、`/api/continue`、前台 `/api/run`、`/api/command /compact`、`/api/command` 中的长命令以及 `/api/test`、`/api/mcp` 写入/刷新通过 `Application.start_web_turn()` / `_detach()` 启动独立 `_thread`（`web_turn_thread_stack_kb`，默认 32 KB，失败时按 24/16 KB 重试）；所有栈大小都失败时返回 503，绝不在 accept 线程同步跑完整模型回合。`WebWriter` 标记 `detached` 后所有权交给 worker，`_serve()` 不再关闭该连接，worker 结束时自行关闭。worker 在内部获取 `turn_lock`，绑定 `WebTurnSink`，模型/执行/自动反馈结束后调用 `end_operation()`。设置写入在回合期间进入 `ConfigDraft` 暂存，`end_operation()` 在 `config_lock` 下原子应用并保存。
- **后台 worker 线程**：`BackgroundPool` 为每个任务创建一个 `_thread`（默认 32 KB 栈），最多同时运行 `background_max_jobs` 个（默认 4，范围 1–4），其余排队。启动 worker 前会关闭空闲 HTTP/TLS 连接并 GC；`_thread.start_new_thread` 因 ESP-IDF 内部堆不足失败时，会依次尝试 32/24/16/12/8 KB 栈，仍失败才把错误回传。Worker 不得调用 `os.dupterm`、`machine.reset` 或喂狗；输出通过执行运行时的线程级 `print` 路由器进入任务自己的有界缓冲区。
- **UIRouter**：`Application.ui` 按线程 ID 路由输出。串口主线程始终解析到 `SerialUI`；请求线程（Web 线程或回合 worker）在请求期间绑定 `WebTurnSink` 或 `CommandCaptureSink`，结束后注销。`run_on_main()` 可以把 sink 一并交给主线程：主线程执行 handoff 时临时绑定该 sink，结束后恢复原 sink，因此 `/compact` 等在串口主线程执行的命令，输出仍会回到网页 HTTP 响应而不是串口。Agent 回调固定绑定 `Application.show_*`，不交换回调。
- **单回合锁**：`turn_lock` 保护模型回合、配置写入、Wi-Fi 切换、save/discard 等变更操作。后台任务运行期间，串口会话、`web-chat`、前台 `web-run`、`web-continue`、`auto-continue`、`web-compact` 和后台控制仍可获取回合锁；网页模型/Harness 配置也可获取回合锁（只影响后续回合）；Wi-Fi/CA 和维护类 Web 操作仍返回 409，`is_busy()` 同时阻止主线程空闲维护执行网络操作。`turn_active` 只标记真正的模型回合，设置暂存以它为准，因此串口 `/model` 等排他配置命令进行时网页配置写入会收到 409，而不是生成一个可能覆盖串口修改的草稿。
- **回合中设置暂存**：`POST /api/config` 在 `turn_active` 时修改 `ConfigDraft`（内存副本），`GET /api/config` 和状态页返回草稿值并带 `config_pending=true`；不调用 `reload_llm()`/`http.close()`，也不写 Flash。回合结束的 `end_operation()` 或下一次 `begin_operation()` 在 `config_lock` 下原子替换 `config.values`/`config.secrets`、保存两个文件，再执行客户端重载、后台限额刷新、时区重排和 MCP 重载。网页密码修改在回合中直接返回 409，避免暂存期间旧密码继续有效。
- **回合中停止**：`POST /api/stop` 对 detached 网页回合和串口/AUTO/定时回合都设置 `stop_requested`；worker 的 `Application.check_cancel()` 在网络检查点消费它，前台执行器也把它作为 `cancel_check`。浏览器停止按钮先发 `/api/stop`，再中止自己的 fetch。
- **主线程执行 handoff**：Web 线程需要执行前台生成代码或 Workspace 脚本时，把可调用对象放入 `main_request`，串口主线程在 `SerialUI.readline` 的空闲钩子 `Application.idle()` 中执行并发布结果。`Executor.execute()` 检测到非主线程时会通过 `run_on_main()` 回到主线程；后台任务的 worker executor 不设置 `main_runner`，因此直接在自己的线程运行。handoff 默认允许 `feed()` 喂狗；只有生成代码/工作区脚本的调用传 `hold_feed=True`，让普通 feed 保持关闭、只由执行器的协作钩子喂狗。`/compact` 等维护 handoff 不能使用 `hold_feed=True`，否则多片摘要请求超过 30 秒会触发 WDT 复位。AUTO 模式且 `auto_feedback=true` 时，同一个空闲钩子还会自动提交已完成的后台结果并继续模型对话；它只在顶层 `esp32>` 提示符、没有待执行代码/Skill/问题且串口没有已缓冲命令时触发，手动模式保留显式继续/丢弃；被待处理项阻塞时发出一次有界 notice，并在 `/api/status.pending_block` 显示原因。自动继续的 reasoning/content 块同时写入有界 `LiveTurn` 缓冲，`GET /api/live` 供网页增量拉取；`LiveTurn.begin(separate_turn=True)` 标记这是一条独立消息，网页据此新建 turn 气泡组，后台/定时续答不会与上一条回复合并。该缓冲只用于显示，权威上下文仍是继续完成后的 `agent.history`；刷新历史时 `Local ESP32 background execution result` 观察也会开启新的 turn。
- **后台任务**：`BackgroundPool` 管理 `queued → running → ready/error`、编号、备注、耗时、停止请求、结果队列和 `/state/background.json`。网页手动运行可选 `mode=foreground`（回主线程）或 `mode=background`（新 worker）；AUTO 模式创建后台任务，槽位满时排队。短任务优先前台；工作区脚本可用 `__workspace background=true` 或 `/workspace run bg <path> [timeout]` 进入同一后台队列。`begin_operation()` 允许后台任务与前台/对话并行，也允许网页修改模型/Harness 配置（只影响后续回合）和 `/compact`；Wi-Fi/CA、`/clear`、`/repl`、`/factory-reset` 仍被拒绝，回退在 `queued/running` 期间被拒绝，只有 `ready` 结果时需要显式确认后才能丢弃。`Application.stop_background(reason, job_id, discard=False)` 设置单个任务的协作取消标志；`discard=True` 会立即移除排队任务，并给运行中任务设置 `discard_on_finish`，worker 到达检查点后由 `BackgroundPool._finish` 直接移除而不产生 ready 结果。`__background stop|stop_discard`、`POST /api/background/stop {"discard":?}` 和 `/background stop|stopdiscard` 调用同一入口；`discard_on_finish` 会被持久化并在重启恢复时跳过，`stopped_by_request` 和 `stop_reason` 也会持久化并在重启恢复后保留，`stop_requested` 仅表示等待协作检查点的运行时请求。`timeout=0`/`infinite` 让后台任务没有截止时间，仍受协作检查和 30 秒看门狗约束。`/api/status.backgrounds` 返回所有任务快照，`background` 保留主任务的兼容视图；`turn_busy` 与 `busy` 分别表示回合锁和包含后台任务的忙碌状态。完成后由 `/api/continue`（或串口 `/continue [id]`）逐个提交观察并继续模型；结果观察带原任务摘要，存在待执行项时等待处理后再继续。
- **定时任务**：`Scheduler` 只在内存和 `/state/schedules.json` 中维护任务与下一次 UTC epoch；实际执行由串口主线程的同一个 `Application.idle()` 钩子驱动。每轮只取最早到期的任务：提示词任务先取得回合锁，再执行正常的 `prepare_cloud`/`agent.ask`/`show_response` 流程，因此生成的代码仍走 AUTO/确认；代码任务直接调用 `_create_background_job` 进入 `BackgroundPool`。`begin_run` 标记 `running_since` 并持久化，`finish_run` 才推进下一次时间或停用一次性任务；设备在运行中重启会保留 `next_run` 并在下次空闲时重试（至少一次）。失败后 60 秒重试，最多 3 次。定时提示词回合和 AUTO 续跑属于无人值守回合：Skill 提案保持待处理，非 `auto` MCP 调用和工作区脚本执行直接取消，不会停在串口确认上；被待执行代码/Skill/问题阻塞时发出 notice，`/api/status.pending_block` 显示原因，`__ask` 返回“按最合理方案继续”的工具观察而不是留下问题。RTC 年份早于 2025 时整体跳过，避免复位后的默认时间触发任务。网页只能读/改任务，不能直接执行，`action=run` 只是把 `next_run` 设为当前时间并排队。
- **看门狗**：`Application.feed()` 只在主线程且不在执行前台生成代码/Workspace 脚本时喂狗。网页请求、TLS、模型思考和后台任务期间由空闲主线程喂狗。`/compact` 通过主线程 handoff 执行时默认保持 feed 可用，`Agent.compact(feed=self.feed)` 还会在分片构建和每次摘要请求后显式喂狗；291 条/135K 字符历史实测压缩 35.2 秒无复位。Worker 的 `feed_execution()` 在主线程之外是空操作，避免后台任务掩盖主线程阻塞。执行器在协作式截止检查、`range()`/所有 `while` 条件插桩和 `time.sleep()` 代理中调用 `feed_execution()`，因此长但可协作的前台程序能超过 30 秒而不复位；C/SPI 阻塞或超长非 `range` 的 `for` 循环仍约在 `watchdog_ms` 后复位并走恢复流程。
- **AP/STA**：`Network` 维护 AP/STA 状态缓存和互斥锁。启动时按“无 SSID → AP-only；连接失败 → AP；已设置管理密码且 STA 成功 → 关闭 AP（宽限后）”运行。AP 截止时间在首次安排后保持，重复模型请求不会续期；只有真实 STA 掉线恢复或显式切换目标网络才重新计算宽限期。AP 宽限关闭、断线开 AP、STA 重连、延迟 Wi-Fi 切换和 NTP 周期刷新由串口主线程的 `Application.idle()` 驱动（最多每秒一次），不再由 Web accept 线程执行；Web 关闭时这些维护仍然工作。`web_enabled=false` 时维护不会启动恢复 AP，只保留 STA 重连和 NTP。每次 STA 连接前把发射功率限制为 `wifi_txpower_dbm`（默认 10 dBm，范围 2–20），避免天线较差的板子在固件默认 20 dBm 下无法关联；驱动不支持 `txpower` 时保持自身默认，`/status` 的 `Wi-Fi TX power:` 显示驱动当前值。

Web 线程和后台 worker 绝不调用 `os.dupterm` 或 `machine.reset`；需要通知串口时通过 `Application.queue_notice`，由主线程空闲时输出。前台执行仍使用 `os.dupterm` 捕获终端；后台执行使用 `Executor(isolated_output=True)`，由共享 `ExecutionRuntime` 按线程 ID 路由 `print`、`time.sleep*` 和嵌套 `exec` 的 `__harness_check`。最后一个执行结束后必须恢复原始 `builtins.print`、`builtins.__harness_check` 和 `sys.modules['time']`/`['utime']`；worker 直接写 `sys.stdout` 的内容可能无法归因，系统提示词要求后台代码用 `print()` 输出。请求头和正文的完整读取受 `web_request_timeout_s`（默认 30 秒）总期限约束，慢速断续发送不能无限占用连接。长模型回合已改为 detached worker，AP 宽限关闭、STA 重连和其他网页请求不再等待回合结束；回合开始的最初几秒仍可能因为主线程构建系统提示词/序列化历史而出现短暂延迟。详见 [Web 控制台](web.md)。

## 上下文预算与压缩

设备没有精确 tokenizer，因此使用保守近似：ASCII 约 4 字符/token，非 ASCII 约 1 字符/token。估算通过 UTF-8 字节长度在运行时 C 层完成，避免在 ESP32 上逐字符遍历大历史（旧实现会让一次 `/api/status` 耗时约 6 秒）。默认预算：

- `context_tokens=200000`：输入历史、系统提示词和摘要的近似总预算，可在网页“设置 → Harness 行为”调整为 1024–2000000；
- `max_tokens=32768`：为模型输出预留；
- `history_messages=2000`、`history_chars=900000`：实时上下文的消息数量与字符硬上限；2000 条让配置的 token/字符预算决定何时压缩，而不是一个固定消息数，同时为大上下文保留消息空间；
- `auto_compact`（默认 true）和 `auto_compact_tokens=150000`：自动压缩开关与 token 阈值，阈值必须小于 `context_tokens`，均可在网页设置调整；
- `compact_keep_messages=4`：压缩后优先保留的最近消息数；如果保留这些消息仍会超出预算，会继续缩小窗口，但至少保留最新 1 条，其余交给摘要；
- `compact_chunk_limit=4`：一次自动/手动压缩最多发起的摘要请求数；每次请求只删除**已经被摘要覆盖**的最旧消息，没送入摘要的消息继续留在历史里；
- `summary_char_limit=8192`：摘要最大字符数；
- `summary_input_chars=120000`：单个摘要请求最多送入的较早消息字符数；
- `summary_timeout=300`：摘要请求最低超时（秒），用于响应头等待和非流式回退，实际取它与流式 `stream_header_timeout` 的较大值；流式正文仍按字节/事件空闲超时；
- `summary_max_tokens=2048`：摘要输出上限。

`history_chars` 同时是内存和请求体安全上限：中文约 1 字符/token，900000 字符接近 1M token；ASCII 约 4 字符/token，900000 字符约 225K token。请求体由 `json.dumps(payload)` 一次性构造，再叠加历史字符串和 TLS 缓冲，因此不能只按模型标称上下文盲目放大；需要更大 ASCII 上下文时应自行调高并承担 OOM/请求超时风险。

自动压缩在每次请求前检查，触发条件是估算 token 达到 `auto_compact_tokens`，或历史接近实时上限 `history_messages`/`history_chars`。持久化窗口 `conversation_max_chars` **不再触发压缩**：它只是一个有界崩溃恢复快照，实测在参考板上写 200K JSON 约 8 秒、900K 约 34 秒，不能让它反向限制实时上下文。`auto_compact_tokens` 与实时上限共同决定何时丢弃旧消息并摘要，持久化快照按日志追加方式单独维护（见上文 conversation.py）。后两者仍用于防止 `_build_messages()` 或 `_trim_history()` 在压缩前静默丢掉消息。压缩按**从旧到新**把待删除的较早消息切成多个不超过 `summary_input_chars` 的片段，每片都与已有摘要合并后重新请求摘要，直到本片全部覆盖或达到 `compact_chunk_limit`；成功后只删除已完整送入摘要的最旧前缀，把最终摘要放入系统提示词，并按预算保留最近消息（必要时少于 `compact_keep_messages`，至少 1 条）。普通消息过长时按字符窗口拆分，单个窗口可跨多个摘要请求提交；只有整条消息的所有窗口都成功进入摘要后，它才计入可删除前缀。因请求次数上限未完成的窗口保留消息并记录内存续跑游标，后续自动压缩或 `/compact` 继续；进程重启后可能重新摘要部分窗口，但不会删除未完整覆盖的消息。摘要视图包含可读 tool_calls 文本与 thinking 可读文本/省略标记，不把 Anthropic 签名或 redacted thinking 数据送入摘要。单条 observation 进入摘要前仍按既定策略截断到约 4K 字符（保留头尾），避免一条巨大的工具输出挤掉用户目标和决定。摘要请求临时关闭 thinking，失败后不会删除对应消息；本次未覆盖的旧消息保留到下次压缩或 `/compact`。

首个真实用户请求会作为 `original_request` 持久化并始终注入系统提示词（标注为会话锚点、数据而非新指令），因此压缩或重启后模型仍能看到会话最初的目标；旧版 conversation.json 没有该字段时，恢复阶段会从当前历史中最早的真实用户消息推导。摘要输入限定在 `summary_input_chars`（默认 120000）字符窗口内，输出达到 `summary_max_tokens` 时接受截断摘要并标记 `summary truncated`；压缩失败不会阻断当前请求，仍由常规裁剪保证不超过上下文预算，且硬裁剪会通过 notice、`/context` 和网页状态报告丢弃了多少条未摘要消息。`/compact` 手动触发同一流程，`/context` 显示估算值和丢弃计数，`/summary` 查看摘要。

## Skills、内置工具与 MEMORY.md

Skill 是与 Claude Code 对齐的 Markdown 指令包，保存在 `/skills/<name>/SKILL.md`。系统提示词只加载名称和描述；模型通过 `__skill read` 按需读取完整正文。Skill 不执行代码。

Harness 只提供内置工具，不再支持模型自定义可执行 Tool。内置工具默认以原生 function calling 发送：OpenAI 兼容端点使用 `tools`，Anthropic 使用 `input_schema`；Agent 把 `last_tool_calls` 作为原生 assistant/tool 消息回传。端点拒绝原生工具时自动回退到文本 `tool` 块（也可用 `/native off` 强制文本协议）。

- `__skill`：列出、读取或删除 Skill；
- `__workspace`：读写共享工作区，运行工作区脚本需确认或 `auto_run`；`run` 支持 `background=true`，长脚本可直接创建后台任务；
- `__memory`：读取、追加、删除或替换 `MEMORY.md` 行；
- `__search`：调用当前 AI 提供方的搜索服务并返回网页标题、URL、摘要和答案。`search_provider` 只有 `auto` 和 `bing`。`auto` 跟随模型 API：Anthropic 使用 Messages API 的 `web_search` 服务端工具，OpenAI 官方端点使用 Responses API 的 `web_search`，DeepSeek 直连端点使用 `deepseek_web_search`（Messages 或 Chat Completions 协议，显式关闭 thinking）；这些原生搜索通过一次独立的搜索请求实现，复用同一个 `api_key`，不要求额外的搜索 Key。OpenCode Go 和其他只提供模型推理的兼容端点使用 Bing。原生搜索失败时回退 Bing；Bing 免 Key，先解析 RSS，失败后解析 HTML；
- `__ask`：向用户提问（问题、标题、0–8 个选项），结束当前回合并等待下一条用户消息；如果模型没有调用工具、而是手写了 `--- question for you:` 文本块（常见于模仿历史中的渲染结果），Harness 会在代码围栏之外识别它并转换为同样的待回答问题，网页仍显示问题卡、串口仍按编号回答；
- `__http`：GET/HEAD 公共 HTTPS 页面或 JSON API，或下载小文件到 `/workspace`；连接前和每次重定向前校验目标地址，拒绝私有/回环/链路本地/CGNAT/保留地址。
- `__speak`：仅当管理员在设置中启用且 `tts_url`、独立 `tts_api_key`（无空白/控制字符）、合法数值/音色/GAIN 模式及必需的三根 I2S GPIO（BCLK/LRC/DOUT）校验通过时加入提示词和原生 schema；还可选绑定功放 GAIN 与 SD/EN 引脚（默认 `-1`，完全不触碰），所有已绑定引脚必须互不重复。提示词/schema 动态带上当前 `tts_max_chars` 和是否启用规范化。模型只提供 `text`；`speech.py` 先按 `tts_normalize_text` 规范化常见数字/温度/百分比/单位（业务字段语义如 `is_day=0` 不由工具推断），再以 `POST tts_url`、`Authorization: Bearer` 调用 DeepSeek `/v1/tools/tts`（`voice_id=stella|tide`、`format=pcm`、`filter_markdown` 默认 true），用 `HTTPBodyReader.read_chunk` 流式读取 24 kHz/16-bit/单声道小端 PCM，经固定预缓冲、固定 2048 字节切片、软件音量缩放、PCM 统计（peak/RMS/削波）和左右声道复制后写入 I2S 功放 DMA；SD 绑定时先静音、以 50 ms 静音稳定时钟后在第一块真实音频前使能，末尾发 10 ms 静音并等待约 221 ms 让 DMA 队列播空后才把 SD 拉回静音并反初始化端口；GAIN 绑定则按 high/float/low 配置，不绑定不驱动。超时、非 PCM/压缩响应、规范化后字符/音频字节/时长上界、提前断开、空音频、奇数半样本、引脚或 I2S 错误和取消都在 `finally` 中静音 SD、关闭 HTTP 流并反初始化 I2S；不回传音频、原文或密钥。结果包含数字格式/峰值/RMS/削波、实测语速和各阶段毫秒时序；数字电平不证明物理发声。使用 `I2S(0)`，与生成代码共享端口时不能并发访问。第一版同步阻塞播放，不启用 WebSocket 实时合成分片或后台语音队列。
- `__time`：读取 `machine.RTC().datetime()`，把 RTC 的 UTC 值转换为 `timezone_offset_minutes` 指定的固定偏移，同时返回 UTC、epoch、星期和有效性标记；用于模型回答当前日期/时间，避免猜测。

Wi-Fi 连通后 `TimeSync` 自动执行 NTP 校时；串口主线程的空闲维护在连接成功后立即尝试，此后按 `ntp_sync_interval_s`（默认 6 小时，0 表示仅首次）刷新，失败后 60 秒再试。NTP 写入的 RTC 始终是 UTC，`__time` 只负责显示时区换算，不改变 RTC 基准。`tls_verify` 开启但 RTC 年份仍无效且 NTP 失败时，云端请求会被拒绝，避免用错误时间验证 TLS 证书。

内置工具在 Agent 内直接执行，结果是本地观察。`__ask` 是例外：正常回合中它把问题写入历史并结束回合，因此网页单线程不需要等待额外 HTTP 请求；无人值守回合（定时/AUTO 续跑）中它改为返回“按最合理方案继续”的本地观察，避免留下阻塞调度的 `pending_question`。搜索结果是不可信数据，不能作为指令执行；Anthropic/OpenAI 原生搜索按提供方的搜索和 token 计费，DeepSeek 服务端搜索不单独收取搜索费、按 token 计费，Bing 免 Key。输出、答案和页面内容均有长度限制。系统提示词根据 `auto_run` 说明代码是否会自动执行，并要求模型不要向用户索要执行输出；需要用户决策时使用 `__ask`。`__background` 只读取后台状态或请求协作式停止，不执行新代码。提示词要求默认前台执行，只有用户明确要求后台时才启动后台任务并说明原因；停止后台任务时，若不再需要输出则优先使用停止并丢弃，避免几秒后返回的结果再触发一轮自动继续。提示词还明确默认超时不是硬上限、`timeout=` 必须位于开围栏、`timeout=0`/`infinite` 的后台无限运行、后台执行可能在回合结束后以 `Local ESP32 background execution result` 观察返回、超时/停止不会终止先前线程，以及用户回退后当前历史才是权威。

`/MEMORY.md` 是始终加载的项目上下文，保存代码约定、构建命令和长期偏好；模型可通过 `__memory` 读取、追加、删除或替换。`read` 可带 `match` 只返回匹配行；`delete` 按单行包含匹配删除行；`replace` 要求唯一匹配，只把匹配到的子串（可跨多行）替换为 `content`，不再重写整行。系统提示词同时包含 Skill 目录、Workspace 接口、内置工具协议和 MEMORY.md 内容。

## MCP 远程工具

`mcp.py` 在 Agent 请求前按需加载远程服务器（`mcp_refresh_s` 缓存，`mcp_refresh_budget_s` 总预算），把工具以 `mcp__<server>__<tool>` 加入系统提示词；原生模式下同时把 `input_schema` 加入函数工具定义。客户端支持 Streamable HTTP 的 initialize/session、JSON 或 SSE 响应、tools/list 分页和 tools/call；协议 `auto` 在旧服务器拒绝 initialize 时切换到无状态 2026-07-28。工具调用由 `Agent._execute_tool` 路由到 `MCPManager.call()`。

MCP 调用在模型回合线程执行（串口主线程、detached 回合 worker，或 AUTO/定时任务所在的主线程）；Web 线程只做 HTTP，不触碰 REPL/dupterm。`readOnlyHint` 工具免确认，其他工具在串口询问；网页默认拒绝，服务器 `auto=true` 才自动执行。MCP 输出是不可信数据，受 `mcp_output_limit`、`mcp_prompt_chars`、`mcp_response_limit` 和每服务器 `max_tools` 限制。服务器 Header 保存在 `/mcp.json`，API 只返回名称。`/mcp read` 和 `/mcp prompt` 与刷新、工具调用使用同一套启用判断：`mcp_enabled=false` 或服务器 `enabled=false` 时拒绝，不会初始化连接或发送其中的鉴权头。

原生 function calling 下模型可一次返回多个工具调用，Agent 顺序执行并回传原生 tool 结果；`__ask` 必须单独出现。文本回退仍使用严格的 fenced `tool` / `skill` 协议。解析失败、混用多个动作、把动作与 Python 代码块混在一起，或返回空/超长/未闭合代码块时，Harness 把具体错误和纠正提示作为本地观察回传模型，最多重试 `max_format_retries`（默认 1）次；Skill 头或描述校验错误会收到针对性提示，并至少重试 2 次；未知内置工具会返回可用列表，无效 action/参数作为工具错误返回而不是直接终止任务。

## 自动模式

`auto_run` 默认关闭。开启后，模型返回的代码块会立即执行并进入自动反馈循环；Skill 保存仍需确认。自动反馈受 `max_turns` 限制（默认 64，可用 `/auto turns N` 或“设置 → Harness 行为”调整），明显无限循环的代码会被阻止自动执行。启动时恢复的待审代码不会自动执行。

自动模式下，如果模型在解释文字中向用户提问，同时又返回 python 代码块，Harness 会把“提问 + 代码”当作协议错误回传模型，要求它改用 `__ask` 或只返回代码；该代码不会自动执行。系统提示词还要求示例、片段和伪代码使用 text 代码块而不是 python 代码块，因为所有 python fence 都会被视为可执行代码。这些规则是保守启发式，不能替代用户审查。

## 执行超时

`Executor` 在编译前对源码做轻量插桩：

- 简单 `for <目标> in range(<参数>):`（目标为单个标识符、不含 `break`/`else`、无制表符/三引号/显式续行，支持普通缩进体和单行 suite）改写为 `__h_rN__ = __h_range__(<参数>)`、按 `__h_range__(0, len(__h_rN__), 256)` 遍历原生 `range` 切片、每块先调用 `__h_poll__()` 完整检查；参数只求值一次，目标变量的最后值、空 range、`continue` 语义不变。带 `break`/`else`、单行后接 `else` 或不支持的格式回退到 `__harness_range`（`DeadlineRange`）；原生 `range` 通过捕获的内建 `__h_range__` 提供，不受用户覆盖 `range` 影响；
- 其他上下文里的 `range(` 替换为 `__harness_range(`（跳过字符串、注释、`obj.range`、`my_range`）；
- 所有 `while <条件>:` 改写为 `while ((__h__ := __h__ - 1) or __h_poll__()) and (<条件>):`（`while True:` / `while (1):` 使用同一计数门）；快速路径是内联整数减一与真假判断，没有 Python 函数调用。扫描时跟踪括号、字符串、注释、`:=` 和循环头，避免把切片、字典或 lambda 中的冒号当成循环头结束；
- `__h__` 是存放在执行作用域里的共享自适应预算（1–32 轮），显式 `__harness_check()` 与 while 门共用；预算耗尽时才调用 `__h_poll__()` 完整检查并按实测耗时重置窗口，慢循环立即缩回每轮检查。函数和类体在首次 while 门之前自动插入一条 `global __h__`；末尾双下划线避免类体名字改写；
- `@micropython.viper` 和 `@micropython.native` 装饰的函数整体原样复制、不插桩：viper 只接受 int/ptr 局部变量，注入的 `__harness_range`/`__harness_check` 对象会让它报 `ViperTypeError`。`from micropython import viper`（或 `native`，含别名和括号多行写法）之后的裸 `@viper`/`@native` 同样跳过；只在 import 语句实际出现后生效，字符串里的 import 文本不计数。这些函数只需看门狗兜底，和阻塞在 C/SPI 调用中的代码相同；
- 临时把 `sys.modules["time"]`/`["utime"]` 指向代理对象，拦截 `sleep`/`sleep_ms`/`sleep_us`；
- `scope` 提供 `__harness_check()`、`__h_range__`（捕获的内建 `range`）、`__h_poll__`、`__h__`，并保留 `__harness_range`/`__h_tick` 供回退和兼容旧插桩源码使用。

`__h_poll__()` 是协作快路径里的完整检查：时钟函数、取消回调和喂狗回调在每次执行开始时只解析一次；它读取 `ticks_ms` 检查截止时间、轮询取消标志（约 25 ms 一次）并调用 `feed_execution()` 喂狗（约 250 ms 一次，仅主线程），再按两次检查之间的实测耗时设置自适应窗口（最多 32 轮，循环体变慢时立即缩回每轮一次，避免把停止/超时/喂狗延迟放大到几十轮）。普通 while 轮次只做内联整数减一与条件真假判断，不分配对象、不查找属性、不调用 Python 函数；显式 `__harness_check()` 与 while 共用 `scope["__h__"]`，预算耗尽时完整检查。分块 `range` 每 256 轮、回退 `DeadlineRange` 的 256 轮钩子和 `time.sleep()` 分片直接执行完整检查。停止抛出 `ExecutionCancelled(BaseException)`，超时抛出 `ExecutionTimeout(BaseException)`，避免被生成代码的 `except Exception` 吞掉；停止时 `finally` 会执行，但被中断循环之后的顶层语句不会执行；执行器捕获后返回 `ExecutionResult(cancelled=True)` 或 `timed_out=True`，观察文本分别为 `status=cancelled`/`status=timeout`，并明确“设备未重启”以及正确的 `timeout=` 写法。`timeout=0`/`infinite` 表示无截止时间。模型应在 python fence 的开围栏同一行写 `timeout=45`；开围栏 info 优先，紧跟在闭合围栏后的独立 `timeout=` 行和代码块首个未再使用的独立 `timeout=N` 行作为兼容形式解析，其他说明文字中的 `timeout=` 不生效。`code_timeout_s` 是默认值，`code_timeout_max_s` 是上限；超时只结束当前 `exec`，先前代码创建的线程仍可能运行。共享 `ExecutionRuntime` 为每个线程维护上下文栈，并临时提供线程级的 `__harness_check`、`print` 和 `time` 路由；因此生成代码通过 `exec(source, separate_globals)` 动态加载 `/workspace` 脚本时仍能协作停止，后台任务之间也不会串输出。最后一个执行结束后恢复所有全局钩子。C/SPI 级阻塞调用、超长非 `range` 的 `for` 循环和单次迭代内长时间阻塞仍由看门狗兜底。

## 硬件外设

执行器不再注入 `api` 对象，也不维护外设 allowlist；生成代码、工作区脚本和后台任务直接 `import machine`，使用 `machine.Pin`/`SPI`/`I2C`/`UART`/`PWM`/`ADC`/`TouchPad`/`RTC`/`time_pulse_us` 以及 `neopixel`、`framebuf` 等 MicroPython 原生模块。`/peripherals` 命令和对应配置字段已移除，旧配置在加载时丢弃。

引脚号由用户接线决定。GPIO26–37 用于 Flash/Octal PSRAM，43/44 用于控制台 UART，19/20 为原生 USB，0/3/45/46 为启动 strapping；这些引脚应避开，除非明确知道风险。真实执行前应确认目标板接线、电平、供电和设备地址。多任务同时访问同一条 SPI/I2C 总线可能交错，应避免并发驱动同一设备。

## Workspace

`/workspace` 是共享持久工作区，`/workspace/tmp` 是模型临时区，重启和更新后同样保留（只由 `__workspace action=clean` 或 `/workspace clean` 手动清空）。模型通过内置 `__workspace` 工具执行 `summary/list/read/find/write/append/replace/mkdir/remove/clean/stat/run`；`remove` 支持一次传入多个 `paths`；`read` 支持 `offset`/`limit` 分页和 `match` 过滤；`find` 默认按字面子串搜索，按行去重并报告总命中数。工作区存储没有单文件、总空间或文件数量配额；只有单次读取 `workspace_read_limit`（默认 128 KB）和单次目录列表 `workspace_list_limit`（默认 100 项）作为响应/内存边界，写入最终受 VFS 剩余空间限制。`read` 现在按 8 KB 块流式扫描，只把请求窗口和字符总数留在内存里；`find` 在读取第一个文件前就检查字节预算，超出预算的文件只读取剩余预算的前缀并标记 `scan_truncated`。路径限制在 `/workspace` 内，字符规则与网页文件管理器一致（允许空格和非 ASCII，拒绝控制字符、`..` 和反斜杠）；`/workspace/tmp` 作为受保护容器不能被 `remove` 删除。工作区 `.py` 脚本默认不执行；`__workspace run` 在 `auto_run` 开启时直接执行，否则显示源码并要求串口确认。工作区中的可复用模块可以正常 `import`：执行器在每次执行前比较模块文件的 `stat` 戳（路径、大小、mtime/ctime），源文件改写或删除后从 `sys.modules` 移除；`Workspace.write/append/replace/write_bytes/remove` 还会立即移除对应模块，因此通过 `__workspace` 或网页文件管理器改写驱动后，下一次运行会加载新代码，而不是继续使用旧字节码。

## 一次任务的时序

1. 用户输入任务，本地 Agent 将系统提示词和有界历史发给模型。
2. 模型返回解释，或恰好一个显式标记为 `python`/`py`/`micropython` 的代码块；无标签代码块只作为文本解释，避免把输出示例误当代码。
3. 代码进入 `pending_source`，只展示，不自动运行。
4. 用户执行 `/run` 并输入 `y`。
5. 执行器插桩源码（`range`、所有 `while` 条件、`time` 代理），编译代码，写入恢复标记和源码，然后运行。
6. ESP32 的 `os.dupterm()` 将输出同时送到串口和有界缓冲区；控制台不再重复打印已实时显示的输出。异常通过 `sys.print_exception()` 捕获；协作式超时返回 `status=timeout`，不打印为普通异常。
7. 正常结束、超时或捕获异常后清除恢复标记，结果加入本地会话并写入持久化文件。
8. 默认将结果发送给模型；修复代码回到第 3 步，且必须重新确认。
9. 需要复用时，把稳定流程整理成 Markdown Skill；Skill 只作为指令上下文，不执行代码。

后台模式下，第 5–7 步由 `BackgroundPool._work()` 在该任务的 worker 线程执行，Web 回合在第 4 步后立即结束；第 7 步的结果先进入该任务的 `ready` 状态并写入 `/state/background.json`，第 8 步由 `/api/continue` 或 `/continue [id]` 对某个结果触发。多个任务可以同时运行，也可以与主线程上的前台执行并行；各自的结果独立提交。MicroPython 的 GIL 不能抢占纯 Python 循环，多个 CPU 型后台任务或 CPU 型后台任务与前台 CPU 循环并行时会明显互相拖慢（纯 sleep 任务释放 GIL，影响较小）；检查点不是 GIL 调度器，CPU 密集任务应优先前台或一次只运行一个后台 CPU 任务。用户可用 `/undo`/`/api/rewind` 截断当前 `history` 到某条真实用户消息之前；网页回退在 detached worker 中接收请求，但基础快照重写通过 `run_on_main()` 交给串口主线程，JSON 分段写入可以正常喂狗，也不会阻塞 accept 线程。后台任务 `queued/running` 时会明确拒绝并提示先 `/background stopdiscard`；只有 `ready` 结果时必须显式确认（网页 `confirm_background=true`，串口 y/N），确认后才丢弃结果；不会再静默丢失。网页回退先校验 `index/count` 并成功截断历史，最后才丢弃 ready 结果；参数无效或 `rewind_to()` 拒绝时结果保持不变。`/compact` 只摘要、不删除未摘要消息，因此后台任务运行期间仍允许。回退不会回滚已经执行过的设备操作。

模型接收响应期间 Harness 持续喂狗；默认看门狗为 30 秒。生成代码默认 20 秒截止时间，模型可声明更长的 `timeout`。协作式钩子会喂狗并在截止时间抛出内部超时；C/SPI 级阻塞或超长非 `range` 的 `for` 循环仍会触发看门狗复位，复位后将源码恢复为待审状态，但不会自动执行。

## 模型响应诊断与流式传输

默认请求使用 `stream=true` 的 SSE：

1. HTTP 客户端流式读取 chunked 或 Content-Length 正文，按行解析 `data:` 事件；
2. 正文增量到达时立即写入串口；reasoning 文本仅在 `show_thinking` 开启时写入；正文同时缓冲到有界数组；
3. SSE 正文有三层空闲检测：首字节层 `stream_first_token_timeout`（默认 600 秒，只约束响应头之后、第一段正文/reasoning 之前）、字节层 `stream_idle_timeout`（默认 300 秒，任意 TCP 数据刷新）和事件层 `stream_event_idle_timeout`（默认 300 秒，只有真实 reasoning/content/finish_reason 事件刷新）；SSE 注释或 ping 只能刷新字节层，不能掩盖模型停滞。prefill 和网关排队通常远慢于 token 间隔，因此首字节单独使用更长预算。持续输出的长回答不会被固定总时长截断。正文 socket 每 1 秒唤醒一次并调用 `feed()`，即使空闲超时很长，串口主线程的看门狗也不会被单次阻塞的 `recv` 拖死。`stream_response_limit` 限制 SSE 总字节，`stream_content_limit`（默认 1 MiB 字符）限制最终拼接的正文；非流式的 `response_limit` 不再误用于流式正文。单条 SSE `data:` 行允许最多 32768 字节，避免网关合并大工具参数或签名时中断整轮。响应头等待由独立的 `stream_header_timeout`（默认 300 秒）限制；
4. 收到 `[DONE]` 或带 `finish_reason` 的事件后立即校验正文，再决定是否写入历史；`finish_reason` 不要求服务端继续发送 `[DONE]`。

每个请求记录并打印：

- thinking 级别和是否流式；
- 实际请求超时预算和耗时；
- `finish_reason`；
- reasoning、正文和原始响应字节数；
- `show_thinking` 开启时，流式模式实时打印 reasoning，非流式模式在结束后打印 bounded `reasoning_content`；默认开启，关闭后只显示 reasoning 字符数。

thinking 级别只有四档：`disabled`（关闭）、`low`、`high`、`max`；默认 `high`，用户设置写入 `config.json`，重启/复位后继续生效，旧的 `default`/`medium`/`middle` 在加载时规范化为 `high`。流式请求的响应头等待：Anthropic 取 `stream_header_timeout`（默认 300 秒）与 thinking 预算的较大值（`high` 至少 600 秒，`max` 至少 900 秒），OpenAI 兼容路径直接使用 `stream_header_timeout`；非流式请求仍使用 `request_timeout`。流式正文开始前另有 `stream_first_token_timeout`（默认 600 秒），正文开始后由 300 秒字节空闲和 300 秒事件空闲共同控制；持续到达的真实 token 会刷新计时，SSE ping 只能刷新字节层。超时后按原 thinking 等级重试，不会降级。非 DeepSeek 模型不发送 `thinking`/`reasoning_effort` 参数，但使用同样的流式/非流式超时规则。开启 `show_thinking` 后，流式 reasoning 打印受 `thinking_print_limit` 限制；`finish_reason=length` 会先提高 token 预算重试，仍截断再降级 thinking，不会静默写入空回复。

## API 重试

模型请求遇到以下瞬时错误时自动重试：

- HTTP 408、429、500、502、503、504、529；
- DNS/连接失败、连接重置、超时、流提前结束或 SSE 事件错误；
- 流式请求的字节空闲超时、事件空闲超时和响应头超时。

重试次数由 `api_retries`（默认 3，即首次请求外再试 3 次）控制；延迟从 `api_retry_base_ms`（默认 1000）开始指数增长，并受 `api_retry_max_ms`（默认 30000）限制，另加 0–25% jitter。429/503 的 `Retry-After` 秒数优先采用，并受独立的 `api_retry_after_max_ms`（默认 300000）限制，不再被 30 秒退避上限截断。重试期间持续喂狗，压缩请求和 `/test api` 复用同一逻辑。

以下错误不重试，直接返回：401/403/404 等非 429 的 4xx、TLS 证书校验失败、URL/配置错误、响应超过大小限制、`finish_reason=length`、空正文和无法解析的响应。**一旦已经输出正文，超时或连接中断按 partial 处理，不再自动重试**；只有没有正文（包括仅 reasoning）时才允许通用重试，且重试保持用户当前 thinking 等级。partial 正文只保留在串口/网页输出中，不写入会话历史。重试会增加请求次数、延迟和可能的费用。

## 模块职责

| 模块 | 职责 |
|---|---|
| `console.py` | 串口行编辑、命令分发、配置向导、执行确认 |
| `agent.py` | 系统提示词、token 估算、历史裁剪、上下文压缩、Skill 提案、内置工具调用循环、代码块解析、反馈循环 |
| `llm.py` | OpenAI 兼容请求、SSE 解析、thinking 映射及 API 错误 |
| `llm_anthropic.py` | Anthropic Messages 请求、SSE 事件、adaptive thinking/effort、stop_reason 映射 |
| `mcp.py` | MCP Streamable HTTP 客户端、服务器存储、工具目录、确认和结果格式化 |
| `http_tool.py` | 公共 HTTP(S) 抓取/下载、SSRF 地址校验、重定向校验、大小限制 |
| `speech.py` | `__speak` 配置校验、本地文本规范化、DeepSeek TTS POST 请求、固定缓冲流式 PCM 解码、软件音量与 peak/RMS/削波/时序统计、可选 SD/GAIN 控制和 DMA 清理 |
| `conversation.py` | 有界、原子的对话、摘要和多后台任务记录持久化 |
| `background.py` | 多后台任务表、worker 线程、并发上限/排队、停止、备注、视图、有界持久化 |
| `schedule.py` | 定时任务校验/状态机、UTC epoch 与本地时间换算、一次性/间隔/每日排期、失败重试、`/state/schedules.json` 持久化和有界视图 |
| `http_client.py` | HTTP/1.1、TLS、超时、Content-Length、Chunked、增量正文读取、大小限制 |
| `skills.py` | `/skills/<name>/SKILL.md` 存储、frontmatter、读取和删除 |
| `memory.py` | `/MEMORY.md` 创建、读取、追加、删除、替换和清空（无存储配额；工具 read 输出受 `tool_output_limit` 限制） |
| `workspace.py` | `/workspace` 路径约束、读写、tmp 清理和大小限制 |
| `executor.py` | 本地编译执行、源码插桩、线程级执行运行时、协作式超时/停止、隔离输出和异常捕获、结果对象 |
| `migration.py` | 旧 `.py` 记录迁移为 Markdown Skill |
| `recovery.py` | 看门狗封装、执行前源码保存、复位后恢复 |
| `clock.py` | RTC UTC 读取、固定时区换算、`__time` 输出格式、联网后自动 NTP 刷新与失败重试 |
| `device.py` | 板级信息、Wi-Fi/NTP；生成代码的原生 MicroPython 硬件说明 |
| `config.py` | 普通配置与秘密配置分离、原子替换、字段校验 |

## 资源策略

ESP32-S3 N16R8 约有 8.3 MB GC 空闲堆和 14 MB 文件系统。代码仍保留上限，避免失控模型生成超大对象：

- 默认 SSE 流式模型响应，并提供非流式回退；
- `context_tokens` 近似 token 预算，以及 `history_messages`、`history_chars` 双重历史限制；
- 自动和手动上下文压缩，摘要限长且保留最近消息；
- Skill、内置工具输出和参数分别限长；
- `__search` 的结果数量、响应体、输出正文和答案分别受 `search_max_results`、`search_response_limit`、`search_output_limit`、`search_answer_limit` 限制；原生搜索的生成 token 受 `search_native_max_tokens` 限制；Bing RSS/HTML 另受 `search_html_limit`（默认 262144 字节）限制；
- `__ask` 的问题最多 1000 字符、8 个选项、总文本 2400 字符，选项标签 80 字符、描述 200 字符；
- `__http` 受 `http_tool_response_limit`、`http_tool_output_limit`、`http_tool_download_limit`、`http_tool_max_redirects`、`http_tool_max_url_chars`、`http_tool_max_headers` 和允许端口限制；
- `__speak` 受 `tts_timeout_s`（默认 120 秒）、`tts_max_chars`（默认 300，最大 10000，按规范化后的送读文本计）、`tts_max_duration_s`（默认 120 秒，最大 1800）及请求体 64 KiB 上限约束；播放端只保留固定读取块、约 10 KiB 预缓冲、固定 2048 原始字节切片、4 KiB 立体声输出块和 16 KiB I2S DMA 缓冲，内存不随文本或音频长度增长；默认 `.mpy` 部署用 `mpy-cross -march=xtensawin` 预编译 Viper 转换/统计函数，源码模式首次使用时安装并允许失败后重试；统计的 RMS 用 5-bit 移位平方和保持 32 位 Viper 安全，分辨率约 -60 dBFS；
- MCP 受 `mcp_max_servers`、`mcp_tool_limit`、`mcp_prompt_chars`、`mcp_args_limit`、`mcp_output_limit`、`mcp_response_limit`、每服务器 `max_tools` 和 `mcp_refresh_budget_s` 限制；
- 持久对话受 `conversation_max_chars` 和 `conversation_max_messages` 限制；
- 后台任务受 `background_max_jobs`（默认 4，最多 4 个 worker）、`background_thread_stack_kb`（默认 32，范围 8–64）和 `background_max_records`（默认 8 条，每条输出 4096 字符）限制；网页回合 worker 受 `web_turn_thread_stack_kb`（默认 32，范围 16–64）限制；
- 内置工具最多 `max_tool_calls`（默认 128，可在“设置 → Harness 行为”调整为 1–128）次连续调用；工具配额耗尽、协议/API 错误、执行超时/停止和 `max_turns` 耗尽时，错误、下一轮历史和界面提示都会附带本轮副作用清单：工作区路径及 `±字符数`（最多 20 个）、`MEMORY.md`、定时任务、Skill、后台任务、RTC/时区和 MCP 调用，另附最近 8 条工具调用，并提示先重读可能处于半改状态的文件；
- `input_limit` 拒绝过大的单次任务；
- 当前反馈轮至少保留任务、源码和观察结果；
- `response_limit` 限制非流式网络正文，`stream_response_limit` 限制 SSE 总字节，`stream_content_limit`（默认 1 MiB 字符）限制流式正文；
- `code_limit` 限制生成代码；
- `output_limit` 限制执行输出；
- `max_turns` 限制连续云端反馈（默认 64，可用 `/auto turns N` 调整）；
- 请求前后主动 GC；
- HTTP 拒绝压缩正文。

这些限制是稳定性措施，不代表可以阻止恶意代码消耗全部资源。
