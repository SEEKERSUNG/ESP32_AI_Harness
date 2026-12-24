# Changelog

## 未发布

### Added

- 新增管理员可选的 `__speak` 语音朗读工具：通过 DeepSeek `/v1/tools/tts`（`format=pcm`，24 kHz/16-bit/单声道）流式接收音频并写入 `I2S(0)`；提供固定缓冲、超时/字符/时长/请求体上限和取消清理，第一版保持同步 HTTP POST，不启用 WebSocket、压缩音频解码、自动朗读或后台语音队列；
- 新增 `tts_enabled`、`tts_url`、`tts_api_key`（仅保存于 `/secrets.json`）、`tts_voice_id`、`tts_filter_markdown`、`tts_normalize_text`、`tts_timeout_s`、`tts_max_chars`、`tts_max_duration_s`、`tts_volume` 配置及网页“设置 → 语音朗读”面板；提示词与原生工具描述会带出当前 `tts_max_chars` 和规范化状态，文本上限按规范化后的实际送读文本判断且不静默截断；
- 新增可选功放控制 `i2s_gain_pin`、`i2s_sd_pin`、`i2s_sd_active_low`、`i2s_gain_mode`（`high`/`float`/`low`），默认 `-1` 完全不触碰；绑定 SD 时先静音、以 50 ms 静音稳定 I2S 时钟、在真实音频前使能，播空 DMA 后在 `finally` 恢复静音并先于 I2S `deinit`，异常/取消同样静音；绑定 GAIN 时按模式驱动；
- `__speak` 返回 PCM 格式、peak/peak_dbfs/rms_dbfs/clipped_samples、规范化前后字符数、实测语速、`timings_ms`（`headers`/`first_pcm`/`first_i2s_write`/`drain`/`total`）及 SD/GAIN 处理结果；明确数字电平不能证明物理发声；
- 新增本地通用文本规范化：覆盖负数/小数、`°C`/`°F`/`℃`/`℉`/`°`、`%`、`hPa`/`kPa`、`mm`/`cm`/`km`/`kg`/`m/s`/`km/h` 等常见测量读法，不推断 `is_day=0 → 傍晚` 等业务语义；
- 更新中文/英文 README、命令手册、Web API/设置文档、架构、硬件接线、安全边界、开发测试说明、AGENTS 不变式和 `config.example.json` 示例；主机测试增至 921 项，并补充 `tests/test_speech.py` 与语音/API/界面/部署测试覆盖；

### Fixed

- 网页登录慢：`webauth.iterated_password_hash()` 在默认 10000 轮迭代 SHA-256 期间临时暂停自动 GC（最多 20000 轮）并在 `finally` 恢复，避免应用堆增大后反复全堆扫描把登录拖到 10–20 秒；MemoryError 时恢复 GC 重试。真机登录接口实测从约 10.17 秒降到约 0.41 秒；

### Changed

- 默认 README 改为英文（`README.md`），中文版移至 `README.zh-CN.md`；精简中英文 README 开头，以“让 AI 在单片机里自写代码控外设并进化”为主旨介绍项目，并同步文档索引入口；
- 降低常驻内存与回合 CPU：将网页 UI 的 HTML/CSS/JS 源移到 `device/harness/webui_*.{html,css,js}` 静态文件，运行时流式发送（固定 32 KB 读缓冲），不再把约 193 KB 字符串导入 MicroPython 堆；静态响应带 `ETag`/`If-None-Match` 304 校验并允许浏览器重新验证缓存，部署器清单、`--changed`、完整清理、备份回滚与设备安装检查覆盖这三个文件。真机空闲堆增加约 210–215 KiB（7,474,640 → 约 7.67–7.69 MB，约 +2.8–2.9%，含下列优化）；
- Agent 在回合同步缓存系统提示词与原生工具定义，缓存键覆盖相关配置、原始请求/摘要、TTS/I2S 字段和 Skill/Memory/MCP revision（含 MCP 工具列表变化），无 revision 的注入式测试桩自动绕过缓存；系统提示词/原生工具定义重建从约 43 ms/32 ms 降到命中约 0.9–2 ms（真机热身后），token 预算改走精确缓存。消息 token/字符统计合并为单次遍历，并用历史缓存避免每轮重复序列化工具调用与 thinking 块；
- 空闲调度快路径：`Scheduler.has_due_candidates()` 在读取 RTC 前跳过空任务表或全部禁用/无 `next_run` 的任务，真机约 56 µs/次替代约 1.9 ms 的 `clock.snapshot()`（10 Hz 空闲循环约节省 20 ms/s）；仍有候选任务时保持原有时钟/到期语义；
- TTS 为可选懒加载模块：禁用 TTS 时不会为了构建提示词或报告状态而导入 `speech.py`（节省约 18 KB 及导入时间）；启用时首次需要即导入并正常缓存；
- 新增部署清单/清理/备份静态资源、Web 流式响应、ETag/304 校验、提示词/工具缓存失效、禁用 TTS 不导入语音模块与空闲调度快路径测试；主机测试 932 项全部通过；
- 进一步降低循环插桩开销：`for ... in range(...)` 改为 256 轮一组的原生 `range` 分块（捕获内建 `__h_range__`，每组先 `__h_poll__()` 完整检查；保留参数只求值一次、`continue`、空 range 和目标变量最后值语义，支持普通缩进体与单行 suite；带 `break`/`else`/复杂格式回退 `DeadlineRange`）；`while` 改为内联计数门 `while ((__h__ := __h__ - 1) or __h_poll__()) and (<条件>):`，快路径无 Python 调用，函数/类在首次使用前自动声明一次 `global __h__`（末尾双下划线避免类名改写），显式 `__harness_check()` 与 while 共用 `scope["__h__"]` 的 1–32 轮自适应预算；参考板 30,000 次循环微基准：`range` 约从 399 ms 降至 162 ms（与原生 range/预建 tuple 约 156–167 ms 持平，约 2.5 倍），`while` 从约 580–635 ms 降至约 383–399 ms（约 1.5–1.6 倍，原生 while 约 262 ms），单行 range 约 162 ms；函数/类内超时、赋值表达式条件、嵌套循环和类体作用域均通过实机验证；新增对应测试，主机测试 937 项全部通过；

## 0.6.13 - 2026-12-16

### Fixed

- `/state/background.json` 持久化白名单补上 `stopped_by_request`：`BackgroundStore._serialize_job()`/`_normalize_job()` 现在保存并恢复 `stopped_by_request` 与 `stop_reason`，Web/模型/串口停止后的任务在重启恢复后仍能区分“已请求停止的取消”；`stop_requested` 仍是仅运行时的待处理标志，重启后清零；
- `__background status` 输出补上 `stopped_by_request` 和 `stop_reason` 字段；串口 `/background status ID` 改为显式输出 `stop_requested`、`stopped_by_request` 和 `stop_reason`，未设置时显示 `<none>`；
- AUTO 交付或手动继续后，`BackgroundPool.take()` 会把已交付任务移出配额和 `/api/status.backgrounds` 列表，但在内存中保留最近 4 条 `phase=delivered` 的有界副本（输出尾部最多 2048 字符，不占 `background_max_records`，重启后清除）；`/background status ID` 和 `__background status` 仍可按 ID 复查已交付任务的停止信息和输出尾部；
- 文档同步持久化字段、状态输出和已交付任务复查行为；版本升至 `0.6.13`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.12 - 2026-12-15

### Fixed

- 后台任务 `task` 为空导致 `/background status` 显示 `<unknown>`：`--create_background_job` 在 `Agent.ask()` 尚未填写 `last_user_index` 时回退到 `last_task`，再回退到最近真实用户消息；AI 在模型回合内启动的后台任务现在也能保留原任务摘要；
- 后台停止可观测性：新增 `stopped_by_request` 字段并保留 `stop_reason`；任务停止完成后 `stop_requested` 仍清除，但 `/background status`、`/api/status.backgrounds` 和摘要行会标明这是已请求停止的取消，并显示原因；
- 文档补充 MicroPython GIL 限制：纯 Python CPU 循环不可抢占，多个 CPU 型后台任务或与前台 CPU 循环并行时会相互拖慢，纯 sleep 任务释放 GIL；CPU 密集任务应优先前台或一次只运行一个后台 CPU 任务；
- 文档补充协作停止语义：`ExecutionCancelled` 会执行 `try/finally`，但循环后的顶层语句不会执行，停止收尾必须放在 `finally`；
- 版本升至 `0.6.12`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.11 - 2026-12-14

### Fixed

- 新增 `wifi_maintain_timeout_s`（默认 5s，1–30s），主线程断线重连的单次等待低于 `run_on_main()` 的 10s 接受窗口；重连前若已有排队的 main-thread handoff 则直接跳过本次维护，避免窄窗口内 handoff 超时；
- 版本升至 `0.6.11`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.10 - 2026-12-14

### Fixed

- `load_manifest()` 拒绝合法 JSON 但非对象的清单（如 `[1,2]`），不再在 `--changed` 比较时抛 `AttributeError`；此类清单会降级为完整部署；
- `save_manifest()` 改为同目录 `.tmp + os.replace()` 原子替换，失败时清理临时文件并保留旧清单；
- `prune_backups()` 在比较保护备份前统一 `resolve()`，修复 Windows 8.3 短名下 `--changed` 备份清理多保留一份的问题；
- `device_is_fully_installed()` 只要求 `boot.py`/`main.py`；使用私有 CA 路径并删除 `/ca.pem` 时，`--changed` 空跑不再误触发完整部署；
- `.mpy` 版本探针失败关闭的错误信息加入可直接执行的 `python tools/deploy.py --port <PORT> --allow-unverified-mpy` 示例；
- 版本升至 `0.6.10`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.9 - 2026-12-12

### Fixed

- 串口主线程网络维护：`service_network()` 在有待处理串口输入（含未完成行）时跳过重连；Wi-Fi 维护和 NTP 分别持有 turn lock，NTP 在后台任务/回合期间不运行；`web_boot_timeout_s` 加入 1–120s 钳制；网络维护外层增加异常保护和每分钟一次的提示节流；`_query_status()` 的 `sta.isconnected()` 不再把驱动异常抛进 `idle()`；
- `/api/rewind` 在 detached worker 中接收请求，但基础快照重写通过 `run_on_main()` 交给串口主线程，900K 对话重写期间分块 `feed()` 正常工作；
- 部署回滚闭环：备份 `/ca.pem`；回滚先删除本次已上传的文件，再恢复原文件；`--changed` 无变化时检查设备清单产物，换板/刷机/恢复出厂后自动改走完整部署；`.mpy` 版本探针不可用时默认失败关闭，新增 `--allow-unverified-mpy`，首次 exec 与提示符竞争时自动重试一次；备份清理按 `YYYYMMDD-HHMMSS` 精确匹配、按 mtime 排序并保护本次新建备份，不再删除 `backups/harness-notes` 等用户目录；
- Web 登录：密码哈希改在 detached 单飞 worker 中执行，accept 线程不再承担 10000 轮 SHA-256；旧单轮哈希升级写盘失败时恢复 RAM 中的旧值；限速表满时不再淘汰仍在锁定中的 IP；
- Web 配置：`max_tokens` 和 `temperature` 的网页写入补齐上限；`_compact_worker` 增加外层异常响应；Web server 启动失败或线程异常退出时清除过期的 `stack_kb`；网页回合 worker 栈下限提高到 16 KB，与 Web server 一致；
- 配置加载归一化字符串/列表默认值，`http_tool_allowed_ports` 会过滤非法端口；`_query_status()` 防御驱动异常；
- 工作区 `_walk()`/`_remove_tree()` 改为显式栈，移除深度限制后不再受 Python 递归上限影响；返回值增加 `delta_unit`，文本写入/替换为 `chars`，删除/清空/二进制为 `bytes`；
- OpenAI 官方 endpoint 的流式请求加入 `stream_options.include_usage`，兼容网关不受影响；`parse_tool_call()` 用原始 fenced body 做上限检查，避免为多 MiB 参数再 `json.dumps()` 一份；
- 无人值守 `__ask` 最多连续 3 次，超过后返回“自行假设继续”；定时任务阻塞提示会带出其他到期任务数量；
- `tools/check.py --quick` 加入 `test_ports` 和 `test_serial_console`；快速设备冒烟更新 `/smoke`、后台线程和 20 µs 阈值的说明；
- 文档同步网络维护/重写交接/部署回滚/登录 worker/栈下限/配置归一化和测试数量；版本升至 `0.6.9`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.8 - 2026-12-10

### Fixed

- `estimate_tokens()` 改为保守上界：额外 UTF-8 字节按 1 token 计，2 字节的拉丁/西里尔/希腊文不再被明显低估；混合 ASCII/CJK 可能略高估；
- Web 登录密码改为随机盐 + 10000 轮迭代 SHA-256，旧单轮哈希在首次成功登录后自动升级；失败登录不再在 accept 线程 sleep；限速表新增 `web_login_max_ips`（默认 16），`retry_after()` 不再为未知 IP 创建条目；
- 串口输入保留 Tab；非法/截断 UTF-8 以替换字符显示而不是静默丢字；`serial_console` 的回显过滤在流不匹配时重新输出已匹配前缀，避免吞掉真实输出；
- `clean_tmp()` 删除文件时立即失效模块缓存，并用删除过程累计的字节数计算 delta，不再遍历整个工作区两次；
- 加载配置时归一化所有数值/布尔默认值并钳制安全相关范围（`max_tokens`、`web_port`、`stream_content_limit`、`max_turns`、`web_login_max_ips` 等）；`ca_file` 禁止位于 `/workspace`，避免模型通过 `__workspace` 改写 TLS 信任根；
- `ConversationStore` 增加内部锁，save/load/clear 不再完全依赖 `Application.turn_lock`；
- OpenAI 兼容流式/非流式响应采集 `usage`（prompt/completion/cached tokens）到共享模型元数据；`_convert_messages()` 丢弃不匹配任何前置 `tool_calls` 的孤立 tool 结果；Anthropic 移除未使用的 `last_usage` 字典；
- 正则 `find` 两条路径统一按匹配行计数；MCP `tools/list` 检测重复 cursor，`_read_json` 允许恰好等于上限的正文，收窄 `_looks_modern` 判定；
- `split_url` 正确处理无斜杠的 query（`https://host?q=a@b`）并拒绝空格；HTTP 头解码改为替换非法字节；`is_public_ipv4` 补充 IETF/AS112 特殊段；
- `/api/setup` 在后续步骤失败时同时回滚磁盘配置；`/api/auto` 保存失败恢复内存旧值；`web_turn_thread_stack_kb` 在启动线程前再次钳制 8–64；Web 单连接慢请求占用 accept 线程的时间明确记录在文档；
- `--changed` 无源码变化时也会清除 `/maintenance.flag`，不再把维护模式留在设备上；
- 部署测试补上默认 `.mpy` 成功路径；`--quick` 测试列表加入 deploy/workspace/mcp/schedule/web_auth/web_http；新增真实 `Application` 的 `ConfigDraft` 原子应用测试；
- 文档同步：README.en `max_turns` 64/1–128、SECURITY.md 版本与 detached worker/所有 `while` 描述、architecture/development/safety 的响应头超时差异、safety 内置工具清单与工作区配额措辞、commands 的 `/workspace run` 与下载配额、mcp 保留头和协议版本说明、workspace 正则 `matches` 语义、web/setup 的迭代哈希/CA 路径/数值钳制说明；
- 版本升至 `0.6.8`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.7 - 2026-12-10

