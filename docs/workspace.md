# Workspace 工作区

`/workspace` 是 Harness 的共享工作区，用来保存用户明确要求保存的笔记、配置、校准数据、脚本和常用资料。它与 Skill 目录 `/skills/<name>/` 分开。

```text
/workspace/              持久数据
/workspace/tmp/          AI 临时数据，重启和更新后保留（不会自动清空）
```

## 模型如何使用

模型可以通过内置的 `__workspace` 工具操作工作区。查看目录或读取文件时应直接调用 `summary`/`list`/`read`/`stat`；不要为了“看一眼 Workspace”生成 `import os` 再 `listdir`/`open` 的 Python 代码，只有确实需要对文件内容做计算时才生成代码。

> 旧版模型自定义 Tool 已移除。工作区文件操作请使用 `__workspace`；生成代码需要硬件时直接 `import machine`/`neopixel` 等 MicroPython 原生模块。没有 `api` 对象，也没有 `api.workspace`。

````text
```tool
{"name":"__workspace","args":{"action":"summary"}}
```

```tool
{"name":"__workspace","args":{"action":"list","path":""}}
```

```tool
{"name":"__workspace","args":{"action":"read","path":"notes/board.md"}}
```

```tool
{"name":"__workspace","args":{"action":"read","path":"tmp/big.py","offset":65536,"limit":32768}}
```

```tool
{"name":"__workspace","args":{"action":"read","path":"tmp/big.py","match":"GPIO"}}
```

```tool
{"name":"__workspace","args":{"action":"find","pattern":"GPIO","path":"","max_hits":20,"ctx":0}}
```

```tool
{"name":"__workspace","args":{"action":"run","path":"tmp/script.py"}}
```

```tool
{"name":"__workspace","args":{"action":"write","path":"notes/board.md","content":"..."}}
```

```tool
{"name":"__workspace","args":{"action":"append","path":"tmp/script.py","content":"..."}}
```

```tool
{"name":"__workspace","args":{"action":"replace","path":"tmp/script.py","match":"old text","content":"new text"}}
```

```tool
{"name":"__workspace","args":{"action":"mkdir","path":"datasets"}}
```

```tool
{"name":"__workspace","args":{"action":"remove","path":"notes/old.md"}}
```

```tool
{"name":"__workspace","args":{"action":"remove","paths":["tmp/a.py","tmp/b.py"]}}
```

```tool
{"name":"__workspace","args":{"action":"clean"}}
```
````

`write` 默认覆盖已有文件；传入 `"overwrite": false` 可以拒绝覆盖。`append` 在文件末尾追加；`replace` 用 `match` 定位并用 `content` 替换，`match` 必须唯一，除非传 `"all": true`；`content` 为空表示删除匹配内容。`remove` 可以用单个 `path`，也可以用 `paths` 数组一次删除多个文件；`clean` 清空 `/workspace/tmp`，等价于 `/workspace clean`。`/workspace/tmp` 是受保护容器，`remove` 不能删除它本身。`write`/`append`/`replace` 只修改文件，不执行代码。返回的 `delta` 带 `delta_unit`：`write`/`append`/`replace` 为正文字符数（`chars`），`remove`/`clean`/`write_bytes` 为字节数（`bytes`），避免调用方把两种单位混在一起。

### 分页读取与查找

`read` 默认一次最多返回 `workspace_read_limit` 字符（默认 131072）；传入 `offset`/`limit` 可分页。结果包含文件总字符 `chars`、本次返回 `returned`、起始 `offset`、下一次偏移 `next_offset` 和 `truncated`；还有内容时提示用 `offset=next_offset` 继续。分页读取按 8 KB 块流式扫描，只把请求窗口和总字符数留在内存中；读取 900 KB 文件的一页不会再一次性分配整份文件。`read` 带 `match` 时只返回匹配行，等价于对该文件执行 `find`（此时忽略 `offset`/`limit`）。工作区存储本身没有单文件大小上限，分页只限制单次响应。

`find` 默认是字面子串搜索（`regex=true` 才使用正则），默认忽略大小写（`icase=false` 关闭）。返回格式：

