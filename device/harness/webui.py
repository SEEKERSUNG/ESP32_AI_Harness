"""Embedded single-page UI for the on-device web console."""

INDEX_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>ESP32 Harness</title>
<link rel="stylesheet" href="/app.css">
</head>
<body>
<button id="authLangBtn" class="ghost auth-lang" type="button" hidden>EN</button>
<div id="app">
  <section id="loginView" class="view auth-view" hidden>
    <div class="auth-card">
      <div class="auth-brand">
        <span class="brand-mark" aria-hidden="true">H</span>
        <div class="auth-brand-text">
          <h1>ESP32 Harness</h1>
          <p class="auth-tagline" data-i18n="设备端智能体控制台">设备端智能体控制台</p>
        </div>
      </div>
      <p class="muted auth-copy" data-i18n="登录后即可对话、运行 / 命令和管理设备。">登录后即可对话、运行 / 命令和管理设备。</p>
      <p id="loginNotice" class="hint" hidden></p>
      <form id="loginForm" class="auth-form">
        <label class="field" data-i18n="管理密码">管理密码<input id="loginPassword" type="password" autocomplete="current-password" required></label>
        <button type="submit" class="btn-block" data-i18n="登录">登录</button>
        <p id="loginError" class="error" hidden></p>
      </form>
      <p class="auth-foot" data-i18n="仅限可信局域网使用 · 请勿映射到公网">仅限可信局域网使用 · 请勿映射到公网</p>
    </div>
  </section>

  <section id="setupView" class="view auth-view" hidden>
    <div class="auth-card auth-card-wide">
      <div class="auth-brand">
        <span class="brand-mark" aria-hidden="true">H</span>
        <div class="auth-brand-text">
          <h1 data-i18n="首次设置">首次设置</h1>
          <p class="auth-tagline" data-i18n="连接设备 AP，配置网络与模型">连接设备 AP，配置网络与模型</p>
        </div>
      </div>
      <p id="setupHint" class="muted auth-copy"></p>
      <form id="setupForm" class="auth-form">
        <section class="form-section">
          <h2 class="section-title" data-i18n="管理密码">管理密码</h2>
          <p class="hint" data-i18n="至少 8 位，用于登录网页控制台。">至少 8 位，用于登录网页控制台。</p>
          <label class="field" data-i18n="管理密码（至少 8 位）">管理密码（至少 8 位）<input id="setupPassword" type="password" minlength="8" autocomplete="new-password" required></label>
          <label class="field" data-i18n="重复管理密码">重复管理密码<input id="setupConfirm" type="password" minlength="8" autocomplete="new-password" required></label>
        </section>
        <section class="form-section">
          <h2 class="section-title">Wi-Fi</h2>
          <p class="hint" data-i18n="ESP32-S3 仅支持 2.4 GHz 网络。">ESP32-S3 仅支持 2.4 GHz 网络。</p>
          <label class="field">SSID<input id="setupSsid" autocomplete="off" placeholder="家庭 Wi-Fi 名称" data-i18n-placeholder="家庭 Wi-Fi 名称"></label>
          <label class="field" data-i18n="密码">密码<input id="setupWifiPassword" type="password" autocomplete="off" placeholder="留空表示开放网络" data-i18n-placeholder="留空表示开放网络"></label>
        </section>
        <section class="form-section">
          <h2 class="section-title"><span data-i18n="模型">模型</span> <span class="badge soft" data-i18n="可稍后设置">可稍后设置</span></h2>
          <label class="field" data-i18n="API 格式">API 格式<select id="setupProvider">
            <option value="openai" data-i18n="OpenAI 兼容（chat/completions）">OpenAI 兼容（chat/completions）</option>
            <option value="anthropic">Anthropic Messages</option>
          </select></label>
          <label class="field">Base URL<input id="setupBaseUrl" placeholder="https://api.deepseek.com"></label>
          <label class="field">Model<input id="setupModel" placeholder="deepseek-flash"></label>
          <label class="field">API Key<input id="setupApiKey" type="password" autocomplete="off"></label>
        </section>
        <button type="submit" class="btn-block" data-i18n="保存并进入">保存并进入</button>
        <p id="setupError" class="error" hidden></p>
      </form>
    </div>
  </section>

  <section id="mainView" class="view app-view" hidden>
    <div id="sidebarBackdrop" class="sidebar-backdrop" hidden></div>
    <aside id="sidebar" class="sidebar" aria-label="主菜单" data-i18n-aria="主菜单">
      <div class="sidebar-head">
        <div class="brand">
          <span class="brand-mark small" aria-hidden="true">H</span>
          <span class="brand-name">ESP32 Harness</span>
        </div>
        <button id="sidebarCloseBtn" class="icon-btn" type="button" aria-label="收起侧边栏" data-i18n-aria="收起侧边栏">«</button>
      </div>
      <nav class="side-nav">
        <button class="nav-item" data-nav="status" type="button"><span class="nav-dot"></span><span data-i18n="状态">状态</span></button>
        <button class="nav-item active" data-nav="chat" type="button"><span class="nav-dot"></span><span data-i18n="对话">对话</span></button>
        <div class="nav-group open" data-group="tasks">
          <button class="nav-item nav-parent" data-group-toggle="tasks" type="button"><span class="nav-dot"></span><span data-i18n="任务">任务</span><span class="chevron">▸</span></button>
          <div class="nav-sub" id="navTasksSub">
            <button class="nav-item sub" data-nav="background" type="button" data-i18n="后台任务">后台任务</button>
            <button class="nav-item sub" data-nav="schedules" type="button" data-i18n="自动化任务">自动化任务</button>
          </div>
        </div>
        <button class="nav-item" data-nav="skills" type="button"><span class="nav-dot"></span>Skill</button>
        <button class="nav-item" data-nav="files" type="button"><span class="nav-dot"></span><span data-i18n="文件">文件</span></button>
        <div class="nav-group" data-group="settings">
          <button class="nav-item nav-parent" data-group-toggle="settings" type="button"><span class="nav-dot"></span><span data-i18n="设置">设置</span><span class="chevron">▸</span></button>
          <div class="nav-sub" id="navSettingsSub" hidden>
            <button class="nav-item sub" data-nav="settings-network" type="button" data-i18n="网络">网络</button>
            <button class="nav-item sub" data-nav="settings-model" type="button" data-i18n="模型">模型</button>
            <button class="nav-item sub" data-nav="settings-voice" type="button" data-i18n="语音朗读">语音朗读</button>
            <button class="nav-item sub" data-nav="settings-mcp" type="button">MCP</button>
            <button class="nav-item sub" data-nav="settings-search" type="button" data-i18n="网页搜索">网页搜索</button>
            <button class="nav-item sub" data-nav="settings-behavior" type="button" data-i18n="Harness 行为">Harness 行为</button>
            <button class="nav-item sub" data-nav="settings-security" type="button" data-i18n="安全">安全</button>
            <button class="nav-item sub" data-nav="settings-factory" type="button" data-i18n="恢复出厂设置">恢复出厂设置</button>
          </div>
        </div>
      </nav>
      <div class="sidebar-foot">
        <div class="side-status">
          <span id="sideConnDot" class="conn-dot" aria-hidden="true"></span>
          <span id="sideStatusText" class="status-text"></span>
        </div>
        <button id="logoutBtn" class="ghost btn-block" type="button" data-i18n="退出登录">退出登录</button>
      </div>
    </aside>

    <div class="main-area">
      <header class="appbar">
        <button id="sidebarToggleBtn" class="icon-btn" type="button" aria-label="显示或隐藏侧边栏" data-i18n-aria="显示或隐藏侧边栏">☰</button>
        <div class="appbar-main">
          <h1 id="screenTitle" class="appbar-title">对话</h1>
          <span id="autoBadge" class="badge danger" hidden>AUTO</span>
        </div>
        <div class="appbar-meta">
          <span id="connDot" class="conn-dot" aria-hidden="true"></span>
          <span id="modeText" class="status-text"></span>
          <button id="langBtn" class="ghost appbar-btn" type="button">EN</button>
          <a class="ghost appbar-btn appbar-link" href="https://github.com/SEEKERSUNG/ESP32_AI_Harness" target="_blank" rel="noopener noreferrer" title="GitHub" aria-label="GitHub">GitHub</a>
          <button id="refreshBtn" class="ghost appbar-btn" type="button" data-i18n="刷新">刷新</button>
        </div>
      </header>

      <main class="screens">
        <section id="screenStatus" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card">
              <div class="card-head">
                <h2 data-i18n="状态">状态</h2>
                <p id="statusLine" class="muted"></p>
              </div>
              <div class="stat-grid">
                <div class="stat-cell"><span class="stat-label" data-i18n="网络模式">网络模式</span><strong id="statusMode" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label">IP</span><strong id="statusIp" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label">Wi-Fi</span><strong id="statusSsid" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="可用堆">可用堆</span><strong id="statusHeap" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="Flash 剩余">Flash 剩余</span><strong id="statusFlash" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="Web 栈">Web 栈</span><strong id="statusWebStack" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="模型">模型</span><strong id="statusModel" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="会话">会话</span><strong id="statusSessions" class="stat-value">-</strong></div>
              </div>
              <p id="statusWifiError" class="error" hidden></p>
              <p id="statusVersion" class="hint"></p>
            </section>
            <section class="settings-card">
              <div class="card-head">
                <h2 data-i18n="上下文">上下文</h2>
                <p class="hint" data-i18n="清空会删除全部对话历史；压缩会调用模型生成摘要。">清空会删除全部对话历史；压缩会调用模型生成摘要。</p>
              </div>
              <div class="context-meter"><div id="contextBar" class="context-bar"></div></div>
              <p id="contextText" class="muted"></p>
              <p id="contextSummary" class="hint"></p>
              <div class="button-row">
                <button id="clearBtn" type="button" class="danger" data-i18n="清空对话">清空对话</button>
                <button id="compactBtn" type="button" data-i18n="压缩上下文">压缩上下文</button>
                <button id="historyBtn" type="button" class="ghost" data-i18n="刷新历史">刷新历史</button>
              </div>
            </section>
            <section class="settings-card">
              <div class="card-head"><h2 data-i18n="运行状态">运行状态</h2></div>
              <div class="stat-grid">
                <div class="stat-cell"><span class="stat-label" data-i18n="设备回合">设备回合</span><strong id="statusTurn" class="stat-value">空闲</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="后台任务">后台任务</span><strong id="statusBackground" class="stat-value">0</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="实时续答">实时续答</span><strong id="statusLive" class="stat-value">-</strong></div>
                <div class="stat-cell"><span class="stat-label" data-i18n="版本">版本</span><strong id="statusVersionShort" class="stat-value">-</strong></div>
              </div>
            </section>
          </div>
        </section>

        <section id="screenChat" class="screen chat-screen">
          <div id="chatEmpty" class="empty-state">
            <span class="empty-icon" aria-hidden="true">H</span>
            <h2 data-i18n="开始新的对话">开始新的对话</h2>
            <p data-i18n="发送消息与设备上的 Agent 交流。输入 / 可直接运行命令；思考、工具调用、代码和正文会分别显示。">发送消息与设备上的 Agent 交流。输入 / 可直接运行命令；思考、工具调用、代码和正文会分别显示。</p>
          </div>
          <div id="chatLog" class="chat-log"></div>
          <form id="chatForm" class="composer">
            <div class="composer-inner">
              <div class="composer-options" aria-label="对话行为" data-i18n-aria="对话行为">
                <label class="composer-thinking"><span class="composer-thinking-label">Thinking</span>
                  <select id="chatThinking" aria-label="Thinking 强度" data-i18n-aria="Thinking 强度">
                    <option value="disabled" data-i18n="关闭">关闭</option>
                    <option value="low">Low</option>
                    <option value="high">High</option>
                    <option value="max">Max</option>
                  </select>
                </label>
                <label class="check auto-toggle danger-text" title="自动运行模型生成的代码；开启需要确认" data-i18n-title="自动运行模型生成的代码；开启需要确认">
                  <input id="chatAuto" type="checkbox"> AUTO
                </label>
              </div>
              <textarea id="chatInput" rows="1" placeholder="输入消息，或 / 命令；Enter 发送，Shift+Enter 换行" data-i18n-placeholder="输入消息，或 / 命令；Enter 发送，Shift+Enter 换行"></textarea>
              <button id="stopBtn" type="button" class="ghost" hidden data-i18n="停止">停止</button>
              <button id="sendBtn" type="submit" data-i18n="发送">发送</button>
            </div>
          </form>
        </section>

        <section id="screenBackground" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card">
              <div class="card-head">
                <h2 data-i18n="后台任务">后台任务</h2>
                <p class="hint" data-i18n="后台程序在独立线程运行；完成后可继续对话或丢弃结果。AUTO 模式下设备会自动继续结果。">后台程序在独立线程运行；完成后可继续对话或丢弃结果。AUTO 模式下设备会自动继续结果。</p>
                <p id="backgroundQuota" class="hint"></p>
                <div class="button-row"><button id="backgroundClearBtn" type="button" class="ghost" data-i18n="清空已完成结果">清空已完成结果</button></div>
              </div>
              <div id="backgroundList" class="background-list"></div>
            </section>
          </div>
        </section>

        <section id="screenSchedules" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card">
              <div class="card-head">
                <h2 data-i18n="自动化任务">自动化任务</h2>
                <p class="hint" data-i18n="按设备 RTC 的本地时间执行。一次性任务重启后仍保留；重复任务错过多次时只补跑一次。提示词任务会让 AI 在指定时间执行，代码任务在后台运行。">按设备 RTC 的本地时间执行。一次性任务重启后仍保留；重复任务错过多次时只补跑一次。提示词任务会让 AI 在指定时间执行，代码任务在后台运行。</p>
              </div>
              <div id="scheduleList" class="schedule-list"></div>
              <details id="scheduleEditor" class="schedule-editor">
                <summary id="scheduleEditorSummary" data-i18n="新建定时任务">新建定时任务</summary>
                <p class="hint" data-i18n="时间使用设置页中的时区。代码任务拥有完整设备权限，保存前会再次确认。">时间使用设置页中的时区。代码任务拥有完整设备权限，保存前会再次确认。</p>
                <label class="field" data-i18n="名称">名称<input id="scheduleName" maxlength="48" autocomplete="off"></label>
                <label class="field" data-i18n="类型">类型
                  <select id="scheduleType">
                    <option value="prompt" data-i18n="提示词（到点后让 AI 执行）">提示词（到点后让 AI 执行）</option>
                    <option value="code" data-i18n="MicroPython 代码（后台运行）">MicroPython 代码（后台运行）</option>
                  </select>
                </label>
                <label class="field" id="schedulePromptField" data-i18n="提示词">提示词<textarea id="schedulePrompt" rows="3" maxlength="2000"></textarea></label>
                <label class="field" id="scheduleSourceField" hidden data-i18n="代码">代码<textarea id="scheduleSource" rows="6" maxlength="8192" spellcheck="false"></textarea></label>
                <label class="field" id="scheduleTimeoutField" hidden data-i18n="代码超时（秒，0 = 不限）">代码超时（秒，0 = 不限）<input id="scheduleTimeout" type="number" min="0" step="1" inputmode="numeric"></label>
                <label class="field" data-i18n="执行方式">执行方式
                  <select id="scheduleWhen">
                    <option value="once" data-i18n="一次性">一次性</option>
                    <option value="interval" data-i18n="按间隔重复">按间隔重复</option>
                    <option value="daily" data-i18n="每天固定时间">每天固定时间</option>
                  </select>
                </label>
                <div id="scheduleOnceFields">
                  <label class="field" data-i18n="延迟（秒）">延迟（秒）<input id="scheduleDelay" type="number" min="1" step="1" inputmode="numeric"></label>
                  <label class="field" data-i18n="或本地时间（YYYY-MM-DD HH:MM）">或本地时间（YYYY-MM-DD HH:MM）<input id="scheduleAt" autocomplete="off" placeholder="2026-11-27 08:00"></label>
                </div>
                <label class="field" id="scheduleIntervalField" hidden data-i18n="间隔（秒，至少 30）">间隔（秒，至少 30）<input id="scheduleEvery" type="number" min="30" step="1" inputmode="numeric"></label>
                <label class="field" id="scheduleDailyField" hidden data-i18n="每天时间（HH:MM）">每天时间（HH:MM）<input id="scheduleDailyAt" autocomplete="off" placeholder="08:00"></label>
                <label class="check" data-i18n="启用"><input id="scheduleEnabled" type="checkbox" checked>启用</label>
                <div class="button-row">
                  <button id="scheduleSaveBtn" type="button" data-i18n="创建任务">创建任务</button>
                  <button id="scheduleCancelBtn" type="button" class="ghost" hidden data-i18n="取消编辑">取消编辑</button>
                </div>
              </details>
            </section>
          </div>
        </section>

        <section id="screenSkills" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card">
              <div class="card-head">
                <h2>Skill</h2>
                <p id="skillsStatus" class="hint" data-i18n="Skill 是 Markdown 指令包，不会执行代码。">Skill 是 Markdown 指令包，不会执行代码。</p>
              </div>
              <div id="skillsList" class="skills-list"></div>
            </section>
          </div>
        </section>

        <section id="screenFiles" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card">
              <div class="card-head">
                <h2 data-i18n="文件">文件</h2>
                <p class="hint" data-i18n="浏览设备 VFS。只有 /workspace 下的文件可以修改、上传、重命名或删除；系统文件只读，/secrets.json 和 /mcp.json 不会通过网页读取或下载。">浏览设备 VFS。只有 /workspace 下的文件可以修改、上传、重命名或删除；系统文件只读，/secrets.json 和 /mcp.json 不会通过网页读取或下载。</p>
              </div>
              <div class="file-toolbar">
                <button id="fileUpBtn" type="button" class="ghost" data-i18n="上一级">上一级</button>
                <button id="fileRefreshBtn" type="button" class="ghost" data-i18n="刷新">刷新</button>
                <button id="fileMkdirBtn" type="button" class="ghost" data-i18n="新建文件夹">新建文件夹</button>
                <button id="fileNewBtn" type="button" class="ghost" data-i18n="新建文本文件">新建文本文件</button>
                <button id="fileUploadBtn" type="button" data-i18n="上传文本文件">上传文本文件</button>
                <input id="fileUploadInput" type="file" hidden>
              </div>
              <div id="filePath" class="file-path">/</div>
              <p id="fileHint" class="hint"></p>
              <div id="fileList" class="file-list"></div>
              <section id="fileEditor" class="file-editor" hidden>
                <div class="card-head">
                  <h2 id="fileEditorPath" data-i18n="编辑文件">编辑文件</h2>
                  <p id="fileEditorHint" class="hint"></p>
                </div>
                <textarea id="fileEditorText" rows="12" spellcheck="false"></textarea>
                <div class="button-row">
                  <button id="fileSaveBtn" type="button" data-i18n="保存">保存</button>
                  <button id="fileCancelBtn" type="button" class="ghost" data-i18n="取消">取消</button>
                </div>
              </section>
            </section>
          </div>
        </section>

        <section id="screenSettings" class="screen" hidden>
          <div class="screen-inner">
            <section class="settings-card" data-settings-panel="network" id="settingsPanelNetwork">
              <div class="card-head">
                <h2 data-i18n="网络">网络</h2>
                <p id="netStatus" class="muted"></p>
              </div>
              <label class="field">Wi-Fi SSID<input id="cfgSsid" autocomplete="off"></label>
              <label class="field" data-i18n="Wi-Fi 密码">Wi-Fi 密码<input id="cfgWifiPassword" type="password" autocomplete="off" placeholder="留空保留；勾选清除" data-i18n-placeholder="留空保留；勾选清除"></label>
              <label class="check" data-i18n="清除 Wi-Fi 密码"><input id="cfgWifiClear" type="checkbox">清除 Wi-Fi 密码</label>
              <div class="button-row">
                <button id="wifiSaveBtn" type="button" data-i18n="保存并连接">保存并连接</button>
                <button id="testWifiBtn" type="button" class="ghost" data-i18n="测试 Wi-Fi">测试 Wi-Fi</button>
              </div>
              <p class="hint" data-i18n="修改 Wi-Fi 会先开启 AP；若当前页面断线，请连接设备 AP 后重新打开。">修改 Wi-Fi 会先开启 AP；若当前页面断线，请连接设备 AP 后重新打开。</p>
            </section>

            <section class="settings-card" data-settings-panel="model" id="settingsPanelModel" hidden>
              <div class="card-head">
                <h2 data-i18n="模型">模型</h2>
                <p class="hint" data-i18n="OpenAI 兼容或 Anthropic Messages；留空的密钥字段会保留原值。">OpenAI 兼容或 Anthropic Messages；留空的密钥字段会保留原值。</p>
              </div>
              <label class="field" data-i18n="API 格式">API 格式<select id="cfgProvider">
                <option value="openai" data-i18n="OpenAI 兼容（chat/completions）">OpenAI 兼容（chat/completions）</option>
                <option value="anthropic">Anthropic Messages</option>
              </select></label>
              <label class="field">Base URL<input id="cfgBaseUrl"></label>
              <label class="field">Model<input id="cfgModel"></label>
              <label class="field">API Key<input id="cfgApiKey" type="password" autocomplete="off" placeholder="留空保留；勾选清除" data-i18n-placeholder="留空保留；勾选清除"></label>
              <label class="check" data-i18n="清除 API Key"><input id="cfgApiClear" type="checkbox">清除 API Key</label>
              <label class="check" data-i18n="验证 TLS 证书"><input id="cfgTls" type="checkbox">验证 TLS 证书</label>
              <p id="caStatus" class="hint" data-i18n="不想自定义 CA 时，保持当前路径和 TLS 验证开启即可。">不想自定义 CA 时，保持当前路径和 TLS 验证开启即可。</p>
              <details id="caAdvanced" class="ca-advanced">
                <summary data-i18n="高级：自定义 CA（通常无需修改）">高级：自定义 CA（通常无需修改）</summary>
                <p class="hint" data-i18n="仅私有 CA、企业内网或自建 API 需要修改。修改路径后点“保存模型配置”；上传 PEM 后点“保存 CA”。">仅私有 CA、企业内网或自建 API 需要修改。修改路径后点“保存模型配置”；上传 PEM 后点“保存 CA”。</p>
                <label class="field" data-i18n="CA 路径">CA 路径<input id="cfgCaFile" value="/ca.pem"></label>
                <label class="field" data-i18n="CA PEM（粘贴后保存）">CA PEM（粘贴后保存）<textarea id="cfgCaPem" rows="4" placeholder="-----BEGIN CERTIFICATE-----"></textarea></label>
                <button id="caSaveBtn" type="button" class="ghost" data-i18n="保存 CA">保存 CA</button>
              </details>
              <div class="button-row">
                <button id="modelSaveBtn" type="button" data-i18n="保存模型配置">保存模型配置</button>
                <button id="testApiBtn" type="button" class="ghost" data-i18n="测试 API">测试 API</button>
              </div>
            </section>

            <section class="settings-card" data-settings-panel="mcp" id="settingsPanelMcp" hidden>
              <div class="card-head">
                <h2 data-i18n="MCP（远程工具）">MCP（远程工具）</h2>
                <p class="hint" data-i18n="仅支持远程 HTTP/SSE MCP，不支持 stdio 子进程或 OAuth 浏览器登录。Header 值不会回显；省略 headers 字段表示保留原值。">仅支持远程 HTTP/SSE MCP，不支持 stdio 子进程或 OAuth 浏览器登录。Header 值不会回显；省略 headers 字段表示保留原值。</p>
              </div>
              <label class="check" data-i18n="启用 MCP"><input id="cfgMcpEnabled" type="checkbox">启用 MCP</label>
              <label class="field" data-i18n="MCP 服务器 JSON">MCP 服务器 JSON<textarea id="cfgMcpServers" rows="7" spellcheck="false" placeholder='[{"name":"github","url":"https://api.githubcopilot.com/mcp/","auto":false}]'></textarea></label>
              <div class="button-row">
                <button id="mcpSaveBtn" type="button" data-i18n="保存 MCP 配置">保存 MCP 配置</button>
                <button id="mcpRefreshBtn" type="button" class="ghost" data-i18n="刷新 MCP 工具">刷新 MCP 工具</button>
              </div>
              <p id="mcpStatus" class="hint"></p>
            </section>

            <section class="settings-card" data-settings-panel="voice" id="settingsPanelVoice" hidden>
              <div class="card-head">
                <h2 data-i18n="语音朗读">语音朗读</h2>
                <p class="hint" data-i18n="通过管理员配置的 DeepSeek TTS 端点合成 24 kHz/16-bit/单声道 PCM，并流式播放到 I2S 功放。模型只能调用 __speak(text)，不能修改 URL 或 Key。">通过管理员配置的 DeepSeek TTS 端点合成 24 kHz/16-bit/单声道 PCM，并流式播放到 I2S 功放。模型只能调用 __speak(text)，不能修改 URL 或 Key。</p>
              </div>
              <label class="check" data-i18n="启用 __speak 语音朗读"><input id="cfgTtsEnabled" type="checkbox">启用 __speak 语音朗读</label>
              <label class="field" data-i18n="TTS 端点 URL">TTS 端点 URL<input id="cfgTtsUrl" type="text" maxlength="512" spellcheck="false" autocomplete="off"></label>
              <label class="field" data-i18n="TTS API Key">TTS API Key<input id="cfgTtsApiKey" type="password" autocomplete="off" placeholder="留空保留；勾选清除" data-i18n-placeholder="留空保留；勾选清除"></label>
              <label class="check" data-i18n="清除 TTS API Key"><input id="cfgTtsApiKeyClear" type="checkbox">清除 TTS API Key</label>
              <label class="field" data-i18n="TTS 音色">TTS 音色<select id="cfgTtsVoice">
                <option value="stella" data-i18n="stella（女声）">stella（女声）</option>
                <option value="tide" data-i18n="tide（男声）">tide（男声）</option>
              </select></label>
              <label class="check" data-i18n="朗读前过滤 Markdown"><input id="cfgTtsFilterMarkdown" type="checkbox">朗读前过滤 Markdown</label>
              <label class="check" data-i18n="朗读前规范化数字、单位和符号"><input id="cfgTtsNormalizeText" type="checkbox">朗读前规范化数字、单位和符号</label>
              <label class="field" data-i18n="TTS 超时（秒，1-1800）">TTS 超时（秒，1-1800）<input id="cfgTtsTimeout" type="number" min="1" max="1800" step="1"></label>
              <label class="field" data-i18n="单次最大字符数（1-10000）">单次最大字符数（1-10000）<input id="cfgTtsMaxChars" type="number" min="1" max="10000" step="1"></label>
              <label class="field" data-i18n="单次最大播放时长（秒，1-1800）">单次最大播放时长（秒，1-1800）<input id="cfgTtsMaxDuration" type="number" min="1" max="1800" step="1"></label>
              <label class="field" data-i18n="软件音量（0-100）">软件音量（0-100）<input id="cfgTtsVolume" type="number" min="0" max="100" step="1"></label>
              <label class="field" data-i18n="I2S BCLK GPIO（-1 表示未绑定）">I2S BCLK GPIO（-1 表示未绑定）<input id="cfgI2sBclk" type="number" min="-1" max="48" step="1"></label>
              <label class="field" data-i18n="I2S LRC/WS GPIO（-1 表示未绑定）">I2S LRC/WS GPIO（-1 表示未绑定）<input id="cfgI2sLrc" type="number" min="-1" max="48" step="1"></label>
              <label class="field" data-i18n="I2S DOUT GPIO（-1 表示未绑定）">I2S DOUT GPIO（-1 表示未绑定）<input id="cfgI2sDout" type="number" min="-1" max="48" step="1"></label>
              <label class="field" data-i18n="I2S GAIN GPIO（-1 表示未绑定）">I2S GAIN GPIO（-1 表示未绑定）<input id="cfgI2sGain" type="number" min="-1" max="48" step="1"></label>
              <label class="field" data-i18n="I2S SD/EN GPIO（-1 表示未绑定）">I2S SD/EN GPIO（-1 表示未绑定）<input id="cfgI2sSd" type="number" min="-1" max="48" step="1"></label>
              <label class="field" data-i18n="GAIN 驱动模式">GAIN 驱动模式<select id="cfgI2sGainMode">
                <option value="high" data-i18n="high（高电平，MAX98357A 约 3 dB）">high（高电平，MAX98357A 约 3 dB）</option>
                <option value="float" data-i18n="float（浮空输入，约 9 dB）">float（浮空输入，约 9 dB）</option>
                <option value="low" data-i18n="low（低电平，约 12 dB）">low（低电平，约 12 dB）</option>
              </select></label>
              <label class="check" data-i18n="SD/EN 低电平使能（默认高电平使能）"><input id="cfgI2sSdActiveLow" type="checkbox">SD/EN 低电平使能（默认高电平使能）</label>
              <p class="hint" data-i18n="三线 I2S 必需（BCLK、LRC/WS、DOUT/DIN），启用时三项必须填写且不能重复。GAIN 与 SD/EN 为可选功放控制脚，默认 -1 表示完全不触碰；只有功放板确实把这两脚接到可用 GPIO 时才绑定；SD 绑定时播放前先静音、时钟稳定后再使能，播放完再拉回静音；GAIN 绑定后按所选模式驱动，不绑定时保持硬件/外部设置。所有绑定脚必须互不重复并避开 GPIO0/3/19/20/26-37/43/44/45/46。仅 MAX98357A 类功放可参考 high≈3 dB、float≈9 dB、low≈12 dB（以模块为准）。I2S(0) 与生成代码共用，请勿让后台代码同时占用。API Key 只保存在 secrets.json，不会回显。支持 http/https 自定义地址；保存后会向该地址发送朗读文本和 TTS API Key，请仅使用可信服务（优先 HTTPS）。">三线 I2S 必需（BCLK、LRC/WS、DOUT/DIN），启用时三项必须填写且不能重复。GAIN 与 SD/EN 为可选功放控制脚，默认 -1 表示完全不触碰；只有功放板确实把这两脚接到可用 GPIO 时才绑定；SD 绑定时播放前先静音、时钟稳定后再使能，播放完再拉回静音；GAIN 绑定后按所选模式驱动，不绑定时保持硬件/外部设置。所有绑定脚必须互不重复并避开 GPIO0/3/19/20/26-37/43/44/45/46。仅 MAX98357A 类功放可参考 high≈3 dB、float≈9 dB、low≈12 dB（以模块为准）。I2S(0) 与生成代码共用，请勿让后台代码同时占用。API Key 只保存在 secrets.json，不会回显。支持 http/https 自定义地址；保存后会向该地址发送朗读文本和 TTS API Key，请仅使用可信服务（优先 HTTPS）。</p>
              <div class="button-row"><button id="ttsSaveBtn" type="button" data-i18n="保存语音设置">保存语音设置</button></div>
            </section>

            <section class="settings-card" data-settings-panel="search" id="settingsPanelSearch" hidden>
              <div class="card-head">
                <h2 data-i18n="网页搜索">网页搜索</h2>
                <p class="hint" data-i18n="auto 会跟随当前模型 API：Anthropic 模型使用内置 web_search，OpenAI 官方端点使用 Responses web_search，DeepSeek 直连端点使用 deepseek_web_search 服务端搜索；OpenCode Go 和其他只提供模型推理的兼容端点使用 Bing 免 Key 搜索。原生搜索不可用时自动回退到 Bing。">auto 会跟随当前模型 API：Anthropic 模型使用内置 web_search，OpenAI 官方端点使用 Responses web_search，DeepSeek 直连端点使用 deepseek_web_search 服务端搜索；OpenCode Go 和其他只提供模型推理的兼容端点使用 Bing 免 Key 搜索。原生搜索不可用时自动回退到 Bing。</p>
              </div>
              <label class="check" data-i18n="启用 __search"><input id="cfgSearchEnabled" type="checkbox">启用 __search</label>
              <label class="field" data-i18n="搜索提供方">搜索提供方
                <select id="cfgSearchProvider">
                  <option value="auto" data-i18n="auto（跟随模型 API，推荐）">auto（跟随模型 API，推荐）</option>
                  <option value="bing" data-i18n="Bing（免 Key）">Bing（免 Key）</option>
                </select>
              </label>
              <p id="searchEffective" class="hint"></p>
              <label class="check" data-i18n="启用 __http 公共网络抓取（HTTPS）"><input id="cfgHttpToolEnabled" type="checkbox">启用 __http 公共网络抓取（HTTPS）</label>
              <label class="check" data-i18n="允许明文 HTTP（不安全，默认关闭）"><input id="cfgHttpAllowPlain" type="checkbox">允许明文 HTTP（不安全，默认关闭）</label>
              <div class="button-row"><button id="searchSaveBtn" type="button" data-i18n="保存搜索与网络设置">保存搜索与网络设置</button></div>
            </section>

            <section class="settings-card" data-settings-panel="behavior" id="settingsPanelBehavior" hidden>
              <div class="card-head">
                <h2 data-i18n="Harness 行为">Harness 行为</h2>
                <p class="hint" data-i18n="Thinking 强度和 AUTO 开关在对话框旁。AUTO 控制是否自动运行模型生成的代码；此处配置思考文本、执行结果自动反馈、后台执行、NTP/RTC 自动校时和显示时区。">Thinking 强度和 AUTO 开关在对话框旁。AUTO 控制是否自动运行模型生成的代码；此处配置思考文本、执行结果自动反馈、后台执行、NTP/RTC 自动校时和显示时区。</p>
              </div>
              <label class="check" data-i18n="显示思考文本"><input id="cfgShowThinking" type="checkbox">显示思考文本</label>
              <label class="check" data-i18n="自动反馈执行结果"><input id="cfgAutoFeedback" type="checkbox">自动反馈执行结果</label>
              <label class="check" data-i18n="允许后台执行（仅在明确要求时使用）"><input id="cfgBackground" type="checkbox">允许后台执行（仅在明确要求时使用）</label>
              <label class="field" data-i18n="同时运行的后台程序数（1-4）">同时运行的后台程序数（1-4）<input id="cfgBackgroundMax" type="number" min="1" max="4" step="1"></label>
              <label class="field" data-i18n="自动反馈最大轮数（1-128）">自动反馈最大轮数（1-128）<input id="cfgMaxTurns" type="number" min="1" max="128" step="1"></label>
              <label class="field" data-i18n="单回合工具调用上限（1-128）">单回合工具调用上限（1-128）<input id="cfgMaxToolCalls" type="number" min="1" max="128" step="1"></label>
              <label class="field" data-i18n="上下文长度（tokens，1024-2000000）">上下文长度（tokens，1024-2000000）<input id="cfgContextTokens" type="number" min="1024" max="2000000" step="1024"></label>
              <label class="field" data-i18n="自动压缩阈值（tokens，需小于上下文长度）">自动压缩阈值（tokens，需小于上下文长度）<input id="cfgAutoCompactTokens" type="number" min="1024" max="2000000" step="1024"></label>
              <label class="check" data-i18n="启用自动压缩"><input id="cfgAutoCompact" type="checkbox">启用自动压缩</label>
              <label class="field" data-i18n="NTP 服务器">NTP 服务器<input id="cfgNtpServer" type="text" maxlength="255" autocomplete="off"></label>
              <label class="field" data-i18n="时区偏移（分钟，UTC+8 = 480）">时区偏移（分钟，UTC+8 = 480）<input id="cfgTimezoneOffset" type="number" min="-720" max="840" step="1"></label>
              <label class="field" data-i18n="自动校时间隔（小时，0 = 仅首次）">自动校时间隔（小时，0 = 仅首次）<input id="cfgNtpIntervalHours" type="number" min="0" max="24" step="1"></label>
              <label class="check" data-i18n="保存对话上下文（重启后恢复）"><input id="cfgPersistConversation" type="checkbox">保存对话上下文（重启后恢复）</label>
              <div class="button-row"><button id="behaviorSaveBtn" type="button" data-i18n="保存行为与时间设置">保存行为与时间设置</button></div>
            </section>

            <section class="settings-card" data-settings-panel="security" id="settingsPanelSecurity" hidden>
              <div class="card-head">
                <h2 data-i18n="安全">安全</h2>
                <p id="securityStatus" class="muted"></p>
              </div>
              <label class="field" data-i18n="当前管理密码">当前管理密码<input id="cfgCurrentPassword" type="password" autocomplete="current-password"></label>
              <label class="field" data-i18n="新管理密码">新管理密码<input id="cfgNewPassword" type="password" autocomplete="new-password"></label>
              <label class="field" data-i18n="重复新密码">重复新密码<input id="cfgNewPassword2" type="password" autocomplete="new-password"></label>
              <div class="button-row"><button id="passwordSaveBtn" type="button" data-i18n="修改管理密码">修改管理密码</button></div>
              <label class="field" data-i18n="AP 密码（下次 AP 启动生效）">AP 密码（下次 AP 启动生效）<input id="cfgApPassword" type="password" autocomplete="new-password"></label>
              <div class="button-row"><button id="apPasswordBtn" type="button" data-i18n="修改 AP 密码">修改 AP 密码</button></div>
            </section>

            <section class="settings-card settings-card-danger" data-settings-panel="factory" id="settingsPanelFactory" hidden>
              <div class="card-head">
                <h2 data-i18n="恢复出厂设置">恢复出厂设置</h2>
                <p class="hint" data-i18n="删除 config.json、secrets.json、MEMORY.md、待恢复代码、Skill、旧版 Tool 目录、工作区和对话记录，然后重启。固件、启动文件和公共 CA 证书保留。重启后 Wi-Fi 配置也会清除，需要连接设备 AP 重新设置。">删除 config.json、secrets.json、MEMORY.md、待恢复代码、Skill、旧版 Tool 目录、工作区和对话记录，然后重启。固件、启动文件和公共 CA 证书保留。重启后 Wi-Fi 配置也会清除，需要连接设备 AP 重新设置。</p>
              </div>
              <label class="field" data-i18n="当前管理密码">当前管理密码<input id="factoryPassword" type="password" autocomplete="current-password"></label>
              <label class="check" data-i18n="我确认删除所有用户数据并重启设备"><input id="factoryConfirm" type="checkbox">我确认删除所有用户数据并重启设备</label>
              <div class="button-row"><button id="factoryResetBtn" type="button" class="danger" data-i18n="恢复出厂设置">恢复出厂设置</button></div>
            </section>
          </div>
        </section>
      </main>
    </div>
  </section>