### Fixed

- 网页回退先校验并成功截断历史，最后才丢弃 ready 后台结果；`index/count` 非法或 `rewind_to()` 拒绝时结果保持不变；
- 网页回合线程创建失败（栈分配耗尽）时返回可重试的 503，不再退回 accept 线程同步执行整回合；
- Wi-Fi 重连、AP 回退和周期 NTP 移到串口主线程的 `idle()`（最多每秒一次），不再由 Web accept 线程执行；`web_enabled=false` 或 Web 启动失败时维护仍然工作，重连不再阻塞 HTTP；`web_enabled=false` 时不启动恢复 AP；
- 流式正文改用独立的 `stream_content_limit`（默认 1 MiB 字符），不再用非流式的 `response_limit`（64 KiB）在完整输出并计费后拒绝长回答；SSE 单行上限从 8 KiB 提高到 32768 字节，避免大工具参数/签名被误判为协议错误；
- `time.sleep_us()` 在插桩执行中保留微秒精度：整毫秒走 `sleep_ms()`，余数忙等并定期 poll，不再把亚毫秒延时放大/截短到 1 ms；
- 执行器识别 `import micropython as mp` 的 `@mp.viper`/`@mp.native`，不再向 viper 函数注入 `__h_tick`；
- `auto_source_is_safe()` 按缩进区分循环/函数出口，内层 `for` 的 `break` 和嵌套 `def` 的 `return` 不再被当作外层 `while True` 的退出；
- `BackgroundPool.take()` 只在锁内标记 `committing`，提交回调（可能重写对话）在锁外执行；提交失败清除标记并保留 job；后台结果去重扫描整个有界历史，不再只看最近 8 条；
- 对话基础快照重写通过分块写入器每 8 KB 调用 `feed()`，900K 重写（约 34 秒）不会再触发 30 秒看门狗；
- `__workspace read` 按 8 KB 块流式扫描，只保留请求窗口和总字符数；`find` 在读取第一个文件前检查字节预算，超预算文件只读取剩余预算前缀；
- Workspace 路径规则与网页文件管理器统一：允许空格和非 ASCII，不再限制目录层数；拒绝删除 `/workspace/tmp` 容器；网页文件查看在超过 512 KB 时直接返回 413，不再先加载整份文件；
- 损坏的 `config.json`/`secrets.json` 会改名为 `<name>.bad` 并用默认值继续启动，串口打印警告；`tls_verify` 采用失败关闭语义，只有显式 `false` 才关闭证书校验；
- MCP `read_resource`/`get_prompt` 复用启用判断：`mcp_enabled=false` 或服务器 `enabled=false` 时拒绝初始化，不再发送其鉴权头；
- `__http download` 直接把 `http_tool_download_limit` 作为 HTTP 读取上限，64K–256K 的文件不再被完整接收后才拒绝；
- 部署清单改为 `build/manifests/<端口>-<mpy|src>-<编译器版本>.json`，两块板/恢复出厂/模式切换不再误判“无变化”；完整部署备份并清理 `/harness` 中源码已不存在的模块；mpy-cross 只通过 `sys.executable -m mpy_cross` 调用，并在部署前把探针字节码版本与设备 `_mpy` 比较；
- 版本升至 `0.6.7`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.6 - 2026-12-09

### Fixed

- 无人值守停摆可见化：定时/AUTO 回合遇到待执行代码、Skill 提案或待回答问题时会发出一次有界 notice，并在 `/api/status.pending_block` 暴露原因；`__ask` 在无人值守回合不再创建 `pending_question`，而是返回“按最合理方案继续”的工具观察；手写问题块也不会转成 pending question；
- 部署回滚只在设备真正被修改后执行：新增 `device_touched`，备份/确认阶段失败或 Ctrl-C 不会触发无意义的全量恢复；回滚异常不会吞掉原始错误；
- `/maintenance.flag` 纳入普通部署备份，并把删除标志移到所有复制和目录检查之后；失败时板子保持维护模式，不会用不完整的新代码启动；
- `--clean` 的 VFS 备份会打印明文密钥警告并尽量限制目录权限；新增备份保留策略（`vfs-*` 保留 3 份，`harness-*` 保留 5 份）；
- `/undo`、`/rewind` 和 `/api/rewind` 也移出 accept 线程，避免基础快照重写阻塞状态/停止请求；
- `_send_turn_error` 增加已发送/已关闭保护，避免同一连接写第二个响应头；
- Web 服务器栈改为 32/24/16 KB 重试，`start_thread()` 返回实际栈大小，状态页新增“Web 栈”并显示 `/api/status.web_stack_kb`；
- 设备目录清单改用 JSON 编码，文件名包含 `|` 或换行时不再解析错误；
- `docs/setup.md` 补充 `--clean --yes` 会跳过确认、执行前必须核对端口的警告；
- 版本升至 `0.6.6`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.5 - 2026-12-09

### Fixed

- 无人值守回合不再阻塞串口确认：新增 `Application.unattended_turn()` 统一判断 AUTO 续跑和定时提示词回合；Workspace 脚本确认补上同一判断（之前完全没有检查，AUTO 续跑也会卡住），非 `auto` MCP 调用和工作区脚本直接取消，Skill 提案保持待处理，不再占着 `turn_lock` 让后续定时/网页/串口回合全部 busy；
- 网页长命令移出 accept 线程：`/api/command` 的 `/continue`、`/run`、`/test`、`/search`、`/http`、`/workspace run`、`/mcp` 非只读操作现在使用 detached worker；`/api/test`、`POST /api/mcp` 写入和 `/api/mcp/refresh` 也分离执行。执行期间状态轮询、`/api/stop` 和后台停止仍可达，长命令按回合语义暂存设置；
- 部署器先编译后动设备：`build_mpy()` 和产物校验移到任何设备删除之前，`mpy-cross` 缺失或编译失败时板子保持原样；删除前把 `/harness`、`boot.py`、`main.py` 备份到 `backups/harness-<时间>/`，复制失败自动回滚；
- `--clean` 加固：执行前打印目标设备和 Flash 信息，把整个 VFS 备份到 `backups/vfs-<时间>/`，要求输入 `CLEAN`（非交互需 `--yes`）；README/docs 明确说明会删除配置、密钥、MCP、`MEMORY.md`、技能、工作区、会话/定时状态和启动文件，随后只重新部署 Harness、启动文件和公共 CA；
- 敏感文件保护覆盖原子写临时文件：`/secrets.json.tmp`、`/mcp.json.tmp` 及根目录下同类变体不再可读/下载，列表标记为敏感；启动时对 `config.json.tmp`/`secrets.json.tmp`/`mcp.json.tmp` 尝试恢复或清理，避免掉电/看门狗复位后泄露 API Key、Wi-Fi 密码或 MCP Header；
- Web 服务器线程改用 `threads.start_thread()`：与后台/回合 worker 共用 `_thread.stack_size` 锁，并按 32/24/16/12/8 KB 重试，避免并发启动时拿到错误栈大小或 32 KB 分配失败后 Web 服务起不来；
- 版本升至 `0.6.5`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.4 - 2026-12-06

### Changed

- 取消 MEMORY.md 的总大小限制（原 `memory_char_limit=8192`）和单次 append/replace/match 限制（原 `memory_append_limit=2048`）。完整 MEMORY.md 现在每轮注入系统提示词；因为每个字符都会发送，仍建议保持简洁；
- `__memory read` 的工具输出仍受 `tool_output_limit`（默认 4096 字符）限制并带截断提示，完整内容已经在系统提示词中；`/memory`、`/status` 和 `__memory action=summary` 不再显示 memory 配额；
- 旧配置中的 `memory_char_limit`/`memory_append_limit` 键会在加载时移除并重新保存；
- 版本升至 `0.6.4`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.3 - 2026-12-06

### Added

- 网页状态页新增“Flash 剩余”：`/api/status` 返回 `flash_free` 和 `flash_total`（来自 `os.statvfs("/")`），页面显示可用文件系统空间；不可用时显示 `-`，不影响状态轮询。版本升至 `0.6.3`，User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.2 - 2026-12-06

### Changed

- 取消 Workspace 的存储配额：不再限制单文件大小（原 `workspace_file_limit=131072`）、工作区总字符（原 `workspace_total_limit=2097152`）和文件数量（原 `workspace_files_limit=64`）。`write`/`append`/`replace`/`write_bytes` 只受 VFS 剩余空间限制，`/workspace run` 读取完整脚本，`find` 不再按单文件上限跳过文件；`__workspace action=summary`、`/workspace` 和 `/status` 不再显示配额；
- 旧配置中的三个配额键会在加载时从内存和 `config.json` 移除；仍保留 `workspace_read_limit`（单次读取/分页，默认 131072）和 `workspace_list_limit`（单次目录列表，默认 100）作为响应/内存边界；
- 网页文件页的查看/编辑/下载单次最多 512 KB、上传请求体最多 1 MB；这是 HTTP/浏览器内存边界，不是工作区存储限制。通过 `__workspace` 或生成代码写入的文件不受这些传输上限约束；
- 版本升至 `0.6.2`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.1 - 2026-12-06

### Fixed

- 修复网页 `/compact` 在长历史上触发看门狗复位（表现为返回登录页、网页会话丢失）：`pump_main_request` 之前对所有主线程 handoff 设置 `execution_active=True`，使整个压缩期间 HTTP 接收循环里的 `feed()` 全部变成空操作；超过 30 秒的摘要请求因此复位。现在只有生成代码/工作区脚本 handoff 传 `hold_feed=True`，压缩和普通维护 handoff 保持看门狗可喂；`Agent.compact(feed=...)` 还会在分片构建前、构建后和摘要请求后显式喂狗。实测 291 条 / 135217 字符历史压缩为 4 条 + 3629 字符摘要，耗时 35.2 秒，未复位，期间 `/api/status` 轮询正常；
- 版本升至 `0.6.1`；User-Agent 仍为 `esp32-harness/0.6`。

## 0.6.0 - 2026-12-05

### Added

- 网页回合工作线程：`/api/chat`、`/api/continue` 和前台 `/api/run` 现在把长回合交给独立 worker 线程，Web 线程立即回到 `accept`；writer 标记为 `detached`，由 worker 负责关闭。回合进行中状态、历史、配置读取、任务列表、文件读取、`/api/stop` 和后台停止仍可正常访问，不再排在长连接后面。线程创建沿用 32/24/16/12 KB 栈重试，失败时退回原来的同步执行；新增 `web_turn_thread_stack_kb`（默认 32，范围 8–64）；
- 回合中设置暂存：`POST /api/config` 在模型回合进行时写入 `ConfigDraft`，`GET /api/config`、状态页和设置表单立即显示暂存值并标记 `config_pending`，回合结束时在 `config_lock` 下原子替换内存配置、保存文件并执行 `reload_llm`/`http.close`/后台限额刷新/时区重排/MCP 重载。网页密码仍只能在空闲时修改，避免暂存期间旧密码继续有效造成误解；
- 回合中停止：`POST /api/stop` 现在也能取消 detached 的网页回合，worker 在下一个网络检查点消费 `stop_requested`；浏览器停止按钮先发 `/api/stop` 再中止流，前台执行器的 `cancel_check` 同样生效；
- `/compact` 网页执行也移到 worker：压缩的摘要请求仍通过 `run_on_main` 在串口主线程执行，但 Web 线程可以继续服务状态/设置请求，不再在压缩的十几秒内整站卡住；
- 后台任务与上下文编辑规则：后台任务 `queued/running` 时，网页和串口的 `/rewind`、`/undo` 明确拒绝并提示先 `/background stopdiscard`；只有 `ready` 结果时要求网页 `confirm_background=true` 或串口确认，确认后才丢弃结果，不再静默丢失。`/compact` 只做摘要、不删除未摘要消息，后台任务运行时仍允许，网页和串口行为一致；
- 状态轮询开销：`Agent.context_usage()` 增加按历史列表/长度/摘要长度失效的 token/字符缓存，Web 状态页在回合中每 5 秒轮询时不再重复遍历整段历史；`tick()` 在模型回合进行时跳过 NTP 同步，避免校时插入流式请求；
- 版本升至 `0.6.0`，User-Agent/MCP 客户端版本更新为 `esp32-harness/0.6`。

## 0.5.0 - 2026-12-05

### Added