```text
mpu6500.py:41: ACC_SCALE = 16410
st7735.py:241:     def show(self):
-- 12 of 1643 matches shown (max_hits=20)
```

- 上下文行使用 `path-line- text`（`ctx` 默认 0，最大 5）。
- 同一行多次命中按行号去重，只输出一条；`shown` 是实际输出的匹配行数，`matches` 在字面搜索中是命中次数（`str.count` 的精确总数），在正则搜索中是匹配行数（主机与设备行为一致）。
- 最多返回 `max_hits` 条（默认 20，最大 100）；`max_hits=0` 表示只给总数、不返回行。footer 明确显示 `N of M`，不会静默截断。
- 字面搜索对每个文件用一次 `count()` 拿总数、只用 `find()` 定位要显示的前几条，行号只对显示条目计算；不会逐行跑 Python 循环。字面搜索仍有 1 MB（按读取字节计）扫描预算，避免超大工作区的一次搜索逼近 20 秒回合上限。预算在读取第一个文件前就会检查；单个文件超过剩余预算时只读取预算内的前缀并设置 `scan_truncated=true`，不会先把整个大文件读入内存。`find` 单次最多遍历 `workspace_list_limit * 4`（默认 400）个文件，超出时 `files_truncated=true`；这是搜索遍历边界，不是文件数量配额。
- `regex=true` 时 MicroPython 的 `re` 没有 `IGNORECASE` flag，Harness 会把 pattern 和文本同时小写化（保留 `\S`/`\W`/`\D` 等反斜杠转义的大小写）来实现默认忽略大小写。正则扫描有 512 KB / 4096 次匹配的预算，超出时 footer 会显示 `scan stopped after ... bytes read`，不会拖到看门狗复位。
- 两条路径超出预算时都返回 `scan_truncated=true` 并显示 footer；不会静默截断。footer 打印实际读取字节数、预算和已扫描文件数，例如 `-- scan stopped after 1040048 bytes read (budget 1048576 bytes; 8 of 9 files); match total may be incomplete`。
- 单行超过 120 字符会截断并加省略号。
- `__workspace` 工具结果中的 `elapsed_ms` 现在是实际耗时，便于判断 find/read 的性能。
- 只搜索 `/workspace`；系统模块（`/harness/*.mpy` 等）不在搜索范围内。

### 使用约定

- 用户说“保存 / 记录 / 以后要用”时，写入 `/workspace` 持久区。
- 解析中间结果、临时脚本、一次性数据写入 `/workspace/tmp`。
- 需要多轮调试的较长程序：第一次用 `write` 写到 `/workspace/tmp/<name>.py`，之后用 `replace`/`append` 只发送改动的片段，再 `run` 这个文件；不要在每一轮重新返回完整程序，也不要同时再放一份相同的 python 代码块。短小的一次性程序仍可直接返回 python 代码块。
- 工作区脚本是数据，不会自动执行。开启 `/auto run on` 后，模型可用 `__workspace run` 直接执行 `.py` 文件并把输出作为工具结果；未开启时，Harness 会显示源码并等待串口确认，拒绝则取消执行。执行超时是 JSON `args.timeout` 字段（可选，受 `code_timeout_max_s` 限制），与 Python 代码块开围栏上的 `timeout=` 注解相互独立。`__workspace run` 和串口 `/workspace run` 都读取完整脚本，不再受工作区单文件上限约束；`code_limit` 只限制模型生成的 python 代码块，不限制已经写入工作区的脚本。
- 默认前台执行。只有用户明确要求后台运行时，才传入 `"background": true`（或串口 `/workspace run bg <path>`）创建后台任务；后台脚本仍受 `background_execution`、最大并发、协作停止和看门狗约束，`timeout=0` 只表示无截止时间，不是硬杀。后台任务运行时，前台 `__workspace run` 仍通过主线程 handoff 执行；避免与后台任务同时读写同一个工作区文件。脚本访问硬件时直接 `import machine`/`neopixel` 等 MicroPython 原生模块。
- 可复用驱动可以放在 `/workspace` 下并在脚本里 `import`。MicroPython 默认会把已导入模块缓存在 `sys.modules` 中且不再检查源文件；Harness 会在每次执行前比较 `/workspace` 模块的 stat 戳（路径、大小、mtime/ctime），文件改写或删除后自动移除缓存，通过 `__workspace` 写入/删除时还会立即失效。因此改完驱动再运行同一脚本会加载新代码，不需要在脚本里手动 `sys.modules.pop()`。
- 不要把密钥、Wi-Fi 密码或 API Key 写进工作区；这些仍属于 `secrets.json`。
- 写入前先 `list`/`stat`，避免误覆盖用户文件。

