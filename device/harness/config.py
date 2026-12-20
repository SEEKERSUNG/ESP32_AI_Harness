import json
import os


DEFAULTS = {
    "api_provider": "openai",
    "base_url": "https://api.openai.com/v1",
    "model": "",
    "ca_file": "/ca.pem",
    "tls_verify": True,
    "ntp_server": "pool.ntp.org",
    "ntp_sync_interval_s": 21600,
    "timezone_offset_minutes": 480,
    "max_tokens": 32768,
    "truncation_retry_max_tokens": 49152,
    "temperature": 0.2,
    "stream": True,
    "stream_header_timeout": 300,
    "stream_idle_timeout": 300,
    "stream_event_idle_timeout": 300,
    "stream_first_token_timeout": 600,
    "thinking_fallback": "low",
    "thinking_level": "high",
    "show_thinking": True,
    "show_model_meta": True,
    "thinking_print_limit": 8192,
    "response_limit": 65536,
    "stream_response_limit": 16777216,
    # Content (not wire bytes) accumulated from one streamed answer. It must
    # fit the configured max_tokens output; response_limit is the non-stream
    # body bound and used to cap streamed content by mistake.
    "stream_content_limit": 1048576,
    "history_messages": 2000,
    "history_chars": 900000,
    "persist_conversation": True,
    "conversation_file": "/state/conversation.json",
    "conversation_max_chars": 200000,
    "conversation_max_messages": 400,
    "context_tokens": 200000,
    "auto_compact": True,
    "auto_compact_tokens": 150000,
    "compact_keep_messages": 4,
    "compact_chunk_limit": 4,
    "summary_max_tokens": 2048,
    "summary_char_limit": 8192,
    "summary_input_chars": 120000,
    "summary_timeout": 300,
    "max_tool_calls": 128,
    "native_tools": True,
    "prompt_cache": True,
    "max_format_retries": 1,
    "api_retries": 3,
    "api_retry_base_ms": 1000,
    "api_retry_max_ms": 30000,
    "api_retry_after_max_ms": 300000,
    "api_retry_jitter_pct": 25,
    "tool_output_limit": 4096,
    "tool_args_limit": 2048,
    "skills_in_prompt": 20,
    "skill_char_limit": 16384,
    "skill_list_limit": 50,
    "workspace_read_limit": 131072,
    "workspace_list_limit": 100,
    "search_enabled": True,
    "search_provider": "auto",
    "http_tool_enabled": True,
    "http_tool_timeout": 30,
    "http_tool_response_limit": 262144,
    "http_tool_output_limit": 8192,
    "http_tool_max_redirects": 3,
    "http_tool_allow_http": False,
    "http_tool_allowed_ports": [80, 443],
    "http_tool_max_url_chars": 512,
    "http_tool_max_headers": 8,
    "http_tool_header_chars": 512,
    "http_tool_download_limit": 65536,
    # DeepSeek speech synthesis through the built-in __speak tool. The model
    # only supplies the text; endpoint, credential and I2S wiring stay in
    # administrator settings. -1 means an unbound three-wire I2S pin.
    "tts_enabled": False,
    "tts_url": "https://api.deepseek.com/v1/tools/tts",
    "tts_voice_id": "stella",
    "tts_filter_markdown": True,
    "tts_timeout_s": 120,
    "tts_max_chars": 300,
    "tts_max_duration_s": 120,
    "tts_volume": 80,
    "tts_normalize_text": True,
    "i2s_bclk_pin": -1,
    "i2s_lrc_pin": -1,
    "i2s_dout_pin": -1,
    # Optional MAX98357A-style amplifier control pins. -1 leaves the pin
    # completely untouched (for modules that strap GAIN or tie SD/SHUTDOWN on
    # the board). SD is driven muted during setup and after playback; GAIN
    # follows i2s_gain_mode. Values match Amp's high=3 dB, float=9 dB, low=12 dB.
    "i2s_gain_pin": -1,
    "i2s_sd_pin": -1,
    "i2s_sd_active_low": False,
    "i2s_gain_mode": "high",
    "search_bing_url": "https://cn.bing.com/search?q=",
    "search_bing_rss": True,
    "search_user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/120.0 Safari/537.36",
    "search_html_limit": 262144,
    "search_count": 5,
    "search_max_results": 10,
    "search_timeout": 60,
    "search_response_limit": 65536,
    "search_output_limit": 8192,
    "search_answer_limit": 2048,
    "search_anthropic_tool": "web_search_20250305",
    "search_openai_tool": "web_search",
    "search_native_max_tokens": 1024,
    "mcp_enabled": True,
    "mcp_file": "/mcp.json",
    "mcp_refresh_s": 600,
    "mcp_refresh_budget_s": 60,
    "mcp_prompt_chars": 12000,
    "mcp_args_limit": 8192,
    "mcp_output_limit": 8192,
    "mcp_response_limit": 262144,
    "mcp_tool_limit": 32,
    "mcp_max_servers": 8,
    "mcp_timeout_s": 60,
    "input_limit": 2000,
    "code_limit": 12288,
    "output_limit": 4096,
    "code_timeout_s": 20,
    "code_timeout_max_s": 300,
    "max_turns": 64,
    "request_timeout": 120,
    "wifi_timeout": 25,
    # Keep the main-thread reconnect attempt well below run_on_main()'s
    # 10-second acceptance window so a narrow overlap cannot cause a handoff
    # timeout.
    "wifi_maintain_timeout_s": 5,
    "watchdog_ms": 30000,
    "http_trace": False,
    "auto_feedback": True,
    "background_execution": True,
    "background_max_jobs": 4,
    "background_max_records": 8,
    "background_thread_stack_kb": 32,
    "web_turn_thread_stack_kb": 32,
    "schedule_file": "/state/schedules.json",
    "schedule_max_tasks": 8,
    "schedule_min_interval_s": 30,
    "auto_run": False,
    "web_enabled": True,
    "web_port": 80,
    "web_boot_timeout_s": 10,
    "web_session_ttl_s": 43200,
    "web_max_sessions": 8,
    "web_login_fail_limit": 5,
    "web_login_lock_ms": 30000,
    "web_login_max_ips": 16,
    "web_body_limit": 32768,
    "web_request_timeout_s": 30,
    "web_command_limit": 4096,
    "web_output_limit": 16384,
    "web_stream_batch_chars": 32,
    "web_history_limit": 200,
    "web_history_chars": 131072,
    "ap_ssid_prefix": "ESP32-Harness",
    "ap_channel": 6,
    "ap_grace_ms": 300000,
    "ap_fallback_enabled": True,
    "wifi_lost_grace_ms": 30000,
    "wifi_reconnect_interval": 60000,
    # Some boards cannot associate at the firmware's 20 dBm default because of
    # a marginal antenna, so the harness connects at 10 dBm unless raised.
    "wifi_txpower_dbm": 10,
    "web_setup_ap_only": True,
}

