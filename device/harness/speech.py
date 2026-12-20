"""Streaming DeepSeek TTS playback through an I2S amplifier.

DeepSeek ``POST /v1/tools/tts`` can return raw PCM as it synthesizes speech:
24 kHz, signed 16-bit little-endian, mono. This module asks for that PCM and
feeds it through fixed-size stereo-duplicated I2S blocks. It never buffers a
whole utterance, so memory use does not grow with text length or duration.

Optional synthesis (and audio playback duration) is still bounded by the
administrator settings for characters, seconds and timeouts. Optional
GAIN/SD amplifier pins are driven only when the administrator binds them.
"""

import json
import math
import re
import time
from array import array

from .config import (
    ConfigError,
    normalize_i2s_gain_mode,
    normalize_tts_voice,
    validate_i2s_pins,
    validate_tts_url,
)
from .http_client import HTTPError


TTS_SAMPLE_RATE = 24000
TTS_BITS = 16
TTS_AUDIO_BYTES_PER_SECOND = 48000
TTS_MAX_REQUEST_BYTES = 65536
READ_CHUNK_BYTES = 2048
PLAY_RAW_BYTES = 2048       # 1024 mono frames -> 4096-byte stereo block
PREBUFFER_RAW_BYTES = 10240  # about 213 ms before the first I2S write
I2S_IBUF_BYTES = 16384
I2S_OUTPUT_BYTES_PER_SECOND = TTS_SAMPLE_RATE * 4
# I2S.write queues samples in the DMA ring and returns before they have all
# played. Keep the channel alive long enough to drain the largest possible
# queued block plus a safety margin before deinit discards it.
I2S_DRAIN_MS = (
    (I2S_IBUF_BYTES * 1000 + I2S_OUTPUT_BYTES_PER_SECOND - 1)
    // I2S_OUTPUT_BYTES_PER_SECOND + 50)
DRAIN_POLL_MS = 20
SILENCE_FRAMES = 240        # 10 ms flush after the final block
# When an SD pin is bound, clocks run for 50 ms while the amplifier is still
# muted, then SD enables just before the first real block (matches the settle
# sequence used by machine.I2S amplifiers).
SILENCE_SETTLE_FRAMES = TTS_SAMPLE_RATE * 50 // 1000
PLAY_FRAMES = PLAY_RAW_BYTES // 2
MAX_PLAY_SECONDS = 1800
MAX_CHARS = 10000
GAIN_MODES = ("high", "float", "low")


class SpeechError(Exception):
    """A bounded, secret-free explanation of a speech failure."""


def _ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _elapsed_ms(started, now):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(now, started)
    return now - started


def _brief_message(exc, limit=140):
    text = str(exc) if exc is not None else ""
    cleaned = []
    for char in text:
        code = ord(char)
        if 32 <= code < 127:
            cleaned.append(char)
        elif char in "\r\n\t":
            cleaned.append(" ")
    result = "".join(cleaned).strip()
    if not result:
        result = "request failed"
    if len(result) > limit:
        result = result[:limit - 3] + "..."
    return result


def _interrupted(state, message):
    frames = state[0]
    if frames <= 0:
        return "Speech failed: %s" % message
    ms = frames * 1000 // TTS_SAMPLE_RATE
    return "Speech interrupted after %d.%03ds: %s" % (
        ms // 1000, ms % 1000, message)


def _int_setting(config, name, default, minimum, maximum):
    value = config.get(name, default)
    if isinstance(value, bool):
        raise SpeechError("TTS setting %s must be an integer" % name)
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        raise SpeechError("TTS setting %s must be an integer" % name)
    if number < minimum or number > maximum:
        raise SpeechError(
            "TTS setting %s must be %d-%d" % (name, minimum, maximum))
    return number


def require_tts_settings(config):
    """Validate speech configuration and return the resolved non-secret data.

    Raises SpeechError with a concise message suitable for a tool observation.
    """
    if not config.get("tts_enabled", False):
        raise SpeechError("Speech output is disabled; configure TTS in Settings")
    try:
        url = validate_tts_url(config.get("tts_url", ""))
    except ConfigError as exc:
        raise SpeechError(str(exc))
    voice = normalize_tts_voice(config.get("tts_voice_id", "stella"), "")
    if not voice:
        raise SpeechError("TTS voice must be stella or tide")
    key = str(config.secret("tts_api_key") or "").strip()
    if not key:
        raise SpeechError("TTS API key is not configured")
    if len(key) > 512:
        raise SpeechError("TTS API key is too long")
    for char in key:
        if ord(char) < 33 or ord(char) > 126:
            raise SpeechError("TTS API key contains invalid characters")
    gain_mode = normalize_i2s_gain_mode(
        config.get("i2s_gain_mode", "high"), "")
    if not gain_mode:
        raise SpeechError("I2S gain mode must be high, float or low")
    try:
        pins = validate_i2s_pins(
            config.get("i2s_bclk_pin", -1),
            config.get("i2s_lrc_pin", -1),
            config.get("i2s_dout_pin", -1),
            config.get("i2s_gain_pin", -1),
            config.get("i2s_sd_pin", -1),
            require=True,
        )
    except ConfigError as exc:
        raise SpeechError(str(exc))
    return {
        "url": url,
        "voice_id": voice,
        "api_key": key,
        "bclk": pins[0],
        "lrc": pins[1],
        "dout": pins[2],
        "gain_pin": pins[3],
        "sd_pin": pins[4],
        "gain_mode": gain_mode,
        "sd_active_low": config.get("i2s_sd_active_low", False) is True,
        "filter_markdown": config.get("tts_filter_markdown", True) is not False,
        "normalize_text": config.get("tts_normalize_text", True) is not False,
        "timeout_s": _int_setting(config, "tts_timeout_s", 120, 1, 1800),
        "max_chars": _int_setting(
            config, "tts_max_chars", 300, 1, MAX_CHARS),
        "max_duration_s": _int_setting(
            config, "tts_max_duration_s", 120, 1, MAX_PLAY_SECONDS),
        "volume": _int_setting(config, "tts_volume", 80, 0, 100),
    }


def tts_available(config):
    try:
        require_tts_settings(config)
        return True
    except SpeechError:
        return False


# ---------------------------------------------------------------------------
# Text normalization for predictable Mandarin pronunciation
# ---------------------------------------------------------------------------
_CN_DIGITS = "零一二三四五六七八九"
_CN_SMALL_UNITS = ("", "十", "百", "千")
_CN_BIG_UNITS = ("", "万", "亿")


def _cn_group(group):
    if group == 0:
        return ""
    result = ""
    zero_pending = False
    for position in (3, 2, 1, 0):
        divisor = 10 ** position
        digit = (group // divisor) % 10
        if digit == 0:
            if result and group % divisor != 0:
                zero_pending = True
            continue
        if zero_pending:
            result += "零"
            zero_pending = False
        result += _CN_DIGITS[digit] + _CN_SMALL_UNITS[position]
    return result


def _cn_integer(number):
    if number == 0:
        return "零"
    if number < 20:
        spoken = _cn_group(number)
        if spoken.startswith("一十"):
            spoken = spoken[1:]
        return spoken
    groups = []
    while number > 0:
        groups.append(number % 10000)
        number //= 10000
    result = ""
    zero_gap = False
    for index in range(len(groups) - 1, -1, -1):
        group = groups[index]
        if group == 0:
            if result:
                zero_gap = True
            continue
        if result and (zero_gap or group < 1000):
            result += "零"
        result += _cn_group(group) + _CN_BIG_UNITS[index]
        zero_gap = False
    return result


def _spoken_number(token, negative_prefix="负"):
    token = token.replace("−", "-")
    negative = token.startswith("-")
    if token[:1] in "+-":
        token = token[1:]
    integer, dot, fraction = token.partition(".")
    if not integer:
        integer = "0"
    if len(integer) > 9:
        spoken_integer = "".join(_CN_DIGITS[ord(c) - 48] for c in integer)
    else:
        spoken_integer = _cn_integer(int(integer))
    spoken = spoken_integer
    if dot and fraction:
        spoken += "点" + "".join(
            _CN_DIGITS[ord(c) - 48] for c in fraction)
    nonzero = False
    for char in integer + fraction:
        if char not in "0":
            nonzero = True
            break
    if negative and nonzero:
        return negative_prefix + spoken
    return spoken


_NUMBER_PATTERN = r"([+\-−]?\d+(?:\.\d+)?)"


def _replace_temperature_celsius(match):
    return _spoken_number(match.group(1), "零下") + "摄氏度"


def _replace_temperature_fahrenheit(match):
    return _spoken_number(match.group(1), "零下") + "华氏度"


def _replace_degree(match):
    return _spoken_number(match.group(1), "零下") + "度"


def _replace_percent(match):
    token = match.group(1).replace("−", "-")
    negative = token.startswith("-")
    if token[:1] in "+-":
        token = token[1:]
    spoken = _spoken_number(token)
    if negative and any(c not in "0" for c in token.replace(".", "")):
        return "负百分之" + spoken
    return "百分之" + spoken


def _unit_replacer(spoken_unit):
    def replace(match):
        return _spoken_number(match.group(1), "负") + spoken_unit
    return replace


_RE_TEMP_C = re.compile(
    _NUMBER_PATTERN + r"\s*(?:°\s*[Cc]|℃)")
_RE_TEMP_F = re.compile(
    _NUMBER_PATTERN + r"\s*(?:°\s*[Ff]|℉)")
_RE_DEGREE = re.compile(_NUMBER_PATTERN + r"\s*°")
_RE_PERCENT = re.compile(_NUMBER_PATTERN + r"\s*[%％]")
# Order matters: longer units first, e.g. km/h before km and mm before m.
_UNIT_PATTERNS = tuple(
    (re.compile(_NUMBER_PATTERN + r"\s*" + unit), _unit_replacer(spoken))
    for unit, spoken in (
        ("km/h", "公里每小时"),
        ("m/s", "米每秒"),
        ("km²", "平方公里"),
        ("km2", "平方公里"),
        ("μg/m³", "微克每立方米"),
        ("µg/m³", "微克每立方米"),
        ("ug/m3", "微克每立方米"),
        ("hPa", "百帕"),
        ("kPa", "千帕"),
        ("mm", "毫米"),
        ("cm", "厘米"),
        ("km", "公里"),
        ("kg", "千克"),
        ("m³", "立方米"),
        ("m²", "平方米"),
        ("dB", "分贝"),
    )
)


def normalize_speech_text(text):
    """Expand common weather/measurement notation into spoken Mandarin.

    The transformation is intentionally limited to generic numeric/unit
    notation. Domain semantics such as ``is_day=0`` meaning "dusk" cannot be
    inferred here and must be resolved by the caller before speaking.
    """
    if not isinstance(text, str):
        return text
    result = _RE_TEMP_C.sub(_replace_temperature_celsius, text)
    result = _RE_TEMP_F.sub(_replace_temperature_fahrenheit, result)
    result = _RE_DEGREE.sub(_replace_degree, result)
    result = _RE_PERCENT.sub(_replace_percent, result)
    for pattern, replacer in _UNIT_PATTERNS:
        result = pattern.sub(replacer, result)
    return result


def _poll_io(http):
    cancel = getattr(http, "cancel_check", None)
    if cancel is not None:
        cancel()
    feed = getattr(http, "feed", None)
    if feed is not None:
        feed()


def _sleep_ms(milliseconds):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(milliseconds)
    else:
        time.sleep(milliseconds / 1000.0)


def _drain_i2s(i2s, http):
    """Wait while queued DMA frames play, keeping cancellation responsive."""
    remaining = I2S_DRAIN_MS
    while remaining > 0:
        step = DRAIN_POLL_MS if remaining > DRAIN_POLL_MS else remaining
        _sleep_ms(step)
        _poll_io(http)
        remaining -= step


def _status_error(status):
    if status == 400:
        return "TTS rejected the text (HTTP 400; empty text or content moderation)"
    if status == 429:
        return "TTS rate limit reached (HTTP 429)"
    if status == 503:
        return "TTS service is busy (HTTP 503)"
    if status == 504:
        return "TTS synthesis timed out (HTTP 504)"
    return "TTS request failed (HTTP %s)" % status


def _response_header(reader, wanted):
    headers = getattr(reader, "headers", None)
    if not isinstance(headers, dict):
        return ""
    wanted = wanted.lower()
    for name in headers:
        if str(name).lower() == wanted:
            value = headers[name]
            return str(value or "")
    return ""


def _check_response(reader):
    try:
        status = int(getattr(reader, "status", 0))
    except (TypeError, ValueError):
        status = 0
    if status != 200:
        raise SpeechError(_status_error(status))
    content_type = _response_header(reader, "content-type").lower()
    if ";" in content_type:
        content_type = content_type.split(";", 1)[0].strip()
    if content_type not in (
            "audio/pcm", "audio/l16", "application/octet-stream"):
        shown = _brief_message(content_type, 48) if content_type else "(missing)"
        raise SpeechError(
            "TTS response is not raw PCM (Content-Type %s)" % shown)
    encoding = _response_header(reader, "content-encoding").strip().lower()
    if encoding not in ("", "identity"):
        raise SpeechError(
            "TTS response is compressed (%s); raw PCM is required"
            % _brief_message(encoding, 32))


# A viper implementation keeps per-sample volume adjustment and diagnostics
# fast enough for 24 kHz playback on ESP32-S3. CPython lacks the micropython
# module and uses the identical Python fallback below for host tests.
try:
    import micropython
    # MicroPython's compiler recognizes @micropython.viper even on builds
    # where the built-in module does not expose a viper attribute for
    # hasattr(); the guarded definition below verifies actual support.
    _HAS_VIPER = True
except Exception:
    micropython = None
    _HAS_VIPER = False


def _pcm_to_stereo_python(src, dst, frames, gain, stats):
    for index in range(frames):
        offset = index * 2
        value = src[offset] | (src[offset + 1] << 8)
        if value >= 32768:
            value -= 65536
        value = (value * gain) >> 8
        if value > 32767:
            value = 32767
            stats[2] += 1
        elif value < -32768:
            value = -32768
            stats[2] += 1
        absolute = value if value >= 0 else -value
        if absolute > stats[0]:
            stats[0] = absolute
        # Exact squares of a 5-bit-shifted sample fit in signed 32-bit for a
        # full 1024-frame block. This bounds Viper integer overflow while
        # retaining better than -60 dBFS RMS diagnostic resolution.
        shifted = value >> 5
        stats[1] += shifted * shifted
        encoded = value & 65535
        out_lo = encoded & 255
        out_hi = encoded >> 8
        out_offset = index * 4
        dst[out_offset] = out_lo
        dst[out_offset + 1] = out_hi
        dst[out_offset + 2] = out_lo
        dst[out_offset + 3] = out_hi


_pcm_to_stereo = _pcm_to_stereo_python
_viper_installed = False
_pcm_to_stereo_viper = None


def _try_install_viper():
    """Install the native converter on first use (and retry after failure).

    Default ``.mpy`` deployments precompile the viper function. Source-mode
    boots can hit the ESP32 port's transient first native-emission MemoryError
    at import time, before Application calls warm_viper_compiler(); deferring
    installation until playback means a later call can still upgrade to viper
    instead of remaining on the slower Python fallback forever.
    """
    global _pcm_to_stereo, _pcm_to_stereo_viper, _viper_installed
    if not _HAS_VIPER or _viper_installed:
        return
    try:
        @micropython.viper
        def _viper_converter(
                src: ptr8, dst: ptr8, frames: int, gain: int, stats: ptr32):
            i = 0
            while i < frames:
                offset = i * 2
                value = src[offset] | (src[offset + 1] << 8)
                if value >= 32768:
                    value -= 65536
                value = (value * gain) >> 8
                if value > 32767:
                    value = 32767
                    stats[2] += 1
                elif value < -32768:
                    value = -32768
                    stats[2] += 1
                absolute = value if value >= 0 else -value
                if absolute > stats[0]:
                    stats[0] = absolute
                shifted = value >> 5
                stats[1] += shifted * shifted
                encoded = value & 65535
                out_lo = encoded & 255
                out_hi = encoded >> 8
                out_offset = i * 4
                dst[out_offset] = out_lo
                dst[out_offset + 1] = out_hi
                dst[out_offset + 2] = out_lo
                dst[out_offset + 3] = out_hi
                i += 1
        _pcm_to_stereo_viper = _viper_converter
        _pcm_to_stereo = _viper_converter
        _viper_installed = True
    except Exception:
        # A port without a usable viper emitter still boots and plays
        # correctly, just with slower per-sample volume scaling.
        pass


def _default_i2s_factory(bclk, lrc, dout, rate, ibuf):
    # Imported only on the device so host tests can inject a fake transport.
    from machine import I2S, Pin
    return I2S(
        0,
        sck=Pin(bclk, Pin.OUT),
        ws=Pin(lrc, Pin.OUT),
        sd=Pin(dout, Pin.OUT),
        mode=I2S.TX,
        bits=16,
        format=I2S.STEREO,
        rate=rate,
        ibuf=ibuf,
    )


def _default_pin_factory(number, mode, value):
    # Pin objects are imported lazily so host tests never touch machine.Pin.
    from machine import Pin
    if mode == "input":
        return Pin(number, Pin.IN)
    if value:
        return Pin(number, Pin.OUT, value=1)
    return Pin(number, Pin.OUT, value=0)


def _pin_write(pin, value):
    level = 1 if value else 0
    if hasattr(pin, "value"):
        pin.value(level)
    elif level:
        pin.on()
    else:
        pin.off()


def _configure_gain_pin(factory, number, mode):
    if mode == "float":
        return factory(number, "input", None)
    return factory(number, "output", 1 if mode == "high" else 0)


def _configure_sd_pin(factory, number, active_low):
    # Start muted while I2S clocks are configured, exactly like Amp.__init__.
    # For the usual active-high MAX98357A SD pin, muted is 0 and enabled is 1.
    return factory(number, "output", 1 if active_low else 0)


def _enable_amp(sd_pin, active_low):
    _pin_write(sd_pin, 0 if active_low else 1)


def _mute_amp(sd_pin, active_low):
    if sd_pin is None:
        return None
    try:
        _pin_write(sd_pin, 1 if active_low else 0)
        return True
    except Exception:
        return False


def _close_i2s(i2s):
    if i2s is None:
        return
    try:
        deinit = getattr(i2s, "deinit", None)
        if deinit is not None:
            deinit()
        else:
            close = getattr(i2s, "close", None)
            if close is not None:
                close()
    except Exception:
        pass


def _close_reader(reader):
    if reader is None:
        return
    try:
        reader.close()
    except Exception:
        pass


def _write_frames(src, frames, i2s, out_buffer, gain, state, http, stats):
    _poll_io(http)
    stats[0] = 0
    stats[1] = 0
    stats[2] = 0
    _pcm_to_stereo(src, out_buffer, frames, gain, stats)
    needed = frames * 4
    if needed == len(out_buffer):
        payload = out_buffer
    else:
        payload = out_buffer[:needed]
    try:
        i2s.write(payload)
    except (OSError, RuntimeError) as exc:
        raise SpeechError(_interrupted(
            state, "I2S playback failed: %s" % _brief_message(exc)))
    state[0] += frames
    if stats[0] > state[1]:
        state[1] = stats[0]
    state[2] += stats[1]
    state[3] += stats[2]
    _poll_io(http)


def _db_from_linear(linear):
    if linear <= 0:
        return None
    return round(20.0 * math.log10(linear), 2)


def _prepare_amp_for_audio(i2s, sd_pin, active_low, state, http):
    """Optionally settle I2S clocks muted, then enable SD for real audio."""
    if sd_pin is None:
        return
    try:
        i2s.write(bytearray(SILENCE_SETTLE_FRAMES * 4))
    except (OSError, RuntimeError) as exc:
        raise SpeechError(_interrupted(
            state, "I2S playback failed: %s" % _brief_message(exc)))
    _poll_io(http)
    try:
        _enable_amp(sd_pin, active_low)
    except Exception as exc:
        raise SpeechError(_interrupted(
            state, "could not enable amplifier SD pin: %s"
            % _brief_message(exc)))
    _poll_io(http)


def speak_text(config, http, text, i2s_factory=None, pin_factory=None):
    """Synthesize ``text`` and play PCM through I2S with bounded memory.

    Raises SpeechError on failure (with elapsed playback in the message when
    some audio was already emitted). Cancellation callbacks configured on the
    HTTP client propagate unchanged after closing the response and I2S.
    Returns a small metadata dict; never includes audio, the key or URL.
    """
    settings = require_tts_settings(config)
    if http is None:
        raise SpeechError("HTTP client is unavailable for TTS")
    if not isinstance(text, str):
        raise SpeechError("text must be a string")
    raw_text = text.strip()
    if not raw_text:
        raise SpeechError("Speech text must not be empty")
    text = (normalize_speech_text(raw_text)
            if settings["normalize_text"] else raw_text)
    if not text:
        raise SpeechError("Speech text must not be empty")
    if len(text) > settings["max_chars"]:
        raise SpeechError(
            "Speech text exceeds tts_max_chars=%s (%s characters after normalization)"
            % (settings["max_chars"], len(text)))
    payload = {
        "text": text,
        "voice_id": settings["voice_id"],
        "format": "pcm",
        "filter_markdown": settings["filter_markdown"],
    }
    try:
        body = json.dumps(payload)
    except Exception:
        raise SpeechError("Could not encode TTS request")
    if len(body.encode("utf-8")) > TTS_MAX_REQUEST_BYTES:
        raise SpeechError("TTS request body exceeds 64 KiB")
    headers = {
        "Authorization": "Bearer " + settings["api_key"],
        "Accept": "audio/pcm",
        "Content-Type": "application/json",
    }
    timeout = settings["timeout_s"]
    max_audio_bytes = settings["max_duration_s"] * TTS_AUDIO_BYTES_PER_SECOND
    max_response = max_audio_bytes + READ_CHUNK_BYTES * 4
    _try_install_viper()
    factory = i2s_factory or _default_i2s_factory
    pin_maker = pin_factory or _default_pin_factory
    reader = None
    i2s = None
    gain_pin = None
    sd_pin = None
    amp_enabled = False
    amp_muted = False
    amp_muted_after = None
    stats = array("i", [0, 0, 0])
    # state: [frames_written, peak, sum_of_shifted_squares, clipped_samples]
    state = [0, 0, 0, 0]
    total_bytes = 0
    started_ticks = _ticks_ms()
    headers_ms = None
    first_pcm_ms = None
    first_write_ms = None
    drain_ms = None
    try:
        try:
            if settings["gain_pin"] >= 0:
                gain_pin = _configure_gain_pin(
                    pin_maker, settings["gain_pin"], settings["gain_mode"])
            if settings["sd_pin"] >= 0:
                sd_pin = _configure_sd_pin(
                    pin_maker, settings["sd_pin"], settings["sd_active_low"])
        except Exception as exc:
            raise SpeechError(
                "Could not configure amplifier pins: %s"
                % _brief_message(exc))
        try:
            reader = http.post_stream(
                settings["url"],
                body,
                headers,
                timeout=timeout,
                max_response=max_response,
                tls_verify=config.get("tls_verify", True) is not False,
                ca_file=config.get("ca_file", "/ca.pem"),
                idle_timeout=timeout,
                first_byte_timeout=timeout,
            )
        except SpeechError:
            raise
        except (HTTPError, OSError) as exc:
            raise SpeechError(
                "TTS request failed: %s" % _brief_message(exc))
        headers_ms = _elapsed_ms(started_ticks, _ticks_ms())
        _check_response(reader)
        try:
            i2s = factory(
                settings["bclk"], settings["lrc"], settings["dout"],
                TTS_SAMPLE_RATE, I2S_IBUF_BYTES)
        except Exception as exc:
            raise SpeechError("Could not open I2S output: %s" % _brief_message(exc))
        gain = settings["volume"] * 256 // 100
        out_buffer = bytearray(PLAY_RAW_BYTES * 2)
        raw = bytearray()
        eof = False
        started = False
        amp_ready = False
        while True:
            _poll_io(http)
            if not started and (
                    len(raw) >= PREBUFFER_RAW_BYTES or (eof and raw)):
                started = True
            if started:
                # Enable amplification only once real audio is ready. With an
                # unbound SD pin nothing is touched at all.
                if not amp_ready:
                    _prepare_amp_for_audio(
                        i2s, sd_pin, settings["sd_active_low"], state, http)
                    amp_ready = True
                    amp_enabled = sd_pin is not None
                if first_write_ms is None:
                    first_write_ms = _elapsed_ms(started_ticks, _ticks_ms())
                # MicroPython bytearrays do not support slice deletion.
                # Process fixed-size slices and retain only the short tail.
                consumed = 0
                while len(raw) - consumed >= PLAY_RAW_BYTES:
                    _write_frames(
                        raw[consumed:consumed + PLAY_RAW_BYTES],
                        PLAY_FRAMES, i2s, out_buffer, gain, state, http, stats)
                    consumed += PLAY_RAW_BYTES
                if consumed:
                    raw = raw[consumed:]
            if eof:
                break
            try:
                chunk = reader.read_chunk(READ_CHUNK_BYTES)
            except (HTTPError, OSError) as exc:
                raise SpeechError(
                    _interrupted(state, _brief_message(exc)))
            if not chunk:
                eof = True
                continue
            if first_pcm_ms is None:
                first_pcm_ms = _elapsed_ms(started_ticks, _ticks_ms())
            total_bytes += len(chunk)
            if total_bytes > max_audio_bytes:
                raise SpeechError(_interrupted(
                    state,
                    "audio exceeds tts_max_duration_s=%ss"
                    % settings["max_duration_s"]))
            raw.extend(chunk)
        if total_bytes == 0:
            raise SpeechError("TTS service returned no audio")
        if raw:
            if len(raw) % 2:
                raise SpeechError(_interrupted(
                    state, "TTS PCM stream ended with a partial sample"))
            frames = len(raw) // 2
            if not amp_ready:
                _prepare_amp_for_audio(
                    i2s, sd_pin, settings["sd_active_low"], state, http)
                amp_ready = True
                amp_enabled = sd_pin is not None
            if first_write_ms is None:
                first_write_ms = _elapsed_ms(started_ticks, _ticks_ms())
            _write_frames(
                raw, frames, i2s, out_buffer, gain, state, http, stats)
        try:
            i2s.write(bytearray(SILENCE_FRAMES * 4))
        except (OSError, RuntimeError) as exc:
            raise SpeechError(_interrupted(
                state, "I2S playback failed: %s" % _brief_message(exc)))
        # Let queued DMA frames and the trailing silence play before finally
        # deinitializes the channel; this loop remains cancellable/feeding.
        drain_started = _ticks_ms()
        _drain_i2s(i2s, http)
        drain_ms = _elapsed_ms(drain_started, _ticks_ms())
        # Turn the optional amplifier shutdown pin off after the DMA queue has
        # drained, before returning the observation (and before I2S deinit).
        if sd_pin is not None:
            if not _mute_amp(sd_pin, settings["sd_active_low"]):
                raise SpeechError(_interrupted(
                    state, "could not mute amplifier SD pin"))
            amp_muted = True
            amp_muted_after = True
        played_ms = state[0] * 1000 // TTS_SAMPLE_RATE
        frames = state[0]
        peak = state[1]
        peak_dbfs = _db_from_linear(peak / 32768.0) if peak > 0 else None
        if frames > 0 and state[2] > 0:
            rms_linear = math.sqrt(state[2] / frames) * 32.0
            rms_dbfs = _db_from_linear(rms_linear / 32768.0)
        else:
            rms_dbfs = None
        chars_per_second = (
            round(len(text) * TTS_SAMPLE_RATE / frames, 2) if frames else None)
        total_ms = _elapsed_ms(started_ticks, _ticks_ms())
        return {
            "chars": len(text),
            "source_chars": len(raw_text),
            "text_normalized": text != raw_text,
            "audio_bytes": total_bytes,
            "played_ms": played_ms,
            "sample_rate_hz": TTS_SAMPLE_RATE,
            "bits_per_sample": TTS_BITS,
            "source_channels": 1,
            "wire_channels": 2,
            "peak": peak,
            "peak_dbfs": peak_dbfs,
            "rms_dbfs": rms_dbfs,
            "clipped_samples": state[3],
            "chars_per_second": chars_per_second,
            "timings_ms": {
                "headers": headers_ms,
                "first_pcm": first_pcm_ms,
                "first_i2s_write": first_write_ms,
                "drain": drain_ms,
                "total": total_ms,
            },
            "amp": {
                "sd_pin": settings["sd_pin"],
                "sd_active_low": settings["sd_active_low"],
                "sd_enabled_during_playback": amp_enabled,
                "sd_muted_after": amp_muted_after,
                "gain_pin": settings["gain_pin"],
                "gain_mode": (
                    settings["gain_mode"]
                    if settings["gain_pin"] >= 0 else None),
            },
        }
    finally:
        if sd_pin is not None and not amp_muted:
            _mute_amp(sd_pin, settings["sd_active_low"])
        _close_i2s(i2s)
        _close_reader(reader)