- 上下文持久化改为“基础快照 + 追加日志”：正常回合只把新增消息追加到 `<conversation>.log`，不再每次重写整份 JSON；基础文件只在压缩、回退、裁剪、摘要/锚点变化或日志达到 64K/64 条预算时重写。每条日志带递增 `seq`，加载时先读基础快照再重放新记录，基础重写后的 `seq` 水位线避免重复；断电留下的半条记录会被忽略并强制下一次重写。实测基础重写 200K 约 8 秒、900K 约 34 秒，追加小记录只需毫秒级；
- 自动压缩触发条件扩展：除 `auto_compact_tokens` 外，历史接近实时 `history_messages`（默认 2000）/`history_chars`（默认 900000）时也会触发；持久化快照大小不再参与触发，避免 200K 的恢复窗口把 1M 上下文/768K 压缩阈值变得没有意义；
- 分片合并摘要：从最旧消息开始按 `summary_input_chars` 切片（最多 `compact_chunk_limit` 片），每片与已有摘要合并，只删除已完整进入摘要的最旧前缀；分片失败或取消时未摘要消息继续保留，observation 在摘要输入中截断到约 4K 字符；
- 硬裁剪可见性：`_build_messages`/`_trim_history` 丢弃未摘要消息时通过 notice、`/context`、串口 `/status` 和网页状态报告数量；持久化基础文件记录 `dropped_messages`，恢复时作为 session note 注入摘要，明确说明快照不完整；
- 网页对话 Markdown 渲染：assistant 正文现在支持标题、粗体/斜体、删除线、行内代码、无序/有序列表、引用、分隔线、链接和管道表格，代码围栏仍渲染为可折叠代码卡，并嵌入同一条 assistant 气泡内部，不会把前后正文拆成多个气泡。模型文本先做 HTML 转义再解析 Markdown，链接只允许 `http(s)`、`mailto` 和站内路径；流式增量按约 24ms 合并重绘，避免每个 token 重建 DOM；
- Anthropic Messages 协议加固：`AnthropicClient` 现在始终走 SSE（`complete()` 也内部流式），避免长回答期间阻塞 TLS 读取触发看门狗；`tool_use` 的 `input_json_delta` 只在 `content_block_stop` 后解析，零参数工具按 `{}` 处理；`stop_reason=max_tokens` 时不再返回/执行半截工具调用；同批工具结果合并为一条 user 消息、`tool_result` 排在文本前、失败/超时带 `is_error`、空输出写成 `(no output)`，工具调用与结果之间的事件文本并入同一消息；扩展思考的 text/`thinking`/`redacted_thinking`/`tool_use` 块按原始顺序随原生工具调用原样回传（thinking 带 `signature`）；新增 `prompt_cache`（默认开启）在 system 末尾和最近 `tool_result` 末尾打两个 `ephemeral` 断点，DeepSeek Anthropic 端点自动跳过；`usage` 的输入/输出/缓存读写 token 会显示在串口模型结果、网页模型事件和 `/api/status.model.usage`；未闭合代码围栏的错误现在带围栏序号、起始行号、语言、扫描字符数和 `max_tokens` 截断提示；上下文达到 `context_tokens` 的 90% 且未开启自动压缩时会提前提示开新会话或 `/clear`；
- 可自定义上下文长度与自动压缩阈值：网页“设置 → Harness 行为”新增 `context_tokens`（1024–2000000，默认 200000）、`auto_compact` 开关和 `auto_compact_tokens`（默认 150000，必须小于上下文长度）。`/api/config` 返回并校验这三个值，`/context` 和状态页继续使用新的上限/阈值；自动压缩仍然在每次请求前按 `auto_compact_tokens` 估算触发；
- 网页侧边栏与分区改版：桌面端可收起的左侧导航（状态/对话/任务/Skill/文件/设置，任务和设置带子项），窄屏为带遮罩的抽屉并记住收起状态；对话输入框直接执行 `/` 命令，不再单独提供命令页；Thinking/AUTO 移到输入框左侧的单行紧凑区域，输入框默认一行，手机隐藏 Thinking 文字标签并按实际输入框高度调整聊天底部留白；状态页集中显示网络、堆、上下文占用、后台任务，并提供清空对话/压缩上下文按钮；设置拆成网络、模型、MCP、网页搜索、Harness 行为、安全和恢复出厂设置分区。新增 `GET /api/skills`（`?name=` 读取单个 `SKILL.md`）、`GET /api/files`、`/api/files/read`、`/api/files/download`、`/api/files/write`、`/api/files/upload`、`/api/files/mkdir`、`/api/files/rename`、`/api/files/delete`。文件页浏览整个 VFS：`/workspace` 可写，系统文件只读且不可重命名/删除，`/secrets.json`、`/mcp.json` 不可读/下载；上传仅支持 UTF-8 文本，单文件受 `workspace_file_limit` 约束，下载最大 256 KB。`/api/status.history.summary_chars` 供状态页显示压缩摘要大小；文件上传/写入的请求体上限按 `workspace_file_limit` 放宽（最多 262144）；
- 对话气泡按事件拆分：每个模型请求的 thinking、每次工具调用、每次工具结果、代码围栏、正文文本段、执行结果、问题卡、Skill 提案和代码确认卡各成独立紧凑气泡，不再把所有内容包进一个助手卡片；历史中的 `Local tool result for ...` 也还原为工具结果气泡；实时流式和刷新后的历史使用同一套拆分规则；
- `__workspace` 增量编辑：新增 `append` 和 `replace`（唯一 `match`，`all=true` 全部替换，空 `content` 删除匹配）。系统提示词和工具说明现在建议：需要多轮调试的较长程序先写入 `/workspace/tmp`，之后只发送改动片段并 `run` 存储文件，避免每轮重新输出完整程序；短小的一次性程序仍用普通 python 代码块。`write`/`append`/`replace` 不执行代码，`run` 的确认/AUTO 规则不变；
- 设备自有回合的网页停止：`/api/status.turn_busy` 为真时，即使本页没有打开的流也显示“停止”按钮；`POST /api/stop` 给串口、AUTO 自动继续和定时任务设置主线程协作取消标志，在 `Application.check_cancel()` 的下一个网络检查点生效，也会让主线程执行器在 `__harness_check()`、插桩后的 `range`、所有 `while` 条件或 `time.sleep()` 检查点返回 `cancelled`。取消后定时任务记为失败，自动继续结束，页面刷新历史并隐藏按钮；浏览器自己的 `/api/chat` 流仍通过关闭请求停止；
- 后台任务“停止并丢弃”：`__background action=stop_discard`、`/background stopdiscard [ID]`、网页每个任务的“停止并丢弃 #N”和“停止并丢弃全部”，以及 `POST /api/background/stop {"discard":true}`。排队任务立即移除；运行中任务标记 `discard_on_finish`，在协作检查点结束后直接移除，不产生 ready 结果，不会被自动继续/手动继续，也不会在重启后恢复为 error/ready 记录；
- 定时任务：新增 `schedule.py`、`/state/schedules.json` 持久化和 `__schedule` 内置工具（list/get/create/update/delete/enable/disable/run）。支持一次性（`delay_s` 或本地 `at`）、固定间隔（`every_s`）和每天本地时间（`at=HH:MM`）；提示词任务到点后执行一个正常 Agent 回合，代码任务到点后创建后台任务；AI 创建、修改、启用或立即运行代码任务需要 AUTO，停用/删除不受限。串口主线程在 `Application.idle()` 中逐个执行，RTC 无效时跳过；失败 60 秒后重试、最多 3 次，重复任务错过多次只补跑一次；新增 `/schedule`、`GET/POST /api/schedules` 和网页“任务”页的新建/编辑/启停/立即运行/删除，状态通过 `/api/status.schedules` 和 `schedule_seq` 同步；
- `__time` 写入与时间区管理：`action=set` 支持本地 `at` 或 UTC `epoch` 写入 `machine.RTC()`（始终保存 UTC），`action=timezone` 修改 `timezone_offset_minutes` 并重排每日定时任务；保留默认 `read` 行为；
- 网页“任务”页：后台任务气泡从聊天流移到底部“任务 → 后台任务”，位置固定，不再随新回复漂移；同一页下方管理定时任务；
- `docs/openai.md`：补齐 OpenAI 兼容 Chat Completions 的端点、Header、thinking、流式工具调用、重试和限制说明，与 `docs/anthropic.md` 对称；
- 自动校时与 `__time` 工具：联网成功后自动通过 NTP 校时，启动时立即尝试，之后按 `ntp_sync_interval_s`（默认 21600 秒/6 小时，0 表示仅首次）刷新，失败 60 秒后重试；新增 `ntp_server`、`ntp_sync_interval_s`、`timezone_offset_minutes`（默认 480，UTC+8）配置及网页“行为”设置。`__time` 直接读取 RTC 的 UTC 时间，返回本地 ISO 时间、UTC、epoch、星期、时区偏移和有效性，模型可用原生或文本工具调用回答当前日期/时间；RTC 本身仍保存 UTC，时区只影响显示，不处理夏令时；
- 思考文本默认显示：`show_thinking` 默认值改为 `true`，出厂设置或首次启动后 High/Max 思考模式的 reasoning 会直接显示，不再出现“显示 High 但看不到思考”的观感；仍可用 `/thinking show off` 或网页“显示思考文本”关闭；
- Anthropic 协议的 DeepSeek 思考参数：`AnthropicClient` 检测 DeepSeek 模型或 `deepseek.com` 端点后改发 DeepSeek 的 `thinking: {"type":"enabled"}`（关闭时显式 `disabled`），不再发送会被 DeepSeek 忽略的 Anthropic `adaptive`/`output_config`；修复切到 DeepSeek Anthropic 兼容端点后显示 High 但实际未思考的问题；
- 网页搜索简化为 AUTO / Bing 两种：移除独立 DeepSeek Search API、`search_url` 和 `search_api_key` 专用 Key，也移除显式的 Anthropic/OpenAI/DeepSeek 选项。`search_provider=auto` 跟随模型 API——Anthropic 使用 Messages API 的 `web_search_20250305` 服务端工具，OpenAI 官方端点使用 Responses API 的 `web_search`，DeepSeek 直连端点使用 `deepseek_web_search` 服务端工具（显式关闭 thinking），OpenCode Go 和其他兼容端点使用 Bing 免 Key 搜索；原生搜索通过一次有界的独立 API 请求执行，失败时自动回退 Bing。显式 `bing` 不回退。Bing 优先请求 `&format=rss`，RSS 无结果或失败时再解析 HTML，并正确区分转义 HTML 标签与 `<`/`>` 比较文本。网页设置只显示 AUTO/Bing 和实际生效提供方；`/search provider` 同步只接受这两个值；`/api/config` 返回 `search_provider_effective`/`search_provider_fallback`；新增 `search_bing_rss`、`search_answer_limit`、`search_native_max_tokens`、`search_anthropic_tool`、`search_openai_tool` 配置；旧 `search_url`/`search_api_key` 在配置加载时从内存中移除；
- 更多板载资源 API：新增 `api.pwm`（`machine.PWM`，占空比 0–65535，仅限 `/peripherals pwm <pin>`）、`api.touch`（`machine.TouchPad`，仅限 `/peripherals touch <pin>` 的 GPIO1–14）、`api.rtc`（读取始终可用，写入需 `/peripherals rtc write on`）、`api.pulse.measure`（`machine.time_pulse_us`，用于 HC-SR04 等，要求引脚在 `allowed_gpio_pins` 且先设为输入）和只读 `api.system`（内部温度 `esp32.mcu_temperature`、唤醒/复位原因、唯一 ID、CPU 频率、运行毫秒）；`pwm_pins`/`touch_pins`/`rtc_write` 加入配置和 `/peripherals`，所有旧外设检查继续生效；
- SPI 显示支持：`/peripherals spi <id> <sck> <mosi> <miso|-> [freq] [hw|sw]` 现在默认使用硬件 `machine.SPI`，写入型设备可用 `-` 省略 MISO；`api.spi.write/read/transfer` 在只配置一条总线时可省略 bus 参数；SPI/I2C/UART 数据接受 `memoryview`；新增 `/peripherals transfer <bytes>` 调整 `peripheral_max_transfer`（最高 4096）；`device.info()` 增加 CPU 频率、唯一 ID 和复位原因；`import device` 作为兼容别名可用；
- 原生 function calling：OpenAI 兼容端点使用 `tools`，Anthropic 使用 `input_schema`；Agent 消费 `tool_calls` / `tool_use` 并以原生 assistant/tool 消息回传结果，流式累积工具参数，空正文但有效工具调用不再被误判为空响应。端点拒绝原生工具时自动回退文本 `tool` 块；新增 `/native on|off` 和 `native_tools` 配置；
- 生成代码硬件 API：执行器注入受控全局 `api` 对象（`api.status/available`、`api.gpio/spi/i2c/uart/neopixel/adc`），工作区脚本和后台任务同样可用；所有调用继续受 `peripherals_enabled`、保留引脚、`allowed_gpio_pins`、已配置总线和 `peripheral_max_transfer` 限制，`import api` 兼容旧代码。系统提示词明确可用 `api` 驱动 ST7735 等外设，但不得 `import machine`；
- 工作区脚本后台运行：`__workspace action=run` 新增 `background=true`，串口新增 `/workspace run bg <path> [timeout]`；后台默认使用 `code_timeout_max_s`，短任务仍优先前台，只有长任务才建议后台并说明原因；
- 上下文回退：`/undo [N]` / `/rewind [N]`、网页顶栏“回退”和每条用户消息的“回退到这里”；删除第 N 条最近真实用户消息及其后的全部回复，同时清除待执行代码、Skill 提案、待回答问题和最近执行结果。历史消息新增持久化 `kind` 标记，旧历史按已知观察前缀推断，避免把工具/执行记录当成用户消息；
- 多后台任务：`background_execution`（默认 `true`）现在可创建多个后台任务，每个任务在独立 worker 线程执行，最多同时运行 `background_max_jobs` 个（默认 4，可设 1–4），其余 `queued`；串口主线程保持空闲，可继续对话、前台运行代码或处理网页请求。`/api/status.backgrounds` 返回每个任务的编号、备注、`queued/running/ready/error`、耗时、超时、停止状态和有界结果，`background` 保留单任务兼容视图；网页按任务显示卡片并分别继续/停止/丢弃，自动继续逐个提交。`/api/run` 支持 `mode=foreground|background`；`/api/continue` 支持 `id`；`/api/background/stop|discard` 支持 `id`/`all`。任务记录在 `/state/background.json` 中有界保存，重启后未完成记录显示为 error 且不会自动重跑；
- 执行并发隔离：新增共享 `ExecutionRuntime`，按线程 ID 路由 `time.sleep*`、`print` 和嵌套 `exec` 的 `__harness_check`，使 worker 输出不串线、前台与多个后台任务可同时协作停止；后台 worker 不调用 `os.dupterm`，最后一个执行结束后恢复原始 `builtins`/`time` 钩子；
- 多任务管理界面与工具：新增 `/background [list|status ID|stop [ID]|note ID TEXT|discard ID]`、`/run bg [备注]`、`/continue [id]`、`/discard [ID]`；网页设置新增 `background_max_jobs`；内置 `__background` 支持 `start|list|status|stop|note|discard` 和任务编号；AUTO 模式下 AI 可直接以 `action=start` 启动后台任务（源码、备注、超时），非 AUTO 模式仍要求返回 python 代码块确认；系统提示词说明多任务、备注、前台/后台运行和输出捕获限制；
- 网页历史消息返回绝对 `index` 和 `kind`；新增 `POST /api/rewind`、`POST /api/continue`、`POST /api/background/discard`、`POST /api/background/stop`；`/api/config` 和网页设置新增 `background_execution`。
- 后台任务停止：内置 `__background stop`、网页每个任务的停止按钮、`/background stop` 和 `POST /api/background/stop` 设置协作取消；执行器在检查点抛出 `ExecutionCancelled`，返回 `status=cancelled`，不会硬杀阻塞中的 C/SPI 调用。
- 后台无限超时：代码块可写 `timeout=0`/`infinite`/`inf`/`unlimited`，仅后台执行允许；串口前台 `/run` 会拒绝并保留 pending。无限后台任务仍依赖 `__harness_check()`、插桩循环或 `time.sleep()` 喂狗和接收停止请求。
- 系统提示词和内置工具提示补充后台执行、结果观察、上下文回退、线程存活和 `timeout=` 正确写法；执行超时观察会明确提示开围栏位置。
- 工作区访问提示：系统提示词和内置 `__workspace` 说明现在明确要求用 `summary/list/read/stat` 查看工作区，不要为“看一眼 Workspace”生成 `import os` + `listdir/open/stat` 的 Python 代码；只有确实需要对文件内容做计算时才生成代码。
- AUTO 后台自动继续：`auto_run=true` 且 `auto_feedback=true` 时，设备主线程在串口 `esp32>` 空闲时自动提交已完成的后台结果并继续模型对话，不再显示“继续/丢弃”选择；浏览器关闭或标签页隐藏也能继续。手动模式仍保留网页按钮和 `/continue`。`/api/status.auto.continue_seq` 用于网页在设备自动继续后刷新历史。
- AUTO 后台继续的网页流式显示：新增有界 `LiveTurn` 缓冲和 `GET /api/live`，`/api/status.live` 返回摘要；打开的网页在 `busy_source=auto-continue` 时轮询该接口，把 reasoning/content 增量追加到聊天气泡，不再只显示“正在处理”后突然出现整段回复。完成后仍以 `/api/history` 为准。