THINKING_LEVELS = ("disabled", "low", "high", "max")
THINKING_ALIASES = {
    "disable": "disabled",
    "off": "disabled",
    "none": "disabled",
    # Retired levels keep working as aliases so old configs and scripts do
    # not break; both used to resolve to the high-effort request shape.
    "auto": "high",
    "default": "high",
    "enabled": "high",
    "middle": "high",
    "medium": "high",
}


def normalize_thinking_level(value, default=None):
    level = str(value or "").strip().lower()
    level = THINKING_ALIASES.get(level, level)
    return level if level in THINKING_LEVELS else default


TTS_VOICES = ("stella", "tide")
I2S_GAIN_MODES = ("high", "float", "low")
# ESP32-S3 GPIOs that must not be assigned to the I2S amplifier: strapping
# pins 0/3/45/46, native USB 19/20, flash/PSRAM 26-37, console UART 43/44 and
# the unbonded 22-25 pins.
I2S_BLOCKED_PINS = (
    0, 3, 19, 20, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
    36, 37, 43, 44, 45, 46,
)


def normalize_tts_voice(value, default="stella"):
    voice = str(value or "").strip().lower()
    return voice if voice in TTS_VOICES else default


def normalize_i2s_gain_mode(value, default="high"):
    mode = str(value or "").strip().lower()
    return mode if mode in I2S_GAIN_MODES else default