## 用户命令

```text
/workspace                 # 汇总 + 根目录列表
/workspace list [path]
/workspace read <path>
/workspace run <path>      # 显示源码并确认后前台执行 .py
/workspace run bg <path> [timeout]  # 确认后后台执行；默认 code_timeout_max_s
/workspace mkdir <path>
/workspace remove <path>   # 需要确认
/workspace clean           # 清空 /workspace/tmp，需要确认
```

## 网页文件页

侧边栏“文件”页可以浏览整个设备 VFS、下载文件、查看/编辑文本、上传 UTF-8 文本、新建文件夹或文本文件、重命名和删除。只有 `/workspace` 下的路径可以写入、上传、重命名和删除；`/workspace` 与 `/workspace/tmp` 本身不能删除或重命名。固件、启动文件、`/harness`、`/skills`、`/state` 等系统文件在界面中标为“系统”，只能查看/下载。`/secrets.json` 和 `/mcp.json` 标记“敏感”，网页 API 不读取、不下载。上传只支持文本；上传请求体上限 1 MB，文件查看/编辑/下载单次最多 512 KB；超过 512 KB 的查看请求会在读取前返回 413，不会先分配整份文件。这些是 HTTP/浏览器内存边界，不是工作区存储配额；通过 `__workspace` 或生成代码写入的文件不受 512 KB/1 MB 的工作区存储限制。文件页是 `__workspace` 之外的图形化入口，不是代码执行沙箱。

## 限制

工作区存储不再有单文件大小、总空间大小或文件数量配额，写入最终只受 VFS 剩余空间限制。仍然保留的只是单次响应/列表边界：

| 配置 | 默认值 |
|---|---:|
| `workspace_read_limit` | 131072 字符/次 |
| `workspace_list_limit` | 100 项/次 |

网页文件页的查看/编辑/下载单次最多 512 KB，上传请求体最多 1 MB；这是 HTTP/浏览器内存边界，不是工作区存储限制。`__workspace action=summary` 返回当前文件数、总字符和 tmp 用量，不再报告存储上限。`summary` 只对目录项做 `stat` 求和，不逐个读取文件内容，因此大工作区也能在毫秒级返回；字符数按 VFS 字节大小近似（纯 ASCII 完全一致，UTF-8 中文会偏大）。回合异常结束时，副作用清单会按文件显示动作次数和 `±` 变化；文本写入/替换标为 `chars`，删除/清空标为 `bytes`，便于判断某次 `replace` 是否真正写入，也不会把字节数误读成字符数。

路径可以是相对 `/workspace` 的相对路径，或以 `/workspace` 开头的绝对路径；禁止 `..`、反斜杠和控制字符。字符规则与网页文件管理器一致：允许空格和非 ASCII 名称，不再限制目录层数，因此网页可见的文件都能被 `__workspace` 读写。`/workspace` 本身只作为根目录，`/workspace/tmp` 不能删除。

## 与 Skill 数据目录的区别

| 目录 | 用途 | 生命周期 |
|---|---|---|
| `/workspace` | 用户资料和共享数据 | 持久，启动保留 |
| `/workspace/tmp` | 模型临时文件 | 重启和更新后保留；需要时手动 `__workspace action=clean` 或 `/workspace clean` |
| `/skills/<name>/` | Skill 指令包 | 持久；删除 Skill 时移除 |

工作区不是代码执行沙箱，也不是秘密存储。它只是 Harness 提供的受限文件接口。