### Fixed

- 长对话早期上下文会先被硬裁剪而不是先压缩：旧逻辑只在 token 达到 `auto_compact_tokens` 时压缩，但 `history_messages`（原 200）或持久化窗口会先静默 `pop(0)` 旧消息。现在消息触发为一次最大工具调用回合预留条数，且持久化快照不再触发压缩；`_build_messages`/`_trim_history` 丢消息时必须报告数量；
- 压缩会删除没有进入摘要的消息：旧 `_summary_transcript` 从最新消息反向填充 120K 字符窗口，窗口外的旧消息被直接删除。现在从最旧消息开始分片摘要、每片合并旧摘要，只删除已完整覆盖的前缀；分片失败/取消保留未覆盖消息；
- 旧持久化只保存 120 条/200K 字符且静默丢弃：现在基础快照默认 400 条，记录 `dropped_messages` 并在恢复时告知模型；正常回合改用追加日志，避免每次提交重写整份 JSON；
- 网页 `/compact` 的摘要/进度输出被送到串口而不是 HTTP 响应：`run_on_main` 现在接受并传递 UI sink，主线程执行 `Application.command()` 时把 web 的 `CommandCaptureSink` 绑定到主线程，返回后恢复原 sink；`/api/command {"line":"/compact"}` 现在返回完整的压缩摘要文本；
- 追加日志尾部若缺少换行，下一次追加会与上一条记录粘连：加载时保留可解析的最后一条记录但标记日志损坏，强制下一次基础重写；追加改为一次写入 `line + "\n"`；
- 后台任务运行时网页设置被错误地拒绝：`begin_operation("web-config")` 与后台任务互斥，导致对话空闲但后台代码仍运行时，修改模型、thinking、上下文等设置返回 `Device is busy`。现在允许 `web-config` 与后台任务并行（只影响后续模型回合），模型配置变更会重建模型客户端；Wi-Fi、CA、回退、`/clear`、`/repl` 和恢复出厂设置仍被拒绝；
- 会话锚点可能被上下文测试问题污染：如果锚点为空时第一条用户消息是“压缩后还记不记得我一开始让你干什么”这类元问题，它会被当成原始任务，后续压缩继续保留错误锚点。现在 `ask()` 不把这类问题设为锚点，恢复/压缩时优先从历史中最早的真实用户消息或摘要的“用户目标”重建；新增 `/anchor`、`/anchor reset` 和 `/anchor set TEXT`，`/summary` 同时显示当前锚点，便于人工修正；
- 网页“压缩上下文”缺少反馈且会阻塞网页线程：按钮在摘要请求期间现在显示“压缩中…”，禁用输入框、发送按钮和相关操作按钮，状态栏和聊天气泡提示“正在压缩上下文”；完成后刷新历史并回到正常状态。网页 `/compact` 改由主线程执行，避免在 web 线程做模型请求时不喂看门狗、也避免与共享 HTTP/TLS 状态竞争；
- 压缩后可能丢失最初任务：恢复会话或压缩时如果 `original_request` 为空，原逻辑优先用摘要重建锚点，而摘要可能已经省略了最初请求。现在优先从历史中最早的真实用户消息恢复锚点，只有找不到时才回退到摘要；摘要请求也会显式带上原始请求，要求摘要保留任务目标；
- 上下文压缩在“消息条数不多但单条很大”时会拒绝执行：`len(history) <= compact_keep_messages` 直接返回“Nothing to compact”，随后 `_build_messages` 因超出上下文预算而报错。自动和手动压缩现在按预算动态缩小保留窗口（至少保留最新 1 条），并把当前回合的 `extra_messages` 计入预算；新增少量超大消息的回归测试；
- 自动反馈和工具调用上限：`max_turns`、`max_tool_calls` 默认值从 32/16 提升为 64，网页和 `/auto turns` 允许的上限从 50/64 提升到 128；旧 `config.json` 中仍是旧默认值的配置会自动迁移，显式自定义值保留；超出上限的错误提示和设置页范围同步更新；
- `MEMORY.md` 单次追加/替换默认上限从 512 字符提升到 2048 字符，正常长度的排障记录不再需要压缩后反复重试；总长度仍受 `memory_char_limit`（默认 8192）限制；
- `__workspace replace` 匹配失败时只返回 `match not found`，模型只能盲目重试。现在会附上文件中最相近的最多 3 行及其行号，并提示检查空白/缩进，便于模型直接修正 `match`；
- thinking 生效情况不可见：网页/状态页只显示配置的 `thinking_level`，压缩摘要请求固定使用 `disabled`、DeepSeek 原生搜索也会显式关闭 thinking，但界面只显示 High/Max，容易被误判成“配置没生效”。模型客户端现在记录 `last_thinking_level`、`last_thinking_configured` 和 `last_thinking_overridden`；串口模型结果在本次请求覆盖配置时打印 `thinking: configured=high, this request used=disabled`，网页模型事件/`/api/status.thinking` 也会返回实际生效值。自动压缩摘要会在开始前提示“摘要请求使用 thinking=disabled”；DeepSeek 模型以非关闭 thinking 请求但整轮没有返回任何 reasoning 文本时，串口会提示 provider 可能忽略 thinking，状态页显示“最近一次未返回 thinking 文本”；
- `/workspace` 下被 `import` 的模块不会因源文件改写而失效：MicroPython 会把模块永久缓存在 `sys.modules`，改完驱动再运行同一 import 脚本仍然执行旧字节码，而脚本里的 `open()` 读到的却是新内容，报错还会指向“新加但不存在的属性”。执行器现在在每次执行前比较 `/workspace` 模块的 `stat` 戳（路径、大小、mtime/ctime），文件改写或删除后自动从 `sys.modules` 移除，执行结束后重新登记；`Workspace.write/append/replace/write_bytes/remove` 还会立即忘记对应模块，覆盖同一秒、同大小、通过 `__workspace` 或网页文件管理器改写的场景；文件系统没有可用时间戳时退化为每次执行重新导入。`docs/workspace.md` 和 `AGENTS.md` 补充了约定；
- `while` 插桩的热路径与命名：`while __harness_check() or (<条件>)` 每轮都调用检查函数，动态加载代码经 builtin 分派时单次约 40 µs；`__harness_tick` 这类长名字在 exec globals 的哈希查找本身还会多花约 3.5 µs/轮。`instrument_source()` 现在改为 `while __h_tick() or (<条件>)`：`__h_tick` 是单用途闭包，快路径只递增计数器并与窗口比较，按 1–32 轮自适应窗口执行完整检查（截止时间、停止请求、喂狗）；显式 `__harness_check()` 也共用同一个计数器，`DeadlineRange` 的 256 轮钩子和 `time.sleep()` 分片才直接执行完整检查；`ExecutionRuntime.check()` 内联线程 ID 与上下文栈查找，动态加载模块里经 builtin 的显式检查从约 44 µs 降到约 26 µs。参考板上未插桩与插桩的同源全局循环分别为约 16.3 µs/iter 和 16.6–17.6 µs/iter，带显式检查的插桩循环从约 63 µs/iter 降到约 28 µs/iter；`tools/device_quick_smoke.py` 改为对比同一源码未插桩执行的增量（<15 µs），并保留“插桩 while 必须低于显式检查”的断言；
- 后台结果配额可见与批量清理：保留结果达到 `background_max_records` 时，创建新任务的错误现在带 `records N/M, finished F` 并说明至少需要继续/丢弃几条；如果占用槽位的都是运行中任务，则改为提示等待完成或停止并丢弃，避免让人去清不存在的完成结果。`/background list` 和 `__background list` 的摘要行显示 `records N/M, finished F, S slots free`，网页“后台任务”页显示“记录 N/M · 已完成 F · 空闲 S”和“已达上限”提示。新增 `/background discard all`（别名 `discardall`）、`__background action=discard_all` 和网页“清空已完成结果”按钮，一次清空所有 ready/error 记录并且只重写一次 `/state/background.json`，不再逐个 id 丢弃；`records` 是包含运行中/排队在内的记录总数，`finished` 只统计 ready/error，`slots free` 给出可直接使用的槽位；
- 重启、更新和断电不再清空 `/workspace/tmp`：模型常把多轮调试的脚本保存在 `tmp/` 并继续复用，旧行为在每次启动时删除会让下一轮突然找不到文件。现在 `/workspace/tmp` 和 `/workspace` 一样跨重启保留，只有显式 `/workspace clean`（或 `Workspace(..., clean_tmp=True)`）才清空；`workspace_tmp_cleanup` 配置项已移除，系统提示词里“启动时可能清空 tmp”的措辞也改为“跨重启保留，自行删除不再需要的文件”；
- 编译期 `MemoryError` 的首次失败与报错文本：内联 `@micropython.viper`/`native` 的原生代码是在 `compile()` 时发射的（不是 `def` 执行时），而这块固件在新一次执行里**第一次**发射原生代码可能凭空失败（同轮第二次成功，与 116 字节是否分配得出无关），后台任务因为每次都是新编译上下文所以每次命中。执行器现在对编译期 `MemoryError` 自动 `gc.collect()` 后重试（最多 3 次尝试），`Application` 启动时再用一个极小的 viper 函数预热并吞掉首次失败；`__background action=start` 和定时任务源码的预校验编译共用同一个 `compile_source` 重试，非语法错误会如实报成 `compile-time MemoryError`，不再标成 `source has a syntax error`；仍失败时错误文本注明“compile stage、脚本未开始、没有脚本 print、`compile_retries=N`、`viper/native=yes`、这不是低内存问题”，并建议把 viper/native 放进按 `.mpy` 部署的 import 模块。非 viper 源码的编译期 `MemoryError` 仍会按 `esp32.idf_heap_info` 实际字段 `(total, free, largest_free_block, minimum_free_bytes)` 报告内部堆 `internal_free`/`internal_largest_block` 和 `psram_free`。运行时抛出的 `MemoryError` 不会被误标成编译错误；
- 生成代码里的 `@micropython.viper`（以及 `@micropython.native`）函数被源码插桩破坏：`range(` 被改写为返回对象的 `__harness_range(`，viper 编译器只接受 int/ptr 局部变量，直接报 `ViperTypeError: can't do binary op between 'int' and 'object'`（同一函数放进 `import` 的模块则正常）。`instrument_source()` 现在按缩进整块跳过带这两种装饰器的函数，块尾扫描能跨过三引号字符串、注释和括号续行；`from micropython import viper|native`（含 `as` 别名、逗号列表和括号多行写法）之后的裸 `@viper`/`@native` 也按同样规则跳过，字符串/注释里的 import 文本不计数。这些函数不再有协作检查点，和阻塞 C/SPI 调用一样由看门狗兜底。`tools/device_quick_smoke.py` 增加真实 viper 函数执行断言；
- `__harness_check()` 协作检查点过快：旧实现每个循环条件都调用取消回调、执行 `hasattr(time, "ticks_diff")`、读取 `ticks_ms`/`ticks_diff`、分配多个绑定方法并调用 `WDT.feed()`，参考板上插桩后的空 `while` 循环约 45–80 µs/iter，应用内报告值约 427 µs。执行器现在在每次执行开始时只解析一次时钟函数、取消回调和喂狗回调，快路径只递增计数器并与窗口比较；截止时间在窗口到期时检查，停止请求约 25 ms、看门狗约 250 ms 轮询一次，窗口根据循环体实测耗时在 1–32 之间自适应（慢循环立刻回到每轮检查）。参考板维护模式探针从约 52 µs/iter 降到约 16 µs/iter，单次检查从约 45–57 µs 降到约 10 µs；`tools/device_quick_smoke.py` 增加循环开销回归断言（后续改为对比同一源码未插桩执行的增量）；
- 网页刷新后 thinking 气泡可能消失：`/api/history` 原先把工具/执行 observation 按普通消息的 8192 字符计入 `web_history_chars` 预算，工具密集的回合会先用长输出占满窗口，导致较早的 assistant reasoning 被丢弃。现在 observation 与实时工具结果一样每条最多 2048 字符，为 thinking 留出空间，最近回合的思考气泡在刷新后仍会显示；
- 单回合工具调用上限现在可在网页“设置 → Harness 行为”调整（`max_tool_calls`，1–64，默认 16）；达到上限时的错误会提示该设置，而不是只建议简化任务；
- 已回答的问题卡会被一个早发出、晚到达的 `/api/status` 响应重新画到下一回合的气泡顶部（回答后模型仍在流式回复时尤其明显），刷新页面后又消失。状态恢复现在会忽略正在流式输出的回合，并记录已回答问题的 header/正文；只有新的 `question` 事件会清除该记录并允许再次显示。回答请求失败时会清除记录，下一次状态轮询仍可恢复待回答问题；
- 待执行代码卡片的按钮在代码已被 AUTO、串口或另一次点击消费后仍可能保留：一个在点击前发出的 `/api/status` 响应会在新的执行回合里重新画出代码卡，之后点击只会得到 `request failed: No pending code`，页面还会停在看似空闲的状态。现在代码卡记录源码，运行/丢弃后禁用并清理旧按钮；状态恢复不向流式中的回合插入卡片，也不会恢复已消费的源码；遇到 `No pending code` 会移除死按钮、立即刷新状态并在需要时重建历史。`refreshHistory` 改为从新的 `/api/status` 恢复 pending 卡片，避免使用过期快照；
- 生成代码的 `while <任意条件>:` 此前不会自动插桩，只有 `range()`、字面量 `while True:`/`while 1:` 和 `time.sleep()` 会喂狗；使用 `while time.ticks_diff(...) < ...:` 等轮询循环且不显式调用 `__harness_check()` 时，30 秒看门狗会直接复位设备（`WDT_RESET`）。执行器现在把所有 `while` 条件改写为 `while __h_tick() or (<条件>):`，扫描时跟踪括号、字符串、注释和 `:=`，避免误改切片/字典/lambda 中的冒号；非 `range` 的 `for` 循环和单次迭代内长时间阻塞仍需显式检查；
- 后台任务或定时任务完成后的 Agent 续答会与上一条回复合并到同一个 turn 卡片，看起来像同一条消息。现在后台结果观察和定时任务都从新的 turn 开始；live 自动继续通过 `separate_turn` 标志创建新 turn，并在新 turn 内显示“后台任务 #N 已返回/定时任务 #N 开始执行”的提示。手动“继续”也会先开启新的 turn；
- `__http` 出站信任边界加固：DNS 校验与实际连接原本分别解析，存在 rebinding 窗口；现在把校验过的 IPv4 地址固定用于该次 socket 连接，同时保留原主机名的 TLS SNI 和 Host。跨源重定向会丢弃调用方 Header，HTTPS→HTTP 降级被拒绝；URL 和 Header 中的换行/控制字符、非法 Header 名会被拒绝，避免请求头注入；
- `tools/deploy.py --changed` 现在跟踪 `harness/__init__.py`，只改 `__version__` 的增量部署不会再被静默跳过；部署器改用当前 Python 的 `sys.executable -m mpremote`，避免虚拟环境中的 `mpy-cross` 与系统 Python 的 `mpremote` 混用；
- 快速开始此前只创建虚拟环境并安装依赖，后续却调用系统 `python`/`mpremote`；中英文 README 和部署文档现在明确激活虚拟环境，并把“先刷入匹配的 MicroPython v1.29.0 SPIRAM_OCT 固件”放在部署之前；
- 停止流式响应后实时用户气泡缺少“回退到这里”按钮：中止 fetch 的 `catch` 先清空了 `activeStream`，使 `waitForStoppedTurn` 立即退出，设备回合结束后不会刷新历史。现在停止分支保留 `activeStream` 并持续轮询 `/api/status`，设备空闲后刷新 `/api/history` 并按绝对 `index` 补上按钮；
- 网页顶栏的“回退”按钮没有实际用途且容易误触，现已移除；每条真实用户消息旁的“回退到这里”、`/undo`、`/rewind` 和 `POST /api/rewind` 保持不变；
- 压缩后忘记最初问题：新增持久化的 `original_request` 会话锚点，首次用户请求随 `/state/conversation.json` 保存并始终注入系统提示词；压缩、重启和 HISTORY 裁剪不会丢失会话起点，`/clear` 才重置；
- 网页对话改为按用户请求分组的 turn 卡片：同一轮的每个 thinking 步骤、工具调用/结果、执行结果和最终正文都在一个助手卡片内按顺序展示；assistant reasoning 随对话持久化（每条最多 4096 字符），刷新后仍能看到 thinking，而不是丢标签或出现空助手气泡；
- 网页 live 渲染与刷新后历史不一致：live 中原生 tool call 直接渲染为紧凑的工具调用步骤，刷新后把历史里的 `Native tool call: ...` 助手内容还原为同样的工具卡片，不再出现空助手气泡或只在刷新后才看到的工具调用；
- 网页 live 轮询竞态：状态轮询可能在一个 `/api/live` 请求尚未返回时重置 `liveSeq`/事件索引并启动第二个轮询，导致 thinking 窗口、回复正文或工具卡片重复出现、顺序跳动；现在使用 in-flight 标志和 generation token，只有新回合 id 才重置游标，回合结束后保留游标直到状态确认 inactive；
- 同一回合内重试或 tool-call 的多个模型请求现在在同一个 turn 卡片内各自新增一个折叠的 thinking 步骤，工具、执行结果和正文按实际顺序排列，而不是弹出多个独立气泡；
- `LiveTurn` 现在在每个模型请求开始时写入带内容/推理偏移的 `model_start` 事件，浏览器按偏移先处理回合/工具事件再追加正文片段，避免多条助手回复被合并到同一个气泡，并保持工具卡片与正文的先后顺序；
- 网页自动滚动：原先在追加 DOM 后才检查是否接近底部，大块内容会让页面瞬间变高从而停止跟随；现在在追加前捕获 near-bottom，并在下一帧滚动到底部，覆盖正文、thinking、工具/执行卡片和系统消息；
- 无限循环安检把任何 `while True:` 都当成可疑代码，连有 `break`/`return` 的普通 socket 读取循环也被 `__workspace action=run` 拒绝，模型被迫改写探测脚本；现在按缩进扫描循环体并在去除注释/字符串后识别 `break`/`return`/`raise`，有界循环可通过，真正的无出口循环仍被拒绝；
- `__workspace action=run` 和串口 `/workspace run` 都用 `code_limit`（默认 12288）截断已写入工作区的脚本，13 KB 的正常脚本被拒绝，尽管 `workspace_file_limit` 允许 32768。现在改用 `Workspace.read_source()` 读取完整脚本并以 `workspace_file_limit` 为上限；`code_limit` 只约束模型生成的 python 代码块。缺少 `action` 时也返回明确的 `action is required; ...` 提示，而不是泛泛的 usage；
- 自动继续收到 `cancelled/stopped` 的后台结果时，模型把“被用户停止”误判为“任务未完成”，会自动重新启动同一个后台程序。系统提示和原生工具提示现在明确：取消/停止是用户的明确动作，不得自动重启，除非用户再次要求；应报告停止结果；
- AUTO 后台结果在网页上重复显示：同一结果既由后台卡片展示，又作为 `execution` 事件进入 `/api/live`，停止任务后会连续出现多个“后台已结束/结果”框再出现回复。自动继续的 `LiveTurn` 不再注入 execution 事件；历史刷新把连续的 observation（工具结果、执行结果、后台结果）合并为一个可折叠的“本地执行/工具记录”块，避免一长串结果框；
- 串口在模型请求/网页回合期间缓冲的输入使用 `bytearray`，但 `readline()` 调用 `pending_input.pop(0)`；MicroPython 的 `bytearray` 没有该方法，Ctrl-C 或忙时键入后会让主循环反复打印 `'bytearray' object has no attribute 'pop'`。现在缓冲改为整数列表，并新增回归测试；
- ST7735 实测暴露的提示词/API 问题：`api.spi.write` 原来必须传 bus 参数且没有可见签名，模型先按 `write(data)` 调用后失败，必须额外探测才知道正确形式；原生/文本提示词现在给出完整签名和“单总线可省略 bus”的规则。旧提示词还声称后台任务“never access peripherals from generated code”，与已支持的 `api` 冲突，现已改为协调共享总线；
- 模型把 `content` 和 `action=run` 放在同一个 `__workspace` 调用里时，只收到 `Workspace file not found`，容易多绕一轮；现在直接提示 `action=run` 只执行已有文件，需先 `action=write`；
- 模型按 `device.info()` 的说明写了 `import device`，执行时报 `ImportError: no module named 'device'`；现在除注入全局 `device` 外，还注册 `sys.modules["device"]` 兼容别名，提示词明确要求直接使用全局对象、不要依赖导入；
- 设备能力提示曾宣称存在 `api.gpio/i2c/spi/uart` 和 `api.workspace`，但旧版自定义 Tool 已移除，模型生成 `import api` 后必然失败。现在 `api` 由执行器注入并带完整权限检查（见上方“生成代码硬件 API”），同时清理 `docs/workspace.md` 中残留的 `api.workspace` 示例；
- AUTO 模式无人值守自动继续时可能永久卡在串口询问：模型返回 Skill 提案会触发“是否保存 Skill？”、非 auto MCP 工具会触发“是否执行远程工具？”，而浏览器关闭时没人回答，回合锁一直被占用。自动继续期间现在只提示待处理的 Skill（网页或 `/code` 处理），MCP 调用按未确认取消，不会阻塞；手动 `/continue` 和串口正常流程仍保留询问；
- 正的小数 `timeout_s` 被 `int()` 截断成 0，而 0 在 `Executor` 中表示无限超时；例如 0.2 秒会静默变成无限。现在正小数向上取整到至少 1 秒，整数 0 仍明确表示无限；
- `BackgroundPool.restore()` 在当前 `background_max_records` 较小时会保留最新记录并静默丢弃更早的 `ready` 结果，违反“不静默丢弃已完成结果”的约束。恢复时现在保留全部 ready 结果（仍受存储 16 条上限约束），只裁剪非 ready 记录；
- `auto_run=true` 但 `auto_feedback=false` 时，系统提示词仍声称后台结果会自动继续，与手动恢复行为不一致；提示词和结果观察现在只在两者都开启时声明自动继续；
- 真实设备启动后台任务偶发 `can't create thread`：ESP-IDF 内部堆在模型/TLS 请求后可能不足以为 32 KB worker 栈分配任务。启动前现在关闭空闲 HTTP/TLS 连接并 GC；线程创建失败会依次尝试 32/24/16/12/8 KB 栈，仍失败时返回可操作的错误（提示降低 `background_thread_stack_kb`/`background_max_jobs`）。网页命令页的 `/background`、`/background list`、`/background status ID` 也已加入只读白名单；
- 内置 `__background` 工具没有加入 `parse_tool_call` 的内置工具白名单，模型调用时被误判为“Names may not start with '__'”，重试后仍失败；解析器现在允许该内置名称，并保留对其他未注册 `__` 名称的拒绝；
- 停止后台程序后自动继续报 `Automatic feedback failed: No execution result to send`：重启后后台 job id 会复用，`has_background_result()` 可能匹配到历史中旧的 `(job=1)` 观察，导致 `take_background_result()` 跳过记录、`last_result` 保持为空。现在 job 使用跨重启不重复的 `id@ticks` token，提交时总是记录结果，去重只在启动恢复结果文件时使用；
- 网页正常对话结束后，用户消息旁不显示“回退到这里”，只有手动刷新历史才出现：`done` 事件现在返回本轮用户消息的绝对 `history` 下标，前端在流结束时直接给实时用户气泡补上回退按钮；
- `timeout=` 被模型写在闭合围栏之后时不生效：解析器现在兼容紧跟在闭合围栏后的独立 `timeout=` 行（开围栏 info 仍优先），也兼容代码块首个独立 `timeout=N` 行（仅当源码后续不再使用该名字），并接受 `timeout = 45`、`45s`、结尾逗号等常见写法；超时观察和系统提示词明确说明开围栏位置，避免模型误以为 20 秒上限是硬性的；
- 后台运行 `/workspace/dashboard.py` 约 30 秒后设备被看门狗复位、网页会话丢失：生成代码通过 `exec(..., 独立 globals)` 动态加载脚本时，`__harness_check` 不在其全局命名空间，显式检查退化为 NameError；执行器现在在代码运行期间把同一个检查函数临时挂到 `builtins`，动态加载脚本也能协作停止/喂狗，结束后恢复；
- 设备复位后网页直接回到登录页且没有解释：启动时读取 `machine.reset_cause()`，串口打印警告，`GET /api/setup` 返回 `last_reset`/`reset_note`，登录页显示 WDT_RESET/BROWNOUT_RESET 等原因和排查提示；
- 模型手写 `--- question for you:` 文本块（模仿历史中的渲染格式、没有调用 `__ask`）时，Harness 在代码围栏外识别并转换为待回答问题，网页显示问题卡、串口编号回答继续生效；系统提示词同时要求模型不要手写该格式；
- 网页提问卡片的恢复能力：状态轮询发现卡片已从 DOM 移除时会重新渲染，标签页恢复可见时立即刷新状态，避免后台标签或页面重绘后看不到待回答问题；
- 网页历史与串口 `/history` 不一致：网页视图原来默认只取 50 条/32 KB，长对话看起来像丢了上下文；默认值提高到 200 条/128 KB，旧默认配置自动迁移，`/api/history` 返回 `total_messages`/`shown_messages` 并在网页提示“最近 X/Y 条”和单条 8192 字符上限；`web_history_limit`/`web_history_chars` 加入 `/api/config` 可更新字段；