def validate_tts_url(value):
    """Validate an administrator-configured DeepSeek-compatible TTS URL."""
    if not isinstance(value, str):
        raise ConfigError("TTS URL must be text")
    value = value.strip()
    if not value or len(value) > 512:
        raise ConfigError("TTS URL must be 1-512 characters")
    if not (value.startswith("https://") or value.startswith("http://")):
        raise ConfigError("TTS URL must start with http:// or https://")
    authority = value.split("://", 1)[1]
    if not authority or authority[0] in "/?#":
        raise ConfigError("TTS URL requires a host")
    for char in value:
        if ord(char) < 33 or ord(char) == 127:
            raise ConfigError("TTS URL contains whitespace or control characters")
    # Reuse the HTTP client's exact authority/port rules so an endpoint that
    # passes validation is one the streaming request can actually parse.
    from .http_client import HTTPError, split_url
    try:
        split_url(value)
    except HTTPError as exc:
        raise ConfigError("Invalid TTS URL: %s" % exc)
    return value


def validate_i2s_pin(value, name="I2S pin"):
    """Return -1 for unbound, otherwise a safe ESP32-S3 GPIO number."""
    if value is None or value == "":
        return -1
    if isinstance(value, bool):
        raise ConfigError("%s must be a GPIO number" % name)
    if isinstance(value, int):
        pin = value
    elif isinstance(value, str):
        try:
            pin = int(value.strip())
        except (TypeError, ValueError):
            raise ConfigError("%s must be a GPIO number" % name)
    else:
        raise ConfigError("%s must be a GPIO number" % name)
    if pin == -1:
        return -1
    if pin < 0 or pin > 48:
        raise ConfigError("%s must be -1 or GPIO 0-48" % name)
    if pin in I2S_BLOCKED_PINS:
        raise ConfigError(
            "%s GPIO%s is reserved or unavailable on ESP32-S3" % (name, pin))
    return pin


def validate_i2s_pins(bclk, lrc, dout, gain=-1, sd=-1, require=True):
    """Validate I2S data/clock and optional amplifier GAIN/SD pins.

    Unbound optional pins are -1 and are never touched at runtime. Bound pins
    must be usable and distinct from every other bound I2S/amplifier pin.
    """
    pins = (
        validate_i2s_pin(bclk, "I2S BCLK"),
        validate_i2s_pin(lrc, "I2S LRC/WS"),
        validate_i2s_pin(dout, "I2S DOUT"),
        validate_i2s_pin(gain, "I2S GAIN"),
        validate_i2s_pin(sd, "I2S SD"),
    )
    used = [pin for pin in pins if pin >= 0]
    if len(used) != len(set(used)):
        raise ConfigError(
            "I2S BCLK, LRC/WS, DOUT, GAIN and SD pins must be distinct")
    if require and -1 in pins[:3]:
        raise ConfigError("I2S BCLK, LRC/WS and DOUT pins must be configured")
    return pins


SECRET_DEFAULTS = {
    "wifi_ssid": "",
    "wifi_password": "",
    "api_key": "",
    "tts_api_key": "",
    "web_password_hash": "",
    "web_password_salt": "",
    "ap_password": "esp32setup",
}


class ConfigError(Exception):
    pass


def validate_ca_path(value):
    """Return a normalized absolute .pem path outside /workspace."""
    if not isinstance(value, str) or not value or len(value) > 512:
        raise ConfigError("CA path must be a non-empty text path")
    if "\\" in value:
        raise ConfigError("CA path must use forward slashes")
    for char in value:
        if ord(char) < 32 or ord(char) == 127:
            raise ConfigError("CA path contains a control character")
    if not value.startswith("/"):
        raise ConfigError("CA path must be absolute")
    parts = []
    for part in value.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ConfigError("CA path may not contain '..'")
        parts.append(part)
    if not parts:
        raise ConfigError("CA path is empty")
    path = "/" + "/".join(parts)
    lowered = path.lower()
    if not lowered.endswith(".pem"):
        raise ConfigError("CA path must end with .pem")
    if lowered == "/workspace" or lowered.startswith("/workspace/"):
        raise ConfigError(
            "CA file must not be under /workspace; use /ca.pem or "
            "another system path")
    return path


def join_path(root, name):
    if not root or root == "/":
        return "/" + name
    return root.rstrip("/") + "/" + name


def read_json(path, default=None):
    try:
        with open(path, "r") as handle:
            return json.load(handle)
    except OSError:
        return {} if default is None else default
    except ValueError as exc:
        raise ConfigError("Invalid JSON in %s: %s" % (path, exc))


