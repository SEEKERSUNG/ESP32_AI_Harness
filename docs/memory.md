# MEMORY.md

`/MEMORY.md` 是始终加载的持久项目上下文，类似 Claude Code 的 `CLAUDE.md`：

- 代码约定；
- 构建和部署命令；
- 引脚约定；
- 长期偏好和项目背景。

它在每次模型请求时自动加入系统提示词，和按需加载的 Skills 互补。

## 文件

```text
/MEMORY.md
```

首次启动自动创建模板。`MEMORY.md` 不再有总大小或单次 `append` 限制；因为它每次请求都会完整注入系统提示词，仍应保持简洁。`__memory read` 的**工具输出**受 `tool_output_limit`（默认 4096 字符）限制并带截断标记，但完整文件已经在系统提示词中。

## 用户命令

```text
/memory
/memory append Board serial uses 115200 baud.
/memory replace 115200
/memory delete 115200
/memory clear
```

`/memory append` 会在末尾追加一行；`/memory replace <匹配文本>` 会先显示唯一匹配的整行，再提示输入替换文本（也可用 `match => new` 单行形式）；替换只改匹配到的子串，保留该行其余内容；`/memory delete <匹配文本>` 会列出所有匹配行并要求确认；`/memory clear` 需要确认并恢复模板。匹配是行内包含匹配，区分大小写。

## 模型接口

````text
```tool
{"name":"__memory","args":{"action":"read"}}
```

```tool
{"name":"__memory","args":{"action":"read","match":"ST7735"}}
```

```tool
{"name":"__memory","args":{"action":"append","content":"Use 115200 baud."}}
```

```tool
{"name":"__memory","args":{"action":"delete","match":"old note text"}}
```

```tool
{"name":"__memory","args":{"action":"replace","match":"old note text","content":"Updated note text."}}
```
````

追加内容不再受总长度或单次大小限制；`replace` 的匹配和替换文本可以跨多行，同样不再受长度限制。`read` 带 `match` 时只返回包含它的行（多行 `match` 返回对应整段）；`delete` 删除所有包含单行 `match` 的行；`replace` 要求 `match` 在 MEMORY.md 中恰好出现一次，只把该子串替换为 `content`，行内其余内容保留，`content` 为空时删除该子串。模型修改记忆前应先 `read`。`__memory read` 的返回文本仍受工具输出预算限制，完整 MEMORY.md 已在系统提示词中。回合异常结束时，副作用清单会显示 `MEMORY.md (replace ×N, ±字符数)`，便于判断修改是否落地。不要把 API Key、Wi-Fi 密码写进 MEMORY.md；没有大小限制后尤其要控制增长，因为每一轮都会发送整份文件。

## 建议内容

```markdown
# Project Memory

- 串口：COMx，115200
- 目标：ESP32-S3 N16R8 / MicroPython 1.29
- 代码：单文件、在 `code_timeout_s` 内完成（默认 20 秒；较长任务在开围栏同一行声明 `timeout=`）、不访问核心文件
- 外设：I2C0 SDA=16 SCL=15，SSD1306 地址 0x3C
- 复用：把稳定流程写成 Skill；需要执行时生成一次性代码
```

保持简短；细节和长流程应放到 Skills，数据放 Workspace。