- 回合失败后上下文丢失：重试耗尽、工具/自动反馈上限、用户取消等停止路径现在会把本轮已产生的用户消息、工具结果和一条“本轮未完成”说明写入 `/state/conversation.json`，不再只保留上一次成功提交的内容；
- Anthropic 流式响应头等待不再反向缩短 thinking 预算：实际超时取 `max(stream_header_timeout, thinking 预算)`（`high` 600 秒、`max` 900 秒）；
- 网关 prefill/排队导致的伪空闲超时：新增 `stream_first_token_timeout`（默认 600 秒），只约束响应头之后、首段正文/reasoning 之前；事件空闲在首 token 之前也使用该预算，避免 120 秒字节空闲误杀长时间预填充；
- 修正文档中“正文 socket 每 5 秒唤醒”的过时描述（实际为 1 秒）。

### Changed

- 版本升至 `0.5.0`，User-Agent/MCP 客户端版本更新为 `esp32-harness/0.5`；
- `history_messages` 默认 200/400 → 2000，`conversation_max_messages` 默认 120 → 400；旧配置中的 200/400 和 120 会自动迁移，显式自定义值保留；
- 持久化基础快照仍是 200K 字符/400 条的有界崩溃恢复窗口，不限制实时上下文；需要更大恢复窗口时可自行调高 `conversation_max_chars`，但写盘时间会线性增加；
- 网页后台任务不再插入聊天气泡，统一放入新的底部“任务”标签页；该页同时提供定时任务管理，后台任务的结构化输出抽屉和继续/停止/丢弃操作保持不变；
- 文档索引、README、命令、架构、Web、安全、开发和 AGENTS 说明补充定时任务、`__schedule`、`__time` 写时间/时区和任务页；主机测试增加到 586 项；
- `__ask` 选项上限从 4 提高到 8，问题总文本上限从 1600 提高到 2400；
- `stream_idle_timeout` 默认值从 120 秒提高到 300 秒；缺少 `stream_first_token_timeout` 且值仍为 120 的旧配置在加载时自动迁移，之后显式设置的 120 秒会保留；
- 新增 `tools/check.py` 主机门禁（编译 + 全套/快速测试）、`tools/deploy.py --changed` 增量部署和 `tools/device_quick_smoke.py` 设备快速烟雾；
- 部署器默认把 `certs/ca-bundle.pem` 复制为 `/ca.pem`：完整部署、`--clean` 和首次增量部署都会复制，`--changed` 在 bundle 内容变化时更新；删除 `certs/digicert-global-root-g2.pem`，只维护全量 Mozilla bundle；README 和相关文档同步；
- 自动反馈默认上限 `max_turns` 从 8 提高到 32（范围仍 1–50）；串口 `/auto turns`、网页设置和文档同步；
- 移除 `/peripherals` 命令、`HardwareAPI`/`HardwareManager`、外设 allowlist 和对应配置字段；生成代码直接 `import machine`/`neopixel`/`framebuf` 并使用真实引脚；旧 `config.json` 中的外设键在加载时丢弃；系统提示词、README、硬件文档和安全说明同步；
- 网页命令页放开所有非交互命令（配置、Memory/Skill/Workspace 写入、MCP、后台控制、HTTP），风险操作使用浏览器确认并以 `confirm:true` 重试；需要第二行输入、执行生成代码或重启的命令仍使用专用表单/按钮；
- 开源整理：重写中文 README 并新增英文 `README.en.md`，顶部提供语言切换；清理已移除的 Search API Key 文档引用，补充 `.mpy` 和本地 Claude 设置的忽略规则；
- 更新 README、架构、命令、开发、安全、Web 和 Anthropic 文档。