def write_json(path, value):
    temporary = path + ".tmp"
    with open(temporary, "w") as handle:
        json.dump(value, handle)
    _replace(temporary, path)


def write_text(path, text):
    temporary = path + ".tmp"
    with open(temporary, "w") as handle:
        handle.write(text)
    _replace(temporary, path)


def read_text(path):
    with open(path, "r") as handle:
        return handle.read()


def remove_file(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _replace(source, destination):
    backup = destination + ".bak"
    try:
        os.rename(source, destination)
        remove_file(backup)
        return
    except OSError:
        pass
    # FAT cannot rename over an existing file. Move the old destination aside
    # first so a failure never leaves the destination deleted permanently.
    existed = False
    try:
        os.stat(destination)
        existed = True
    except OSError:
        pass
    if existed:
        remove_file(backup)
        os.rename(destination, backup)
    try:
        os.rename(source, destination)
    except OSError:
        if existed:
            try:
                os.rename(backup, destination)
            except OSError:
                pass
        raise
    if existed:
        remove_file(backup)


def recover_json_file(path, validate=None):
    """Recover ``<path>.tmp``/``<path>.bak`` after an interrupted write.

    The replacement keeps the previous destination as ``<path>.bak`` while
    swapping on filesystems where rename cannot overwrite. If the destination
    is missing, promote a valid temp file first, otherwise restore the backup.
    Leftovers are removed when the destination exists or cannot be recovered.
    """
    temporary = path + ".tmp"
    backup = path + ".bak"

    def exists(candidate):
        try:
            os.stat(candidate)
            return True
        except OSError:
            return False

    if exists(path):
        remove_file(temporary)
        remove_file(backup)
        return False
    for candidate in (temporary, backup):
        if not exists(candidate):
            continue
        try:
            data = read_json(candidate, None)
        except Exception:
            continue
        if data is None:
            continue
        if validate is not None:
            try:
                if not validate(data):
                    continue
            except Exception:
                continue
        try:
            os.rename(candidate, path)
            remove_file(temporary)
            remove_file(backup)
            return True
        except OSError:
            continue
    remove_file(temporary)
    remove_file(backup)
    return False


def cleanup_temp_files(root="/"):
    """Remove or promote leftovers from an interrupted atomic write."""
    for name in ("config.json", "secrets.json", "mcp.json"):
        path = join_path(root, name)
        recover_json_file(path)


class Config:
    def __init__(self, root="/"):
        self.root = root
        self.config_path = join_path(root, "config.json")
        self.secrets_path = join_path(root, "secrets.json")
        # Recover or remove an interrupted atomic write before reading, so a
        # stale secrets.json.tmp/mcp.json.tmp cannot outlive the boot.
        cleanup_temp_files(root)
        self.recovered = []
        stored, _ = self._load_json_file("config.json")
        self.values = dict(DEFAULTS)
        self.values.update(stored)
        # An invalid tls_verify value must fail closed. Only an explicit
        # boolean false disables certificate verification; null, 0 and
        # strings keep the secure default.
        self.values["tls_verify"] = self.values.get("tls_verify") is not False
        try:
            self.values["ca_file"] = validate_ca_path(
                self.values.get("ca_file", DEFAULTS["ca_file"]))
        except ConfigError:
            self.values["ca_file"] = DEFAULTS["ca_file"]
        # Normalize every numeric/boolean default so a hand-edited string
        # cannot reach int(), range() or an allocation path, then clamp the
        # safety-relevant keys below.
        for key, default in DEFAULTS.items():
            value = self.values.get(key, default)
            if isinstance(default, bool):
                if value is not True and value is not False:
                    value = default
                self.values[key] = value
            elif isinstance(default, float):
                if isinstance(value, bool):
                    self.values[key] = default
                else:
                    try:
                        self.values[key] = float(value)
                    except (TypeError, ValueError, OverflowError):
                        self.values[key] = default
            elif isinstance(default, int):
                if isinstance(value, bool) or (
                        isinstance(value, float)
                        and (value != value or int(value) != value)):
                    self.values[key] = default
                else:
                    try:
                        self.values[key] = int(value)
                    except (TypeError, ValueError, OverflowError):
                        self.values[key] = default
            elif isinstance(default, str):
                # A hand-edited number/object in a string setting otherwise
                # reaches .strip()/startswith() deep inside a request path.
                if not isinstance(value, str):
                    self.values[key] = default
            elif isinstance(default, list):
                if not isinstance(value, list):
                    self.values[key] = list(default)
        # The only list default is a port allowlist. Normalize it here so a
        # string or a non-numeric entry cannot reach the HTTP tool's checks.
        ports = []
        for value in self.values.get("http_tool_allowed_ports", []):
            if isinstance(value, bool):
                continue
            if isinstance(value, float) and (value != value or int(value) != value):
                continue
            try:
                port = int(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if 1 <= port <= 65535 and port not in ports:
                ports.append(port)
        self.values["http_tool_allowed_ports"] = (
            ports or list(DEFAULTS["http_tool_allowed_ports"]))
        self.values["temperature"] = max(
            0.0, min(2.0, float(self.values.get("temperature", 0.2))))
        # The old 120 s body idle limit aborted long thinking/prefill gaps that
        # are normal on queueing gateways. Migrate configs written before the
        # first-token budget existed; an explicit later 120 s choice is kept.
        if ("stream_first_token_timeout" not in stored
                and stored.get("stream_idle_timeout") == 120):
            self.values["stream_idle_timeout"] = 300
        # The old 50-message / 32 KB web window hid more than half of a long
        # conversation and looked like lost context. Migrate configurations
        # that still carry both old defaults; later explicit choices are kept.
        if (stored.get("web_history_limit") == 50
                and stored.get("web_history_chars") == 32768):
            self.values["web_history_limit"] = 200
            self.values["web_history_chars"] = 131072
        # Old default limits were too low for long agent loops. Keep explicit
        # custom values, but move configurations that still carry the old
        # defaults to the new ones.
        legacy_limit = False
        for key, old, new in (
            ("max_turns", 32, 64),
            ("max_tool_calls", 16, 128),
            ("max_tool_calls", 64, 128),
            ("workspace_read_limit", 16384, 131072),
            # The old 200/400-message live window could be exhausted long
            # before a large token budget. 2000 lets the configured token and
            # character budgets govern instead of an arbitrary message count.
            ("history_messages", 200, 2000),
            ("history_messages", 400, 2000),
            # The persisted snapshot is a separate, bounded crash-recovery
            # window; 400 messages leaves the journal small while keeping a
            # useful restore tail.
            ("conversation_max_messages", 120, 400),
        ):
            if stored.get(key) == old:
                self.values[key] = new
                legacy_limit = True
        # Drop settings from removed features so old config.json files do not
        # keep advertising them in /status. The standalone DeepSeek Search API
        # and its dedicated key were removed; AUTO now uses provider-native
        # search or keyless Bing.
        legacy_config = legacy_limit
        # Workspace storage quotas were removed. Keep only workspace_read_limit
        # (one response/page) and workspace_list_limit (one directory view).
        for key in ("workspace_file_limit", "workspace_total_limit",
                    "workspace_files_limit", "memory_char_limit",
                    "memory_append_limit"):
            if self.values.pop(key, None) is not None:
                legacy_config = True
        for key in ("auto_save_tools", "tools_in_prompt",
                    "tool_data_file_limit", "tool_data_total_limit",
                    "tool_data_files", "search_url", "search_content_limit",
                    "search_include_content"):
            if self.values.pop(key, None) is not None and key.startswith(
                    "search_"):
                legacy_config = True
        # The /peripherals allowlist was removed. Generated code now uses
        # MicroPython's machine/neopixel modules directly; drop the old keys
        # so they do not linger in config.json or /status.
        for key in (
            "peripherals_enabled", "allowed_gpio_pins", "i2c_buses",
            "spi_buses", "uart_buses", "neopixel_strips", "adc_pins",
            "pwm_pins", "touch_pins", "rtc_write", "peripheral_max_transfer",
        ):
            if self.values.pop(key, None) is not None:
                legacy_config = True
        if str(self.values.get("search_provider", "auto")).lower() not in (
                "auto", "bing"):
            self.values["search_provider"] = "auto"
            legacy_config = True
        # thinking_level is a user preference that survives reboots. Migrate
        # retired levels (default/medium) to the current four-level set on
        # load so /status, the web UI and the next request agree.
        self.values["thinking_level"] = normalize_thinking_level(
            self.values.get("thinking_level"), "high"
        )
        for name, default, minimum, maximum in (
            ("background_max_jobs", 4, 1, 4),
            ("background_max_records", 8, 2, 16),
            ("background_thread_stack_kb", 32, 8, 64),
            # Match the web server's 16 KB floor; a 12 KB worker was below
            # the stack size the HTTP server itself considers safe.
            ("web_turn_thread_stack_kb", 32, 16, 64),
            # ESP-IDF accepts 2-21 dBm; keep one step below its maximum.
            ("wifi_txpower_dbm", 10, 2, 20),
            ("web_login_max_ips", 16, 1, 64),
            ("web_login_fail_limit", 5, 1, 100),
            ("web_login_lock_ms", 30000, 1000, 3600000),
            ("web_max_sessions", 8, 1, 64),
            ("web_session_ttl_s", 43200, 60, 604800),
            ("web_port", 80, 1, 65535),
            ("web_request_timeout_s", 30, 1, 120),
            ("web_body_limit", 32768, 1024, 1048576),
            ("web_output_limit", 16384, 256, 65536),
            ("web_history_limit", 200, 1, 2000),
            ("web_history_chars", 131072, 1024, 1048576),
            ("web_command_limit", 4096, 64, 65536),
            ("web_stream_batch_chars", 32, 1, 4096),
            ("watchdog_ms", 30000, 5000, 300000),
            ("max_tokens", 32768, 1, 200000),
            ("truncation_retry_max_tokens", 49152, 1, 200000),
            ("stream_header_timeout", 300, 1, 3600),
            ("stream_idle_timeout", 300, 0, 3600),
            ("stream_event_idle_timeout", 300, 0, 3600),
            ("stream_first_token_timeout", 600, 0, 3600),
            ("response_limit", 65536, 1024, 1048576),
            ("stream_response_limit", 16777216, 1024, 16777216),
            ("stream_content_limit", 1048576, 1024, 4194304),
            ("history_messages", 2000, 1, 20000),
            ("history_chars", 900000, 1024, 2000000),
            ("conversation_max_chars", 200000, 4096, 900000),
            ("conversation_max_messages", 400, 4, 1000),
            ("context_tokens", 200000, 1024, 2000000),
            ("auto_compact_tokens", 150000, 1024, 2000000),
            ("compact_keep_messages", 4, 0, 100),
            ("compact_chunk_limit", 4, 1, 16),
            ("summary_max_tokens", 2048, 64, 32768),
            ("summary_char_limit", 8192, 256, 65536),
            ("summary_input_chars", 120000, 1024, 900000),
            ("summary_timeout", 300, 1, 3600),
            ("max_tool_calls", 128, 1, 128),
            ("max_format_retries", 1, 0, 5),
            ("api_retries", 3, 0, 10),
            ("api_retry_base_ms", 1000, 0, 300000),
            ("api_retry_max_ms", 30000, 0, 300000),
            ("api_retry_after_max_ms", 300000, 0, 3600000),
            ("api_retry_jitter_pct", 25, 0, 100),
            ("tool_output_limit", 4096, 64, 65536),
            ("tool_args_limit", 2048, 64, 65536),
            ("skills_in_prompt", 20, 0, 100),
            ("skill_char_limit", 16384, 256, 65536),
            ("skill_list_limit", 50, 1, 200),
            ("workspace_read_limit", 131072, 1024, 1048576),
            ("workspace_list_limit", 100, 1, 1000),
            ("search_count", 5, 1, 20),
            ("search_max_results", 10, 1, 50),
            ("search_timeout", 60, 1, 300),
            ("search_response_limit", 65536, 1024, 1048576),
            ("search_output_limit", 8192, 256, 65536),
            ("search_answer_limit", 2048, 64, 16384),
            ("search_native_max_tokens", 1024, 64, 8192),
            ("search_html_limit", 262144, 1024, 1048576),
            ("mcp_refresh_s", 600, 0, 86400),
            ("mcp_refresh_budget_s", 60, 0, 600),
            ("mcp_prompt_chars", 12000, 1024, 65536),
            ("mcp_args_limit", 8192, 256, 65536),
            ("mcp_output_limit", 8192, 256, 65536),
            ("mcp_response_limit", 262144, 1024, 1048576),
            ("mcp_tool_limit", 32, 1, 128),
            ("mcp_max_servers", 8, 1, 32),
            ("mcp_timeout_s", 60, 1, 300),
            ("input_limit", 2000, 64, 20000),
            ("code_limit", 12288, 256, 65536),
            ("output_limit", 4096, 64, 65536),
            ("code_timeout_s", 20, 1, 300),
            ("code_timeout_max_s", 300, 1, 3600),
            ("max_turns", 64, 1, 128),
            ("request_timeout", 120, 1, 3600),
            ("wifi_timeout", 25, 1, 120),
            ("wifi_maintain_timeout_s", 5, 1, 30),
            # Used as an upper bound on the initial STA connection. Keep it in
            # the same range as wifi_timeout so a hand-edited value cannot
            # lengthen the boot freeze.
            ("web_boot_timeout_s", 10, 1, 120),
            ("wifi_lost_grace_ms", 30000, 0, 3600000),
            ("wifi_reconnect_interval", 60000, 1000, 3600000),
            ("ap_grace_ms", 300000, 0, 86400000),
            ("ap_channel", 6, 1, 13),
            ("ntp_sync_interval_s", 21600, 0, 86400),
            ("timezone_offset_minutes", 480, -720, 840),
            ("thinking_print_limit", 8192, 256, 65536),
            ("http_tool_timeout", 30, 1, 120),
            ("http_tool_response_limit", 262144, 1024, 1048576),
            ("http_tool_output_limit", 8192, 256, 65536),
            ("http_tool_download_limit", 65536, 1, 1048576),
            ("http_tool_max_redirects", 3, 0, 10),
            ("http_tool_max_url_chars", 512, 64, 4096),
            ("http_tool_max_headers", 8, 0, 32),
            ("http_tool_header_chars", 512, 16, 4096),
            ("tts_timeout_s", 120, 1, 1800),
            ("tts_max_chars", 300, 1, 10000),
            ("tts_max_duration_s", 120, 1, 1800),
            ("tts_volume", 80, 0, 100),
            ("schedule_max_tasks", 8, 1, 64),
            ("schedule_min_interval_s", 30, 1, 86400),
        ):
            try:
                value = int(self.values.get(name, default))
            except (TypeError, ValueError):
                value = default
            self.values[name] = max(minimum, min(maximum, value))
        try:
            self.values["tts_url"] = validate_tts_url(
                self.values.get("tts_url", DEFAULTS["tts_url"]))
        except ConfigError:
            self.values["tts_url"] = DEFAULTS["tts_url"]
        self.values["tts_voice_id"] = normalize_tts_voice(
            self.values.get("tts_voice_id", DEFAULTS["tts_voice_id"]))
        self.values["i2s_gain_mode"] = normalize_i2s_gain_mode(
            self.values.get("i2s_gain_mode", DEFAULTS["i2s_gain_mode"]))
        for key in ("i2s_bclk_pin", "i2s_lrc_pin", "i2s_dout_pin",
                    "i2s_gain_pin", "i2s_sd_pin"):
            try:
                self.values[key] = validate_i2s_pin(
                    self.values.get(key, -1), key)
            except ConfigError:
                self.values[key] = -1
        self.secrets = dict(SECRET_DEFAULTS)
        stored_secrets, _ = self._load_json_file("secrets.json")
        self.secrets.update(stored_secrets)
        # The old DeepSeek Search key has no consumer anymore. Remove it from
        # memory and rewrite the files once so it does not linger on disk.
        if self.secrets.pop("search_api_key", None) is not None:
            legacy_config = True
        if self.recovered:
            # secrets.json is loaded after the first check above. Re-test here
            # so a corrupt secrets file also writes clean default files.
            legacy_config = True
        if legacy_config:
            try:
                self.save()
                self.save_secrets()
            except Exception:
                pass

    def _load_json_file(self, name):
        """Read one JSON object, quarantining a corrupt file.

        A truncated or hand-edited config.json/secrets.json must not prevent
        the harness from starting. The bad file is moved to ``<name>.bad``
        for manual recovery and defaults are used for this boot.
        """
        path = join_path(self.root, name)
        try:
            data = read_json(path, {})
        except ConfigError:
            data = None
        if isinstance(data, dict):
            return data, False
        bad = path + ".bad"
        try:
            remove_file(bad)
            os.rename(path, bad)
        except OSError:
            return {}, False
        self.recovered.append((name, bad))
        return {}, True

    def get(self, name, default=None):
        return self.values.get(name, default)

    def set(self, name, value, save=True):
        if name == "tls_verify":
            value = value is not False
        self.values[name] = value
        if save:
            self.save()

    def secret(self, name, default=""):
        return self.secrets.get(name, default)

    def set_secret(self, name, value, save=True):
        if name not in SECRET_DEFAULTS:
            raise ConfigError("Unknown secret: %s" % name)
        self.secrets[name] = value
        if save:
            self.save_secrets()

    def save(self):
        write_json(self.config_path, self.values)

    def save_secrets(self):
        write_json(self.secrets_path, self.secrets)

    def save_all(self):
        """Save both files and restore their previous contents on failure.

        Each file still uses atomic replacement. The rollback covers exceptions
        during a two-file update; it cannot make a power cut between the two
        writes globally atomic.
        """
        previous = []
        for path in (self.config_path, self.secrets_path):
            try:
                previous.append((path, read_text(path)))
            except OSError:
                previous.append((path, None))
        try:
            write_json(self.config_path, self.values)
            write_json(self.secrets_path, self.secrets)
        except Exception as exc:
            rollback_errors = []
            for path, text in previous:
                try:
                    if text is None:
                        remove_file(path)
                    else:
                        write_text(path, text)
                except Exception as rollback_error:
                    rollback_errors.append("%s: %s" % (path, rollback_error))
            if rollback_errors:
                raise ConfigError(
                    "Configuration save failed: %s; rollback failed: %s"
                    % (exc, "; ".join(rollback_errors))
                )
            raise

    def reset_memory(self):
        """Restore defaults in RAM without writing either file."""
        self.values = dict(DEFAULTS)
        self.secrets = dict(SECRET_DEFAULTS)

    def public_values(self):
        return dict(self.values)

    def validate_model(self):
        missing = []
        if not self.get("base_url"):
            missing.append("base_url")
        if not self.get("model"):
            missing.append("model")
        if not self.secret("api_key"):
            missing.append("api_key")
        ca_file = str(self.get("ca_file") or "")
        if ca_file:
            ca_file = validate_ca_path(ca_file)
        verify = self.get("tls_verify") is not False
        if verify and not ca_file:
            missing.append("ca_file")
        if missing:
            raise ConfigError("Missing model settings: %s (use /model)" % ", ".join(missing))
        if verify:
            try:
                os.stat(ca_file)
            except OSError:
                raise ConfigError("CA file is missing: %s (use /ca)" % ca_file)

    def validate_wifi(self):
        if not self.secret("wifi_ssid"):
            raise ConfigError("Wi-Fi is not configured (use /wifi)")


class ConfigDraft:
    """Copy-on-write settings used while a model turn is running.

    A staged draft never mutates the live config. It is applied atomically at
    the end of the turn so an in-flight request cannot observe a half-updated
    base_url/model/credential pair.
    """

    def __init__(self, values, secrets):
        self.values = dict(values)
        self.secrets = dict(secrets)
        self.model_changed = False
        self.mcp_changed = False
        self.timezone_changed = False
        self.agent_cache_reset = False
        self.restart_required = False

    @classmethod
    def from_config(cls, config):
        return cls(config.values, config.secrets)

    def clone(self):
        draft = ConfigDraft(self.values, self.secrets)
        draft.model_changed = self.model_changed
        draft.mcp_changed = self.mcp_changed
        draft.timezone_changed = self.timezone_changed
        draft.agent_cache_reset = self.agent_cache_reset
        draft.restart_required = self.restart_required
        return draft

    def get(self, name, default=None):
        return self.values.get(name, default)

    def set(self, name, value, save=True):
        if name == "tls_verify":
            value = value is not False
        self.values[name] = value

    def secret(self, name, default=""):
        return self.secrets.get(name, default)

    def set_secret(self, name, value, save=True):
        if name not in SECRET_DEFAULTS:
            raise ConfigError("Unknown secret: %s" % name)
        self.secrets[name] = value