</div>
<script src="/app.js"></script>
</body>
</html>
"""

APP_CSS = r"""*{box-sizing:border-box}
[hidden]{display:none !important}
:root{
  color-scheme:light dark;
  --font-sans:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",sans-serif;
  --font-mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
  --bg:#f3f5f9;
  --panel:#ffffff;
  --panel-soft:#f8fafc;
  --panel-strong:#eef2f7;
  --text:#0f172a;
  --text-soft:#334155;
  --muted:#64748b;
  --line:#e2e8f0;
  --line-strong:#cbd5e1;
  --accent:#2563eb;
  --accent-strong:#1d4ed8;
  --accent-soft:#e8efff;
  --on-accent:#ffffff;
  --danger:#dc2626;
  --danger-strong:#b91c1c;
  --danger-soft:#fee2e2;
  --on-danger:#ffffff;
  --success:#16a34a;
  --warning:#d97706;
  --user-bubble:#e8f0ff;
  --user-border:#cfe0ff;
  --bot-bubble:#ffffff;
  --code-bg:#f1f5f9;
  --code-text:#0f172a;
  --shadow-sm:0 1px 2px rgba(15,23,42,.06);
  --shadow-lg:0 18px 48px rgba(15,23,42,.14);
  --radius-sm:8px;
  --radius:12px;
  --radius-lg:18px;
  --radius-pill:999px;
  --sidebar-w:264px;
  --appbar-h:57px;
  --composer-h:78px;
  --ring:0 0 0 3px rgba(37,99,235,.28);
  --transition:140ms ease;
}
@media (prefers-color-scheme:dark){:root{
  --bg:#0b111a;
  --panel:#141d2b;
  --panel-soft:#111a27;
  --panel-strong:#1b2637;
  --text:#e6edf6;
  --text-soft:#c6d2e1;
  --muted:#94a3b8;
  --line:#263345;
  --line-strong:#3a4a60;
  --accent:#7aa2ff;
  --accent-strong:#9bbaff;
  --accent-soft:#1b2b48;
  --on-accent:#08111f;
  --danger:#ff7b7b;
  --danger-strong:#ff9a9a;
  --danger-soft:#3a1d24;
  --on-danger:#2a0b0b;
  --success:#4ade80;
  --warning:#fbbf24;
  --user-bubble:#172b47;
  --user-border:#28456d;
  --bot-bubble:#141d2b;
  --code-bg:#0a121d;
  --code-text:#dbe7f5;
  --shadow-sm:0 1px 2px rgba(0,0,0,.4);
  --shadow-lg:0 18px 48px rgba(0,0,0,.5);
  --ring:0 0 0 3px rgba(122,162,255,.35);
}}
html,body{margin:0;min-height:100%;background:var(--bg);color:var(--text);font-family:var(--font-sans);font-size:16px;line-height:1.6;-webkit-text-size-adjust:100%}
h1,h2,h3,h4{margin:0;line-height:1.3;letter-spacing:-.01em}
p{margin:0 0 10px}
p:last-child{margin-bottom:0}
button{font:inherit;font-weight:600;border:1px solid var(--accent);background:var(--accent);color:var(--on-accent);border-radius:var(--radius-sm);padding:10px 16px;min-height:44px;cursor:pointer;transition:background var(--transition),border-color var(--transition),color var(--transition),box-shadow var(--transition),transform var(--transition);-webkit-tap-highlight-color:transparent}
button:hover:not(:disabled){background:var(--accent-strong);border-color:var(--accent-strong)}
button:active:not(:disabled){transform:translateY(1px)}
button.ghost{background:var(--panel);color:var(--text-soft);border-color:var(--line-strong)}
button.ghost:hover:not(:disabled){background:var(--panel-strong);color:var(--text);border-color:var(--line-strong)}
button.danger{background:var(--danger);border-color:var(--danger);color:var(--on-danger)}
button.danger:hover:not(:disabled){background:var(--danger-strong);border-color:var(--danger-strong)}
button:disabled{opacity:.5;cursor:not-allowed;box-shadow:none;transform:none}
button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible,summary:focus-visible{outline:none;box-shadow:var(--ring);border-color:var(--accent)}
input:disabled,textarea:disabled,select:disabled{opacity:.6;cursor:not-allowed;background:var(--panel-strong)}
input,textarea,select{font:inherit;font-size:16px;color:var(--text);background:var(--panel);border:1px solid var(--line-strong);border-radius:var(--radius-sm);padding:10px 12px;width:100%;min-height:44px;transition:border-color var(--transition),box-shadow var(--transition),background var(--transition)}
textarea{resize:vertical;line-height:1.55}
select{background-color:var(--panel)}
input::placeholder,textarea::placeholder{color:var(--muted);opacity:.85}
label{display:block;margin:12px 0;color:var(--text-soft);font-size:14px;font-weight:500}
label input,label textarea,label select{margin-top:6px;font-size:16px;color:var(--text)}
.view{min-height:100vh}
.muted{color:var(--muted)}
.hint{color:var(--muted);font-size:13px;line-height:1.55;margin:6px 0 10px}
.error{color:var(--danger-strong);background:var(--danger-soft);border:1px solid var(--danger);border-radius:var(--radius-sm);padding:10px 12px;margin:10px 0;white-space:pre-wrap;font-size:14px}
.danger-text{color:var(--danger)}
.check{display:flex;gap:10px;align-items:center;color:var(--text);font-size:14px;font-weight:500;min-height:44px;padding:2px 0;cursor:pointer}
.check input[type=checkbox],.auto-toggle input[type=checkbox]{width:22px;height:22px;min-height:0;margin:0;padding:0;flex:0 0 auto;accent-color:var(--accent);cursor:pointer}
.btn-block{width:100%}
.badge{display:inline-flex;align-items:center;gap:4px;font-size:11px;font-weight:700;line-height:1.4;padding:2px 8px;border-radius:var(--radius-pill);background:var(--accent-soft);color:var(--accent-strong);letter-spacing:.02em;white-space:nowrap}
.badge.danger{background:var(--danger);color:var(--on-danger)}
.badge.soft{background:var(--panel-strong);color:var(--text-soft);font-weight:600}
.badge.ok{background:var(--success);color:#fff}
.badge.warn{background:var(--warning);color:#fff}
.brand-mark{display:inline-flex;align-items:center;justify-content:center;width:42px;height:42px;border-radius:12px;background:linear-gradient(135deg,var(--accent),var(--accent-strong));color:var(--on-accent);font-weight:800;font-size:20px;letter-spacing:-.02em;box-shadow:var(--shadow-sm);flex:0 0 auto}
.brand-mark.small{width:28px;height:28px;border-radius:8px;font-size:14px}
.brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:16px;min-width:0}
.brand-name{white-space:nowrap}
.auth-view{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:24px 16px;max-width:560px;margin:0 auto}
.auth-card{width:100%;background:var(--panel);border:1px solid var(--line);border-radius:var(--radius-lg);box-shadow:var(--shadow-lg);padding:28px 22px 20px}
.auth-card-wide{max-width:640px}
.auth-brand{display:flex;align-items:center;gap:14px;margin-bottom:14px}
.auth-brand-text h1{font-size:24px}
.auth-tagline{color:var(--muted);font-size:13px;margin:2px 0 0}
.auth-copy{margin:0 0 14px;font-size:14px}
.auth-form .field:first-of-type{margin-top:0}
.auth-foot{color:var(--muted);font-size:12px;text-align:center;margin:16px 0 0;padding-top:14px;border-top:1px solid var(--line)}
.form-section{border-top:1px solid var(--line);padding-top:16px;margin-top:16px}
.form-section:first-of-type{border-top:0;padding-top:0;margin-top:0}
.section-title{font-size:15px;font-weight:700;color:var(--text);margin-bottom:4px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.app-view{max-width:none}
.sidebar{position:fixed;top:0;left:0;bottom:0;width:var(--sidebar-w);z-index:40;display:flex;flex-direction:column;background:var(--panel);border-right:1px solid var(--line);box-shadow:var(--shadow-sm);transition:transform var(--transition)}
.sidebar-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:12px 12px 10px;border-bottom:1px solid var(--line)}
.side-nav{flex:1;overflow-y:auto;padding:8px;display:flex;flex-direction:column;gap:2px}
.nav-item{width:100%;display:flex;align-items:center;gap:10px;background:transparent;color:var(--text-soft);border:1px solid transparent;border-radius:10px;min-height:42px;padding:8px 10px;font-weight:600;text-align:left;justify-content:flex-start}
.nav-item:hover:not(:disabled){background:var(--panel-strong);color:var(--text);border-color:transparent}
.nav-item.active{background:var(--accent-soft);color:var(--accent-strong);border-color:var(--accent-soft)}
.nav-item.sub{min-height:38px;font-size:14px;padding-left:30px;color:var(--muted)}
.nav-item.sub.active{color:var(--accent-strong);background:var(--accent-soft)}
.nav-dot{width:7px;height:7px;border-radius:50%;background:currentColor;opacity:.55;flex:0 0 auto}
.nav-item.active .nav-dot{opacity:1}
.chevron{margin-left:auto;transition:transform var(--transition);opacity:.7;font-size:12px}
.nav-group.open .chevron{transform:rotate(90deg)}
.nav-sub{display:flex;flex-direction:column;gap:2px;margin:2px 0 4px}
.sidebar-foot{border-top:1px solid var(--line);padding:10px 12px calc(10px + env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:8px}
.side-status{display:flex;align-items:center;gap:8px;min-width:0}
.side-status .status-text{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sidebar-backdrop{position:fixed;inset:0;z-index:35;background:rgba(15,23,42,.45)}
.main-area{margin-left:var(--sidebar-w);min-height:100vh;display:flex;flex-direction:column;transition:margin var(--transition)}
body.sidebar-collapsed .sidebar{transform:translateX(-100%)}
body.sidebar-collapsed .main-area{margin-left:0}
body.sidebar-collapsed .composer{left:0}
.appbar{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:8px;min-height:var(--appbar-h);padding:8px 12px;background:var(--panel);border-bottom:1px solid var(--line);box-shadow:var(--shadow-sm)}
.icon-btn{background:transparent;color:var(--text-soft);border:1px solid transparent;min-height:40px;min-width:40px;padding:4px 8px;font-size:18px;line-height:1}
.icon-btn:hover:not(:disabled){background:var(--panel-strong);border-color:transparent;color:var(--text)}
.appbar-main{display:flex;align-items:center;gap:8px;flex:1;min-width:0}
.appbar-title{font-size:16px;font-weight:700;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.appbar-meta{display:flex;align-items:center;gap:8px;min-width:0}
.appbar-meta .status-text{max-width:38vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.appbar-btn{min-height:38px;padding:6px 12px;font-size:13px}
.appbar-link{display:inline-flex;align-items:center;justify-content:center;text-decoration:none;color:var(--text-soft);background:var(--panel);border:1px solid var(--line-strong);border-radius:var(--radius-sm);font-weight:600}
.appbar-link:hover{background:var(--panel-strong);color:var(--text)}
.auth-lang{position:fixed;top:14px;right:14px;z-index:30;min-height:38px;padding:6px 12px;font-size:13px}
.status-text{color:var(--muted);font-size:12.5px;line-height:1.4;overflow-wrap:anywhere;min-width:0}
.conn-dot{width:9px;height:9px;border-radius:50%;background:var(--muted);flex:0 0 auto;box-shadow:0 0 0 3px var(--panel-strong);transition:background var(--transition)}
.conn-dot.online{background:var(--success)}
.conn-dot.ap{background:var(--warning)}
.conn-dot.warn{background:var(--danger)}
.screens{flex:1;min-height:0}
.screen{padding:0 12px calc(24px + env(safe-area-inset-bottom))}
.screen-inner{max-width:900px;margin:0 auto;padding:16px 2px 48px}
.chat-screen{display:flex;flex-direction:column;min-height:calc(100vh - var(--appbar-h));padding:0 12px calc(var(--composer-h) + env(safe-area-inset-bottom) + 16px)}
.chat-log{width:100%;max-width:860px;margin:0 auto;padding:14px 0 8px;display:flex;flex-direction:column;gap:8px}
.chat-log:empty{min-height:0;padding:0}
.turn{display:flex;flex-direction:column;gap:6px;width:100%}
.turn-answer{display:flex;flex-direction:column;gap:6px;width:100%}
.answer-bubble{display:flex;flex-direction:column;gap:8px}
.code-segment{border-left:3px solid var(--accent);background:var(--panel-soft);border-radius:var(--radius-sm);padding:4px 8px 6px;font-family:var(--font-mono);font-size:13px}
.code-segment .bubble-label{margin-bottom:2px}
.code-segment details.collapsible{margin:2px 0 0;background:var(--code-bg)}
.bubble{position:relative;max-width:min(100%,820px);padding:8px 11px;border-radius:12px;background:var(--bot-bubble);border:1px solid var(--line);box-shadow:var(--shadow-sm);white-space:pre-wrap;word-break:break-word;line-height:1.55;font-size:14.5px}
.bubble.user{background:var(--user-bubble);border-color:var(--user-border);margin-left:auto;border-bottom-right-radius:4px}
.bubble.assistant{border-bottom-left-radius:4px}
.bubble.system{background:transparent;border-style:dashed;color:var(--muted);font-family:var(--font-mono);font-size:13px;box-shadow:none;padding:7px 10px}
.bubble.system.error{border-color:var(--danger);color:var(--danger-strong);background:var(--danger-soft)}
.bubble.tool{border-left:3px solid var(--accent);background:var(--panel-soft);font-family:var(--font-mono);font-size:13px}
.bubble.tool.err{border-left-color:var(--danger);background:var(--danger-soft)}
.bubble.reasoning{background:var(--panel-soft);border-style:dashed;color:var(--muted);font-size:13px;box-shadow:none}
.bubble.code-card{border-left:3px solid var(--accent);font-family:var(--font-mono);font-size:13px}
.bubble.question-card{border-color:var(--accent);background:var(--accent-soft)}
.bubble.background-card{border-color:var(--accent);background:var(--panel-soft)}
.bubble.meta-bubble{background:transparent;border:0;box-shadow:none;color:var(--muted);font-family:var(--font-mono);font-size:11px;padding:0 4px}
.bubble.command-echo{font-family:var(--font-mono);font-size:13px;background:var(--panel-strong);border-color:var(--line-strong)}
.bubble.command-output{font-family:var(--font-mono);font-size:13px;background:var(--panel-soft);border-style:solid;color:var(--text-soft)}
.bubble-label{display:flex;align-items:center;gap:6px;font-size:11.5px;font-weight:700;color:var(--text-soft);letter-spacing:.03em;margin-bottom:4px;font-family:var(--font-sans)}
.bubble-label .badge{margin-left:auto}
.bubble-body{white-space:pre-wrap}
.bubble-meta{display:block;font-size:11px;color:var(--muted);font-family:var(--font-mono);margin-top:4px}
.bubble .meta{display:block;color:var(--muted);font-size:11px;margin-top:8px;font-family:var(--font-mono);line-height:1.4}
.bubble pre,.bubble code{font-family:var(--font-mono);background:var(--code-bg);border-radius:6px}
.bubble pre{padding:10px 12px;overflow:auto;white-space:pre-wrap;border:1px solid var(--line);color:var(--code-text)}
.bubble code{padding:1px 5px;font-size:.9em}
.markdown-body{white-space:normal}
.markdown-body>*:first-child{margin-top:0}
.markdown-body>*:last-child{margin-bottom:0}
.markdown-body p{margin:0 0 8px}
.markdown-body h1,.markdown-body h2,.markdown-body h3,.markdown-body h4,.markdown-body h5,.markdown-body h6{margin:12px 0 6px;line-height:1.3;font-weight:700}
.markdown-body h1{font-size:1.45em}
.markdown-body h2{font-size:1.3em}
.markdown-body h3{font-size:1.16em}
.markdown-body h4,.markdown-body h5,.markdown-body h6{font-size:1.05em}
.markdown-body ul,.markdown-body ol{margin:2px 0 8px;padding-left:22px}
.markdown-body li{margin:2px 0}
.markdown-body blockquote{margin:6px 0;padding:3px 10px;border-left:3px solid var(--line-strong);color:var(--muted)}
.markdown-body hr{border:0;border-top:1px solid var(--line);margin:10px 0}
.markdown-body a{color:var(--accent);text-decoration:underline}
.markdown-body del{color:var(--muted)}
.markdown-body table{border-collapse:collapse;display:block;overflow:auto;max-width:100%;margin:6px 0}
.markdown-body th,.markdown-body td{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
.markdown-body th{background:var(--panel-soft);font-weight:700}
.markdown-body strong{font-weight:700}
.turn-answer .bubble{max-width:min(100%,820px)}
details.reasoning,details.collapsible{margin:4px 0;color:var(--muted);font-size:13px;border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--panel-soft);overflow:hidden}
details summary{cursor:pointer;padding:8px 10px;font-weight:600;color:var(--text-soft);list-style:none;display:flex;align-items:center;gap:8px;min-height:36px;user-select:none}
details summary::-webkit-details-marker{display:none}
details summary::before{content:"";width:0;height:0;border-left:5px solid currentColor;border-top:4px solid transparent;border-bottom:4px solid transparent;transition:transform var(--transition);flex:0 0 auto;opacity:.7}
details[open] summary::before{transform:rotate(90deg)}
details summary:hover{background:var(--panel-strong)}
details.reasoning pre,details.collapsible pre{max-height:300px;overflow:auto;white-space:pre-wrap;margin:0;padding:10px 12px;border:0;border-top:1px solid var(--line);border-radius:0;background:var(--code-bg);color:var(--code-text);font-family:var(--font-mono)}
.card{border:1px solid var(--line);border-radius:var(--radius);padding:10px 12px;margin:0;background:var(--panel);box-shadow:var(--shadow-sm)}
.card .actions{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
.card .actions button{flex:1 1 120px;min-height:40px}
.question-card .question-text{font-size:14.5px;line-height:1.6;margin:0 0 4px;white-space:pre-wrap}
.question-card .question-options button{flex:1 1 180px}
.question-card.answered{opacity:.7}
.question-card.answered .question-options button{cursor:default}
.background-card{border-color:var(--accent);background:var(--panel-soft)}
.background-job{border-top:1px solid var(--line);margin-top:8px;padding-top:8px}
.background-job:first-of-type{border-top:0;margin-top:0;padding-top:0}
.background-list .background-card{border:0;background:transparent;box-shadow:none;padding:0;margin:0}
.background-card .actions,.background-job .actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.background-card .actions button,.background-job .actions button{font-size:13px;padding:6px 10px;min-height:36px}
.skill-job .actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.schedule-list{display:flex;flex-direction:column;gap:10px}
.schedule-list .empty-hint{padding:4px 0}
.schedule-job{border:1px solid var(--line);border-radius:var(--radius);padding:12px 14px;background:var(--panel-soft)}
.schedule-job.disabled{opacity:.7}
.schedule-job h4{font-size:15px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.schedule-job .schedule-meta{font-size:13px;color:var(--muted);line-height:1.55;white-space:pre-wrap;word-break:break-word}
.schedule-job .schedule-preview{font-size:13px;color:var(--text-soft);margin-top:6px;white-space:pre-wrap;word-break:break-word}
.schedule-job .actions{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.schedule-job .actions button{font-size:13px;padding:6px 10px;min-height:36px}
.schedule-editor{margin-top:16px;border-top:1px solid var(--line);padding-top:12px}
.schedule-editor summary{cursor:pointer;font-weight:700;color:var(--text-soft);padding:6px 0}
.schedule-editor .field{margin-top:10px}
.msg-actions{display:flex;justify-content:flex-end;gap:6px;margin-top:6px}
.msg-actions .rewind-btn{font-size:12px;padding:4px 10px;min-height:28px;white-space:normal}
.rewind-btn{font-family:var(--font-sans)}
.empty-state{display:flex;flex-direction:column;align-items:center;text-align:center;padding:44px 20px 24px;color:var(--muted)}
.empty-icon{width:56px;height:56px;border-radius:16px;display:flex;align-items:center;justify-content:center;background:var(--accent-soft);color:var(--accent);font-family:var(--font-mono);font-weight:800;font-size:22px;margin-bottom:14px;border:1px solid var(--line)}
.empty-state h2{font-size:17px;color:var(--text);margin-bottom:6px}
.empty-state p{font-size:14px;max-width:420px;margin:0;line-height:1.6}
.composer{position:fixed;left:var(--sidebar-w);right:0;bottom:0;z-index:20;background:var(--panel);border-top:1px solid var(--line);box-shadow:0 -6px 20px rgba(15,23,42,.06);padding:6px 12px calc(8px + env(safe-area-inset-bottom))}
.composer-inner{max-width:900px;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.composer-options{order:0;display:flex;align-items:center;gap:8px;flex:0 0 auto;min-width:0}
.composer-options label{margin:0;font-size:12px;white-space:nowrap}
.composer-thinking{display:flex;align-items:center;gap:5px;color:var(--muted);font-weight:600}
.composer-thinking select{width:auto;min-width:76px;min-height:38px;padding:4px 8px;font-size:14px;margin-top:0}
.composer-thinking-label{display:inline}
.auto-toggle{display:flex;align-items:center;gap:5px;cursor:pointer;font-weight:700;letter-spacing:.02em;min-height:38px;padding:0 2px;font-size:12px}
.auto-toggle input{width:20px;height:20px;margin:0;accent-color:var(--danger)}
.composer textarea{flex:1 1 180px;min-width:100px;min-height:38px;max-height:140px;font-size:16px;padding:8px 10px}
.composer button{min-width:62px;min-height:38px;padding:8px 12px;font-size:14px}
.settings-card{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius-lg);padding:18px 16px;margin:0 0 16px;box-shadow:var(--shadow-sm)}
.settings-card-danger{border-color:var(--danger)}
.card-head{display:flex;flex-direction:column;gap:4px;margin-bottom:12px;padding-bottom:12px;border-bottom:1px solid var(--line)}
.card-head h2{font-size:16px;font-weight:700;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.card-head h2::before{content:"";width:4px;height:16px;border-radius:2px;background:var(--accent);flex:0 0 auto}
.settings-card-danger .card-head h2::before{background:var(--danger)}
.card-head .muted{font-size:13px;margin:0}
.card-head .hint{margin:0}
.button-row{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.button-row button{flex:1 1 160px}
.ca-advanced{margin:12px 0;color:var(--muted);border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--panel-soft);padding:0 12px 12px}
.ca-advanced summary{margin:0 -12px;border-radius:var(--radius-sm)}
.ca-advanced[open] summary{margin-bottom:8px;border-bottom:1px solid var(--line);border-radius:var(--radius-sm) var(--radius-sm) 0 0}
.ca-advanced .field{margin-top:10px}
.stat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.stat-cell{border:1px solid var(--line);border-radius:var(--radius-sm);padding:9px 11px;background:var(--panel-soft);min-width:0}
.stat-label{display:block;font-size:12px;color:var(--muted);margin-bottom:2px}
.stat-value{display:block;font-size:14px;font-weight:700;overflow-wrap:anywhere}
.context-meter{height:10px;border-radius:var(--radius-pill);background:var(--panel-strong);overflow:hidden;margin:4px 0 10px;border:1px solid var(--line)}
.context-bar{height:100%;width:0;background:var(--accent);transition:width var(--transition)}
.file-toolbar{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
.file-toolbar button{min-height:38px;padding:6px 10px;font-size:13px}
.file-path{font-family:var(--font-mono);font-size:13px;background:var(--panel-soft);border:1px solid var(--line);padding:8px 10px;border-radius:var(--radius-sm);word-break:break-all}
.file-list{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;margin-top:10px;background:var(--panel)}
.file-row{display:flex;align-items:center;gap:8px;padding:8px 10px;border-top:1px solid var(--line);flex-wrap:wrap}
.file-row:first-child{border-top:0}
.file-name{flex:1 1 180px;text-align:left;background:transparent;color:var(--text);border:0;padding:4px 0;min-height:36px;font-weight:600;overflow-wrap:anywhere;display:flex;align-items:center;gap:8px}
.file-name:hover:not(:disabled){background:transparent;color:var(--accent-strong);border:0;text-decoration:underline}
.file-meta{font-size:12px;color:var(--muted);font-family:var(--font-mono)}
.file-actions{display:flex;gap:4px;flex-wrap:wrap}
.file-actions button{font-size:12px;padding:4px 8px;min-height:32px;flex:0 0 auto}
.file-editor{margin-top:16px;border-top:1px solid var(--line);padding-top:12px}
.file-editor textarea{font-family:var(--font-mono);font-size:13px}
.skills-list{display:flex;flex-direction:column;gap:10px}
.skill-job{border:1px solid var(--line);border-radius:var(--radius);padding:12px 14px;background:var(--panel-soft)}
.skill-job h3{font-size:15px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px}
.skill-job p{font-size:13px;color:var(--text-soft);margin:0}
.skill-job .skill-content{margin-top:8px}
.toast{position:fixed;left:50%;bottom:calc(var(--composer-h) + env(safe-area-inset-bottom) + 14px);transform:translateX(-50%);background:var(--text);color:var(--bg);padding:10px 16px;border-radius:var(--radius-pill);z-index:60;font-size:14px;font-weight:600;box-shadow:var(--shadow-lg);max-width:calc(100vw - 32px);text-align:center;animation:toast-in 160ms ease-out}
@keyframes toast-in{from{opacity:0;transform:translate(-50%,6px)}to{opacity:1;transform:translate(-50%,0)}}
@media (max-width:900px){
  .sidebar{transform:translateX(-100%)}
  body.sidebar-open .sidebar{transform:translateX(0)}
  body.sidebar-collapsed .sidebar{transform:translateX(-100%)}
  .sidebar-backdrop{display:block}
  .main-area{margin-left:0}
  body.sidebar-collapsed .main-area{margin-left:0}
  .composer{left:0}
  body.sidebar-collapsed .composer{left:0}
  .appbar-meta .status-text{display:none}
  .bubble{max-width:100%}
}
@media (max-width:640px){
  :root{--composer-h:84px}
  .appbar{padding:6px 10px}
  .appbar-btn{padding:6px 9px}
  .composer{padding:5px 8px calc(5px + env(safe-area-inset-bottom))}
  .composer-inner{gap:6px}
  .composer-options{gap:5px}
  .composer-thinking-label{display:none}
  .composer-thinking select{min-width:68px;min-height:36px;padding:4px 6px;font-size:14px}
  .auto-toggle{font-size:11px;gap:4px;min-height:36px;padding:0}
  .auto-toggle input{width:18px;height:18px}
  .composer textarea{flex:1 1 90px;min-width:80px;min-height:38px;padding:7px 8px}
  .composer button{min-width:54px;min-height:38px;padding:6px 8px;font-size:13px}
  .composer-options label{font-size:12px}
  .auth-card{padding:22px 16px 18px}
  .settings-card{padding:16px 14px;border-radius:var(--radius)}
  .file-name{flex:1 1 100%}
  .file-actions{flex:1 0 100%;justify-content:flex-end}
}
@media (min-width:720px){.auth-view{min-height:100vh}}
@media (min-width:901px){
  .sidebar-backdrop{display:none !important}
}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms !important;animation-iteration-count:1 !important;transition-duration:.01ms !important;scroll-behavior:auto !important}}
"""

APP_JS = r"""'use strict';
var state = {
  status:null, config:null, mcp:null, streaming:false, deviceBusy:false,
  stopWaiting:false, current:null, reasoning:null, setup:false,
  setupInfo:null, authed:false, pendingKey:null, pendingEl:null,
  pendingCode:null, runningCode:null, consumedCodes:[], answeredQuestion:null,
  lastWifiError:'', activeStream:null, behaviorSaving:false, historyLoaded:false,
  backgroundKey:null, backgroundEl:null, backgroundPhase:null,
  backgroundTimer:null, backgroundResuming:false, autoContinueSeq:null,
  autoBusyNotice:false, liveUserEl:null, liveSeq:null, liveContent:'',
  liveReasoning:'', liveEventIndex:0, liveTimer:null, livePolling:false,
  liveGen:0, turnEl:null, scheduleKey:null, scheduleEditId:null,
  scheduleSeq:null, screen:'chat', settingsSection:'network',
  settingsLoaded:false, sidebarCollapsed:false, sidebarOpen:false,
  files:[], filePath:'/', fileEditorPath:null, skills:null,
  skillsLimit:null, fileWritable:false, fileTruncated:false,
  relangPending:false, compacting:false
};
function $(id){return document.getElementById(id);}
function setText(el,text){el.textContent = text == null ? '' : String(text);}
function show(el, yes){if(el) el.hidden = !yes;}
function scrollPageBottom(){
  var root=document.scrollingElement||document.documentElement;
  window.scrollTo(0,root.scrollHeight);
}
function scrollPageBottomSoon(){
  scrollPageBottom();
  if(window.requestAnimationFrame) window.requestAnimationFrame(scrollPageBottom);
}
function pageNearBottom(){
  var root=document.scrollingElement||document.documentElement;
  var offset=window.pageYOffset||root.scrollTop||0;
  return root.scrollHeight-window.innerHeight-offset<160;
}
function scrollIfStick(stick){
  if(stick&&chatVisible()) scrollPageBottomSoon();
}
function updateEmptyState(){
  var empty=$('chatEmpty'); if(empty) empty.hidden=$('chatLog').childElementCount>0;
}
function chatVisible(){
  return !$('mainView').hidden&&state.screen==='chat'&&!$('screenChat').hidden;
}
function autoScrollChat(force){
  if(chatVisible()&&(force||pageNearBottom())) scrollPageBottom();
}
function syncComposerHeight(){
  var composer=$('chatForm');
  if(!composer||!chatVisible()) return;
  var height=composer.offsetHeight||0;
  if(height>0) document.documentElement.style.setProperty('--composer-h',height+'px');
}
function toast(text){
  var el=document.createElement('div');el.className='toast';
  el.setAttribute('role','status');el.textContent=text;
  document.body.appendChild(el);setTimeout(function(){el.remove();},2500);
}
function api(path, options){
  options = options || {};
  var headers = options.headers || {};
  headers['X-Harness'] = '1';
  if (options.body != null) headers['Content-Type'] = 'application/json';
  options.headers = headers;
  options.credentials = 'same-origin';
  return fetch(path, options).then(function(response){
    return response.text().then(function(text){
      var data = null;
      try { data = text ? JSON.parse(text) : {}; } catch (e) { data = {error:text}; }
      if (!response.ok) {
        var err = new Error(data.error || ('HTTP ' + response.status));
        err.status = response.status; err.data = data; throw err;
      }
      return data;
    });
  });
}
function post(path, value){return api(path,{method:'POST',body:JSON.stringify(value || {})});}

/* ---------- language ---------- */
// Keys are the Simplified Chinese source strings; the English table below is
// the only translation data. Templates use {name} placeholders.
var I18N = {en:{
"上次复位原因: {cause} ({code})。":"Last reset reason: {cause} ({code}).",
"设备上次因供电不足复位（BROWNOUT_RESET）。请检查 USB/电源、背光和外设负载。":"The device reset because of insufficient power (BROWNOUT_RESET). Check the USB cable, power supply, backlight and peripheral load.",
"设备上次因看门狗复位（WDT_RESET），网页会话只保存在内存中，所以需要重新登录。常见原因是生成代码长时间阻塞、没有调用 __harness_check()，或长任务超过 watchdog_ms。":"The device reset because of the watchdog (WDT_RESET); web sessions live only in RAM, so sign in again. Common causes are generated code that blocks for a long time without calling __harness_check(), or a task that exceeds watchdog_ms.",
" · AP {minutes} 分钟后关闭":" · AP off in {minutes} min",
" · AP {seconds} 秒后关闭":" · AP off in {seconds} s",
" · 仅显示前 {limit} 字符":" · showing the first {limit} chars",
" · 只读":" · read-only",
" · 已用 ":" · elapsed ",
" · 最近用量 in/out {input}/{output}":" · last usage in/out {input}/{output}",
" · 缓存写 {tokens}":" · cache write {tokens}",
" · 缓存读 {tokens}":" · cache read {tokens}",
" · 超时 {timeout}":" · timeout {timeout}",
" 尾间隔={ms}ms":" tail_gap={ms}ms",
" 最大间隔={ms}ms":" max_gap={ms}ms",
" 目录项过多，仅显示前 200 项。":" too many entries; showing the first 200.",
" 秒 · 超时 {timeout}":" s · timeout {timeout}",
" 首字={ms}ms":" first_token={ms}ms",
"(配置 {level})":"(configured {level})",
"<无>":"<none>",
"<无描述>":"<no description>",
"<无输出>":"<no output>",
"AP 密码需为 8-63 位":"AP password must be 8-63 characters",
"AP 密码（下次 AP 启动生效）":"AP password (applies on the next AP start)",
"AP 模式":"AP mode",
"API 异常":"API error",
"API 格式":"API format",
"API 正常":"API OK",
"AUTO 会自动运行模型生成的代码，绕过逐次确认且拥有设备完整权限。确定开启？":"AUTO runs generated code automatically, bypassing per-run confirmation with full device access. Enable it?",
"AUTO 已关闭":"AUTO off",
"AUTO 已开启":"AUTO on",
"AUTO 模式：设备会自动继续此结果，无需手动选择。":"AUTO mode: the device continues this result automatically; no manual choice is needed.",
"Anthropic 内置 web_search":"Anthropic built-in web_search",
"Bing 免 Key":"Bing (no key)",
"Bing（免 Key）":"Bing (no key)",
"CA PEM（粘贴后保存）":"CA PEM (paste, then save)",
"CA 已保存":"CA saved",
"CA 路径":"CA path",
"DeepSeek 模型内置搜索":"DeepSeek built-in search",
"ESP32-S3 仅支持 2.4 GHz 网络。":"ESP32-S3 supports 2.4 GHz networks only.",
"Harness 行为":"Harness behavior",
"Harness 记录":"Harness record",
"MCP JSON 无效":"Invalid MCP JSON",
"MCP auto 模式会无确认执行远程工具，继续？":"MCP auto mode runs remote tools without confirmation. Continue?",
"MCP 工具已刷新":"MCP tools refreshed",
"MCP 工具已刷新: {count}":"MCP tools refreshed: {count}",
"MCP 已保存，正在刷新工具":"MCP saved; refreshing tools",
"MCP 已关闭":"MCP disabled",
"MCP 服务器 JSON":"MCP servers JSON",
"MCP 状态不可用: {error}":"MCP status unavailable: {error}",
"MCP 配置必须是数组":"MCP configuration must be an array",
"MCP（远程工具）":"MCP (remote tools)",
"MicroPython 代码":"MicroPython code",
"MicroPython 代码（后台运行）":"MicroPython code (background)",
"NTP 服务器":"NTP server",
"OpenAI 兼容或 Anthropic Messages；留空的密钥字段会保留原值。":"OpenAI-compatible or Anthropic Messages; blank secret fields keep their current values.",
"OpenAI 兼容（chat/completions）":"OpenAI compatible (chat/completions)",
"Python 代码":"Python code",
"SKILL.md（{chars} 字符）":"SKILL.md ({chars} chars)",
"STA 已连接":"STA connected",
"Skill 提案":"Skill proposal",
"Skill 提案: {name}":"Skill proposal: {name}",
"Skill 是 Markdown 指令包，不会执行代码。":"Skills are Markdown instruction packages and never execute code.",
"Thinking 已设为 {level}":"Thinking set to {level}",
"Thinking 强度":"Thinking level",
"Thinking 强度和 AUTO 开关在对话框旁。AUTO 控制是否自动运行模型生成的代码；此处配置思考文本、执行结果自动反馈、后台执行、NTP/RTC 自动校时和显示时区。":"Thinking level and AUTO sit next to the composer. AUTO controls automatic code execution; configure thinking text, automatic feedback, background execution, NTP/RTC sync and the display timezone here.",
"Wi-Fi 密码":"Wi-Fi password",
"Wi-Fi 异常":"Wi-Fi error",
"Wi-Fi 正常":"Wi-Fi OK",
"auto 会跟随当前模型 API：Anthropic 模型使用内置 web_search，OpenAI 官方端点使用 Responses web_search，DeepSeek 直连端点使用 deepseek_web_search 服务端搜索；OpenCode Go 和其他只提供模型推理的兼容端点使用 Bing 免 Key 搜索。原生搜索不可用时自动回退到 Bing。":"auto follows the current model API: Anthropic models use built-in web_search, OpenAI endpoints use Responses web_search, direct DeepSeek endpoints use deepseek_web_search, and OpenCode Go or other inference-only compatible endpoints use keyless Bing. Failures fall back to Bing.",
"auto（跟随模型 API，推荐）":"auto (follow the model API, recommended)",
"{chars} 字符":"{chars} chars",
"{count} 个":"{count}",
"{count} 个后台任务正在运行或排队。":"{count} background jobs running or queued.",
"{count} 分钟":"{count} min",
"{count} 天":"{count} days",
"{count} 小时":"{count} h",
"{count} 秒":"{count} s",
"一次 · {time}":"Once · {time}",
"一次 · 延迟 {delay}":"Once · after {delay}",
"一次性":"One-time",
"上一级":"Up",
"上下文":"Context",
"上下文已压缩":"Context compacted",
"上下文长度需为 1024-2000000":"Context length must be 1024-2000000",
"上下文长度（tokens，1024-2000000）":"Context length (tokens, 1024-2000000)",
"上传文本文件":"Upload text file",
"上次: {time}{status} · 已运行 {count} 次":"Last: {time}{status} · ran {count} times",
"上次失败":"Last failed",
"上次错误: {error}":"Last error: {error}",
"下次: {time}":"Next: {time}",
"下载":"Download",
"不想自定义 CA 时，保持当前路径和 TLS 验证开启即可。":"To use the default CA, keep this path and TLS verification enabled.",
"丢弃":"Discard",
"丢弃所有已完成的后台结果？正在运行或排队的任务不受影响。":"Discard all finished background results? Running or queued jobs are unaffected.",
"丢弃结果":"Discard result",
"丢弃记录":"Discard record",
"丢弃这个后台执行结果？":"Discard this background result?",
"两次密码不一致":"Passwords do not match",
"主菜单":"Main menu",
"也可以直接在下方输入自定义回答。":"You can also type a custom answer below.",
"仅支持 UTF-8 文本文件":"UTF-8 text files only",
"仅支持远程 HTTP/SSE MCP，不支持 stdio 子进程或 OAuth 浏览器登录。Header 值不会回显；省略 headers 字段表示保留原值。":"Remote HTTP/SSE MCP only; stdio subprocesses and OAuth browser login are not supported. Header values are never echoed; omit headers to keep the current value.",
"仅私有 CA、企业内网或自建 API 需要修改。修改路径后点“保存模型配置”；上传 PEM 后点“保存 CA”。":"Only private CAs, corporate intranets or self-hosted APIs need changes. After editing the path click 'Save model configuration'; after uploading PEM click 'Save CA'.",
"仅限可信局域网使用 · 请勿映射到公网":"Trusted LAN only · never expose to the Internet",
"从未":"never",
"代码":"Code",
"代码任务":"Code task",
"代码任务会在后台自动执行并拥有完整设备权限。确定保存？":"Code tasks run automatically in the background with full device access. Save?",
"代码块":"Code block",
"代码未调度":"Code not scheduled",
"代码超时（秒，0 = 不限）":"Code timeout (s, 0 = unlimited)",
"代码（自动模式）":"Code (auto mode)",
"任务":"Tasks",
"任务不存在":"Task not found",
"会话":"Sessions",
"你":"You",
"你可以同时发送新消息或在前台运行另一段代码；结果会分别保留。":"You can send new messages or run another foreground program meanwhile; results are kept separately.",
"保存":"Save",
"保存 CA":"Save CA",
"保存 MCP 配置":"Save MCP configuration",
"保存修改":"Save changes",
"保存对话上下文（重启后恢复）":"Persist conversation context (restore after reboot)",
"保存并进入":"Save and continue",
"保存并连接":"Save and connect",
"保存搜索与网络设置":"Save search and network settings",
"保存模型配置":"Save model configuration",
"保存行为与时间设置":"Save behavior and time settings",
"修改 AP 密码":"Change AP password",
"修改 Wi-Fi 会先开启 AP；若当前页面断线，请连接设备 AP 后重新打开。":"Changing Wi-Fi opens the AP first; if this page disconnects, join the device AP and reopen it.",
"修改管理密码":"Change admin password",
"停止":"Stop",
"停止 #{id}":"Stop #{id}",
"停止中":"Stopping",
"停止全部后台程序":"Stop all background jobs",
"停止并丢弃 #{id}":"Stop and discard #{id}",
"停止并丢弃中":"Stopping and discarding",
"停止并丢弃全部":"Stop and discard all",
"停止请求已发送，等待协作检查点。":"Stop requested; waiting for a cooperative checkpoint.",
"停用":"Disable",
"允许明文 HTTP（不安全，默认关闭）":"Allow plain HTTP (insecure, off by default)",
"共 {count} 个 Skill{limit}":"{count} Skill(s){limit}",
"关闭":"Off",
"创建任务":"Create task",
"删除":"Delete",
"删除 config.json、secrets.json、MEMORY.md、待恢复代码、Skill、旧版 Tool 目录、工作区和对话记录，然后重启。固件、启动文件和公共 CA 证书保留。重启后 Wi-Fi 配置也会清除，需要连接设备 AP 重新设置。":"Delete config.json, secrets.json, MEMORY.md, recovered code, Skills, legacy Tool directories, workspace and conversation history, then reboot. Firmware, boot files and the public CA bundle are kept. Wi-Fi settings are cleared too; join the device AP to set them up again.",
"删除 {kind} {path}？":"Delete {kind} {path}?",
"删除定时任务 #{id}？":"Delete scheduled task #{id}?",
"刷新":"Refresh",
"刷新 MCP 工具":"Refresh MCP tools",
"刷新历史":"Refresh history",
"前台运行":"Run foreground",
"单回合工具调用上限（1-128）":"Tool calls per turn (1-128)",
"压缩上下文":"Compact context",
"压缩中…":"Compacting…",
"压缩失败: {error}":"Compaction failed: {error}",
"压缩完成：{text}":"Compaction complete: {text}",
"压缩摘要 {chars} 字符":"Summary {chars} chars",
" · 硬裁剪丢弃 {count} 条未摘要消息":" · hard limit dropped {count} unsummarized messages",
" · 上次请求省略 {count} 条旧消息":" · last request omitted {count} older messages",
"参数（{chars} 字符）":"Arguments ({chars} chars)",
"发送":"Send",
"发送消息与设备上的 Agent 交流。输入 / 可直接运行命令；思考、工具调用、代码和正文会分别显示。":"Chat with the on-device agent. Start with / to run a command; thinking, tool calls, code and text are shown separately.",
"取消":"Cancel",
"取消编辑":"Cancel edit",
"可用堆":"Heap free",
"Flash 剩余":"Flash free",
"Web 栈":"Web stack",
"可稍后设置":"Optional",
"同名文件已存在":"A file with that name already exists",
"同名文件已存在，覆盖 {name}？":"A file with that name exists. Overwrite {name}?",
"同时运行的后台程序数（1-4）":"Concurrent background jobs (1-4)",
"名称":"Name",
"后台任务":"Background jobs",
"后台任务已结束。":"Background jobs finished.",
"后台任务结果":"Background result",
"允许后台执行（仅在明确要求时使用）":"Allow background execution (only when explicitly requested)",
"后台程序在独立线程运行；完成后可继续对话或丢弃结果。AUTO 模式下设备会自动继续结果。":"Background programs run on worker threads; continue the conversation or discard the result when done. In AUTO mode the device continues results automatically.",
"后台运行":"Run in background",
"启用":"Enable",
"启用 MCP":"Enable MCP",
"启用 __http 公共网络抓取（HTTPS）":"Enable __http public fetch (HTTPS)",
"启用 __search":"Enable __search",
"启用自动压缩":"Enable auto-compaction",
"命令":"Command",
"命令失败":"Command failed",
"回退会删除这条用户消息及其后的所有回复（包括工具结果和执行结果）。确定继续？":"Rewind deletes this user message and every later reply (including tool and execution results). Continue?",
"回退到这里":"Rewind to here",
"后台任务仍在运行，请先停止并丢弃它，再回退对话":"A background job is still running. Stop and discard it before rewinding the conversation.",
"将同时丢弃已完成的后台结果 {ids}":"Finished background result(s) {ids} will also be discarded.",
"已暂存，将在当前回合结束后生效":"Saved; it will take effect when the current turn ends.",
"备注: {note}":"Note: {note}",
"失败":"Failed",
"安全":"Security",
"实时续答":"Live continuation",
"家庭 Wi-Fi 名称":"Home Wi-Fi name",
"密码":"Password",
"密码已修改，请重新登录":"Password changed; sign in again",
"对话":"Chat",
"对话行为":"Chat behavior",
"工具结果 · {name} · {status}":"Tool result · {name} · {status}",
"工具调用":"Tool call",
"工具调用 · {name}":"Tool call · {name}",
"工具调用上限需为 1-128":"Tool call limit must be 1-128",
"已上传 {path}":"Uploaded {path}",
"已丢弃":"Discarded",
"已丢弃 {count} 个结果":"Discarded {count} results",
"已丢弃后台结果":"Background result discarded",
"已保存":"Saved",
"已停止":"Stopped",
"已停止接收响应；设备上已开始的代码不会中断，正在等待设备结束。":"Stopped receiving the response; code already running on the device is not interrupted, and the page is waiting for it to finish.",
"已停用":"Disabled",
"已创建文件夹":"Folder created",
"已删除":"Deleted",
"已删除 {count} 项用户数据，设备正在重启":"Deleted {count} user data items; the device is rebooting",
"已刷新":"Refreshed",
"已加载工具: {count} 个":"Tools loaded: {count}",
"已取消: {line}":"Cancelled: {line}",
"已启用":"Enabled",
"已回退 {count} 条消息":"Rewound {count} messages",
"已安装 CA：{file}。不想自定义时保持原样即可；全量公共 CA 已部署时无需替换。":"CA installed: {file}. Keep it as-is unless you need a custom CA; the public bundle needs no replacement.",
"已完成":"Completed",
"已提交":"Submitted",
"已设置":"Set",
"已设置；留空保留；勾选清除":"Set; leave blank to keep; tick to clear",
"已请求停止":"Stop requested",
"已请求停止并丢弃结果，等待协作检查点；结果不会写入对话。":"Stop and discard requested; waiting for a cooperative checkpoint. The result will not enter the conversation.",
"已请求停止当前回合，等待设备结束。":"Stop requested; waiting for the device to finish this turn.",
"已超时":"Timed out",
"已重命名":"Renamed",
"延迟（秒）":"Delay (s)",
"开始新的对话":"Start a new conversation",
"当前实际使用：{provider}{fallback}":"In use: {provider}{fallback}",
"当前目录只读，只能查看或下载系统文件。":"This directory is read-only; system files can only be viewed or downloaded.",
"当前目录可写。":"This directory is writable.",
"当前管理密码":"Current admin password",
"待执行代码":"Pending code",
"思考过程 ({chars} 字)":"Thinking ({chars} chars)",
"恢复出厂设置":"Factory reset",
"恢复出厂设置会删除所有用户数据并重启设备，且不可撤销。确定继续？":"Factory reset deletes all user data and reboots the device. This cannot be undone. Continue?",
"恢复出厂设置已完成。请连接设备 AP（ESP32-Harness-XXXX）后打开 http://192.168.4.1/ 重新设置。":"Factory reset complete. Join the device AP (ESP32-Harness-XXXX) and open http://192.168.4.1/ to set it up again.",
"成功":"Succeeded",
"我确认删除所有用户数据并重启设备":"I understand that all user data will be deleted and the device rebooted",
"或本地时间（YYYY-MM-DD HH:MM）":"Or local time (YYYY-MM-DD HH:MM)",
"执行中":"Running",
"执行方式":"Schedule",
"执行结果":"Execution result",
"执行结果: {result} ({ms} ms)":"Execution result: {result} ({ms} ms)",
"按设备 RTC 的本地时间执行。一次性任务重启后仍保留；重复任务错过多次时只补跑一次。提示词任务会让 AI 在指定时间执行，代码任务在后台运行。":"Runs on the device RTC in local time. One-time tasks survive reboots; missed repeats run once. Prompt tasks let the AI run at the given time; code tasks run in the background.",
"按间隔重复":"Repeat every interval",
"排队中":"Queued",
"接收中":"Receiving",
"提示词":"Prompt",
"提示词任务":"Prompt task",
"提示词（到点后让 AI 执行）":"Prompt (the AI runs it when due)",
"搜索提供方":"Search provider",
"搜索设置已保存":"Search settings saved",
"收起":"Collapse",
"收起侧边栏":"Collapse sidebar",
"敏感":"Sensitive",
"敏感文件不可通过网页读取或下载":"Sensitive files cannot be read or downloaded from the web console",
"文件":"Files",
"文件已保存":"File saved",
"文本":"Text",
"新名称":"New name",
"新建定时任务":"New scheduled task",
"新建文件夹":"New folder",
"新建文本文件":"New text file",
"新文件名（字母、数字、点、下划线、连字符）":"New file name (letters, digits, dot, underscore, hyphen)",
"新文件夹名（字母、数字、点、下划线、连字符）":"New folder name (letters, digits, dot, underscore, hyphen)",
"新管理密码":"New admin password",
"无":"None",
"时区偏移需为 -720 到 840 分钟":"Timezone offset must be -720 to 840 minutes",
"时区偏移（分钟，UTC+8 = 480）":"Timezone offset (minutes, UTC+8 = 480)",
"时间使用设置页中的时区。代码任务拥有完整设备权限，保存前会再次确认。":"Times use the timezone from settings. Code tasks have full device access and are confirmed again before saving.",
"显示思考文本":"Show thinking text",
"显示或隐藏侧边栏":"Show or hide the sidebar",
"暂无 Skill。":"No Skills.",
"暂无后台任务。可以让助手在后台运行长时间程序。":"No background jobs. Ask the assistant to run a long program in the background.",
"暂无定时任务。可以新建任务，也可以直接让助手“10 分钟后提醒我”。":"No scheduled tasks. Create one, or ask the assistant to 'remind me in 10 minutes'.",
"有已完成后台结果，但请先处理待执行代码/Skill 或回答问题，之后才能继续结果。":"A background result is ready, but resolve the pending code/Skill or answer the question first; then you can continue it.",
"有待处理项: {pending}":"Pending item: {pending}",
"未命名":"Unnamed",
"未检测到 CA 文件：{file}。使用公共 HTTPS 前请部署全量 bundle 或在下方上传对应根证书。":"No CA file found at {file}. Deploy the public bundle or upload the matching root CA below before using public HTTPS.",
"未知错误":"unknown error",
"未设置":"Not set",
"本地记录":"Local record",
"查看":"View",
"查看 SKILL.md":"View SKILL.md",
"查看代码（{chars} 字符）":"View code ({chars} chars)",
"查看完整提案（{chars} 字符）":"View full proposal ({chars} chars)",
"查看执行输出 #{id}（{chars} 字符）":"View output #{id} ({chars} chars)",
"查看执行输出（{chars} 字符）":"View execution output ({chars} chars)",
"模型":"Model",
"模型: {status}":"Model: {status}",
"模型可以通过 __skill 提案把常用流程保存为 Skill；也可以在串口使用 /skill-save。":"The model can save recurring workflows as Skills through __skill proposals; /skill-save is also available on the serial console.",
"模型提问: {header}":"Model question: {header}",
"模式 {mode} · STA {sta} · AP {ap}":"Mode {mode} · STA {sta} · AP {ap}",
"正在压缩上下文… · {mode}":"Compacting context… · {mode}",
"正在压缩上下文，请稍候":"Compacting context, please wait",
"正在压缩上下文，请稍候…":"Compacting context, please wait…",
"正在连接，若断线请连接设备 AP":"Connecting; if the page drops, join the device AP",
"每 {interval} 重复":"Every {interval}",
"每天 {time}":"Daily {time}",
"每天固定时间":"Daily at a fixed time",
"每天时间（HH:MM）":"Daily time (HH:MM)",
"测试 API":"Test API",
"测试 Wi-Fi":"Test Wi-Fi",
"浏览设备 VFS。只有 /workspace 下的文件可以修改、上传、重命名或删除；系统文件只读，/secrets.json 和 /mcp.json 不会通过网页读取或下载。":"Browse the device VFS. Only files under /workspace can be edited, uploaded, renamed or deleted; system files are read-only, and /secrets.json and /mcp.json are never exposed through the web console.",
"消息 {messages} 条 · {chars} 字符 · 约 {tokens} tokens · {percent}%":"{messages} messages · {chars} chars · ~{tokens} tokens · {percent}%",
"清空会删除全部对话历史；压缩会调用模型生成摘要。":"Clear deletes all conversation history; compact calls the model to build a summary.",
"清空对话":"Clear conversation",
"清空已完成结果":"Clear finished results",
"清空当前对话历史？":"Clear the current conversation history?",
"清除 API Key":"Clear API key",
"清除 Wi-Fi 密码":"Clear Wi-Fi password",
"版本":"Version",
"版本 {version}{thinking} · 固件运行正常时 heap 会随请求波动":"Version {version}{thinking} · heap varies with requests while the firmware is healthy",
"状态":"Status",
"留空保留；勾选清除":"Leave blank to keep; tick to clear",
"留空表示开放网络":"Leave blank for an open network",
"登录":"Sign in",
"登录后即可对话、运行 / 命令和管理设备。":"Sign in to chat, run / commands and manage the device.",
"目录":"Directory",
"目录为空。":"The directory is empty.",
"确认执行该命令？":"Run this command?",
"空闲":"Idle",
"立即运行":"Run now",
"管理密码":"Admin password",
"管理密码: {web} · AP 密码: {ap}":"Admin password: {web} · AP password: {ap}",
"管理密码（至少 8 位）":"Admin password (at least 8 chars)",
"类型":"Type",
"系统":"System",
"继续 #{id}":"Continue #{id}",
"编辑":"Edit",
"编辑定时任务 #{id}":"Edit scheduled task #{id}",
"编辑文件":"Edit file",
"网络":"Network",
"网络未连接":"Not connected",
"网络模式":"Network mode",
"网页只显示最近 {shown}/{total} 条消息（受 web_history_limit / web_history_chars 限制）；更早的上下文可用串口 /history 查看。":"The web view shows the latest {shown}/{total} messages (bounded by web_history_limit / web_history_chars); use /history on the serial console for older context.",
"网页搜索":"Web search",
"自动化任务":"Scheduled tasks",
"自动压缩阈值需不小于 1024 且小于上下文长度":"Auto-compaction threshold must be at least 1024 and below the context length",
"自动压缩阈值（tokens，需小于上下文长度）":"Auto-compaction threshold (tokens, below the context length)",
"自动反馈执行结果":"Auto-feedback execution results",
"自动反馈最大轮数（1-128）":"Max auto-feedback turns (1-128)",
"自动反馈第 {turn} 轮...":"Auto-feedback turn {turn}...",
"自动校时间隔需为 0-24 小时":"NTP sync interval must be 0-24 hours",
"自动校时间隔（小时，0 = 仅首次）":"NTP sync interval (hours, 0 = first boot only)",
"自动模式已开启，代码已提交执行。":"Auto mode is on; the code was submitted for execution.",
"自动运行模型生成的代码；开启需要确认":"Run model-generated code automatically; confirmation is required to enable",
"至少 8 位，用于登录网页控制台。":"At least 8 characters, used to sign in to the web console.",
"行为与时间设置已保存":"Behavior and time settings saved",
"记录 {records}/{limit} · 已完成 {finished} · 空闲 {free}{full}":"Records {records}/{limit} · finished {finished} · free {free}{full}",
"设备回合":"Device turn",
"设备已结束当前回合。":"The device finished the current turn.",
"设备端智能体控制台":"On-device agent console",
"设置":"Settings",
"设置 · ":"Settings · ",
"请先勾选确认删除所有用户数据":"Tick the confirmation box first",
"请填写延迟秒数或本地时间":"Enter a delay in seconds or a local time",
"请填写每天时间（HH:MM）":"Enter the daily time (HH:MM)",
"请求停止后台程序并丢弃结果？停止仍依赖协作检查点；阻塞中的 C/SPI 调用可能只能等待看门狗，结果不会进入对话。":"Stop the background program and discard its result? Stopping still depends on cooperative checkpoints; a blocked C/SPI call may only stop at the watchdog, and the result will not enter the conversation.",
"请求停止后台程序？只有执行到协作检查点的代码会停止；阻塞中的 C/SPI 调用可能只能等待看门狗。":"Stop the background program? Only code that reaches a cooperative checkpoint stops; a blocked C/SPI call may only stop at the watchdog.",
"请求失败: {message}":"Request failed: {message}",
"请输入代码":"Enter the code",
"请输入当前管理密码":"Enter the current admin password",
"请输入提示词":"Enter the prompt",
"请输入新管理密码":"Enter a new admin password",
"请连接设备 AP{ssid}，然后打开 http://{ip}{port}/ 完成设置。":"Join the device AP{ssid}, then open http://{ip}{port}/ to finish setup.",
"读取文件失败":"Failed to read the file",
"超时停止":"Stopped on timeout",
"输入消息，或 / 命令；Enter 发送，Shift+Enter 换行":"Type a message or / command; Enter sends, Shift+Enter inserts a newline",
"输出（{chars} 字符）":"Output ({chars} chars)",
"运行中":"Running",
"运行状态":"Runtime",
"这段代码没有排入执行；可以让助手重新生成，或直接在下方输入新消息。":"This code was not scheduled to run; ask the assistant to regenerate it or type a new message below.",
"连接设备 AP，配置网络与模型":"Join the device AP to set up network and model",
"退出登录":"Sign out",
"部分消息在网页视图中被截断（每条最多 8192 字符）；完整内容请用串口 /history。":"Some messages are truncated in the web view (8192 chars each); use /history on the serial console for the full content.",
"重命名":"Rename",
"重复新密码":"Repeat new password",
"重复管理密码":"Repeat admin password",
"重复间隔至少 30 秒":"Repeat interval must be at least 30 seconds",
"错误: {error}":"Error: {error}",
"错误: {message}":"Error: {message}",
"问题":"question",
"间隔（秒，至少 30）":"Interval (s, at least 30)",
"首次设置":"First-time setup",
"验证 TLS 证书":"Verify TLS certificates",
"高级：自定义 CA（通常无需修改）":"Advanced: custom CA (usually unchanged)",
"语音朗读":"Voice / TTS",
"通过管理员配置的 DeepSeek TTS 端点合成 24 kHz/16-bit/单声道 PCM，并流式播放到 I2S 功放。模型只能调用 __speak(text)，不能修改 URL 或 Key。":"Synthesizes 24 kHz/16-bit mono PCM through the administrator-configured DeepSeek TTS endpoint and streams it to the I2S amplifier. The model can call only __speak(text); it cannot change the URL or key.",
"启用 __speak 语音朗读":"Enable __speak voice playback",
"TTS 端点 URL":"TTS endpoint URL",
"TTS API Key":"TTS API Key",
"清除 TTS API Key":"Clear TTS API Key",
"TTS 音色":"TTS voice",
"stella（女声）":"stella (female)",
"tide（男声）":"tide (male)",
"朗读前过滤 Markdown":"Filter Markdown before speaking",
"朗读前规范化数字、单位和符号":"Normalize numbers, units and symbols before speaking",
"TTS 超时（秒，1-1800）":"TTS timeout (seconds, 1-1800)",
"单次最大字符数（1-10000）":"Max characters per call (1-10000)",
"单次最大播放时长（秒，1-1800）":"Max playback duration (seconds, 1-1800)",
"软件音量（0-100）":"Software volume (0-100)",
"I2S BCLK GPIO（-1 表示未绑定）":"I2S BCLK GPIO (-1 = unbound)",
"I2S LRC/WS GPIO（-1 表示未绑定）":"I2S LRC/WS GPIO (-1 = unbound)",
"I2S DOUT GPIO（-1 表示未绑定）":"I2S DOUT GPIO (-1 = unbound)",
"I2S GAIN GPIO（-1 表示未绑定）":"I2S GAIN GPIO (-1 = unbound)",
"I2S SD/EN GPIO（-1 表示未绑定）":"I2S SD/EN GPIO (-1 = unbound)",
"GAIN 驱动模式":"GAIN drive mode",
"high（高电平，MAX98357A 约 3 dB）":"high (high level, about 3 dB on MAX98357A)",
"float（浮空输入，约 9 dB）":"float (floating input, about 9 dB)",
"low（低电平，约 12 dB）":"low (low level, about 12 dB)",
"SD/EN 低电平使能（默认高电平使能）":"SD/EN active-low enable (default active-high)",
"三线 I2S 必需（BCLK、LRC/WS、DOUT/DIN），启用时三项必须填写且不能重复。GAIN 与 SD/EN 为可选功放控制脚，默认 -1 表示完全不触碰；只有功放板确实把这两脚接到可用 GPIO 时才绑定；SD 绑定时播放前先静音、时钟稳定后再使能，播放完再拉回静音；GAIN 绑定后按所选模式驱动，不绑定时保持硬件/外部设置。所有绑定脚必须互不重复并避开 GPIO0/3/19/20/26-37/43/44/45/46。仅 MAX98357A 类功放可参考 high≈3 dB、float≈9 dB、low≈12 dB（以模块为准）。I2S(0) 与生成代码共用，请勿让后台代码同时占用。API Key 只保存在 secrets.json，不会回显。支持 http/https 自定义地址；保存后会向该地址发送朗读文本和 TTS API Key，请仅使用可信服务（优先 HTTPS）。":"BCLK, LRC/WS and DOUT/DIN are required and must be set and distinct to enable speech. GAIN and SD/EN are optional amplifier control pins; -1 leaves them completely untouched. Bind them only when the amplifier board actually connects them to usable GPIOs. A bound SD is muted during setup, enabled after clocks settle just before audio, and muted again after playback. A bound GAIN follows the selected drive mode; unbound leaves the hardware/external setting alone. All bound pins must be distinct and avoid GPIO0/3/19/20/26-37/43/44/45/46. MAX98357A-like modules may interpret high/float/low as about 3/9/12 dB (check your module). I2S(0) is shared with generated code; avoid concurrent use. The API key is stored only in secrets.json and never echoed. Custom http/https URLs receive spoken text and the TTS API key, so use only a trusted service (prefer HTTPS).",
"保存语音设置":"Save voice settings",
"请输入有效的整数":"Enter a valid integer",
"（上限 {limit}）":" (limit {limit})",
"（失败时自动回退到 Bing）":" (falls back to Bing on failure)",
"（已达上限，请先继续或丢弃部分结果）":" (limit reached; continue or discard some results first)",
"（最近一次未返回 thinking 文本）":" (the last response returned no thinking text)",
"（本次 {level}）":" (this request: {level})",
"（检测到明显无限循环，需手动运行）":" (obvious infinite loop detected; run manually)",
"；错误: {errors}":"; errors: {errors}"
}};
function initialLang(){
  try{
    var saved=localStorage.getItem('harness-lang');
    if(saved==='zh'||saved==='en') return saved;
  }catch(e){}
  var nav=(navigator.language||navigator.userLanguage||'zh').toLowerCase();
  return nav.indexOf('zh')===0?'zh':'en';
}
var LANG=initialLang();
function t(key, vars){
  var text=key==null?'':String(key);
  if(LANG==='en'&&I18N.en[text]!=null) text=I18N.en[text];
  if(vars){
    text=text.replace(/\{(\w+)\}/g,function(all,name){
      return vars[name]==null?all:String(vars[name]);
    });
  }
  return text;
}
function firstTextNode(el){
  for(var i=0;i<el.childNodes.length;i++){
    var node=el.childNodes[i];
    if(node.nodeType===3&&node.nodeValue.trim()) return node;
  }
  return null;
}
function setNodeText(el,text){
  var node=firstTextNode(el);
  if(node){
    var value=node.nodeValue||'';
    var lead=value.match(/^\s*/)[0];
    var tail=value.match(/\s*$/)[0];
    node.nodeValue=lead+text+tail;
  } else {
    el.appendChild(document.createTextNode(text));
  }
}
function syncLangButtons(){
  var label=LANG==='zh'?'EN':'中文';
  var ids=['langBtn','authLangBtn'];
  for(var i=0;i<ids.length;i++){
    var el=$(ids[i]); if(!el) continue;
    el.textContent=label;
    el.title=LANG==='zh'?'Switch to English':'切换到简体中文';
    el.setAttribute('aria-label',el.title);
  }
}
function applyI18n(){
  var nodes=document.querySelectorAll('[data-i18n]');
  for(var i=0;i<nodes.length;i++){
    setNodeText(nodes[i],t(nodes[i].getAttribute('data-i18n')));
  }
  var attrs=[['data-i18n-placeholder','placeholder'],
             ['data-i18n-title','title'],
             ['data-i18n-aria','aria-label']];
  for(var a=0;a<attrs.length;a++){
    var list=document.querySelectorAll('['+attrs[a][0]+']');
    for(var j=0;j<list.length;j++){
      list[j].setAttribute(attrs[a][1],
        t(list[j].getAttribute(attrs[a][0])));
    }
  }
  document.documentElement.lang=LANG==='zh'?'zh-CN':'en';
  syncLangButtons();
}
function setLang(lang){
  LANG=lang==='en'?'en':'zh';
  try{localStorage.setItem('harness-lang',LANG);}catch(e){}
  applyI18n();
  relocalize();
}

/* ---------- navigation and sidebar ---------- */
var SCREEN_IDS = {
  status:'screenStatus', chat:'screenChat', background:'screenBackground',
  schedules:'screenSchedules', skills:'screenSkills', files:'screenFiles',
  settings:'screenSettings'
};
var SCREEN_TITLES = {
  status:'状态', chat:'对话', background:'后台任务',
  schedules:'自动化任务', skills:'Skill', files:'文件'
};
var SETTINGS_TITLES = {
  network:'网络', model:'模型', voice:'语音朗读', mcp:'MCP', search:'网页搜索',
  behavior:'Harness 行为', security:'安全', factory:'恢复出厂设置'
};
function isMobile(){
  if(window.matchMedia) return window.matchMedia('(max-width:900px)').matches;
  return window.innerWidth<=900;
}
function syncSidebar(){
  var mobile=isMobile();
  if(!mobile&&state.sidebarCollapsed){
    document.body.classList.add('sidebar-collapsed');
  } else {
    document.body.classList.remove('sidebar-collapsed');
  }
  if(mobile&&state.sidebarOpen){
    document.body.classList.add('sidebar-open');
  } else {
    document.body.classList.remove('sidebar-open');
  }
  show($('sidebarBackdrop'),mobile&&state.sidebarOpen);
}
function toggleSidebar(){
  if(isMobile()){state.sidebarOpen=!state.sidebarOpen;}
  else {
    state.sidebarCollapsed=!state.sidebarCollapsed;
    try{localStorage.setItem('harness-sidebar-collapsed',state.sidebarCollapsed?'1':'0');}catch(e){}
  }
  syncSidebar();
}
function closeSidebar(){
  if(isMobile()) state.sidebarOpen=false;
  syncSidebar();
}
function openGroup(name,open){
  var groups=document.querySelectorAll('.nav-group');
  for(var i=0;i<groups.length;i++){
    if(groups[i].getAttribute('data-group')!==name) continue;
    if(open===undefined) open=!groups[i].classList.contains('open');
    if(open) groups[i].classList.add('open');
    else groups[i].classList.remove('open');
    var sub=groups[i].querySelector('.nav-sub');
    if(sub) show(sub,open);
  }
}
function navKey(){
  return state.screen==='settings'?'settings-'+state.settingsSection:state.screen;
}
function updateNavActive(){
  var key=navKey();
  var items=document.querySelectorAll('.nav-item');
  for(var i=0;i<items.length;i++){
    var nav=items[i].getAttribute('data-nav');
    if(!nav) continue;
    if(nav===key) items[i].classList.add('active');
    else items[i].classList.remove('active');
  }
}
function showSettingsPanel(section){
  var panels=document.querySelectorAll('[data-settings-panel]');
  for(var i=0;i<panels.length;i++){
    show(panels[i],panels[i].getAttribute('data-settings-panel')===section);
  }
}
function onScreenShown(name,section){
  if(name==='status'){
    renderStatusScreen(state.status);
    refreshStatus().catch(function(){});
  } else if(name==='background'||name==='schedules'){
    if(state.status){syncBackground(state.status);syncSchedules(state.status);}
  } else if(name==='skills'){
    loadSkills().catch(function(e){toast(e.message);});
  } else if(name==='files'){
    loadFiles(state.filePath).catch(function(e){toast(e.message);});
  } else if(name==='settings'){
    ensureSettings(section||state.settingsSection);
  } else if(name==='chat'){
    updateEmptyState(); autoScrollChat(true); syncComposerHeight();
  }
}
function updateScreenTitle(){
  if(state.screen==='settings'){
    setText($('screenTitle'),t('设置 · ')+t(SETTINGS_TITLES[state.settingsSection]||'网络'));
  } else {
    setText($('screenTitle'),t(SCREEN_TITLES[state.screen]||'对话'));
  }
}
function showScreen(name,section){
  if(!SCREEN_IDS[name]) name='chat';
  state.screen=name;
  if(name==='settings'&&section) state.settingsSection=section;
  var key;
  for(key in SCREEN_IDS){
    show($(SCREEN_IDS[key]),key===name);
  }
  if(name==='settings') openGroup('settings',true);
  updateScreenTitle();
  if(name==='background'||name==='schedules') openGroup('tasks',true);
  updateNavActive();
  if(isMobile()){state.sidebarOpen=false;syncSidebar();}
  onScreenShown(name,state.settingsSection);
}

/* ---------- status ---------- */
function formatBytes(value){
  var number=Number(value);
  if(!isFinite(number)||number<0) return '-';
  if(number<1024) return number+' B';
  if(number<1024*1024) return (Math.round(number/1024*10)/10)+' KB';
  return (Math.round(number/1024/1024*10)/10)+' MB';
}
function renderStatusScreen(status){
  if(!status) return;
  var history=status.history||{};
  var percent=Number(history.percent);
  if(!isFinite(percent)) percent=0;
  percent=Math.max(0,Math.min(100,percent));
  setText($('statusLine'),(status.mode||'off')+' · '+(status.sta_ip||status.ap_ip||'-')+' · '+(status.version||''));
  setText($('statusMode'),status.mode||'off');
  setText($('statusIp'),status.sta_ip||status.ap_ip||'-');
  setText($('statusSsid'),status.sta_ssid||status.ap_ssid||'-');
  setText($('statusHeap'),formatBytes(status.heap_free));
  setText($('statusFlash'),status.flash_free==null?'-':formatBytes(status.flash_free));
  setText($('statusWebStack'),status.web_stack_kb?status.web_stack_kb+' KB':'-');
  setText($('statusModel'),(status.model&&status.model.model)||'-');
  setText($('statusSessions'),status.sessions==null?'-':status.sessions);
  var wifiError=$('statusWifiError');
  if(status.wifi_error){setText(wifiError,'Wi-Fi: '+status.wifi_error);show(wifiError,true);}else{show(wifiError,false);}
  var thinkingState=status.thinking||{};
  var thinkingText=' · thinking '+(thinkingState.level||'-');
  if(thinkingState.effective&&thinkingState.effective!==thinkingState.level){
    thinkingText+=t('（本次 {level}）',{level:thinkingState.effective||'-'});
  }
  if(thinkingState.effective&&thinkingState.effective!=='disabled'&&thinkingState.last_reasoning_chars===0){
    thinkingText+=t('（最近一次未返回 thinking 文本）');
  }
  setText($('statusVersion'),t('版本 {version}{thinking} · 固件运行正常时 heap 会随请求波动',
    {version:status.version||'-',thinking:thinkingText}));
  var bar=$('contextBar'); if(bar) bar.style.width=percent+'%';
  setText($('contextText'),t('消息 {messages} 条 · {chars} 字符 · 约 {tokens} tokens · {percent}%',{
    messages:(history.messages==null)?'-':history.messages,
    chars:(history.chars==null)?'-':history.chars,
    tokens:(history.estimated_tokens==null)?'-':history.estimated_tokens,
    percent:(Math.round(percent*10)/10)}));
  var usage=(status.model&&status.model.usage)||{};
  var summaryText=t('压缩摘要 {chars} 字符',{chars:history.summary_chars||0});
  var droppedMessages=history.trimmed_messages||0;
  if(droppedMessages){
    summaryText+=t(' · 硬裁剪丢弃 {count} 条未摘要消息',{count:droppedMessages});
  }else if(history.omitted_messages){
    summaryText+=t(' · 上次请求省略 {count} 条旧消息',{count:history.omitted_messages});
  }
  if(usage.input_tokens||usage.output_tokens){
    summaryText+=t(' · 最近用量 in/out {input}/{output}',
      {input:(usage.input_tokens||0),output:(usage.output_tokens||0)});
    if(usage.cache_read_tokens) summaryText+=t(' · 缓存读 {tokens}',{tokens:usage.cache_read_tokens||0});
    if(usage.cache_creation_tokens) summaryText+=t(' · 缓存写 {tokens}',{tokens:usage.cache_creation_tokens||0});
  }
  setText($('contextSummary'),summaryText);
  setText($('statusTurn'),status.turn_busy?t('运行中'):t('空闲'));
  var backgrounds=status.backgrounds||[];
  setText($('statusBackground'),backgrounds.length?t('{count} 个',{count:backgrounds.length}):'0');
  var quota=$('backgroundQuota');
  if(quota&&status.background_records!=null&&status.background_limit!=null){
    var records=status.background_records, limit=status.background_limit;
    var finished=backgrounds.filter(function(bg){
      return bg.phase==='ready'||bg.phase==='error';
    }).length;
    setText(quota,t('记录 {records}/{limit} · 已完成 {finished} · 空闲 {free}{full}',{
      records:records,limit:limit,finished:finished,
      free:Math.max(0,limit-records),
      full:records>=limit?t('（已达上限，请先继续或丢弃部分结果）'):''}));
  }
  setText($('statusLive'),status.live&&status.live.active?t('接收中'):t('无'));
  setText($('statusVersionShort'),status.version||'-');
  if(state.compacting){
    setText($('statusLine'),t('正在压缩上下文… · {mode}',{mode:status.mode||'off'}));
  }
}
function statusConnectionText(status){
  var mode=status.mode||'off';
  var ip=status.sta_ip||status.ap_ip||'-';
  var apNote='';
  if(status.ap_active&&status.ap_off_in_s>0){
    apNote=status.ap_off_in_s>=120
      ?t(' · AP {minutes} 分钟后关闭',{minutes:Math.ceil(status.ap_off_in_s/60)})
      :t(' · AP {seconds} 秒后关闭',{seconds:status.ap_off_in_s});
  }
  return mode+' · '+ip+(status.model&&status.model.model?' · '+status.model.model:'')+apNote;
}
function renderStatus(status){
  state.status=status;
  state.deviceBusy=!!(status.turn_busy||(status.live&&status.live.active));
  syncStopButton();
  var text=statusConnectionText(status);
  setText($('modeText'),text);
  setText($('sideStatusText'),text);
  var health=status.wifi_error?'warn':(status.sta_ip?'online':(status.ap_active?'ap':'warn'));
  var title=status.wifi_error?'Wi-Fi: '+status.wifi_error:(status.sta_ip?t('STA 已连接'):(status.ap_active?t('AP 模式'):t('网络未连接')));
  ['connDot','sideConnDot'].forEach(function(id){
    var dot=$(id);
    if(dot){dot.className='conn-dot '+health;dot.title=title;}
  });
  var autoState=status.auto||{};
  var auto=!!autoState.run;
  show($('autoBadge'),auto);
  syncBehaviorControls(!!autoState.run,(status.thinking||{}).level);
  if(status.wifi_error&&state.lastWifiError!==status.wifi_error){toast('Wi-Fi: '+status.wifi_error);state.lastWifiError=status.wifi_error;}
  else if(!status.wifi_error){state.lastWifiError='';}
  renderStatusScreen(status);
  maybeShowPending(status);
  syncBackground(status);
  syncSchedules(status);
  var liveActive=!!(status.live&&status.live.active);
  if(!state.streaming&&((status.turn_busy&&(status.busy_source==='auto-continue'||status.busy_source==='schedule'))||liveActive)){
    state.autoBusyNotice=false;
    startLivePoll();
  } else {
    state.autoBusyNotice=false;
    stopLivePoll();
  }
  var scheduleSeq=status.schedule_seq;
  if(scheduleSeq!=null){
    if(state.scheduleSeq==null){state.scheduleSeq=scheduleSeq;}
    else if(scheduleSeq!==state.scheduleSeq){
      state.scheduleSeq=scheduleSeq;
      if(state.historyLoaded&&!state.streaming){refreshHistory().catch(function(){});}
    }
  }
  var continueSeq=status.auto&&status.auto.continue_seq;
  if(continueSeq!=null){
    if(state.autoContinueSeq==null){state.autoContinueSeq=continueSeq;}
    else if(continueSeq!==state.autoContinueSeq){
      state.autoContinueSeq=continueSeq;
      if(state.historyLoaded&&!state.streaming){refreshHistory().catch(function(){});}
    }
  }
  if(state.relangPending&&!state.streaming&&state.historyLoaded){
    // The turn finished after a language switch: rebuild the chat log so
    // bubble labels match the selected language.
    state.relangPending=false;
    refreshHistory().catch(function(){});
  }
}
function refreshStatus(){
  return api('/api/status').then(function(status){renderStatus(status);return status;}).catch(function(err){if(err.status===401)showLogin();throw err;});
}
function refreshCurrentScreen(){
  var promise;
  if(state.screen==='files') promise=loadFiles(state.filePath);
  else if(state.screen==='skills') promise=loadSkills();
  else if(state.screen==='settings') promise=loadConfig().then(function(){return loadMcp();});
  else promise=refreshStatus().then(function(){if(state.screen==='chat') return refreshHistory();});
  promise.then(function(){toast(t('已刷新'));}).catch(function(err){toast(err.message);});
}

/* ---------- chat bubbles ---------- */
function startTurn(){
  var turn=document.createElement('div'); turn.className='turn';
  $('chatLog').appendChild(turn);
  state.turnEl=turn; state.current=null; state.reasoning=null;
  return turn;
}
function ensureTurn(){
  if(!state.turnEl||!document.body.contains(state.turnEl)) startTurn();
  return state.turnEl;
}
function addBubble(cls,label){
  var stick=pageNearBottom();
  var el=document.createElement('div'); el.className='bubble '+(cls||'assistant');
  if(label){
    var heading=document.createElement('div'); heading.className='bubble-label';
    heading.textContent=label; el.appendChild(heading);
  }
  ensureTurn().appendChild(el); updateEmptyState(); scrollIfStick(stick); return el;
}
function bubbleBody(el,text){
  var body=document.createElement('div'); body.className='bubble-body';
  body.textContent=text==null?'':String(text); el.appendChild(body); return body;
}
function logMessage(role, text, cls){
  if(role==='user'){
    startTurn();
    var el=addBubble('user',t('你')); bubbleBody(el,text);
    return el;
  }
  state.current=null;
  var system=addBubble((cls||'system'),'');
  bubbleBody(system,text);
  return system;
}
function card(title){
  return addBubble('card-bubble',title);
}
function collapsibleBlock(summaryText, text, open){
  var details=document.createElement('details'); details.className='reasoning collapsible';
  if(open===true) details.open=true;
  var summary=document.createElement('summary'); summary.textContent=summaryText; details.appendChild(summary);
  var pre=document.createElement('pre'); pre.textContent=text || ''; details.appendChild(pre);
  return details;
}
function collapsedMessage(summaryText, text){
  var el=addBubble('compact','');
  el.appendChild(collapsibleBlock(summaryText,text,false));
  return el;
}
function blockLabel(language){
  var labels={python:'Python 代码',py:'Python 代码',micropython:'MicroPython 代码',
    tool:'工具调用',tool_call:'工具调用',toolcall:'工具调用','tool-call':'工具调用',
    skill:'Skill 提案',text:'文本',txt:'文本',plain:'文本',
    plaintext:'文本',json:'JSON',bash:'Shell',sh:'Shell',
    javascript:'JavaScript',js:'JavaScript',html:'HTML',css:'CSS'};
  return t(labels[language.toLowerCase()] || language || '代码');
}
function assistantSegments(text){
  var segments=[], cursor=0;
  while(cursor<text.length){
    var start=text.indexOf('```',cursor);
    if(start<0){segments.push({kind:'text',text:text.slice(cursor)});break;}
    if(start>cursor) segments.push({kind:'text',text:text.slice(cursor,start)});
    var lineEnd=text.indexOf('\n',start+3);
    if(lineEnd<0){
      segments.push({kind:'code',label:t('代码块'),content:text.slice(start+3),open:true});
      break;
    }
    var language=text.slice(start+3,lineEnd).trim().split(/\s+/)[0];
    var close=text.indexOf('```',lineEnd+1);
    if(close<0){
      segments.push({kind:'code',label:blockLabel(language),content:text.slice(lineEnd+1),open:true});
      break;
    }
    segments.push({kind:'code',label:blockLabel(language),content:text.slice(lineEnd+1,close),open:false});
    cursor=close+3;
  }
  return segments;
}
function escapeHtmlText(text){
  return String(text==null?'':text)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function safeMarkdownUrl(url){
  var value=String(url||'');
  if(value.indexOf(String.fromCharCode(92))>=0) return '';
  return /^(https?:\/\/|mailto:|\/(?!\/))/i.test(value)?value:'';
}
function markdownInline(text){
  var tokens=[];
  var source=escapeHtmlText(text);
  source=source.replace(/`([^`\n]+)`/g,function(_,code){
    tokens.push('<code>'+code+'</code>');
    return '\u0000'+(tokens.length-1)+'\u0000';
  });
  source=source.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g,function(all,alt,url){
    var safe=safeMarkdownUrl(url);
    if(!safe) return all;
    return '<a href="'+safe+'" target="_blank" rel="noopener noreferrer">'+
      (alt||'image')+'</a>';
  });
  source=source.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,function(all,label,url){
    var safe=safeMarkdownUrl(url);
    if(!safe) return all;
    return '<a href="'+safe+'" target="_blank" rel="noopener noreferrer">'+label+'</a>';
  });
  source=source.replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
  source=source.replace(/__([^_]+)__/g,'<strong>$1</strong>');
  source=source.replace(/~~([^~]+)~~/g,'<del>$1</del>');
  source=source.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g,'$1<em>$2</em>');
  source=source.replace(/(^|[^_\w])_([^_\n]+)_(?!\w)/g,'$1<em>$2</em>');
  source=source.replace(/\u0000(\d+)\u0000/g,function(_,i){
    return tokens[Number(i)];
  });
  return source;
}
function splitMarkdownRow(line){
  var value=String(line||'').trim();
  if(value.charAt(0)==='|') value=value.slice(1);
  if(value.charAt(value.length-1)==='|') value=value.slice(0,-1);
  return value.split('|');
}
function isMarkdownTableSeparator(line){
  if(!line||line.indexOf('-')<0||line.indexOf('|')<0) return false;
  var cells=splitMarkdownRow(line);
  if(!cells.length) return false;
  for(var i=0;i<cells.length;i++){
    if(!/^:?-{3,}:?$/.test(cells[i].trim())) return false;
  }
  return true;
}
function isMarkdownTableStart(lines,index){
  return index+1<lines.length&&lines[index].indexOf('|')>=0&&
    isMarkdownTableSeparator(lines[index+1]);
}
function isMarkdownListLine(line){
  return /^\s*([-*+]|\d+[.)])\s+/.test(line);
}
function isMarkdownRule(line){
  return /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/.test(line);
}
function renderMarkdown(el,text){
  var lines=String(text||'').replace(/\r\n?/g,'\n').split('\n');
  var i=0;
  while(i<lines.length){
    var line=lines[i];
    if(!line.trim()){i++;continue;}
    var heading=line.match(/^(#{1,6})\s+(.*)$/);
    if(heading){
      var h=document.createElement('h'+heading[1].length);
      h.innerHTML=markdownInline(heading[2]);
      el.appendChild(h); i++; continue;
    }
    if(isMarkdownRule(line)){
      el.appendChild(document.createElement('hr')); i++; continue;
    }
    if(/^\s*>/.test(line)){
      var quoteLines=[];
      while(i<lines.length&&/^\s*>/.test(lines[i])){
        quoteLines.push(lines[i].replace(/^\s*>\s?/,''));
        i+=1;
      }
      var quote=document.createElement('blockquote');
      renderMarkdown(quote,quoteLines.join('\n'));
      el.appendChild(quote); continue;
    }
    if(isMarkdownListLine(line)){
      var ordered=/^\s*\d+[.)]\s+/.test(line);
      var list=document.createElement(ordered?'ol':'ul');
      while(i<lines.length){
        var item=ordered
          ?lines[i].match(/^\s*\d+[.)]\s+(.*)$/)
          :lines[i].match(/^\s*[-*+]\s+(.*)$/);
        if(!item) break;
        var li=document.createElement('li');
        li.innerHTML=markdownInline(item[1]);
        list.appendChild(li); i+=1;
      }
      el.appendChild(list); continue;
    }
    if(isMarkdownTableStart(lines,i)){
      var table=document.createElement('table');
      var thead=document.createElement('thead');
      var headRow=document.createElement('tr');
      var headers=splitMarkdownRow(line);
      for(var c=0;c<headers.length;c++){
        var th=document.createElement('th');
        th.innerHTML=markdownInline(headers[c].trim());
        headRow.appendChild(th);
      }
      thead.appendChild(headRow); table.appendChild(thead);
      var tbody=document.createElement('tbody');
      i+=2;
      while(i<lines.length&&lines[i].trim()&&lines[i].indexOf('|')>=0){
        var cells=splitMarkdownRow(lines[i]);
        var row=document.createElement('tr');
        for(var k=0;k<headers.length;k++){
          var td=document.createElement('td');
          td.innerHTML=markdownInline((cells[k]||'').trim());
          row.appendChild(td);
        }
        tbody.appendChild(row); i+=1;
      }
      table.appendChild(tbody); el.appendChild(table); continue;
    }
    var paragraph=[];
    while(i<lines.length&&lines[i].trim()){
      if(paragraph.length&&(isMarkdownListLine(lines[i])||
          /^\s*>/.test(lines[i])||/^#{1,6}\s+/.test(lines[i])||
          isMarkdownRule(lines[i])||isMarkdownTableStart(lines,i))) break;
      paragraph.push(lines[i]); i+=1;
    }
    var p=document.createElement('p');
    p.innerHTML=markdownInline(paragraph.join('\n')).replace(/\n/g,'<br>');
    el.appendChild(p);
  }
}
function scheduleAssistantRender(b){
  if(b.renderTimer) return;
  b.renderTimer=setTimeout(function(){
    b.renderTimer=null;
    var stick=pageNearBottom();
    renderAssistantBody(b);
    scrollIfStick(stick);
  },24);
}
function renderAssistantBody(b){
  if(b.renderTimer){clearTimeout(b.renderTimer);b.renderTimer=null;}
  var openStates=[];
  var oldDetails=b.el.querySelectorAll('details');
  for(var i=0;i<oldDetails.length;i++) openStates.push(oldDetails[i].open===true);
  b.el.textContent=''; b.body=null; b.tailKind='';
  // One assistant message stays one bubble. Text and collapsible code
  // segments are laid out inside it instead of becoming sibling bubbles.
  var bubble=document.createElement('div');
  bubble.className='bubble assistant answer-bubble';
  b.el.appendChild(bubble);
  var segments=assistantSegments(b.text);
  var detailIndex=0;
  for(var s=0;s<segments.length;s++){
    var segment=segments[s];
    if(segment.kind==='text'){
      if(!segment.text||!segment.text.trim()) continue;
      var body=document.createElement('div');
      body.className='bubble-body markdown-body';
      renderMarkdown(body,segment.text); bubble.appendChild(body);
      b.body=body; b.tailKind='text';
    } else {
      var codeEl=document.createElement('div'); codeEl.className='code-segment';
      var label=document.createElement('div'); label.className='bubble-label';
      label.textContent=segment.label; codeEl.appendChild(label);
      var summary=t(segment.open?'代码接收中（{chars} 字符）':'展开代码（{chars} 字符）',
        {chars:segment.content.length});
      codeEl.appendChild(collapsibleBlock(
        summary,segment.content,openStates[detailIndex]===true));
      detailIndex+=1;
      bubble.appendChild(codeEl); b.tailKind='code'; b.body=null;
    }
  }
  b.fenceCount=b.text.split('```').length-1;
}
function assistantAnswer(){
  var host=document.createElement('div'); host.className='turn-answer';
  ensureTurn().appendChild(host);
  return {el:host,text:'',body:null,tailKind:'',fenceCount:0};
}
function ensureAssistant(){if(!state.current) state.current=assistantAnswer();return state.current;}
function appendAssistantText(text){
  var chunk=text||'';
  if(!chunk) return;
  var stick=pageNearBottom();
  var b=ensureAssistant();
  b.text+=chunk;
  var fences=b.text.split('```').length-1;
  if(chunk.indexOf('```')>=0||fences!==b.fenceCount||!b.body){
    renderAssistantBody(b);
  } else {
    // Coalesce Markdown re-renders during a fast token stream.
    scheduleAssistantRender(b);
  }
  scrollIfStick(stick);
}
function setAssistantText(text){
  var stick=pageNearBottom();
  var b=ensureAssistant(); b.text=text||''; renderAssistantBody(b);
  scrollIfStick(stick);
}
function reasoningBubble(){
  var el=addBubble('reasoning','');
  var details=collapsibleBlock(t('思考过程 ({chars} 字)',{chars:0}),'',false);
  el.appendChild(details);
  return {
    el:el, details:details, pre:details.querySelector('pre'),
    summary:details.querySelector('summary'), chars:0
  };
}
function appendReasoning(chunk){
  var text=chunk||'';
  if(!text) return;
  var stick=pageNearBottom();
  if(!state.reasoning) state.reasoning=reasoningBubble();
  var reasoning=state.reasoning;
  var pre=reasoning.pre;
  var nearBottom=pre.scrollHeight-pre.scrollTop-pre.clientHeight<24;
  var previousTop=pre.scrollTop;
  pre.appendChild(document.createTextNode(text));
  reasoning.chars+=text.length;
  reasoning.summary.textContent=t('思考过程 ({chars} 字)',{chars:reasoning.chars});
  pre.scrollTop=nearBottom?pre.scrollHeight:previousTop;
  scrollIfStick(stick);
}
function toolCallBubble(name,args){
  var text=typeof args==='string'?args:JSON.stringify(args||{});
  var el=addBubble('tool',t('工具调用 · {name}',{name:name||''}));
  el.appendChild(collapsibleBlock(t('参数（{chars} 字符）',{chars:text.length}),text,text.length<=200));
}
function toolResultBubble(name,ok,output,error,elapsed){
  var text=(output||'')+(error?'\n'+error:'');
  if(!text) text=t('<无输出>');
  var label=t('工具结果 · {name} · {status}',{name:name||'',status:ok?'OK':'ERROR'});
  if(elapsed!=null) label+=' · '+elapsed+'ms';
  var el=addBubble('tool'+(ok?'':' err'),label);
  el.appendChild(collapsibleBlock(t('输出（{chars} 字符）',{chars:text.length}),text,false));
}
function modelMeta(text){
  var turn=ensureTurn();
  var bubbles=turn.querySelectorAll('.bubble');
  var target=bubbles.length?bubbles[bubbles.length-1]:null;
  if(!target){
    var el=addBubble('meta-bubble',''); el.textContent=text; return;
  }
  var meta=document.createElement('span'); meta.className='bubble-meta';
  meta.textContent=text; target.appendChild(meta);
}

/* ---------- pending cards ---------- */
function questionKey(ev){return (ev.header||'')+'\n'+(ev.question||'');}
function codeConsumed(source){
  var key=String(source||'');
  for(var i=0;i<state.consumedCodes.length;i++){
    if(state.consumedCodes[i]===key) return true;
  }
  return false;
}
function markCodeConsumed(source){
  var key=String(source||'');
  if(!key||codeConsumed(key)) return;
  state.consumedCodes.push(key);
  if(state.consumedCodes.length>8) state.consumedCodes.shift();
}
function unmarkCodeConsumed(source){
  var key=String(source||'');
  var kept=[];
  for(var i=0;i<state.consumedCodes.length;i++){
    if(state.consumedCodes[i]!==key) kept.push(state.consumedCodes[i]);
  }
  state.consumedCodes=kept;
}
function maybeShowPending(status){
  if(state.streaming) return;
  var q=status&&status.question;
  if(q&&q.question){
    if(state.answeredQuestion===questionKey(q)) return;
    var attached=state.pendingEl&&document.body.contains(state.pendingEl);
    if(state.pendingKey!=='question'||!attached) renderQuestion(q);
    return;
  }
  var p=status&&status.pending;
  if(!p||!p.kind||p.kind==='none') return;
  if(p.kind==='code'&&p.code){
    if(codeConsumed(p.code)) return;
    if(state.pendingKey!=='code'){
      state.pendingKey='code';
      renderCode({source:p.code,safe:p.safe,auto:false,timeout_s:p.timeout_s});
    }
    return;
  }
  if(p.kind==='skill'&&p.skill){
    var skillKey='skill:'+(p.skill.name||'');
    if(state.pendingKey!==skillKey){state.pendingKey=skillKey;renderProposal(p.skill);}
  }
}
function disableQuestions(){
  var cards=document.querySelectorAll('.question-card');
  for(var i=0;i<cards.length;i++){
    cards[i].classList.add('answered');
    if(cards[i]._questionKey) state.answeredQuestion=cards[i]._questionKey;
    var buttons=cards[i].querySelectorAll('button');
    for(var j=0;j<buttons.length;j++) buttons[j].disabled=true;
  }
  if(state.pendingKey==='question'){state.pendingKey=null;state.pendingEl=null;}
}
function renderQuestion(ev){
  var el=card(t('模型提问: {header}',{header:ev.header||t('问题')}));
  el.classList.add('question-card');
  el._questionKey=questionKey(ev);
  state.answeredQuestion=null;
  var text=document.createElement('p'); text.className='question-text';
  text.textContent=ev.question||''; el.appendChild(text);
  var options=ev.options||[];
  if(options.length){
    var actions=document.createElement('div'); actions.className='actions question-options';
    options.forEach(function(option,index){
      var label=typeof option==='string'?option:(option.label||'');
      var description=typeof option==='string'?'':(option.description||'');
      var button=document.createElement('button');
      button.type='button'; button.textContent=(index+1)+'. '+label;
      if(description) button.title=description;
      button.onclick=function(){answerQuestion(label,el);};
      actions.appendChild(button);
    });
    el.appendChild(actions);
    if(options.some(function(option){return typeof option!=='string'&&option.description;})){
      var details=document.createElement('p'); details.className='hint';
      details.textContent=options.map(function(option,index){
        var label=typeof option==='string'?option:(option.label||'');
        var description=typeof option==='string'?'':(option.description||'');
        return description?((index+1)+'. '+label+'：'+description):'';
      }).filter(function(value){return value;}).join('  ');
      el.appendChild(details);
    }
  }
  if(ev.allow_custom!==false){
    var hint=document.createElement('p'); hint.className='hint';
    hint.textContent=t('也可以直接在下方输入自定义回答。'); el.appendChild(hint);
  }
  state.pendingKey='question'; state.pendingEl=el;
  return el;
}
function answerQuestion(label,el){
  if(state.streaming) return;
  var input=$('chatInput'); if(!input) return;
  input.value=label;
  sendChat();
}
function disableCodeCards(){
  var cards=document.querySelectorAll('.code-card');
  for(var i=0;i<cards.length;i++){
    var actions=cards[i].querySelector('.actions');
    if(actions) actions.remove();
  }
  if(state.pendingKey==='code'){state.pendingKey=null;state.pendingEl=null;}
  state.pendingCode=null;
}
function removeCodeCards(source){
  var cards=document.querySelectorAll('.code-card');
  for(var i=0;i<cards.length;i++){
    if(cards[i]._codeSource===source) cards[i].remove();
  }
}
function renderCode(ev){
  var runnable=ev.runnable!==false;
  var source=ev.source||'';
  var title=runnable?(ev.auto?t('代码（自动模式）'):(t('待执行代码')+(ev.safe===false?t('（检测到明显无限循环，需手动运行）'):''))):t('代码未调度');
  if(ev.timeout_s!=null) title+=t(' · 超时 {timeout}',{timeout:ev.timeout_s===0?'∞':ev.timeout_s+'s'});
  var el=card(title);
  el.classList.add('code-card');
  el._codeSource=source;
  state.pendingCode=null;
  el.appendChild(collapsibleBlock(t('查看代码（{chars} 字符）',{chars:source.length}),source,false));
  if(!runnable){
    var blocked=document.createElement('p');blocked.className='hint';
    blocked.textContent=t('这段代码没有排入执行；可以让助手重新生成，或直接在下方输入新消息。');
    el.appendChild(blocked);return;
  }
  if(ev.auto){
    var note=document.createElement('p');note.className='hint';
    note.textContent=t('自动模式已开启，代码已提交执行。');el.appendChild(note);return;
  }
  state.pendingKey='code'; state.pendingEl=el; state.pendingCode=source;
  var actions=document.createElement('div'); actions.className='actions';
  var backgroundEnabled=!(state.status&&state.status.auto&&state.status.auto.background===false);
  if(ev.timeout_s!==0){
    var run=document.createElement('button'); run.textContent=t('前台运行');
    run.onclick=function(){runPending('foreground',source);};
    actions.appendChild(run);
  }
  if(backgroundEnabled){
    var bgRun=document.createElement('button'); bgRun.type='button'; bgRun.textContent=t('后台运行');
    bgRun.onclick=function(){runPending('background',source);};
    actions.appendChild(bgRun);
  }
  var discard=document.createElement('button'); discard.className='ghost'; discard.textContent=t('丢弃');
  discard.onclick=function(){
    markCodeConsumed(source);
    post('/api/discard',{}).then(function(){
      removeCodeCards(source);
      state.pendingKey=null; state.pendingEl=null; state.pendingCode=null;
      toast(t('已丢弃')); refreshStatus().catch(function(){});
    }).catch(function(e){toast(e.message);});
  };
  actions.appendChild(discard); el.appendChild(actions);
}
function renderProposal(ev){
  var el=card(t('Skill 提案: {name}',{name:ev.name||''}));
  el.classList.add('skill-card');
  var content=ev.body||'';
  el.appendChild(collapsibleBlock(t('查看完整提案（{chars} 字符）',{chars:content.length}),content,false));
  state.pendingKey='skill:'+(ev.name||''); state.pendingEl=el;
  var actions=document.createElement('div'); actions.className='actions';
  var save=document.createElement('button'); save.textContent=t('保存');
  save.onclick=function(){
    post('/api/save-skill',{}).then(function(){
      state.pendingKey=null;state.pendingEl=null;el.remove();
      toast(t('已保存'));refreshStatus();
    }).catch(function(e){toast(e.message);});
  };
  var discard=document.createElement('button'); discard.className='ghost'; discard.textContent=t('丢弃');
  discard.onclick=function(){
    post('/api/discard',{}).then(function(){
      state.pendingKey=null;state.pendingEl=null;el.remove();
      toast(t('已丢弃'));refreshStatus().catch(function(){});
    }).catch(function(e){toast(e.message);});
  };
  actions.appendChild(save);actions.appendChild(discard);el.appendChild(actions);
}

/* ---------- streaming and events ---------- */
function handleEvent(ev){
  if(!ev||!ev.t) return;
  if(ev.t==='model_start'){
    state.current=null; state.reasoning=null;
    return;
  }
  if(ev.t==='reasoning'){
    if(!state.reasoning) state.current=null;
    appendReasoning(ev.d||'');
    return;
  }
  if(ev.t==='content'){appendAssistantText(ev.d||'');return;}
  if(ev.t==='notice'){
    logMessage('system',ev.d||'','system'); return;
  }
  if(ev.t==='model'){
    var text=t('模型: {status}',{status:ev.ok?'OK':'ERROR'})+(ev.finish?' finish='+ev.finish:'')+(ev.elapsed_ms!=null?' '+ev.elapsed_ms+'ms':'');
    if(ev.first_token_ms) text+=t(' 首字={ms}ms',{ms:ev.first_token_ms});
    if(ev.token_count) text+=' chunks='+ev.token_count;
    if(ev.max_gap_ms) text+=t(' 最大间隔={ms}ms',{ms:ev.max_gap_ms});
    if(ev.tail_gap_ms) text+=t(' 尾间隔={ms}ms',{ms:ev.tail_gap_ms});
    if(ev.input_tokens||ev.output_tokens) text+=' tokens='+(ev.input_tokens||0)+'/'+(ev.output_tokens||0);
    if(ev.cache_read_tokens) text+=' cache_read='+ev.cache_read_tokens;
    if(ev.thinking_level) text+=' thinking='+ev.thinking_level;
    if(ev.thinking_overridden) text+=t('(配置 {level})',{level:ev.thinking_configured});
    if(ev.error) text+=' '+ev.error;
    modelMeta(text);
    return;
  }
  if(ev.t==='tool'){
    state.current=null;
    if(ev.phase==='start') toolCallBubble(ev.name,ev.args||{});
    else toolResultBubble(ev.name,!!ev.ok,ev.output||'',ev.error||'',ev.elapsed_ms);
    return;
  }
  if(ev.t==='response'){
    if(!state.current&&ev.text) setAssistantText(ev.text);
    else if(state.current&&ev.text&&!state.current.text) setAssistantText(ev.text);
    return;
  }
  if(ev.t==='code'){state.current=null;renderCode(ev);return;}
  if(ev.t==='execution'){state.current=null;renderExecution(ev);return;}
  if(ev.t==='skill'){state.current=null;renderProposal(ev);return;}
  if(ev.t==='question'){state.current=null;renderQuestion(ev);return;}
  if(ev.t==='feedback'){
    state.current=null;
    logMessage('system',t('自动反馈第 {turn} 轮...',{turn:ev.turn||'?'}),'system');return;
  }
  if(ev.t==='background'){
    if(!state.backgroundTimer) state.backgroundTimer=setTimeout(pollBackground,500);
    return;
  }
  if(ev.t==='done'){
    state.current=null; state.runningCode=null;
    if(state.liveUserEl){attachRewindButton(state.liveUserEl,ev.user_index);state.liveUserEl=null;}
    if(ev.pending&&ev.pending!=='none'&&ev.pending!=='question'){
      logMessage('system',t('有待处理项: {pending}',{pending:ev.pending}),'system');
    }
    return;
  }
  if(ev.t==='error'){logMessage('system',t('错误: {message}',{message:ev.message||ev.code||''}),'system');return;}
}
function renderExecution(ev){
  var resultText=ev.cancelled?t('已停止'):(ev.timed_out?t('超时停止'):(ev.ok?t('成功'):t('失败')));
  var el=card(t('执行结果: {result} ({ms} ms)',{result:resultText,ms:ev.elapsed_ms||0}));
  el.classList.add('execution-card');
  var output=(ev.output||'')+(ev.error?'\n'+ev.error:'')||t('<无输出>');
  el.appendChild(collapsibleBlock(t('查看执行输出（{chars} 字符）',{chars:output.length}),output,false));
}
function stream(path, value){
  state.stopWaiting=false;
  setBusy(true); state.current=null; state.reasoning=null;
  var controller=null;
  try{controller=new AbortController();}catch(e){}
  var active={controller:controller, stopped:false};
  state.activeStream=active;
  var options={method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Harness':'1'},body:JSON.stringify(value||{})};
  if(controller) options.signal=controller.signal;
  return fetch(path,options)
  .then(function(response){
    if(!response.ok){
      return response.text().then(function(text){
        var data={};try{data=JSON.parse(text);}catch(e){}
        var err=new Error(data.error||('HTTP '+response.status));
        err.status=response.status;throw err;
      });
    }
    var reader=response.body.getReader(); var decoder=new TextDecoder(); var buffer='';
    function pump(){
      return reader.read().then(function(result){
        if(state.activeStream!==active) return;
        if(result.done){
          if(active.stopped){waitForStoppedTurn(active);}
          else {state.activeStream=null;setBusy(false);refreshStatus().catch(function(){});}
          return;
        }
        if(active.stopped){
          try{reader.cancel().catch(function(){});}catch(e){}
          waitForStoppedTurn(active);
          return;
        }
        buffer+=decoder.decode(result.value,{stream:true});
        var index;
        while((index=buffer.indexOf('\n'))>=0){
          var line=buffer.slice(0,index); buffer=buffer.slice(index+1);
          if(line.trim()){try{handleEvent(JSON.parse(line));}catch(e){console.error(e);}}
        }
        return pump();
      });
    }
    return pump();
  }).catch(function(err){
    if(state.activeStream!==active) return;
    if(active.stopped){waitForStoppedTurn(active);return;}
    state.activeStream=null;
    state.stopWaiting=false;
    state.answeredQuestion=null;
    var staleCode=String(err.message||'').indexOf('No pending code')>=0;
    if(staleCode){disableCodeCards();}
    else if(state.runningCode){unmarkCodeConsumed(state.runningCode);}
    state.runningCode=null;
    setBusy(false);
    logMessage('system',t('请求失败: {message}',{message:err.message}),'system');
    if(err.status===401){showLogin();}
    refreshStatus().then(function(){
      if(staleCode){refreshHistory().catch(function(){});}
    }).catch(function(){});
  });
}
function waitForStoppedTurn(active){
  if(state.activeStream!==active||active.waiting) return;
  active.waiting=true;
  pollStoppedTurn(active);
}
function pollStoppedTurn(active){
  if(state.activeStream!==active) return;
  api('/api/status').then(function(status){
    if(state.activeStream!==active) return;
    renderStatus(status);
    var turnBusy=status.turn_busy===undefined?status.busy:status.turn_busy;
    if(turnBusy){setTimeout(function(){pollStoppedTurn(active);},1000);return;}
    state.activeStream=null;
    state.stopWaiting=false;
    setBusy(false);
    logMessage('system',t('设备已结束当前回合。'),'system');
    refreshHistory().catch(function(){});
  }).catch(function(err){
    if(state.activeStream!==active) return;
    if(err.status===401){
      state.activeStream=null;state.stopWaiting=false;setBusy(false);showLogin();return;
    }
    setTimeout(function(){pollStoppedTurn(active);},1500);
  });
}
function pollDeviceStop(){
  if(!state.authed) return;
  refreshStatus().then(function(status){
    var busy=!!(status.turn_busy||(status.live&&status.live.active));
    if(busy){state.stopWaiting=true;syncStopButton();setTimeout(pollDeviceStop,1000);return;}
    state.stopWaiting=false;
    refreshHistory().catch(function(){});
  }).catch(function(){setTimeout(pollDeviceStop,1500);});
}
function stopStream(){
  var active=state.activeStream;
  if(active&&active.stopped) return;
  if(!active){
    if(!state.deviceBusy||state.stopWaiting) return;
    state.stopWaiting=true;
    syncStopButton();
    logMessage('system',t('已请求停止当前回合，等待设备结束。'),'system');
    post('/api/stop',{}).then(function(data){
      toast(data.message||t('已请求停止'));pollDeviceStop();
    }).catch(function(err){
      state.stopWaiting=false;syncStopButton();toast(err.message);
    });
    return;
  }
  active.stopped=true;
  state.stopWaiting=true;
  syncStopButton();
  logMessage('system',t('已停止接收响应；设备上已开始的代码不会中断，正在等待设备结束。'),'system');
  // The turn runs on a worker thread now, so /api/stop can wake the model
  // stream at its next checkpoint; aborting the fetch remains the backstop.
  post('/api/stop',{}).catch(function(){});
  if(active.controller){try{active.controller.abort();}catch(e){}}
  waitForStoppedTurn(active);
}
function runPending(mode, source){
  if(state.streaming)return;
  source=source||state.pendingCode;
  if(source) markCodeConsumed(source);
  state.runningCode=source||null;
  disableCodeCards();
  stream('/api/run',{mode:mode||'background'});
}

/* ---------- history ---------- */
function attachRewindButton(el,index){
  if(!el||index==null||el.querySelector('.rewind-btn')) return;
  var actions=document.createElement('div'); actions.className='msg-actions';
  var button=document.createElement('button'); button.type='button';
  button.className='ghost rewind-btn'; button.textContent=t('回退到这里');
  button.onclick=function(){rewindContext({index:index});};
  actions.appendChild(button); el.appendChild(actions);
}
function rewindContext(payload){
  if(state.streaming) return;
  var status=state.status||{};
  if(status.background_active){
    toast(t('后台任务仍在运行，请先停止并丢弃它，再回退对话'));
    return;
  }
  var ready=(status.backgrounds||[]).filter(function(bg){return bg.phase==='ready';});
  var message=t('回退会删除这条用户消息及其后的所有回复（包括工具结果和执行结果）。确定继续？');
  if(ready.length){
    message+=' '+t('将同时丢弃已完成的后台结果 {ids}',{ids:ready.map(function(bg){return '#'+bg.id;}).join(', ')});
  }
  if(!confirm(message)) return;
  var body=Object.assign({},payload||{count:1});
  if(ready.length) body.confirm_background=true;
  post('/api/rewind',body).then(function(data){
    state.pendingKey=null;state.pendingEl=null;state.liveUserEl=null;
    toast(t('已回退 {count} 条消息',{count:data.removed||0}));
    return refreshHistory();
  }).then(function(){return refreshStatus();}).catch(function(err){toast(err.message);});
}
function renderNativeToolCalls(content){
  var lines=String(content||'').split('\n');
  for(var i=0;i<lines.length;i++){
    var line=lines[i];
    var match=line.match(/^Native tool call:\s*(\S+)\s*(.*)$/);
    if(match) toolCallBubble(match[1],match[2]||'{}');
    else if(line.trim()) logMessage('system',line,'system');
  }
}
function refreshHistory(){
  if(state.streaming) return Promise.resolve();
  stopLivePoll(); state.liveSeq=null; state.liveContent=''; state.liveReasoning=''; state.liveEventIndex=0;
  return api('/api/history?limit=200').then(function(data){
    $('chatLog').innerHTML='';
    state.current=null; state.reasoning=null; state.pendingKey=null; state.pendingEl=null;
    state.pendingCode=null; state.liveUserEl=null; state.turnEl=null;
    state.backgroundEl=null; state.backgroundKey=null; state.backgroundPhase=null;
    function renderObservation(content){
      if(content.indexOf("Local tool result for '")===0){
        var match=content.match(/^Local tool result for '([^']+)'/);
        toolResultBubble(match?match[1]:'tool',true,content,'',null);
        return;
      }
      var label=t('本地记录');
      if(content.indexOf('Local ESP32 background execution result')===0){
        label=t('后台任务结果'); startTurn();
      }
      else if(content.indexOf('Local ESP32')===0) label=t('执行结果');
      else if(content.indexOf('Local harness event')===0) label=t('Harness 记录');
      collapsedMessage(label,content);
    }
    (data.messages||[]).forEach(function(message){
      var role=message.role==='assistant'?'assistant':'user';
      if(message.role==='user'&&message.kind==='observation'){
        renderObservation(message.content||''); return;
      }
      if(role==='assistant'){
        var content=message.content||'';
        var reasoning=message.reasoning||'';
        var native=content.indexOf('Native tool call:')===0;
        if(reasoning){
          var reasoningEl=addBubble('reasoning','');
          reasoningEl.appendChild(collapsibleBlock(t('思考过程 ({chars} 字)',{chars:reasoning.length}),reasoning,false));
        }
        if(native) renderNativeToolCalls(content);
        else if(content.trim()){
          var bubble=assistantAnswer(); bubble.text=content; renderAssistantBody(bubble);
        }
      } else {
        var el=logMessage(role,message.content,role);
        if(message.kind==='user') attachRewindButton(el,message.index);
      }
    });
    updateEmptyState();
    if(data.truncated){
      var shown=data.shown_messages||(data.messages||[]).length;
      var total=data.total_messages||shown;
      logMessage('system',t('网页只显示最近 {shown}/{total} 条消息（受 web_history_limit / web_history_chars 限制）；更早的上下文可用串口 /history 查看。',{shown:shown,total:total}),'system');
    }
    if((data.messages||[]).some(function(message){return message.truncated;})){
      logMessage('system',t('部分消息在网页视图中被截断（每条最多 8192 字符）；完整内容请用串口 /history。'),'system');
    }
    state.historyLoaded=true;
    refreshStatus().catch(function(){});
    autoScrollChat(true);
  }).catch(function(err){if(err.status===401)showLogin();throw err;});
}

/* ---------- live continuation polling ---------- */
function stopLivePoll(){
  if(state.liveTimer){clearTimeout(state.liveTimer);state.liveTimer=null;}
  state.livePolling=false;
  state.liveGen+=1;
  state.liveSeq=null; state.liveContent=''; state.liveReasoning=''; state.liveEventIndex=0;
}
function startLivePoll(){
  if(state.liveTimer||state.livePolling||state.streaming) return;
  state.liveGen+=1; state.livePolling=true; pollLive();
}
function pollLive(){
  var gen=state.liveGen;
  state.liveTimer=null;
  if(!state.authed||state.streaming){state.livePolling=false;return;}
  if(document.hidden){state.livePolling=false;state.liveTimer=setTimeout(pollLive,800);return;}
  state.livePolling=true;
  api('/api/live').then(function(data){
    if(gen!==state.liveGen||state.streaming) return;
    data=data||{};
    if(!data.id){state.livePolling=false;state.liveTimer=setTimeout(pollLive,400);return;}
    if(state.liveSeq!==data.id){
      state.liveSeq=data.id; state.liveContent=''; state.liveReasoning=''; state.liveEventIndex=0;
      state.current=null; state.reasoning=null;
      if(data.separate_turn) startTurn();
    }
    var content=data.content||'';
    var reasoning=data.reasoning||'';
    var replace=content!==state.liveContent&&content.indexOf(state.liveContent)!==0;
    if(replace){
      state.current=null; state.reasoning=null;
      state.liveContent=''; state.liveReasoning='';
    }
    var events=data.events||[];
    var base=data.event_base||0;
    var pos=state.liveContent.length;
    for(var i=0;i<events.length;i++){
      var absolute=base+i;
      if(absolute<state.liveEventIndex) continue;
      var ev=events[i];
      var cut=typeof ev.c==='number'?ev.c:content.length;
      if(cut<pos) cut=pos;
      if(cut>content.length) cut=content.length;
      if(cut<=pos){handleEvent(ev);state.liveEventIndex=absolute+1;}
    }
    if(reasoning.length>state.liveReasoning.length&&
       reasoning.slice(0,state.liveReasoning.length)===state.liveReasoning){
      handleEvent({t:'reasoning',d:reasoning.slice(state.liveReasoning.length)});
    }
    state.liveReasoning=reasoning;
    for(var j=0;j<events.length;j++){
      var absolute2=base+j;
      if(absolute2<state.liveEventIndex) continue;
      var ev2=events[j];
      var cut2=typeof ev2.c==='number'?ev2.c:content.length;
      if(cut2<pos) cut2=pos;
      if(cut2>content.length) cut2=content.length;
      if(cut2>pos){handleEvent({t:'content',d:content.slice(pos,cut2)});pos=cut2;}
      handleEvent(ev2);
      state.liveEventIndex=absolute2+1;
    }
    if(pos<content.length) handleEvent({t:'content',d:content.slice(pos)});
    state.liveContent=content;
    if(data.active){state.livePolling=false;state.liveTimer=setTimeout(pollLive,250);}
    else {
      state.livePolling=false;
      setTimeout(function(){refreshStatus().catch(function(){});},350);
    }
  }).catch(function(){
    if(gen!==state.liveGen||state.streaming) return;
    state.livePolling=false;state.liveTimer=setTimeout(pollLive,1200);
  });
}

/* ---------- composer behavior and commands ---------- */
function syncBehaviorControls(run, level){
  if(state.behaviorSaving) return;
  if(level==='default'||level==='medium'||level==='middle') level='high';
  if(level!=='disabled'&&level!=='low'&&level!=='high'&&level!=='max') level='high';
  $('chatThinking').value=level;
  $('chatAuto').checked=!!run;
  $('chatAuto').indeterminate=false;
}
function restoreChatBehavior(){
  var cfg=state.config||{};
  var status=state.status||{};
  var auto=status.auto||{};
  var thinking=status.thinking||{};
  var run=auto.run===undefined?!!cfg.auto_run:!!auto.run;
  syncBehaviorControls(run,thinking.level||cfg.thinking_level||'high');
}
function syncBehaviorDisabled(){
  var disabled=state.streaming||state.behaviorSaving||state.compacting;
  $('chatThinking').disabled=disabled;
  $('chatAuto').disabled=disabled;
}
function setBehaviorSaving(saving){state.behaviorSaving=saving;syncBehaviorDisabled();}
function changeThinking(level){
  setBehaviorSaving(true);
  return post('/api/config',{thinking_level:level}).then(function(){
    if(state.config) state.config.thinking_level=level;
    setBehaviorSaving(false);
    toast(t('Thinking 已设为 {level}',{level:level}));
    refreshStatus().catch(function(){});
  }).catch(function(err){
    setBehaviorSaving(false);restoreChatBehavior();toast(err.message);
    refreshStatus().catch(function(){});
  });
}
function changeAuto(enable){
  if(enable&&!confirm(t('AUTO 会自动运行模型生成的代码，绕过逐次确认且拥有设备完整权限。确定开启？'))){
    restoreChatBehavior();return Promise.resolve(false);
  }
  var feedback=state.config&&typeof state.config.auto_feedback==='boolean'?state.config.auto_feedback:
    (state.status&&state.status.auto&&typeof state.status.auto.feedback==='boolean'?state.status.auto.feedback:true);
  setBehaviorSaving(true);
  return post('/api/auto',{auto_run:enable,auto_feedback:feedback,confirm:true}).then(function(){
    if(state.config){state.config.auto_run=enable;}
    setBehaviorSaving(false);
    toast(enable?t('AUTO 已开启'):t('AUTO 已关闭'));
    refreshStatus().catch(function(){});
    return true;
  }).catch(function(err){
    setBehaviorSaving(false);restoreChatBehavior();toast(err.message);
    refreshStatus().catch(function(){});
    return false;
  });
}
function syncStopButton(){
  show($('stopBtn'),!!(state.streaming||state.deviceBusy)&&!state.stopWaiting);
  syncComposerHeight();
}
function setBusy(busy){
  state.streaming=busy; $('sendBtn').disabled=busy; $('chatInput').disabled=busy;
  syncStopButton(); syncBehaviorDisabled();
  // Refresh stays available: the turn now runs on a worker thread, so status
  // and settings requests are still served while it streams. History and the
  // context-editing buttons stay disabled until the turn ends.
  ['historyBtn','clearBtn','compactBtn','testWifiBtn','testApiBtn'].forEach(function(id){
    var el=$(id); if(el) el.disabled=busy;
  });
}
function setCompacting(active){
  state.compacting=!!active;
  var button=$('compactBtn');
  if(button){
    button.disabled=!!active;
    button.textContent=active?t('压缩中…'):t('压缩上下文');
  }
  var input=$('chatInput'), send=$('sendBtn');
  if(input) input.disabled=!!active||state.streaming;
  if(send) send.disabled=!!active||state.streaming;
  ['historyBtn','clearBtn','compactBtn','testWifiBtn','testApiBtn'].forEach(function(id){
    var el=$(id);
    if(el) el.disabled=!!active||state.streaming;
  });
  syncBehaviorDisabled();
  if(active) toast(t('正在压缩上下文，请稍候…'));
}
function commandAffectsHistory(line){
  var command=String(line||'').split(/\s+/)[0].toLowerCase();
  return command==='/clear'||command==='/compact'||command==='/undo'||
    command==='/rewind'||command==='/run'||command==='/continue'||
    command==='/workspace';
}
function commandEcho(line){
  var el=addBubble('user command-echo',t('命令'));
  bubbleBody(el,line);
  scrollPageBottomSoon();
}
function commandOutput(text,isError){
  if(!text) return;
  state.current=null;
  var el=addBubble('system command-output'+(isError?' error':''),'');
  bubbleBody(el,text);
  scrollPageBottomSoon();
}
function compactContext(){
  if(state.compacting||state.streaming) return;
  setCompacting(true);
  var waiting=logMessage('system',t('正在压缩上下文，请稍候…'),'system');
  post('/api/command',{line:'/compact'}).then(function(data){
    if(data.ok===false){
      toast(t('压缩失败: {error}',{error:data.error||t('未知错误')}));
    }else{
      var text=(data.output||'').replace(/\s+/g,' ').trim();
      toast(text?text.slice(0,160):t('上下文已压缩'));
      return refreshHistory().then(function(){
        if(text) logMessage('system',t('压缩完成：{text}',{text:text.slice(0,300)}),'system');
      });
    }
    return refreshHistory();
  }).catch(function(e){
    toast(t('压缩失败: {error}',{error:e.message}));
    refreshStatus().catch(function(){});
  }).then(function(){
    if(waiting&&waiting.parentNode) waiting.parentNode.removeChild(waiting);
    setCompacting(false);
    refreshStatus().catch(function(){});
  });
}
function runCommand(line, confirmed){
  var command=String(line||'').split(/\s+/)[0].toLowerCase();
  if(command==='/compact'){
    compactContext();
    return;
  }
  post('/api/command',{line:line,confirm:!!confirmed}).then(function(data){
    if(data.ok===false){
      commandOutput(data.output||'','');
      commandOutput(t('错误: {error}',{error:data.error||t('命令失败')}),true);
    } else if(data.output){
      commandOutput(data.output,false);
    }
    refreshStatus().catch(function(){});
    if(commandAffectsHistory(line)){refreshHistory().catch(function(){});}
  }).catch(function(err){
    var data=err.data||{};
    if(data.code==='confirm'&&!confirmed){
      if(window.confirm((data.error||t('确认执行该命令？'))+'\n\n'+line)){
        commandOutput(data.output||'','');
        runCommand(line,true);return;
      }
      commandOutput(t('已取消: {line}',{line:line}),false);return;
    }
    commandOutput(t('错误: {error}',{error:err.message}),true);
  });
}
function sendChat(event){
  if(event) event.preventDefault();
  if(state.compacting){toast(t('正在压缩上下文，请稍候'));return;}
  if(state.streaming) return;
  var input=$('chatInput'); var text=input.value.trim(); if(!text) return;
  input.value='';
  if(text.charAt(0)==='/'){
    commandEcho(text);
    runCommand(text,false);
    return;
  }
  disableQuestions();
  state.liveUserEl=logMessage('user',text,'user');
  scrollPageBottomSoon();
  stream('/api/chat',{text:text});
}

/* ---------- background jobs ---------- */
function backgroundJobs(status){
  var jobs=status&&status.backgrounds;
  if(jobs&&jobs.length) return jobs;
  var one=status&&status.background;
  if(one&&one.phase&&one.phase!=='none') return [one];
  return [];
}
function backgroundRunning(bg){return !!bg&&(bg.phase==='queued'||bg.phase==='running');}
function backgroundBlocked(status){
  if(!status) return false;
  if(status.question&&status.question.question) return true;
  var pending=status.pending;
  return !!(pending&&pending.kind&&pending.kind!=='none');
}
function stopBackgroundPoll(){
  if(state.backgroundTimer){clearTimeout(state.backgroundTimer);state.backgroundTimer=null;}
}
function pollBackground(){
  state.backgroundTimer=null;
  if(!state.authed||document.hidden)return;
  refreshStatus().catch(function(){});
}
function backgroundStateLabel(bg){
  if(bg.phase==='queued'||bg.phase==='running'){
    if(bg.discard_on_finish) return t('停止并丢弃中');
    if(bg.stop_requested) return t('停止中');
  }
  if(bg.phase==='queued') return t('排队中');
  if(bg.phase==='running') return t('运行中');
  if(bg.phase==='ready'){
    var r=bg.result||{};
    return r.cancelled?t('已停止'):(r.timed_out?t('已超时'):(r.ok?t('成功'):t('失败')));
  }
  return t('失败');
}
function stopBackground(id, discard){
  var message=discard
    ? t('请求停止后台程序并丢弃结果？停止仍依赖协作检查点；阻塞中的 C/SPI 调用可能只能等待看门狗，结果不会进入对话。')
    : t('请求停止后台程序？只有执行到协作检查点的代码会停止；阻塞中的 C/SPI 调用可能只能等待看门狗。');
  if(!confirm(message))return;
  var body=id==null?{}:{id:id};
  if(discard) body.discard=true;
  post('/api/background/stop',body).then(function(data){
    toast(data.message||t('已请求停止'));refreshStatus().catch(function(){});
  }).catch(function(err){toast(err.message);});
}
function discardBackground(id){
  if(state.streaming)return;
  if(!confirm(t('丢弃这个后台执行结果？')))return;
  post('/api/background/discard',id==null?{}:{id:id}).then(function(){
    toast(t('已丢弃后台结果'));refreshStatus().catch(function(){});
  }).catch(function(err){toast(err.message);});
}
function autoContinueBackground(jobId){
  if(state.streaming||state.backgroundResuming||!state.historyLoaded) return;
  if(state.status&&state.status.turn_busy) return;
  if(backgroundBlocked(state.status)) return;
  state.backgroundResuming=true;
  stopBackgroundPoll();
  startTurn();
  stream('/api/continue',{id:jobId}).then(function(){
    state.backgroundResuming=false;
    setTimeout(function(){refreshStatus().catch(function(){});},300);
  }).catch(function(){state.backgroundResuming=false;});
}
function backgroundJobEl(bg){
  var wrap=document.createElement('div');
  wrap.className='background-job';
  wrap.setAttribute('data-job-id',String(bg.id));
  var head=document.createElement('p'); head.className='hint';
  head.textContent='#'+bg.id+' · '+backgroundStateLabel(bg)+t(' · 已用 ');
  var elapsed=document.createElement('span'); elapsed.className='bg-elapsed';
  elapsed.textContent=Math.round((bg.elapsed_ms||0)/1000);
  head.appendChild(elapsed);
  head.appendChild(document.createTextNode(t(' 秒 · 超时 {timeout}',{
    timeout:bg.timeout_s===0?'∞':(bg.timeout_s==null?'?':bg.timeout_s+'s')})));
  wrap.appendChild(head);
  var note=document.createElement('p'); note.className='hint';
  note.textContent=t('备注: {note}',{note:(bg.note||bg.task||'').slice(0,160)||t('<无>')});
  wrap.appendChild(note);
  if((bg.phase==='running'||bg.phase==='queued')&&bg.stop_requested){
    var stopping=document.createElement('p'); stopping.className='hint';
    stopping.textContent=bg.discard_on_finish
      ? t('已请求停止并丢弃结果，等待协作检查点；结果不会写入对话。')
      : t('停止请求已发送，等待协作检查点。');
    wrap.appendChild(stopping);
  }
  if(bg.phase==='ready'&&bg.result){
    var output=(bg.result.output||'')+(bg.result.error?'\n'+bg.result.error:'');
    wrap.appendChild(collapsibleBlock(
      t('查看执行输出 #{id}（{chars} 字符）',{id:bg.id,chars:output.length}),
      output||t('<无输出>'),false));
  }
  if(bg.phase==='error'&&bg.error){
    var err=document.createElement('p'); err.className='hint';
    err.textContent=t('错误: {error}',{error:bg.error.slice(0,240)}); wrap.appendChild(err);
  }
  var actions=document.createElement('div'); actions.className='actions';
  if(backgroundRunning(bg)){
    if(!bg.stop_requested){
      var stop=document.createElement('button'); stop.type='button'; stop.className='ghost';
      stop.textContent=t('停止 #{id}',{id:bg.id}); stop.onclick=function(){stopBackground(bg.id,false);};
      actions.appendChild(stop);
    }
    if(!bg.discard_on_finish){
      var stopDiscard=document.createElement('button'); stopDiscard.type='button'; stopDiscard.className='danger';
      stopDiscard.textContent=t('停止并丢弃 #{id}',{id:bg.id});
      stopDiscard.onclick=function(){stopBackground(bg.id,true);};
      actions.appendChild(stopDiscard);
    }
  }
  if(bg.phase==='ready'&&bg.result){
    var autoState=state.status&&state.status.auto||{};
    var deviceAuto=!!(autoState.run&&autoState.feedback!==false)&&!bg.recovered;
    if(deviceAuto){
      var waiting=document.createElement('p'); waiting.className='hint';
      waiting.textContent=t('AUTO 模式：设备会自动继续此结果，无需手动选择。');
      wrap.appendChild(waiting);
    } else {
      var blocked=backgroundBlocked(state.status);
      if(!blocked&&!state.backgroundResuming){
        var cont=document.createElement('button'); cont.type='button';
        cont.textContent=t('继续 #{id}',{id:bg.id});
        cont.onclick=function(){autoContinueBackground(bg.id);};
        actions.appendChild(cont);
      }
      var disc=document.createElement('button'); disc.type='button'; disc.className='ghost';
      disc.textContent=t('丢弃结果'); disc.onclick=function(){discardBackground(bg.id);};
      actions.appendChild(disc);
    }
  } else if(bg.phase==='error'){
    var disc2=document.createElement('button'); disc2.type='button'; disc2.className='ghost';
    disc2.textContent=t('丢弃记录'); disc2.onclick=function(){discardBackground(bg.id);};
    actions.appendChild(disc2);
  }
  if(actions.childNodes.length) wrap.appendChild(actions);
  return wrap;
}
function backgroundEmptyHint(){
  var host=$('backgroundList'); if(!host) return;
  host.textContent='';
  var p=document.createElement('p'); p.className='hint empty-hint';
  p.textContent=t('暂无后台任务。可以让助手在后台运行长时间程序。');
  host.appendChild(p);
}
function rebuildBackgroundBody(el,jobs){
  el.textContent='';
  var blocked=backgroundBlocked(state.status);
  var active=jobs.filter(backgroundRunning).length;
  var hint=document.createElement('p'); hint.className='hint';
  hint.textContent=(active?t('{count} 个后台任务正在运行或排队。',{count:active}):t('后台任务已结束。'))+
    t('你可以同时发送新消息或在前台运行另一段代码；结果会分别保留。');
  el.appendChild(hint);
  if(blocked){
    var wait=document.createElement('p'); wait.className='hint';
    wait.textContent=t('有已完成后台结果，但请先处理待执行代码/Skill 或回答问题，之后才能继续结果。');
    el.appendChild(wait);
  }
  jobs.forEach(function(bg){el.appendChild(backgroundJobEl(bg));});
  if(active>1){
    var all=document.createElement('div'); all.className='actions';
    var stopAll=document.createElement('button'); stopAll.type='button'; stopAll.className='ghost';
    stopAll.textContent=t('停止全部后台程序');
    stopAll.onclick=function(){stopBackground(null,false);};
    all.appendChild(stopAll);
    var stopDiscardAll=document.createElement('button'); stopDiscardAll.type='button'; stopDiscardAll.className='danger';
    stopDiscardAll.textContent=t('停止并丢弃全部');
    stopDiscardAll.onclick=function(){stopBackground(null,true);};
    all.appendChild(stopDiscardAll);
    el.appendChild(all);
  }
}
function renderBackgroundCard(jobs){
  var host=$('backgroundList'); if(!host) return;
  var key=jobs.map(function(bg){
    return bg.id+':'+bg.phase+':'+(bg.stop_requested?'s':'')+':'+
      (bg.discard_on_finish?'d':'')+':'+(bg.result?bg.result.elapsed_ms:0)+':'+
      (bg.note||'')+':'+(bg.error||'');
  }).join('|');
  if(state.backgroundKey!==key||!state.backgroundEl||!host.contains(state.backgroundEl)){
    if(state.backgroundEl) state.backgroundEl.remove();
    host.textContent='';
    var el=document.createElement('div'); el.className='background-card';
    state.backgroundKey=key; state.backgroundEl=el;
    host.appendChild(el); rebuildBackgroundBody(el,jobs); return;
  }
  jobs.forEach(function(bg){
    var row=state.backgroundEl.querySelector('[data-job-id="'+bg.id+'"]');
    if(!row) return;
    var span=row.querySelector('.bg-elapsed');
    if(span) span.textContent=Math.round((bg.elapsed_ms||0)/1000);
  });
}
function syncBackground(status){
  var jobs=backgroundJobs(status);
  if(!jobs.length){
    stopBackgroundPoll();
    if(state.backgroundEl){state.backgroundEl.remove();state.backgroundEl=null;state.backgroundKey=null;}
    backgroundEmptyHint();
    return;
  }
  renderBackgroundCard(jobs);
  var active=jobs.filter(backgroundRunning).length;
  if(active){
    if(!state.backgroundTimer) state.backgroundTimer=setTimeout(pollBackground,1200);
  }
  var blocked=backgroundBlocked(status);
  if(blocked){
    if(!state.backgroundTimer) state.backgroundTimer=setTimeout(pollBackground,2000);
    return;
  }
  var turnBusy=status.turn_busy===undefined?!!status.busy:!!status.turn_busy;
  if(turnBusy){
    if(!state.backgroundTimer) state.backgroundTimer=setTimeout(pollBackground,1500);
    return;
  }
  if(!active) stopBackgroundPoll();
  /* AUTO-mode ready jobs are continued by the device main thread. The
     browser must not auto-continue them: manual mode and auto_feedback=false
     keep the explicit continue/discard controls. */
}

/* ---------- scheduled tasks ---------- */
function scheduleHumanSeconds(value){
  value=parseInt(value,10)||0;
  if(value>=86400&&value%86400===0) return t('{count} 天',{count:value/86400});
  if(value>=3600&&value%3600===0) return t('{count} 小时',{count:value/3600});
  if(value>=60&&value%60===0) return t('{count} 分钟',{count:value/60});
  return t('{count} 秒',{count:value});
}
function scheduleWhenLabel(task){
  if(task.when==='once') return task.at_text?t('一次 · {time}',{time:task.at_text}):t('一次 · 延迟 {delay}',{delay:scheduleHumanSeconds(task.delay_s)});
  if(task.when==='interval') return t('每 {interval} 重复',{interval:scheduleHumanSeconds(task.every_s)});
  return t('每天 {time}',{time:task.at_text});
}
function scheduleStateLabel(task){
  if(task.running) return t('执行中');
  if(!task.enabled){return (task.when==='once'&&task.last_status==='ok')?t('已完成'):t('已停用');}
  if(task.last_status==='error') return t('上次失败');
  return t('已启用');
}
function scheduleEmptyHint(){
  var host=$('scheduleList'); if(!host) return;
  host.textContent='';
  var p=document.createElement('p'); p.className='hint empty-hint';
  p.textContent=t('暂无定时任务。可以新建任务，也可以直接让助手“10 分钟后提醒我”。');
  host.appendChild(p);
}
function renderScheduleRow(task){
  var row=document.createElement('div');
  row.className='schedule-job'+(task.enabled?'':' disabled');
  row.setAttribute('data-schedule-id',String(task.id));
  var head=document.createElement('h4');
  head.appendChild(document.createTextNode('#'+task.id+' · '+(task.name||t('未命名'))+' '));
  var badge=document.createElement('span');
  badge.className='badge'+(task.enabled?'':' soft');
  badge.textContent=scheduleStateLabel(task);
  head.appendChild(badge); row.appendChild(head);
  var meta=document.createElement('div'); meta.className='schedule-meta';
  var lines=[];
  lines.push((task.type==='prompt'?t('提示词任务'):t('代码任务'))+' · '+scheduleWhenLabel(task));
  lines.push(t('下次: {time}',{time:task.next_local||'-'}));
  lines.push(t('上次: {time}{status} · 已运行 {count} 次',{
    time:task.last_local||t('从未'),
    status:task.last_status?(' · '+task.last_status):'',
    count:task.run_count||0}));
  meta.textContent=lines.join('\n'); row.appendChild(meta);
  if(task.preview){
    var preview=document.createElement('div'); preview.className='schedule-preview';
    preview.textContent=task.preview; row.appendChild(preview);
  }
  if(task.last_status==='error'&&task.last_error){
    var error=document.createElement('p'); error.className='hint';
    error.textContent=t('上次错误: {error}',{error:task.last_error.slice(0,240)}); row.appendChild(error);
  }
  var actions=document.createElement('div'); actions.className='actions';
  if(!task.running){
    var run=document.createElement('button'); run.type='button'; run.textContent=t('立即运行');
    run.onclick=function(){scheduleAction('run',task.id);}; actions.appendChild(run);
  }
  var toggle=document.createElement('button'); toggle.type='button'; toggle.className='ghost';
  toggle.textContent=task.enabled?t('停用'):t('启用');
  toggle.onclick=function(){scheduleAction(task.enabled?'disable':'enable',task.id);};
  actions.appendChild(toggle);
  var edit=document.createElement('button'); edit.type='button'; edit.className='ghost';
  edit.textContent=t('编辑'); edit.onclick=function(){editSchedule(task.id);};
  actions.appendChild(edit);
  var remove=document.createElement('button'); remove.type='button'; remove.className='danger';
  remove.textContent=t('删除'); remove.onclick=function(){scheduleAction('delete',task.id);};
  actions.appendChild(remove);
  row.appendChild(actions);
  return row;
}
function syncSchedules(status){
  var tasks=(status&&status.schedules)||[];
  var host=$('scheduleList'); if(!host) return;
  var key=tasks.map(function(task){
    return [task.id,task.enabled?'1':'0',task.running?'r':'',task.next_run,
      task.last_run,task.last_status,task.run_count,task.name,task.type,
      task.when,task.at_text,task.delay_s,task.every_s,task.last_error].join(':');
  }).join('|');
  if(state.scheduleKey===key) return;
  state.scheduleKey=key;
  host.textContent='';
  if(!tasks.length){scheduleEmptyHint();return;}
  tasks.forEach(function(task){host.appendChild(renderScheduleRow(task));});
}
function syncScheduleForm(){
  var type=$('scheduleType').value;
  show($('schedulePromptField'),type==='prompt');
  show($('scheduleSourceField'),type==='code');
  show($('scheduleTimeoutField'),type==='code');
  var when=$('scheduleWhen').value;
  show($('scheduleOnceFields'),when==='once');
  show($('scheduleIntervalField'),when==='interval');
  show($('scheduleDailyField'),when==='daily');
}
function resetScheduleForm(closeEditor){
  state.scheduleEditId=null;
  $('scheduleEditorSummary').textContent=t('新建定时任务');
  $('scheduleSaveBtn').textContent=t('创建任务');
  show($('scheduleCancelBtn'),false);
  $('scheduleName').value=''; $('schedulePrompt').value='';
  $('scheduleSource').value=''; $('scheduleTimeout').value='';
  $('scheduleDelay').value=''; $('scheduleAt').value='';
  $('scheduleEvery').value=''; $('scheduleDailyAt').value='';
  $('scheduleEnabled').checked=true;
  $('scheduleType').value='prompt'; $('scheduleWhen').value='once';
  syncScheduleForm();
  if(closeEditor) $('scheduleEditor').open=false;
}
function editSchedule(id){
  api('/api/schedules?id='+encodeURIComponent(id)).then(function(data){
    var task=(data.tasks||[])[0];
    if(!task){toast(t('任务不存在'));return;}
    state.scheduleEditId=task.id;
    $('scheduleEditor').open=true;
    $('scheduleEditorSummary').textContent=t('编辑定时任务 #{id}',{id:task.id});
    $('scheduleSaveBtn').textContent=t('保存修改');
    show($('scheduleCancelBtn'),true);
    $('scheduleName').value=task.name||'';
    $('scheduleType').value=task.type||'prompt';
    $('schedulePrompt').value=task.prompt||'';
    $('scheduleSource').value=task.source||'';
    $('scheduleTimeout').value=task.timeout_s==null?'':task.timeout_s;
    $('scheduleWhen').value=task.when||'once';
    $('scheduleDelay').value='';
    $('scheduleAt').value=(task.when==='once')?(task.next_input||task.at_text||''):'';
    $('scheduleEvery').value=task.every_s||'';
    $('scheduleDailyAt').value=task.when==='daily'?(task.at_text||''):'';
    $('scheduleEnabled').checked=task.enabled!==false;
    syncScheduleForm();
    try{$('scheduleEditor').scrollIntoView({behavior:'smooth',block:'start'});}catch(e){}
  }).catch(function(err){toast(err.message);});
}
function scheduleAction(action,id){
  if(action==='delete'&&!confirm(t('删除定时任务 #{id}？',{id:id}))) return;
  post('/api/schedules',{action:action,id:id}).then(function(data){
    toast(data.message||t('已提交'));refreshStatus().catch(function(){});
  }).catch(function(err){toast(err.message);});
}
function saveSchedule(){
  var type=$('scheduleType').value;
  var when=$('scheduleWhen').value;
  var body={action:state.scheduleEditId?'update':'create',name:$('scheduleName').value.trim(),type:type,when:when,enabled:$('scheduleEnabled').checked};
  if(state.scheduleEditId) body.id=state.scheduleEditId;
  if(type==='prompt'){
    body.prompt=$('schedulePrompt').value.trim();
    if(!body.prompt){toast(t('请输入提示词'));return;}
  } else {
    body.source=$('scheduleSource').value;
    if(!body.source.trim()){toast(t('请输入代码'));return;}
    var timeout=parseInt($('scheduleTimeout').value,10);
    body.timeout=isFinite(timeout)&&timeout>=0?timeout:null;
  }
  if(when==='once'){
    var at=$('scheduleAt').value.trim();
    var delay=parseInt($('scheduleDelay').value,10);
    if(at) body.at=at;
    else if(isFinite(delay)&&delay>0) body.delay_s=delay;
    else {toast(t('请填写延迟秒数或本地时间'));return;}
  } else if(when==='interval'){
    var every=parseInt($('scheduleEvery').value,10);
    if(!isFinite(every)||every<30){toast(t('重复间隔至少 30 秒'));return;}
    body.every_s=every;
  } else {
    var daily=$('scheduleDailyAt').value.trim();
    if(!daily){toast(t('请填写每天时间（HH:MM）'));return;}
    body.at=daily;
  }
  if(type==='code'){
    if(!confirm(t('代码任务会在后台自动执行并拥有完整设备权限。确定保存？'))) return;
    body.confirm=true;
  }
  post('/api/schedules',body).then(function(data){
    toast(data.message||t('已保存'));
    resetScheduleForm(true);refreshStatus().catch(function(){});
  }).catch(function(err){toast(err.message);});
}

/* ---------- skills ---------- */
function loadSkills(){
  return api('/api/skills').then(function(data){
    state.skills=data.skills||[];
    state.skillsLimit=data.limit;
    renderSkills(state.skills,data.limit);
    return data;
  }).catch(function(err){if(err.status===401)showLogin();throw err;});
}
function renderSkills(skills,limit){
  var host=$('skillsList'); if(!host) return;
  host.textContent='';
  setText($('skillsStatus'),skills.length?
    t('共 {count} 个 Skill{limit}',{count:skills.length,limit:limit?t('（上限 {limit}）',{limit:limit}):''}):t('暂无 Skill。'));
  if(!skills.length){
    var empty=document.createElement('p'); empty.className='hint';
    empty.textContent=t('模型可以通过 __skill 提案把常用流程保存为 Skill；也可以在串口使用 /skill-save。');
    host.appendChild(empty); return;
  }
  skills.forEach(function(skill){
    var row=document.createElement('div'); row.className='skill-job';
    var head=document.createElement('h3');
    head.appendChild(document.createTextNode(skill.name));
    var badge=document.createElement('span'); badge.className='badge soft';
    badge.textContent=t('{chars} 字符',{chars:skill.chars||0}); head.appendChild(badge);
    row.appendChild(head);
    var desc=document.createElement('p'); desc.className='hint';
    desc.textContent=skill.description||t('<无描述>'); row.appendChild(desc);
    var host2=document.createElement('div'); row.appendChild(host2);
    var view=document.createElement('button'); view.type='button'; view.className='ghost';
    view.textContent=t('查看 SKILL.md');
    view.onclick=function(){
      if(host2.childNodes.length){
        host2.hidden=!host2.hidden;
        view.textContent=host2.hidden?t('查看 SKILL.md'):t('收起');
        return;
      }
      view.disabled=true;
      api('/api/skills?name='+encodeURIComponent(skill.name)).then(function(data){
        host2.appendChild(collapsibleBlock(
          t('SKILL.md（{chars} 字符）',{chars:data.chars||0}),data.content||'',true));
        host2.hidden=false; view.disabled=false; view.textContent=t('收起');
      }).catch(function(err){
        view.disabled=false; toast(err.message);
      });
    };
    row.appendChild(view);
    host.appendChild(row);
  });
}

/* ---------- file manager ---------- */
function loadFiles(path){
  return api('/api/files?path='+encodeURIComponent(path||'/')).then(function(data){
    state.filePath=data.path||'/';
    state.fileParent=data.parent||'';
    state.files=data.entries||[];
    state.fileWritable=!!data.writable;
    state.fileTruncated=!!data.truncated;
    renderFiles(data);
    return data;
  }).catch(function(err){if(err.status===401)showLogin();throw err;});
}
function renderFileHint(){
  setText($('fileHint'),(state.fileWritable?
    t('当前目录可写。'):t('当前目录只读，只能查看或下载系统文件。'))+
    (state.fileTruncated?t(' 目录项过多，仅显示前 200 项。'):''));
}
function renderFileList(){
  var host=$('fileList'); host.textContent='';
  if(!state.files.length){
    var empty=document.createElement('p'); empty.className='hint';
    empty.textContent=t('目录为空。'); host.appendChild(empty);
  }
  state.files.forEach(function(entry){host.appendChild(fileRow(entry));});
}
function renderFiles(data){
  setText($('filePath'),data.path||'/');
  $('fileUpBtn').disabled=!data.parent;
  $('fileMkdirBtn').disabled=!data.writable;
  $('fileNewBtn').disabled=!data.writable;
  $('fileUploadBtn').disabled=!data.writable;
  renderFileHint();
  renderFileList();
  state.fileEditorPath=null; show($('fileEditor'),false);
}
function fileRow(entry){
  var row=document.createElement('div'); row.className='file-row';
  var name=document.createElement('button'); name.type='button';
  name.className='file-name'; name.textContent=entry.name;
  if(entry.sensitive){
    name.onclick=function(){toast(t('敏感文件不可通过网页读取或下载'));};
  } else {
    name.onclick=function(){
      if(entry.kind==='dir'){loadFiles(entry.path).catch(function(e){toast(e.message);});}
      else {openFile(entry.path);}
    };
  }
  row.appendChild(name);
  var meta=document.createElement('span'); meta.className='file-meta';
  meta.textContent=(entry.kind==='dir'?t('目录'):formatBytes(entry.size));
  row.appendChild(meta);
  if(entry.sensitive){
    var sensitive=document.createElement('span'); sensitive.className='badge warn';
    sensitive.textContent=t('敏感'); row.appendChild(sensitive);
  } else if(entry.protected){
    var locked=document.createElement('span'); locked.className='badge soft';
    locked.textContent=t('系统'); row.appendChild(locked);
  }
  var actions=document.createElement('div'); actions.className='file-actions';
  if(entry.kind==='file'&&!entry.sensitive){
    var download=document.createElement('button'); download.type='button'; download.className='ghost';
    download.textContent=t('下载');
    download.onclick=function(){window.location.href='/api/files/download?path='+encodeURIComponent(entry.path);};
    actions.appendChild(download);
  }
  if(entry.kind==='file'&&!entry.sensitive){
    var edit=document.createElement('button'); edit.type='button'; edit.className='ghost';
    edit.textContent=entry.editable?t('编辑'):t('查看');
    edit.onclick=function(){openFile(entry.path);};
    actions.appendChild(edit);
  }
  if(entry.writable){
    var rename=document.createElement('button'); rename.type='button'; rename.className='ghost';
    rename.textContent=t('重命名'); rename.onclick=function(){renameFile(entry);};
    actions.appendChild(rename);
    var remove=document.createElement('button'); remove.type='button'; remove.className='danger';
    remove.textContent=t('删除'); remove.onclick=function(){deleteFile(entry);};
    actions.appendChild(remove);
  }
  if(actions.childNodes.length) row.appendChild(actions);
  return row;
}
function openFile(path){
  return api('/api/files/read?path='+encodeURIComponent(path)).then(function(data){
    state.fileEditorPath=data.path;
    setText($('fileEditorPath'),data.path);
    var editor=$('fileEditorText');
    editor.value=data.text||'';
    editor.readOnly=!data.editable;
    $('fileSaveBtn').disabled=!data.editable;
    $('fileSaveBtn').hidden=!data.editable;
    setText($('fileEditorHint'),
      t('{chars} 字符',{chars:data.chars})+(data.truncated?t(' · 仅显示前 {limit} 字符',{limit:data.limit||131072}):'')+
      (data.editable?'':t(' · 只读')));
    show($('fileEditor'),true);
    try{$('fileEditor').scrollIntoView({behavior:'smooth',block:'start'});}catch(e){}
    return data;
  }).catch(function(err){toast(err.message);throw err;});
}
function saveFile(){
  var path=state.fileEditorPath;
  if(!path) return;
  post('/api/files/write',{path:path,content:$('fileEditorText').value}).then(function(){
    toast(t('文件已保存'));loadFiles(state.filePath).catch(function(e){toast(e.message);});
  }).catch(function(err){toast(err.message);});
}
function uploadFile(name,text,overwrite){
  var path=(state.filePath==='/'?'':state.filePath)+'/'+name;
  path=path.replace(/\/+/g,'/');
  return post('/api/files/upload',{
    path:path,content:text,overwrite:!!overwrite
  }).then(function(data){
    toast(t('已上传 {path}',{path:data.path}));
    return loadFiles(state.filePath);
  });
}
function readUpload(file){
  return new Promise(function(resolve,reject){
    var reader=new FileReader();
    reader.onerror=function(){reject(new Error(t('读取文件失败')));};
    reader.onload=function(){
      var text=String(reader.result||'');
      if(text.indexOf('\u0000')>=0) reject(new Error(t('仅支持 UTF-8 文本文件')));
      else resolve(text);
    };
    reader.readAsText(file);
  });
}
function chosenUpload(){
  var input=$('fileUploadInput');
  var file=input.files&&input.files[0];
  if(!file) return;
  var name=file.name;
  var exists=state.files.some(function(entry){return entry.name===name;});
  var overwrite=exists;
  if(exists&&!confirm(t('同名文件已存在，覆盖 {name}？',{name:name}))){input.value='';return;}
  readUpload(file).then(function(text){
    return uploadFile(name,text,overwrite);
  }).then(function(){input.value='';}).catch(function(err){
    input.value='';toast(err.message);
  });
}
function newTextFile(){
  if(!state.fileWritable) return;
  var name=prompt(t('新文件名（字母、数字、点、下划线、连字符）'));
  if(!name) return;
  var exists=state.files.some(function(entry){return entry.name===name;});
  if(exists){toast(t('同名文件已存在'));return;}
  uploadFile(name,'',false).then(function(){
    openFile((state.filePath==='/'?'':state.filePath)+'/'+name).catch(function(){});
  }).catch(function(err){toast(err.message);});
}
function newFolder(){
  if(!state.fileWritable) return;
  var name=prompt(t('新文件夹名（字母、数字、点、下划线、连字符）'));
  if(!name) return;
  var path=(state.filePath==='/'?'':state.filePath)+'/'+name;
  post('/api/files/mkdir',{path:path.replace(/\/+/g,'/')}).then(function(){
    toast(t('已创建文件夹'));loadFiles(state.filePath).catch(function(e){toast(e.message);});
  }).catch(function(err){toast(err.message);});
}
function renameFile(entry){
  var name=prompt(t('新名称'),entry.name);
  if(!name||name===entry.name) return;
  post('/api/files/rename',{path:entry.path,name:name}).then(function(data){
    toast(t('已重命名'));loadFiles(state.filePath).catch(function(e){toast(e.message);});
    if(state.fileEditorPath===entry.path) show($('fileEditor'),false);
  }).catch(function(err){toast(err.message);});
}
function deleteFile(entry){
  if(!confirm(t('删除 {kind} {path}？',{kind:entry.kind==='dir'?t('目录'):t('文件'),path:entry.path}))) return;
  post('/api/files/delete',{path:entry.path}).then(function(){
    toast(t('已删除'));
    if(state.fileEditorPath===entry.path){state.fileEditorPath=null;show($('fileEditor'),false);}
    loadFiles(state.filePath).catch(function(e){toast(e.message);});
  }).catch(function(err){toast(err.message);});
}

/* ---------- settings ---------- */
function ensureSettings(section){
  showSettingsPanel(section);
  if(!state.settingsLoaded){
    state.settingsLoaded=true;
    loadConfig().then(function(){return loadMcp();}).catch(function(e){
      state.settingsLoaded=false;
      toast(e.message);
    });
  } else if(section==='mcp'){
    loadMcp().catch(function(){});
  }
}
function searchProviderLabel(name){
  var labels={deepseek:'DeepSeek 模型内置搜索',anthropic:'Anthropic 内置 web_search',openai:'OpenAI Responses web_search',bing:'Bing 免 Key'};
  return t(labels[name]||name||'-');
}
function renderConfigHints(cfg){
  if(!cfg) return;
  $('cfgWifiPassword').placeholder=cfg.wifi_password_set?t('已设置；留空保留；勾选清除'):t('未设置');
  $('cfgApiKey').placeholder=cfg.api_key_set?t('已设置；留空保留；勾选清除'):t('未设置');
  if(cfg.ca_present){
    setText($('caStatus'),t('已安装 CA：{file}。不想自定义时保持原样即可；全量公共 CA 已部署时无需替换。',{file:cfg.ca_file||'/ca.pem'}));
  } else {
    setText($('caStatus'),t('未检测到 CA 文件：{file}。使用公共 HTTPS 前请部署全量 bundle 或在下方上传对应根证书。',{file:cfg.ca_file||'/ca.pem'}));
  }
  setText($('searchEffective'),t('当前实际使用：{provider}{fallback}',{
    provider:searchProviderLabel(cfg.search_provider_effective||cfg.search_provider||'auto'),
    fallback:cfg.search_provider_fallback?t('（失败时自动回退到 Bing）'):''}));
  setText($('netStatus'),t('模式 {mode} · STA {sta} · AP {ap}',{
    mode:cfg.mode||'',sta:cfg.sta_ip||'-',
    ap:cfg.ap_active?(cfg.ap_ssid||'on'):'off'}));
  setText($('securityStatus'),t('管理密码: {web} · AP 密码: {ap}',{
    web:cfg.web_password_set?t('已设置'):t('未设置'),
    ap:cfg.ap_password_set?t('已设置'):t('未设置')}));
}
function renderMcpStatus(mcp){
  if(!mcp) return;
  var errors=mcp.errors||{}; var names=Object.keys(errors);
  var text=t('已加载工具: {count} 个',{count:mcp.tools||0});
  if(names.length){text+=t('；错误: {errors}',{errors:names.map(function(n){return n+': '+errors[n];}).join('; ')});}
  if(!mcp.enabled){text=t('MCP 已关闭');}
  setText($('mcpStatus'),text);
}
function loadConfig(){
  return api('/api/config').then(function(cfg){
    state.config=cfg;
    $('cfgSsid').value=cfg.wifi_ssid||'';
    $('cfgWifiPassword').value=''; $('cfgWifiClear').checked=false;
    $('cfgProvider').value=cfg.api_provider||'openai';
    $('cfgBaseUrl').value=cfg.base_url||'';
    $('cfgModel').value=cfg.model||'';
    $('cfgApiKey').value=''; $('cfgApiClear').checked=false;
    $('cfgTls').checked=!!cfg.tls_verify;
    $('cfgCaFile').value=cfg.ca_file||'/ca.pem';
    if(cfg.ca_present){$('caAdvanced').open=false;}
    else {$('caAdvanced').open=true;}
    renderConfigHints(cfg);
    syncBehaviorControls(!!cfg.auto_run,cfg.thinking_level||'high');
    $('cfgShowThinking').checked=!!cfg.show_thinking;
    $('cfgAutoFeedback').checked=!!cfg.auto_feedback;
    $('cfgBackground').checked=cfg.background_execution!==false;
    $('cfgBackgroundMax').value=cfg.background_max_jobs||4;
    $('cfgMaxTurns').value=cfg.max_turns||64;
    $('cfgMaxToolCalls').value=cfg.max_tool_calls||128;
    $('cfgContextTokens').value=cfg.context_tokens||200000;
    $('cfgAutoCompactTokens').value=cfg.auto_compact_tokens||150000;
    $('cfgAutoCompact').checked=cfg.auto_compact!==false;
    $('cfgNtpServer').value=cfg.ntp_server||'pool.ntp.org';
    $('cfgTimezoneOffset').value=cfg.timezone_offset_minutes==null?480:cfg.timezone_offset_minutes;
    $('cfgNtpIntervalHours').value=Math.round((cfg.ntp_sync_interval_s==null?21600:cfg.ntp_sync_interval_s)/3600*100)/100;
    $('cfgPersistConversation').checked=cfg.persist_conversation!==false;
    $('cfgSearchEnabled').checked=cfg.search_enabled!==false;
    $('cfgSearchProvider').value=cfg.search_provider||'auto';
    $('cfgHttpToolEnabled').checked=cfg.http_tool_enabled!==false;
    $('cfgHttpAllowPlain').checked=!!cfg.http_tool_allow_http;
    $('cfgTtsEnabled').checked=!!cfg.tts_enabled;
    $('cfgTtsUrl').value=cfg.tts_url||'';
    $('cfgTtsApiKey').value=''; $('cfgTtsApiKeyClear').checked=false;
    $('cfgTtsApiKey').placeholder=cfg.tts_api_key_set?t('已设置；留空保留；勾选清除'):t('未设置');
    $('cfgTtsVoice').value=cfg.tts_voice_id||'stella';
    $('cfgTtsFilterMarkdown').checked=cfg.tts_filter_markdown!==false;
    $('cfgTtsNormalizeText').checked=cfg.tts_normalize_text!==false;
    $('cfgTtsTimeout').value=cfg.tts_timeout_s||120;
    $('cfgTtsMaxChars').value=cfg.tts_max_chars||300;
    $('cfgTtsMaxDuration').value=cfg.tts_max_duration_s||120;
    $('cfgTtsVolume').value=cfg.tts_volume==null?80:cfg.tts_volume;
    $('cfgI2sBclk').value=cfg.i2s_bclk_pin==null?-1:cfg.i2s_bclk_pin;
    $('cfgI2sLrc').value=cfg.i2s_lrc_pin==null?-1:cfg.i2s_lrc_pin;
    $('cfgI2sDout').value=cfg.i2s_dout_pin==null?-1:cfg.i2s_dout_pin;
    $('cfgI2sGain').value=cfg.i2s_gain_pin==null?-1:cfg.i2s_gain_pin;
    $('cfgI2sSd').value=cfg.i2s_sd_pin==null?-1:cfg.i2s_sd_pin;
    $('cfgI2sGainMode').value=cfg.i2s_gain_mode||'high';
    $('cfgI2sSdActiveLow').checked=!!cfg.i2s_sd_active_low;
    return cfg;
  }).catch(function(err){if(err.status===401)showLogin();throw err;});
}
function loadMcp(){
  return api('/api/mcp').then(function(mcp){
    state.mcp=mcp;
    $('cfgMcpEnabled').checked=!!mcp.enabled;
    var servers=(mcp.servers||[]).map(function(s){
      return {name:s.name,url:s.url,enabled:s.enabled,auto:s.auto,
        timeout_s:s.timeout_s,protocol:s.protocol};
    });
    $('cfgMcpServers').value=JSON.stringify(servers,null,2);
    renderMcpStatus(mcp);
    return mcp;
  }).catch(function(err){
    setText($('mcpStatus'),t('MCP 状态不可用: {error}',{error:err.message}));throw err;
  });
}
function saveConfig(fields){
  return post('/api/config',fields).then(function(result){
    toast(result.relogin_required
      ? t('密码已修改，请重新登录')
      : (result.deferred?t('已暂存，将在当前回合结束后生效'):t('已保存')));
    if(result.relogin_required){showLogin();return result;}
    return refreshStatus().then(loadConfig);
  }).catch(function(err){toast(err.message);throw err;});
}

/* ---------- auth and boot ---------- */
function resetNoteText(setup){
  var info=(setup&&setup.last_reset)||{};
  var name=info.name||'';
  if(name==='WDT_RESET') return t('设备上次因看门狗复位（WDT_RESET），网页会话只保存在内存中，所以需要重新登录。常见原因是生成代码长时间阻塞、没有调用 __harness_check()，或长任务超过 watchdog_ms。');
  if(name==='BROWNOUT_RESET') return t('设备上次因供电不足复位（BROWNOUT_RESET）。请检查 USB/电源、背光和外设负载。');
  if(name==='PWRON_RESET'||name==='HARD_RESET') return '';
  if(name) return t('上次复位原因: {cause} ({code})。',{cause:name,code:info.code==null?'?':info.code});
  return (setup&&setup.reset_note)||'';
}
function renderLoginNote(){
  var note=resetNoteText(state.setupInfo);
  var el=$('loginNotice');
  if(note){setText(el,note);show(el,true);}
  else show(el,false);
}
function showLogin(){
  state.authed=false; state.historyLoaded=false; state.liveUserEl=null;
  state.sidebarOpen=false; syncSidebar(); stopBackgroundPoll();
  show($('loginView'),true); show($('setupView'),false);
  show($('mainView'),false); show($('loginNotice'),false);
  show($('authLangBtn'),true);
  renderLoginNote();
}
function showSetup(setup){
  state.setup=setup;state.authed=false;state.historyLoaded=false;
  state.sidebarOpen=false;syncSidebar();stopBackgroundPoll();
  show($('setupView'),true);show($('loginView'),false);show($('mainView'),false);
  show($('authLangBtn'),true);
  if(setup){
    var port=setup.port||80;
    setText($('setupHint'),t('请连接设备 AP{ssid}，然后打开 http://{ip}{port}/ 完成设置。',{
      ssid:setup.ap_ssid?' '+setup.ap_ssid:'',
      ip:setup.ap_ip||'192.168.4.1',
      port:port===80?'':':'+port}));
  }
}
function showApp(){
  state.authed=true;
  show($('mainView'),true);show($('loginView'),false);
  show($('setupView'),false);show($('loginNotice'),false);
  show($('authLangBtn'),false);
  syncSidebar();
}
function relocalize(){
  // Re-render everything that is generated in JavaScript so the whole page
  // follows the selected language without losing in-flight streams.
  syncLangButtons();
  if(!state.authed){
    if(!$('loginView').hidden) renderLoginNote();
    else if(state.setup&&!$('setupView').hidden) showSetup(state.setup);
    return;
  }
  updateScreenTitle();
  state.backgroundKey=null; state.backgroundEl=null; state.scheduleKey=null;
  if(state.status) renderStatus(state.status);
  if(state.screen==='skills'&&state.skills) renderSkills(state.skills,state.skillsLimit);
  else if(state.screen==='files'){renderFileHint();renderFileList();}
  else if(state.screen==='settings'){
    renderConfigHints(state.config);renderMcpStatus(state.mcp);
  }
  if(state.historyLoaded&&!state.streaming) refreshHistory().catch(function(){});
  else if(state.streaming) state.relangPending=true;
}
function boot(){
  try{state.sidebarCollapsed=localStorage.getItem('harness-sidebar-collapsed')==='1';}catch(e){}
  applyI18n();
  syncSidebar();
  return api('/api/setup').then(function(setup){
    state.setupInfo=setup;
    if(setup.setup_required){showSetup(setup);return;}
    return refreshStatus().then(function(){
      showApp();showScreen('chat');return refreshHistory();
    }).catch(function(){showLogin();});
  }).catch(function(){showLogin();});
}

/* ---------- event wiring ---------- */
document.addEventListener('DOMContentLoaded',function(){
  $('loginForm').onsubmit=function(e){
    e.preventDefault();setText($('loginError'),'');
    post('/api/login',{password:$('loginPassword').value}).then(function(){
      showApp();showScreen('chat');return refreshStatus();
    }).then(function(){return refreshHistory();}).catch(function(err){
      setText($('loginError'),err.message);show($('loginError'),true);
    });
  };
  $('setupForm').onsubmit=function(e){
    e.preventDefault();setText($('setupError'),'');
    var password=$('setupPassword').value, confirmValue=$('setupConfirm').value;
    if(password!==confirmValue){setText($('setupError'),t('两次密码不一致'));show($('setupError'),true);return;}
    var body={password:password,confirm:confirmValue,wifi_ssid:$('setupSsid').value,
      wifi_password:$('setupWifiPassword').value,api_provider:$('setupProvider').value,
      base_url:$('setupBaseUrl').value,model:$('setupModel').value,api_key:$('setupApiKey').value};
    post('/api/setup',body).then(function(){
      showApp();showScreen('chat');return refreshStatus();
    }).then(function(){return refreshHistory();}).catch(function(err){
      setText($('setupError'),err.message);show($('setupError'),true);
    });
  };
  $('chatForm').onsubmit=sendChat;
  $('chatInput').addEventListener('keydown',function(e){
    if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendChat();}
  });
  $('sendBtn').onclick=sendChat;
  $('stopBtn').onclick=stopStream;
  $('chatThinking').onchange=function(){changeThinking(this.value);};
  $('chatAuto').onchange=function(){changeAuto(this.checked);};
  $('refreshBtn').onclick=refreshCurrentScreen;
  $('sidebarToggleBtn').onclick=toggleSidebar;
  $('sidebarCloseBtn').onclick=toggleSidebar;
  $('sidebarBackdrop').onclick=closeSidebar;
  $('logoutBtn').onclick=function(){post('/api/logout',{}).then(function(){showLogin();});};
  $('langBtn').onclick=function(){setLang(LANG==='zh'?'en':'zh');};
  $('authLangBtn').onclick=function(){setLang(LANG==='zh'?'en':'zh');};
  var navItems=document.querySelectorAll('.nav-item');
  for(var i=0;i<navItems.length;i++){
    navItems[i].onclick=function(){
      var nav=this.getAttribute('data-nav');
      if(!nav) return;
      if(nav.indexOf('settings-')===0) showScreen('settings',nav.slice(9));
      else showScreen(nav);
    };
  }
  var groupToggles=document.querySelectorAll('[data-group-toggle]');
  for(var g=0;g<groupToggles.length;g++){
    groupToggles[g].onclick=function(){
      openGroup(this.getAttribute('data-group-toggle'));
    };
  }
  window.addEventListener('resize',function(){syncSidebar();syncComposerHeight();});
  function switchProviderBase(selectId,baseId){
    var base=$(baseId).value.replace(/\/+$/,'');
    var known=['https://api.openai.com/v1','https://api.openai.com','https://api.anthropic.com','https://api.deepseek.com','https://api.deepseek.com/v1'];
    if(known.indexOf(base)>=0){
      $(baseId).value=$(selectId).value==='anthropic'?'https://api.anthropic.com':'https://api.openai.com/v1';
    }
  }
  $('setupProvider').onchange=function(){switchProviderBase('setupProvider','setupBaseUrl');};
  $('cfgProvider').onchange=function(){switchProviderBase('cfgProvider','cfgBaseUrl');};
  $('wifiSaveBtn').onclick=function(){
    var body={ssid:$('cfgSsid').value,password:$('cfgWifiClear').checked?'-':$('cfgWifiPassword').value};
    post('/api/wifi/connect',body).then(function(result){
      toast(result.connecting?t('正在连接，若断线请连接设备 AP'):t('已提交'));refreshStatus().catch(function(){});
    }).catch(function(e){toast(e.message);});
  };
  $('modelSaveBtn').onclick=function(){
    var body={api_provider:$('cfgProvider').value,base_url:$('cfgBaseUrl').value,
      model:$('cfgModel').value,tls_verify:$('cfgTls').checked,ca_file:$('cfgCaFile').value};
    if($('cfgApiClear').checked) body.api_key_clear=true;
    else if($('cfgApiKey').value) body.api_key=$('cfgApiKey').value;
    saveConfig(body);
  };
  $('ttsSaveBtn').onclick=function(){
    var valid=true;
    function numberField(id,allowBlank){
      var raw=$(id).value.trim();
      if(allowBlank&&raw==='') return -1;
      if(!/^-?[0-9]+$/.test(raw)){
        valid=false;
        return 0;
      }
      var parsed=parseInt(raw,10);
      if(!isFinite(parsed)){valid=false;return 0;}
      return parsed;
    }
    var body={
      tts_enabled:$('cfgTtsEnabled').checked,
      tts_url:$('cfgTtsUrl').value,
      tts_voice_id:$('cfgTtsVoice').value,
      tts_filter_markdown:$('cfgTtsFilterMarkdown').checked,
      tts_normalize_text:$('cfgTtsNormalizeText').checked,
      tts_timeout_s:numberField('cfgTtsTimeout'),
      tts_max_chars:numberField('cfgTtsMaxChars'),
      tts_max_duration_s:numberField('cfgTtsMaxDuration'),
      tts_volume:numberField('cfgTtsVolume'),
      i2s_bclk_pin:numberField('cfgI2sBclk',true),
      i2s_lrc_pin:numberField('cfgI2sLrc',true),
      i2s_dout_pin:numberField('cfgI2sDout',true),
      i2s_gain_pin:numberField('cfgI2sGain',true),
      i2s_sd_pin:numberField('cfgI2sSd',true),
      i2s_gain_mode:$('cfgI2sGainMode').value,
      i2s_sd_active_low:$('cfgI2sSdActiveLow').checked
    };
    if(!valid){toast(t('请输入有效的整数'));return;}
    if($('cfgTtsApiKeyClear').checked) body.tts_api_key_clear=true;
    else if($('cfgTtsApiKey').value) body.tts_api_key=$('cfgTtsApiKey').value;
    saveConfig(body).catch(function(){});
  };
  $('caSaveBtn').onclick=function(){
    post('/api/config/ca',{pem:$('cfgCaPem').value}).then(function(){toast(t('CA 已保存'));}).catch(function(e){toast(e.message);});
  };
  $('mcpSaveBtn').onclick=function(){
    var raw=$('cfgMcpServers').value.trim(); var servers=[];
    if(raw){try{servers=JSON.parse(raw);}catch(e){toast(t('MCP JSON 无效'));return;}}
    if(!Array.isArray(servers)){toast(t('MCP 配置必须是数组'));return;}
    var auto=servers.some(function(s){return s&&s.auto;});
    if(auto&&!confirm(t('MCP auto 模式会无确认执行远程工具，继续？'))) return;
    post('/api/config',{mcp_enabled:$('cfgMcpEnabled').checked}).then(function(){
      return post('/api/mcp',{servers:servers,confirm:auto});
    }).then(function(){
      toast(t('MCP 已保存，正在刷新工具'));return post('/api/mcp/refresh',{});
    }).then(function(){toast(t('MCP 工具已刷新'));return loadMcp();})
      .catch(function(e){toast(e.message);});
  };
  $('mcpRefreshBtn').onclick=function(){
    post('/api/mcp/refresh',{}).then(function(result){
      toast(t('MCP 工具已刷新: {count}',{count:result.tools||0}));return loadMcp();
    }).catch(function(e){toast(e.message);});
  };
  $('searchSaveBtn').onclick=function(){
    saveConfig({
      search_enabled:$('cfgSearchEnabled').checked,
      search_provider:$('cfgSearchProvider').value,
      http_tool_enabled:$('cfgHttpToolEnabled').checked,
      http_tool_allow_http:$('cfgHttpAllowPlain').checked
    }).then(function(){toast(t('搜索设置已保存'));}).catch(function(){});
  };
  $('behaviorSaveBtn').onclick=function(){
    var cfg=state.config||{};
    var currentAuto=(state.status&&state.status.auto)||{};
    var run=typeof cfg.auto_run==='boolean'?cfg.auto_run:!!currentAuto.run;
    var ntpHours=parseFloat($('cfgNtpIntervalHours').value);
    if(!isFinite(ntpHours)||ntpHours<0||ntpHours>24){toast(t('自动校时间隔需为 0-24 小时'));return;}
    var tzOffset=parseInt($('cfgTimezoneOffset').value,10);
    if(!isFinite(tzOffset)||tzOffset< -720||tzOffset>840){toast(t('时区偏移需为 -720 到 840 分钟'));return;}
    var toolCalls=parseInt($('cfgMaxToolCalls').value,10);
    if(!isFinite(toolCalls)||toolCalls<1||toolCalls>128){toast(t('工具调用上限需为 1-128'));return;}
    var contextTokens=parseInt($('cfgContextTokens').value,10);
    if(!isFinite(contextTokens)||contextTokens<1024||contextTokens>2000000){toast(t('上下文长度需为 1024-2000000'));return;}
    var compactTokens=parseInt($('cfgAutoCompactTokens').value,10);
    if(!isFinite(compactTokens)||compactTokens<1024||compactTokens>=contextTokens){toast(t('自动压缩阈值需不小于 1024 且小于上下文长度'));return;}
    post('/api/config',{
      show_thinking:$('cfgShowThinking').checked,
      background_execution:$('cfgBackground').checked,
      background_max_jobs:parseInt($('cfgBackgroundMax').value,10)||4,
      max_turns:parseInt($('cfgMaxTurns').value,10)||64,
      max_tool_calls:parseInt($('cfgMaxToolCalls').value,10)||128,
      context_tokens:contextTokens,
      auto_compact_tokens:compactTokens,
      auto_compact:$('cfgAutoCompact').checked,
      persist_conversation:$('cfgPersistConversation').checked,
      ntp_server:$('cfgNtpServer').value.trim(),
      timezone_offset_minutes:tzOffset,
      ntp_sync_interval_s:Math.round(ntpHours*3600)
    }).then(function(){
      return post('/api/auto',{auto_run:run,auto_feedback:$('cfgAutoFeedback').checked,confirm:true});
    }).then(function(){toast(t('行为与时间设置已保存'));return refreshStatus();})
      .catch(function(e){toast(e.message);});
  };
  $('passwordSaveBtn').onclick=function(){
    if(!$('cfgNewPassword').value){toast(t('请输入新管理密码'));return;}
    var body={web_password:$('cfgNewPassword').value,
      current_password:$('cfgCurrentPassword').value,
      confirm_password:$('cfgNewPassword2').value};
    saveConfig(body).then(function(){
      $('cfgCurrentPassword').value='';$('cfgNewPassword').value='';$('cfgNewPassword2').value='';
    }).catch(function(){});
  };
  $('apPasswordBtn').onclick=function(){
    var value=$('cfgApPassword').value;
    if(value.length<8||value.length>63){toast(t('AP 密码需为 8-63 位'));return;}
    saveConfig({ap_password:value}).then(function(){$('cfgApPassword').value='';}).catch(function(){});
  };
  $('clearBtn').onclick=function(){
    if(confirm(t('清空当前对话历史？'))){
      post('/api/command',{line:'/clear'}).then(function(){
        refreshHistory();refreshStatus();
      }).catch(function(e){toast(e.message);});
    }
  };
  $('compactBtn').onclick=function(){compactContext();};
  $('historyBtn').onclick=function(){refreshHistory().catch(function(e){toast(e.message);});};
  $('factoryResetBtn').onclick=function(){
    if(!$('factoryConfirm').checked){toast(t('请先勾选确认删除所有用户数据'));return;}
    var password=$('factoryPassword').value;
    if(!password){toast(t('请输入当前管理密码'));return;}
    if(!confirm(t('恢复出厂设置会删除所有用户数据并重启设备，且不可撤销。确定继续？'))) return;
    post('/api/factory-reset',{confirm:true,password:password}).then(function(data){
      $('factoryPassword').value='';$('factoryConfirm').checked=false;
      toast(t('已删除 {count} 项用户数据，设备正在重启',{count:(data.deleted||[]).length}));
      setTimeout(function(){
        showLogin();
        setText($('loginError'),t('恢复出厂设置已完成。请连接设备 AP（ESP32-Harness-XXXX）后打开 http://192.168.4.1/ 重新设置。'));
        show($('loginError'),true);
      },1500);
    }).catch(function(e){toast(e.message);});
  };
  $('testWifiBtn').onclick=function(){
    post('/api/test',{kind:'wifi'}).then(function(data){toast(data.ok?t('Wi-Fi 正常'):t('Wi-Fi 异常'));}).catch(function(e){toast(e.message);});
  };
  $('testApiBtn').onclick=function(){
    post('/api/test',{kind:'api'}).then(function(data){toast(data.ok?t('API 正常'):t('API 异常'));}).catch(function(e){toast(e.message);});
  };
  $('scheduleType').onchange=syncScheduleForm;
  $('scheduleWhen').onchange=syncScheduleForm;
  $('backgroundClearBtn').onclick=function(){
    if(!confirm(t('丢弃所有已完成的后台结果？正在运行或排队的任务不受影响。')))return;
    post('/api/background/discard',{all:true}).then(function(res){
      toast(t('已丢弃 {count} 个结果',{count:(res&&res.discarded)||0}));
      refreshStatus();
    }).catch(function(e){toast(e.message);});
  };
  $('scheduleSaveBtn').onclick=saveSchedule;
  $('scheduleCancelBtn').onclick=function(){resetScheduleForm(true);};
  $('fileUpBtn').onclick=function(){
    if(state.fileParent) loadFiles(state.fileParent).catch(function(e){toast(e.message);});
  };
  $('fileRefreshBtn').onclick=function(){loadFiles(state.filePath).catch(function(e){toast(e.message);});};
  $('fileMkdirBtn').onclick=newFolder;
  $('fileNewBtn').onclick=newTextFile;
  $('fileUploadBtn').onclick=function(){$('fileUploadInput').click();};
  $('fileUploadInput').onchange=chosenUpload;
  $('fileSaveBtn').onclick=saveFile;
  $('fileCancelBtn').onclick=function(){state.fileEditorPath=null;show($('fileEditor'),false);};
  setInterval(function(){
    // Keep the status card live even while a turn is streaming; the device
    // serves this on the web thread instead of queueing it behind the turn.
    if(state.authed&&!document.hidden){refreshStatus().catch(function(){});}
  },5000);
  document.addEventListener('visibilitychange',function(){
    if(!document.hidden&&state.authed&&!state.streaming){refreshStatus().catch(function(){});}
  });
  syncScheduleForm();backgroundEmptyHint();scheduleEmptyHint();boot();
});
"""