## 0.4.0 - 2026-11-13

### Added

- 模型协议选择：`api_provider=openai|anthropic`，可在 `/setup`、`/model` 和网页设置页选择；
- `llm_anthropic.py`：Anthropic Messages `/v1/messages`、`x-api-key`、`anthropic-version`、`x-opencode-session`、adaptive thinking + `output_config.effort`、SSE content-block 解析、`stop_reason`/refusal/错误分类；
- 对话持久化：`/state/conversation.json` 原子保存已提交历史和摘要，复位/重启后恢复；`/clear`、恢复出厂设置删除，网页可关闭；
- 协作式执行超时：`code_timeout_s`（默认 20 秒）、`code_timeout_max_s`（默认 300 秒）、`range`/`while True` 源码插桩、`time.sleep` 代理和 `__harness_check()`；超时返回 `status=timeout` 并反馈模型，不重启设备；
- 模型自选超时：python fence info 支持 `timeout=SECONDS`；
- MCP 远程工具：`mcp.py` 支持 Streamable HTTP（initialize/session 与无状态 2026-07-28）、JSON/SSE、`tools/list` 分页、`tools/call`、`resources/read`、`prompts/get`、静态 Header、会话过期重初始化；
- MCP 管理：串口 `/mcp add/remove/refresh/tools/enable/auto/timeout/protocol/read/prompt`，网页设置和 `GET/POST /api/mcp`、`POST /api/mcp/refresh`；Header 值只写不读；
- MCP 安全：`readOnlyHint` 免确认，其他工具默认确认，按服务器 `auto` 可关闭确认；输出限长并作为不可信数据；
- `__ask` 内置工具：模型可向用户提问（标题、问题、最多 4 个选项、自定义回答），串口打印编号选项，网页显示问题卡；问题结束当前回合并由下一条用户消息回答，不阻塞设备线程；
- 系统提示词根据 `auto_run` 说明代码是否自动执行，明确要求模型不要向用户索要执行输出；需要用户决策时使用 `__ask`；
- 搜索提供方：`search_provider=auto|deepseek|bing`；`auto` 在没有 DeepSeek 搜索 Key 或当前不是 DeepSeek 端点时使用 Bing 免 Key HTML 搜索，DeepSeek 401/403 时自动回退到 Bing；
- 新增 `__http` 内置工具和串口 `/http get|head|download`：抓取公共 HTTPS 页面/JSON、查看响应头、下载小文件到 `/workspace`；SSRF 地址校验、重定向逐跳校验、明文 HTTP 默认关闭、请求头注入防护和大小限制；
- 串口 `/search provider|key|on|off` 和网页设置新增搜索配置；`search_api_key` 只写不回显；
- 自动模式提问守卫：模型在解释中提问并同时返回 python 代码时，Harness 将其作为协议错误要求纠正，代码不会先执行；示例/片段应使用 ```text；
- 流式 socket 轮询从 5 秒缩短到 1 秒，减少串口模型回合期间网页状态请求被饿死的情况；
- 新增 `docs/anthropic.md`、`docs/mcp.md`，更新 README、命令、架构、开发、扩展、安全和 Web 文档。

### Changed

- 版本升至 `0.4.0`，User-Agent 更新为 `esp32-harness/0.4`；
- 自动反馈默认上限 `max_turns` 从 4 提高到 8，新增 `/auto turns N` 和网页设置（1–50）；达到上限时提示如何调整；
- thinking 级别精简为四档：`disabled`（关闭）、`low`、`high`、`max`，默认 `high`；用户设置会写入 `config.json`，重启/复位后继续生效；旧的 `default`/`medium`/`middle` 自动映射到 `high`；
- 流式响应超时不再降低 thinking 等级，按用户当前等级重试（受 `api_retries` 限制）；只有 `finish_reason=length` 且提高 `max_tokens` 后仍截断时才使用 `thinking_fallback`；
- 执行器在超时/协作检查期间通过 `feed_execution()` 喂狗，长但可协作的程序可以超过 30 秒；看门狗仍是最后防线；
- `ExecutionResult` 和工具结果新增 `timed_out`，执行观察状态可为 `timeout`；
- `config.example.json` 重新按 `DEFAULTS` 生成，新增持久化、超时和 MCP 配置；
- Web 状态/配置增加 `api_provider`、`mcp`、`persist_conversation`；
- 工厂重置新增 `mcp.json` 和 `/state`。

### Fixed

- 修复 MicroPython 中 `for i in range(...)` 绕过 globals 覆盖的问题（源码插桩）；
- 修复 MicroPython 内建模块不允许 `setattr` 导致 `time.sleep` 代理失败的问题（临时替换 `sys.modules`）；
- 修复执行超时被生成代码 `except Exception` 吞掉的问题（`ExecutionTimeout` 继承 `BaseException`）；
- 修复 OpenCode Go Anthropic 端点因缺少 `x-opencode-session` 返回 HTTP 400 的问题；
- 修复大历史下 `/api/status` 和网页回合准备阶段耗时约 6–13 秒的问题：`estimate_tokens()` 改用 UTF-8 字节长度在 C 层估算，不再逐字符遍历历史；实测状态轮询从约 6.3 秒降到 0.1–0.2 秒；
- 流式 socket 轮询从 5 秒缩短到 1 秒，串口模型回合期间网页状态请求不再长时间等待。

## Unreleased

> 说明：本段 Added/Changed/Fixed 条目保留了 0.3.0 开发过程中的历史记录；其中自定义可执行 Tool 已在 `Removed` 中移除，当前行为以 `Removed` 和 README/docs 为准。

### Added

- SSE 流式模型响应，支持 chunked、Content-Length 和连接关闭三种正文读取；
- reasoning 和正文到达时可实时打印；reasoning 文本默认隐藏，可用 `/thinking show on` 开启；并保留 finish_reason、耗时、超时和长度诊断；
- SSE 两层空闲超时：`stream_idle_timeout`（默认 120 秒，任意字节刷新）和 `stream_event_idle_timeout`（默认 300 秒，只有真实 reasoning/content/finish_reason 刷新）；SSE ping 只能刷新字节层；
- 流式响应头使用独立的 `stream_header_timeout`（默认 300 秒），不再随 thinking 级别自动升高；非流式请求仍按 thinking 使用至少 600/900 秒；
- `finish_reason` 到达即完成，不要求服务端继续发送 `[DONE]`；
- 已输出正文后的超时/断流标记为 partial，不自动重试；thinking 降级只用于尚未输出正文的流；
- 串口 Ctrl+C 和网页断连可在响应头等待、隐藏 reasoning 和正文阶段取消当前请求；
- `Retry-After` 使用独立的 `api_retry_after_max_ms`（默认 300000），不再被 30 秒退避上限截断；重试退避增加 0–25% jitter；
- 模型结果新增 header/idle/event-idle、headers、first-token、token-events、max-gap 和 tail-gap 诊断，网页显示首字、最大间隔和尾间隔；
- 修复执行输出捕获中 `BufferWriter.write()` 对 UTF-8 返回字符数而不是字节数，导致多参数 `print` 的中文输出被截断；
- 约 200K token 的近似上下文预算，按 ASCII/非 ASCII 分别估算；
- 自动上下文压缩：达到阈值后摘要较早消息，保留最近消息并注入系统提示词；
- 手动 `/compact`、`/context`、`/summary` 命令；
- `stream_response_limit` 独立限制 SSE 总字节；
- 压缩请求临时关闭 thinking，避免 reasoning 占用摘要输出预算；
- Skill 对齐 Claude Code：`/skills/<name>/SKILL.md`，带 frontmatter，系统提示词只加载目录，模型用 `__skill read` 按需加载正文；
- `__skill delete`：模型可在用户明确要求时删除 Skill 目录；
- 恢复出厂设置：串口 `/factory-reset`（确认后输入 `RESET`）和 Web 设置页 / `POST /api/factory-reset`（当前管理密码 + `confirm:true`）；删除配置、秘密、`MEMORY.md`、recovery 文件、Skill、Tool、Workspace 和对话状态后重启，保留固件、启动文件和公共 CA；
- Tool：`tooldef` 块提出的可执行 `run(args, api)`，保存后立即进入模型工具列表，无需批准；
- Tool 沙箱：受限 builtins、静态源码检查、源码校验和、私有 `/tools/<name>/` 数据目录和大小限制；
- `/tools`、`/tool`、`/tool-show`、`/tool-delete` 命令；
- `/MEMORY.md` 始终加载的项目上下文，模型可通过 `__memory` 读取/追加/删除/替换；
- `/memory`、`/memory append`、`/memory delete`、`/memory replace`、`/memory clear` 命令；
- MEMORY.md 按行编辑：`delete` 删除所有包含匹配文本的行，`replace` 要求唯一匹配并重写整行，均受 `memory_append_limit` 和总长度限制；
- GPIO、I2C、SPI、UART、NeoPixel、ADC 能力 API；外设默认关闭，按引脚/总线显式配置；
- `/peripherals` 子命令：enable/disable/clear、gpio、i2c、spi、uart、neopixel、adc、remove、scan；
- NeoPixel 能力：`neopixel_strips` 配置、单条灯带最多 64 像素，`api.neopixel.write/fill/clear/read`；支持 GPIO48 板载 RGB LED；
- ADC 能力：`adc_pins` 配置和 `api.adc.read`，采样前自动设置 11 dB 衰减；
- 保留 Flash/PSRAM、USB、strapping 和控制台 UART 引脚保护；
- 自动审批模式：`auto_run` 自动执行生成代码并自动反馈，`auto_save_tools` 自动保存 Tool；
- `/auto`、`/auto run`、`/auto tools` 命令，默认关闭并显示醒目的安全警告；
- 默认 thinking 级别改为 `high`；
- 默认 `max_tokens` 提高到 32768，减少高 thinking 先耗尽输出预算的情况；
- 高 thinking 流在尚未输出正文时空闲超时，会按 `thinking_fallback`（默认 low）重试一次；已输出正文后不再自动重试；（0.4.0 起超时不再降级，改为按原 thinking 等级重试）
- `finish_reason=length` 时自动提高 `truncation_retry_max_tokens`（默认 49152）重试，仍截断再降级 thinking；
- 非流式高 thinking 请求超时最低 600 秒，`max` 最低 900 秒；流式请求改用独立的首字节预算；
- 单任务 `max_tool_calls` 默认提高到 16；
- `stream_response_limit` 默认提高到 16 MiB，适配高 thinking 的长 SSE 流；
- 开启 `show_thinking` 后，流式 reasoning 打印受 `thinking_print_limit` 限制，避免高 thinking 刷爆串口；
- 自动运行静态保护：明显包含 `while True`/`while 1` 的代码不会被自动执行，必须人工 `/run`；
- 技能名禁止 `__` 前缀，保留给内置工具；
- 新增内置 `__search`：调用 DeepSeek Search API，支持 `count`、`need_content`、搜索语法和 `/search <query>` 手动调用；
- 新增搜索配置：`search_enabled/search_url/search_count/search_max_results/search_timeout/search_response_limit/search_output_limit/search_content_limit/search_include_content`；
- 新增可选 secret `search_api_key`，为空时回退到 `api_key`；
- 新增 `certs/ca-bundle.pem`：Mozilla 全量公共根证书 bundle（118 个根，约 200 KB），可直接安装为 `/ca.pem`，支持更换 API 地址和访问其他公共 HTTPS 服务；
- 新增 `certs/README.md`，记录 bundle 来源、日期、大小、SHA-256、安装和切换方法；
- 新增 `/workspace` 共享工作区和 `/workspace/tmp` 临时区；
- 模型内置 `__workspace` 工具：`summary/list/read/write/mkdir/remove/stat/run`；
- 新增 `/workspace run <path>`：显示源码并确认后执行工作区 `.py` 脚本；
- tool 协议容错：`tool_call`/`arguments` 别名、字符串 `args`、action 大小写不敏感、未知工具列出可用列表、`max_format_retries`（默认 1）修复循环；
- 动作协议错误改为回传模型重试：混用 `tool`/`skill`/`tooldef` 与 Python 代码块、一次返回多个动作、空代码块、超长代码块和未闭合代码块都会把具体错误与纠正提示作为本地观察送回模型，而不是立即终止任务；每次有效动作后重试预算重置；系统提示词同时明确禁止在同一回复中混用工具调用和代码块；
- tooldef/skill 头、元数据和源码校验错误（如 `__name__`/`if __name__ == '__main__'`、缺少 `run(args, api)`、非法 capability、缺少 description）现在会收到针对性纠正提示，并至少重试 2 次，避免自动反馈因模型重复同一个格式错误而突然停止；
- `__workspace run` 在 `auto_run` 开启时可直接执行脚本并把输出返回模型；关闭时显示源码并要求串口确认，拒绝则取消；
- Tool 新增 `workspace` 能力和 `api.workspace`；
- `/workspace` 用户命令、启动清空 tmp、路径约束和容量限制；
- 模型 API 瞬时失败自动重试：408/429/500/502/503/504/529、连接失败、超时和流中断按指数退避重试，默认 3 次；支持 `Retry-After` 并受独立的 `api_retry_after_max_ms` 上限约束；401/403、证书错误、大小超限和截断不重试；
- `api_retries`、`api_retry_base_ms`、`api_retry_max_ms`、`api_retry_after_max_ms`、`api_retry_jitter_pct` 配置项；压缩请求和 `/test api` 复用同一重试逻辑；
- `stream_header_timeout`、`stream_event_idle_timeout` 配置项；Web `/api/config` 可读取/更新流式超时和重试参数；
- 压缩请求改为流式调用（`stream=false` 时回退非流式），新增 `summary_timeout`（默认 300 秒），避免网关上的非流式摘要请求超时；
- 网络错误分类识别 `ETIMEDOUT`、`EPIPE`、`EHOSTUNREACH` 等 errno 名称，修复被 `HTTPError` 包装后不再重试的问题；
- 每个会话生成稳定的 `x-opencode-session: ses_...` 请求头，兼容 OpenCode Go 的会话路由要求；`/clear` 时轮换；
- 非流式请求 User-Agent 更新为 `esp32-harness/0.2`；
- 新增 `tools/serial_console.py` 简单交互式串口终端：按 UTF-8 字符边界分块限速发送，过滤设备对当前输入行的回显，避免本地回显和设备回显重复；适合长中文输入和任意串口设备；`:quit`/`:exit` 退出，`Ctrl-C` 发送 `0x03`，支持 `--baud`/`--chunk`/`--delay`；
- 新增设备端 Web 控制台：后台 `_thread` HTTP/1.1 服务器、静态 SPA、管理密码登录、RAM 会话 Cookie、登录限速、Host/Origin/X-Harness 校验、严格 CSP 和安全响应头；
- Web API：`/api/setup`、`/api/login`、`/api/logout`、`/api/status`、`/api/history`、`/api/config`、`/api/config/ca`、`/api/auto`、`/api/chat`、`/api/run`、`/api/discard`、`/api/save-skill`、`/api/save-tool`、`/api/command`、`/api/wifi/connect`、`/api/test`；
- 聊天和执行使用 NDJSON 流：`start/model_start/reasoning/content/notice/model/tool/response/code/execution/skill/tooldef/saved/feedback/done/error`；
- 网页端对话、代码运行/丢弃、Skill/Tool 提案、命令页、Wi-Fi/模型/API Key/CA/管理密码/AP 密码/thinking/自动模式设置和状态轮询；
- 网页对话新增停止按钮：浏览器停止接收后，设备端通过 HTTP 客户端的取消检查在响应头等待、reasoning 和正文阶段中止当前模型请求并释放回合锁，不保存部分回答；页面等待真实回合结束，已开始的代码或 Tool 不会被强制中断；
- 对话/命令导航栏固定在页面底部，输入框位于导航栏上方；
- 流式 reasoning/正文默认每 32 字符批量发送，可用 `web_stream_batch_chars` 调整；
- 网页思考框在用户接近底部时自动跟随滚动，摘要显示已接收字数；
- 网页 reasoning 和正文显示都不再受 `web_output_limit` 限制，长 thinking 和长回答可以完整显示；思考框改为增量追加文本节点，正文流式渲染对纯文本走增量追加，避免长文本反复重建 DOM 造成浏览器卡顿；
- 首次使用或 Wi-Fi 失败自动开启 WPA2 AP：`ESP32-Harness-XXXX` / 默认 `esp32setup` / `192.168.4.1`；AP 宽限期、断线重开 AP、STA 自动重连和首次设置 AP-only 限制；
- 新增 `/web` 和 `/web reset-password`；`/setup` 末尾可设置网页管理密码；
- 新增 `web_request_timeout_s`（默认 30 秒）：请求头和正文共享完整读取总期限，防止慢客户端通过断续发送无限占用唯一 Web 线程；
- 新增 `Config.save_all()`：Web 首次设置和配置更新在第二次写盘失败时恢复两个文件旧内容；密码会话只在全部保存成功后轮换；
- 自定义 CA 改为 Web 设置中的高级折叠项，并提示全量 bundle 已安装时保持原样即可；CA 缺失时自动展开提醒，串口 `/model` 和 `/setup` 同步补充说明，TLS 验证默认不变；
- 对话框旁新增 Thinking 强度和 AUTO 控件，设置页不再重复；AUTO 同时切换 `auto_run` 和 `auto_save_tools`，支持半选状态、开启确认和保存失败恢复；
- 代码、Tool/Skill 块、执行输出、Tool 调用详情和历史本地记录改为默认折叠展示，点击摘要查看全文，流式更新保留展开状态；
- 新增一组 `web_*`/`ap_*` 配置项和 `web_password_hash`、`web_password_salt`、`ap_password` secrets；
- 新增 `UIRouter` 按线程路由 UI 输出；网页和串口共享历史，`turn_lock` 互斥，串口只读命令在网页回合期间仍可用；
- 新增主线程执行 handoff：`Application.run_on_main/pump_main_request`、`Executor.main_runner` 和 `ToolRunner.main_runner`；网页触发的代码、普通 Tool 调用和执行器工作区脚本都回到串口主线程，`os.dupterm` 只在主线程调用；
- 网页自动模式与串口 `/auto` 共用 `auto_run`/`auto_save_tools`/`auto_feedback`，需要二次确认，仍执行无限循环保护；
- Web 线程使用 32 KB 栈；看门狗只由主线程喂，网页请求/模型请求期间由空闲主线程喂狗，网页触发的死循环代码或 Tool 仍会复位并恢复 pending；
- 新增 `docs/web.md`，并更新 README、setup、commands、architecture、development、safety 和 AGENTS；
- 版本升至 `0.3.0`，User-Agent 更新为 `esp32-harness/0.3`。

### Removed

- 移除模型自定义可执行 Tool：删除 `tooldef` 提案、`/tools`、`/tool`、`/tool-show`、`/tool-delete`、`auto_save_tools`、Tool 存储/运行器/数据目录、Web `/api/save-tool` 和 Tool 提案卡；保留 `__skill`、`__workspace`、`__memory`、`__search` 内置工具；
- 旧 `/skills/*.py` 迁移现在只生成 Markdown Skill；恢复出厂设置仍清理旧版 `/tools` 目录；
- 移除 Tool 专属的受限硬件 API、`WorkspaceAPI` 和 `PeripheralAPI`；`/peripherals` 配置和 `scan` 保留。

### Changed

- Web 控制台默认端口从 `8080` 改为 `80`，页面地址变为 `http://<设备IP>/`；`web_port` 仍可配置；
- thinking 文本显示默认关闭（`show_thinking=false`）；新增 `/thinking show on|off`（别名 `/thinking display`）开关，开启后才打印 reasoning 正文；结果元数据仍显示 reasoning 字符数；
- 串口 Skill 查看和删除命令改为 `/skill-show` 和 `/skill-delete`，与 `/tool-show`、`/tool-delete` 对齐。
- `/code` 和 `/peripherals scan` 改为独占命令，分别避免提案保存/丢弃竞态和并发 I2C 事务；
- `/api/history` 的字符预算优先保留最新消息，再按时间正序返回；
- thinking 的 `middle` 统一归一化为 `medium`，串口、Web 和降级重试共用同一别名表；
- Web JSON 布尔字段严格要求 `true`/`false`，不再用 Python 真值规则解释字符串；
- 开源整理：新增 MIT `LICENSE`、`SECURITY.md`、`requirements.txt`；README 重写为面向开源用户的结构，文档统一使用 `<PORT>` 占位并说明 `HARNESS_PORT`/自动检测；主机工具不再硬编码机器特定串口；
- 文档和验证记录移除本地串口、临时测试配置等机器特定信息；仓库仍不包含真实配置、秘密、固件或串口日志。

### Fixed

- 修复重复模型请求前的 `connect()` 不断重置 AP 宽限截止时间的问题；同一 STA 的重复连接确认不再续期，只有真实掉线恢复或显式目标切换才重新计时，ESSID 查询失败路径也不会反复续期；
- 修复网页 Tool 在 Web 线程直接执行、死循环时主线程仍喂狗并永久持有回合锁的问题；所有 Tool 统一回主线程；
- 修复 GPIO 撤销授权后仍可写、I2C/SPI/UART 重配置后仍使用旧总线，以及 NeoPixel 数量变化仍使用旧灯带的问题；
- 修复当前 ESSID 查询失败时跳过目标 AP 切换并把旧连接误报为成功的问题；未知 SSID 现在显式重连目标网络；
- 修复 Web 配置用 `bool("false")` 误开启自动运行等选项的问题；
- 修复 setup 中途写盘失败导致下次直接 409、普通配置仅恢复 RAM 而 Flash 未回滚，以及保存成功后响应发送失败又错误回滚 RAM 的问题；
- 修复 `/api/status` 在 pending 类型和源码之间发生串口清理时抛出 `AttributeError` 并返回 500 的问题；
- 修复 `/api/history` 预算不足时优先丢弃最新消息的问题；
- 修复 Web“测试 Wi-Fi”错误依赖模型、API Key 和 CA 配置的问题；
- 修复 WebServer 停止超时后 `start()` 假成功但不建立 listener 的问题；`stop()` 现在返回实际停止状态；
- 修复 LF-only/CR-only 串口输入把下一次空行确认吞掉的问题；串口直接读取 `sys.stdin.buffer`，绕过 `TextIOWrapper` 的 CR→LF 转换，设备上 CRLF/LFCR 仍只产生一次换行且保留真实空行；
- 修复 Tool 静态检查使用 `str.isalnum()` 在 MicroPython 上抛出 `AttributeError` 的问题，改为 ASCII 字母/数字范围判断；
- 修复 Tool 列表 limit 按目录项而不是实际 Tool 计数的问题；
- 修复 Tool 静态检查误杀 `pos.`、普通注释和字符串正文的问题，保留真实危险标识符和 `__` 限制；
- 修复网页命令收到 HTTP 200 + `ok:false` 时前端忽略错误、只显示空白的问题；
- 修复网页从命令页切回对话页后滚动到顶部、必须手动下滑才能看到最新消息的问题；标签切换和刷新历史定位到底部，新内容仅在接近底部时自动跟随；
- Wi-Fi 连接失败时读取 `WLAN.status()` 并把状态附加到错误信息；密码错误或找不到 AP 仍会快速失败，但会先等待 5 秒扫描/关联稳定窗口。ESP-IDF 在新连接开始后可能仍返回上一次的 `STAT_NO_AP_FOUND`（MicroPython 1.29 中为 201），此前会在约 200 ms 内把这种临时状态误判为最终失败，导致 AP 模式下第一次改回正确 Wi-Fi 失败、第二次或复位后才成功；
- 修复非 DeepSeek 模型（例如 OpenCode Go 的 `iceman-contributor-free`）在 thinking 非 disabled 时仍使用 120 秒请求超时的问题；现在所有模型在 thinking 非 disabled 时都至少使用 600 秒、`max` 至少 900 秒。真实设备上小请求 8 秒成功，但长提示首次响应头曾连续超时，需要重试才成功；
- 修复 SSE 流式正文被固定总超时截断的问题：现在每收到一段正文或事件都刷新空闲计时，只有连续 `stream_idle_timeout` 无数据才中止；`request_timeout` 仍约束响应头等待和非流式请求，`stream_response_limit` 约束总字节；
- 默认 `stream_idle_timeout` 从 30 秒提高到 120 秒，并让正文 socket 每 5 秒唤醒喂狗。真实网页压力测试中网关经常在输出部分 reasoning/正文后停顿 30–90 秒，30 秒会误杀仍在进行的长回答并触发重试，表现为正文突然停住后重新开始；
- 修复 ESP-IDF 仍在连接时再次调用 `WLAN.connect()` 导致 `Wifi Internal State Error`（`sta is connecting, cannot set config`）的问题：连接前先断开并等待驱动状态稳定，失败/超时后清理在途连接，内部状态错误自动断开并重试一次，同时校验实际连接的 SSID；清理在途连接失败时返回明确错误而不是裸 OSError；只有本次调用实际发起连接且未连上时才断开驱动，避免 `feed()`/状态采集等无关异常拆掉健康链路；
- 修复 MicroPython `bytearray` 不支持切片删除导致的 SSE 读取失败；
- 修复执行输出在串口重复显示的问题；`os.dupterm()` 已实时显示的输出不再二次打印；
- 捕获输出时统一 CRLF/CR 为 LF，避免执行结果出现多余空行；
- 修复无语言标签的代码块被误判为可执行 Python 的问题；现在只有显式 `python`/`py`/`micropython` 代码块会进入待执行状态；
- 丢弃待执行代码时写入本地事件，使后续多轮对话能正确理解代码已被丢弃；
- 修复多个名称时 `/skills`/`/tools` 对字典排序导致的错误；
- Tool I2C API 支持省略总线号，默认总线 0；
- 新增 `api.i2c.get(bus)` 总线对象，兼容 `writeto`/`readfrom` 等常见 Tool 写法；修复迁移前 `oled_text` 的 `'I2CAPI' object has no attribute 'get'` 错误；
- 自动迁移旧 `/skills/*.py` 记录：带 Tool 元数据的转成 `/tools`，普通程序转成 `SKILL.md`；
- 流式响应异常时也会保留已读取的字节数和 reasoning 字符数；
- 流式正文仍完整缓冲后解析代码，代码确认执行语义不变；
- 修复 MicroPython 上自定义 `WebError` 调用 `Exception.__init__` 导致所有认证/参数错误变成 500 的问题；
- 修复 `unquote()` 把 UTF-8 百分号编码按字节转字符导致的乱码；
- 修复 `WebServer` 无条件调用 `socket.getsockname()` 在 MicroPython 上失败的问题；
- 修复 Web 服务器错误通知因 `WebApp` 缺少 `queue_notice` 被静默丢弃的问题；
- 修复网页输出预算被 reasoning 占满后正文完全不可见的问题；reasoning 与正文分别受 `web_output_limit` 约束；
- 修复状态响应缺少 `ap_ip`、网页待处理项刷新丢失、设置页密码输入未清空和聊天 Enter 发送等问题；
- 修复 `.card-view{display:flex}` 覆盖 `[hidden]` 导致登录、首次设置和主界面同时显示的问题；
- Web 顶栏和串口 `/web` 显示 AP 宽限关闭倒计时，便于确认 AP 仍开启的原因。

### Verified

- 280 项 CPython 单元测试；
- 真实设备 Web 控制台：STA 登录、静态资源、Host/Origin/X-Harness 拒绝、401/403/409/415/421 错误、配置和状态脱敏、白名单命令、AP-only 首次设置限制和 `/web reset-password`；
- 设备烟雾测试覆盖 `_thread`、32 KB Web 线程栈、localhost HTTP 解析/响应、`WebAuth` 哈希/会话、`os.dupterm` 主线程 handoff、模型驱动 `__skill delete`、外设缓存重建、词法检查和 HTTP 总超时；
- 设备上的恢复出厂设置文件删除测试使用临时目录，验证配置/秘密/MEMORY/recovery/Skill/Tool/Workspace 被删除，`boot.py`/`main.py`/`ca.pem` 保留；串口 `/factory-reset` 确认提示可取消，Web `/api/factory-reset` 未认证返回 401；
- Node DOM 行为检查：命令页切回对话页滚动到底部、新内容仅在接近底部时跟随、隐藏对话页不自动滚动；
- 串口 LFCR/CRLF 和中文 UTF-8 输入烟雾测试通过；
- 设备实测：串口把 SSID 改为不存在的 `Definitely-Not-An-AP`（密码留空保留原值），约 5 秒后返回 `Wi-Fi connection failed: AP not found ...` 并进入 AP 模式（192.168.4.1）；**不重启**把 SSID 改回原网络后 2–3 秒内重新获得 STA IP，`/status` 显示 `mode: apsta`；测试后 `secrets.json` 与测试前备份逐项一致，临时备份已删除；
- 设备实测修复前的首次在线切换：失败一次并开 AP 后，第一次 `Network.connect()` 在 214 ms 内误报 `AP not found`，第二次 2.2 秒成功；修复后同一路径第一次 2.2 秒成功；
- 设备实测在已有 STA 连接尝试进行中再次调用 `Network.connect()`：自动清理在途连接，不再出现 `Wifi Internal State Error`；清理失败和重试失败均有明确错误，无关异常不会断开已连接的健康链路；
- 设备实测 OpenCode 长提示：120 秒配置下首次响应头超时，短提示重试后可成功；把 `request_timeout` 提高到 600 秒做对照，长提示第一次等待响应头 603 秒后超时，重试 85 秒成功，输出 4612 字符，总耗时约 691 秒。据此把 thinking 非 disabled 的 600/900 秒最低超时应用到所有模型，并保留重试；
- 串口长对话压力测试（关闭 thinking，临时 `request_timeout=150`、`api_retries=8`）：三轮提示 123/125/122 字，分别耗时 46.0/37.3/37.8 秒，正文 2120/1520/约 1500 字，形成 6 条消息、5501 字符历史；`/compact` 在 43.7 秒内压缩 2 条旧消息、保留 4 条并生成 2269 字符摘要，压缩后暗号回忆 97 字、10.5 秒成功；
- 网页 API 压力测试：首轮在网关连续响应头超时后返回结构化错误且不写历史、释放回合锁；后两轮成功输出 2591 和 3853 字正文（1354.9 和 344.2 秒）；网页 `/api/command /setup` 返回 400，浏览器断开后 111.8 秒释放 `busy`，最终历史 8 条、`busy=False`；
- 真实浏览器 UI 压力测试（Playwright + Edge，420×720 视口）：登录成功，长对话增长到 5787 字符，设置页、恢复出厂按钮和 Wi-Fi 设置可见，命令页 `/status` 正常；从命令页切回对话页后页面位于底部、`#chatLog.scrollTop` 为 0；控制台只有登录前预期的 401；
- 真实网页流式回归（120 秒空闲上限）：36.6 秒完成，2481 字正文、265 字 reasoning，最大 token 间隔 7.4 秒，无 `SSE idle timeout`；此前 30 秒配置在相同网关下多次在输出 693–1299 字后误杀并重试；
- Web 线程在 32 KB 栈上完成真实 HTTPS/TLS 请求（example.com，CA 验证开启）；
- 真实 DeepSeek `/test api` SSE 流式响应；
- `/thinking high` 实时 reasoning 和正文输出；
- 手动 `/compact`、`/summary`、`/context` 及压缩后上下文回忆；
- 低阈值自动压缩、摘要合并和压缩后上下文回忆；
- OpenCode Go 网关上的流式摘要压缩：8152 tokens 触发，压缩 20 条消息、保留 4 条、摘要 639 字符；第二次 8234 tokens 触发，压缩 22 条消息并把旧摘要合并到 912 字符，均无失败；
- 两次压缩后模型都能正确回忆只在首轮出现的暗号 `ORANGE-42`；压缩后 `hw_probe` 仍能控制 GPIO48 板载 RGB LED 并读取 GPIO4 ADC；
- 16 轮约 730 字符长消息加 8 轮延续的串口压力测试，验证限速长行输入、自动压缩触发和摘要合并；
- 模型创建 `board-notes` Skill（SKILL.md），`/skill-show` 和 `__skill read` 均返回正文；
- 模型创建 `echo_tool` Tool，保存后立即出现在 `/tools`，`/tool` 返回 `hello-tool`；
- 旧 4 个 Plugin 自动迁移为 `/tools`，OLED 工具继续可用；
- 模型在 high thinking 下直接回答并把 `__skill`/`__memory` 加入上下文；
- `/MEMORY.md` 追加后，模型在后续请求中正确回答 115200；
- 模型通过 `__workspace write/read` 写入并读取 `/workspace/tmp/hello.txt`，重启后 tmp 自动清空；
- 模型生成并保存 `ws_demo` Tool，通过 `api.workspace` 写入 `/workspace/tmp/plugin.txt` 并成功读取；
- SCL=15、SDA=16 上扫描到 SSD1306 `0x3C`，迁移后的 `oled_text` 工具显示 Hello；
- 高 thinking 下的 4 MiB SSE 流限制和 8 KiB 实时 reasoning 打印上限通过真实请求验证；
- 中文任务输入、流式输出和本地执行闭环。

### Pending hardware verification

- 恢复出厂设置的完整端到端清空（会真实删除 `config.json`、`secrets.json`、Wi-Fi/API 凭据和用户数据）尚未在参考板执行，以免破坏现有配置；文件删除逻辑、串口确认提示和 Web API 鉴权已在设备验证。执行前应自行确认可重新配置 Wi-Fi 和管理密码。

## 0.2.0 - 2026-11-07

### Changed

- 目标硬件迁移到 ESP32-S3 N16R8（16 MB Flash + 8 MB Octal PSRAM）；
- 固件升级到 MicroPython v1.29.0 `ESP32_GENERIC_S3-SPIRAM_OCT`；
- 移除经典 ESP32 的 TLS 预热、keep-alive 心跳、请求写前日志、session worker 和自动恢复重启；
- 恢复 Claude Code 式客户端会话模型：每轮重放消息，HTTP/TLS 连接独立建立或按需复用；
- 主机工具不再硬编码默认串口，支持 `--port`、`HARNESS_PORT` 和自动检测；
- 保留中文 UTF-8 串口输入、代码确认执行、技能和看门狗恢复；
- 版本号升级为 0.2.0。

### Fixed

- DeepSeek thinking 默认耗尽 900 token 输出预算导致空 `content`；
- Harness 曾把空 assistant 内容当作正常回复写入历史；
- 现在拒绝 `finish_reason=length` 和空模型响应；
- `max_tokens` 提高到 4096，请求超时提高到 120 秒，响应上限提高到 64 KiB；
- 成功执行后的自动反馈不再鼓励生成无关的额外代码块；
- 系统提示和设备能力描述改为 ESP32-S3 N16R8；
- 新增 `/thinking`：disable/default/low/middle/high/max；
- 每个请求打印 thinking、耗时、超时预算、finish_reason、reasoning/content/body 长度；
- 打印 bounded `reasoning_content`，便于诊断空回复、截断和超时；
- thinking 非 disabled 时自动延长请求超时，middle 按 DeepSeek 规则映射 high。

### Verified

- ESP32-S3 16 MB Flash、8 MB PSRAM，GC 空闲堆约 8.3 MB，文件系统约 14 MB；
- 54 项 CPython 单元测试；
- 设备部署、控制台、UTF-8 和本地执行烟雾测试；
- 真实 DeepSeek `deepseek-flash` 多轮对话；
- `/thinking low/high` 和 reasoning 打印；
- 中文任务 → 生成代码 → 确认执行 → 自动反馈 → 继续追问，无重启、无空回复。

## 0.1.0 - 2026-11-03

### Added

- ESP32 本地 Agent、串口自然语言交互和 `/` 命令；
- OpenAI 兼容非流式 Chat Completions 客户端；
- 有界 HTTP/TLS、会话、代码和执行输出；
- 生成代码串口确认、本地编译执行、结果反馈和恢复标记；
- 技能保存、查看、运行、删除和上一版回滚；
- Wi-Fi、模型和 CA 的串口配置向导；
- `/repl` 维护模式和 `/reconnect` 安全连接重建；
- 与 MicroPython 1.29 匹配的 `.mpy` 构建和部署，避免设备端编译碎片；
- 导入 UI 前的 TLS 预热、HTTP keep-alive 和可选心跳；
- 每次云端请求的写前日志、最小 worker 重放和跨重启会话恢复；
- PC 单元测试、设备烟雾测试、串口控制台测试；
- 架构、部署、命令、开发、扩展和安全文档；
- 按总截止时间重试短期接收超时，严格校验 Content-Length 和提前 EOF；
- 模型响应验证通过后才提交会话历史，并保留当前任务、源码和观察结果；
- 单次任务受 `input_limit` 约束，恢复代码执行后跳过无上下文自动反馈；
- Wi-Fi 重配置强制断开旧连接；
- 恢复代码禁止自动反馈，异常和观察结果均限长；
- 技能当前版与上一版分别保存任务元数据；
- 增加 DeepSeek 所需的 DigiCert Global Root G2 公开根证书；
- 模型配置会明确报告缺失的 CA 文件，`/status` 显示 CA 是否存在。

### Fixed

- 串口同时兼容 CRLF/LFCR，避免残留行结束符把 Wi-Fi SSID 等下一项输入提前提交为空；
- 交互式 Wi-Fi 配置拒绝空 SSID，并在同一会话内重新提示；
- 修复经典 ESP32 上完整 Agent 的 TLS 握手因 C 堆碎片随机失败或触发看门狗的问题；
- NTP 暂时失败但 RTC 时间有效时继续 TLS，而不是跳过云端预热；
- 服务端关闭 keep-alive 连接时，通过写前日志和最小 worker 恢复请求，避免会话与反馈丢失；
- 默认 20 秒 HTTPS 心跳，避免空闲对话后每次请求都触发恢复重启；
- 串口行编辑支持增量 UTF-8 解码，可输入中文 SSID 和中文任务。

### Verified

- 51 项 CPython 单元测试；
- Generic ESP32 / MicroPython 1.29.0 部署；
- 真实 MicroPython 编译执行、异常输出捕获、技能回滚和模拟 Agent 闭环；
- `/status`、`/help`、`/skills` 真实串口交互；
- `/repl` 进入维护模式、部署后自动恢复控制台；
- 受控死循环触发看门狗、复位恢复待审源码并确认丢弃；
- LFCR 输入同步、中文 UTF-8 SSID 接收及 Ctrl-C 取消不保存；
- 空闲 100 秒后仍复用 TLS 连接，不重启、不重新握手；
- 真实 DeepSeek `deepseek-flash` API 请求和两次连续请求；
- 完整“生成代码 → 用户确认执行 → TLS 卡死触发 30 秒看门狗 → 写前日志 → worker 重启补发 → 会话恢复 → 最终结果”闭环。

### Not automatically exercised

- 长时间运行、Flash 写前日志磨损和所有 DeepSeek 边缘节点组合；
- 除 DeepSeek 外的模型供应商；
- 无 PSRAM 经典 ESP32 在高频多轮调用下的长期稳定性。
