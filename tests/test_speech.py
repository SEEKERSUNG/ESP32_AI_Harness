import json
import math
import tempfile
import unittest
from array import array

from harness.agent import (
    Agent,
    ToolResult,
    builtin_tool_prompt,
    parse_tool_call,
    _native_tool_prompt,
    native_tool_definitions,
)
from harness.config import (
    Config,
    ConfigError,
    normalize_i2s_gain_mode,
    normalize_tts_voice,
    validate_i2s_pin,
    validate_i2s_pins,
    validate_tts_url,
)
from harness.http_client import HTTPError, HTTPBodyReader
from harness.llm import LLMStreamCancelled
from harness import speech as speech_module
from harness.speech import (
    I2S_DRAIN_MS,
    PREBUFFER_RAW_BYTES,
    PLAY_RAW_BYTES,
    SpeechError,
    TTS_SAMPLE_RATE,
    normalize_speech_text,
    require_tts_settings,
    speak_text,
    tts_available,
)
from tests.support import DummyBoard, DummyConfig


def speech_config(**overrides):
    values = {
        "tts_enabled": True,
        "i2s_bclk_pin": 4,
        "i2s_lrc_pin": 5,
        "i2s_dout_pin": 6,
        "tts_timeout_s": 30,
        "tts_max_chars": 20,
        "tts_max_duration_s": 2,
        "tts_volume": 100,
    }
    values.update(overrides)
    config = DummyConfig(**values)
    config.secrets["tts_api_key"] = "tts-secret-key"
    return config


def pcm_bytes(samples):
    result = bytearray()
    for sample in samples:
        encoded = sample & 65535
        result.append(encoded & 255)
        result.append(encoded >> 8)
    return bytes(result)


def pcm_chunks(raw, size=2048):
    return [raw[offset:offset + size]
            for offset in range(0, len(raw), size)]


def expected_stereo(samples, volume):
    gain = volume * 256 // 100
    result = bytearray()
    for sample in samples:
        value = (sample * gain) >> 8
        if value > 32767:
            value = 32767
        elif value < -32768:
            value = -32768
        encoded = value & 65535
        result.extend((encoded & 255, encoded >> 8,
                       encoded & 255, encoded >> 8))
    return bytes(result)


class FakeReader:
    def __init__(self, chunks=None, status=200,
                 headers=None, error_after=None, error=None,
                 events=None):
        self.chunks = list(chunks or [])
        self.status = status
        self.headers = ({"content-type": "audio/pcm"}
                        if headers is None else headers)
        self.closed = False
        self.reads = 0
        self.error_after = error_after
        self.error = error or HTTPError("Stream ended inside chunk")
        self.events = events
        self.limit_seen = []

    def read_chunk(self, limit=2048):
        self.reads += 1
        self.limit_seen.append(limit)
        if self.events is not None:
            self.events.append(("read", self.reads))
        if self.error_after is not None and self.reads >= self.error_after:
            raise self.error
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        return chunk[:limit]

    def close(self):
        self.closed = True


class FakeHttp:
    def __init__(self, reader=None, error=None, events=None):
        self.reader = reader
        self.error = error
        self.calls = []
        self.feed_count = 0
        self.feed = self._feed
        self.cancel_check = None
        self.events = events

    def _feed(self):
        self.feed_count += 1

    def post_stream(self, url, body, headers, **kwargs):
        self.calls.append({
            "url": url,
            "body": body,
            "headers": headers,
            "kwargs": kwargs,
        })
        if self.error is not None:
            raise self.error
        return self.reader


class FakeI2S:
    def __init__(self, parent, pins, rate, ibuf):
        self.parent = parent
        self.pins = pins
        self.rate = rate
        self.ibuf = ibuf
        self.writes = []
        self.deinited = False
        self.closed = False
        self.write_error = parent.write_error

    def write(self, payload):
        if self.write_error is not None:
            raise self.write_error
        data = bytes(payload)
        self.writes.append(data)
        if self.parent.events is not None:
            self.parent.events.append(("write", len(data), len(self.writes)))
        self.parent.write_hooks.fire(self, data)

    def deinit(self):
        self.deinited = True
        if self.parent.events is not None:
            self.parent.events.append(("deinit", len(self.writes)))

    def close(self):
        self.closed = True


class WriteHooks:
    def __init__(self):
        self.callbacks = []

    def add(self, callback):
        self.callbacks.append(callback)

    def fire(self, i2s, data):
        for callback in self.callbacks:
            callback(i2s, data)


class FakeI2SFactory:
    def __init__(self, events=None, write_error=None):
        self.calls = []
        self.instances = []
        self.events = events
        self.write_error = write_error
        self.write_hooks = WriteHooks()

    def __call__(self, bclk, lrc, dout, rate, ibuf):
        self.calls.append((bclk, lrc, dout, rate, ibuf))
        i2s = FakeI2S(self, (bclk, lrc, dout), rate, ibuf)
        self.instances.append(i2s)
        return i2s


class FakePin:
    def __init__(self, parent, number, mode, initial):
        self.parent = parent
        self.number = number
        self.mode = mode
        self.level = initial

    def value(self, level=None):
        if level is None:
            return self.level
        self.level = 1 if level else 0
        if self.parent.events is not None:
            self.parent.events.append(
                ("pin_write", self.number, self.level))
        if self.parent.write_error is not None:
            raise self.parent.write_error
        return self.level


class FakePinFactory:
    def __init__(self, events=None, write_error=None):
        self.calls = []
        self.pins = []
        self.events = events
        self.write_error = write_error

    def __call__(self, number, mode, value):
        initial = value if mode == "output" else None
        self.calls.append((number, mode, initial))
        pin = FakePin(self, number, mode, initial)
        self.pins.append(pin)
        if self.events is not None:
            self.events.append(("pin_init", number, mode, initial))
        return pin


class SpeechSettingsTests(unittest.TestCase):
    def test_valid_deepseek_tts_and_three_i2s_pins(self):
        config = speech_config()
        self.assertTrue(tts_available(config))
        settings = require_tts_settings(config)
        self.assertEqual("https://api.deepseek.com/v1/tools/tts",
                         settings["url"])
        self.assertEqual("stella", settings["voice_id"])
        self.assertEqual("tts-secret-key", settings["api_key"])
        self.assertEqual((4, 5, 6),
                         (settings["bclk"], settings["lrc"], settings["dout"]))
        self.assertEqual((-1, -1), (settings["gain_pin"], settings["sd_pin"]))
        self.assertEqual("high", settings["gain_mode"])
        self.assertIs(False, settings["sd_active_low"])
        self.assertIs(True, settings["normalize_text"])
        self.assertTrue(settings["filter_markdown"])
        self.assertEqual(24000, TTS_SAMPLE_RATE)

        optional = speech_config(
            i2s_gain_pin=18, i2s_sd_pin=8, i2s_gain_mode="LOW",
            i2s_sd_active_low=True, tts_normalize_text=False)
        settings = require_tts_settings(optional)
        self.assertEqual((18, 8), (settings["gain_pin"], settings["sd_pin"]))
        self.assertEqual("low", settings["gain_mode"])
        self.assertIs(True, settings["sd_active_low"])
        self.assertIs(False, settings["normalize_text"])

    def test_disabled_or_incomplete_config_is_not_available(self):
        cases = []
        cases.append((speech_config(tts_enabled=False),
                      "Speech output is disabled"))
        cases.append((speech_config(tts_url="ftp://example.test/tts"),
                      "TTS URL must start with http:// or https://"))
        config = speech_config()
        config.secrets["tts_api_key"] = ""
        cases.append((config, "TTS API key is not configured"))
        cases.append((speech_config(tts_voice_id="other"),
                      "TTS voice must be stella or tide"))
        cases.append((speech_config(i2s_bclk_pin=-1),
                      "I2S BCLK, LRC/WS and DOUT pins must be configured"))
        cases.append((speech_config(i2s_lrc_pin=26),
                      "reserved or unavailable"))
        cases.append((speech_config(i2s_dout_pin=4),
                      "must be distinct"))
        cases.append((speech_config(i2s_gain_pin=4),
                      "must be distinct"))
        cases.append((speech_config(i2s_sd_pin=5),
                      "must be distinct"))
        cases.append((speech_config(i2s_gain_pin=18, i2s_sd_pin=18),
                      "must be distinct"))
        cases.append((speech_config(i2s_sd_pin=26),
                      "reserved or unavailable"))
        cases.append((speech_config(i2s_gain_mode="bogus"),
                      "I2S gain mode must be high, float or low"))
        config = speech_config()
        config.secrets["tts_api_key"] = "bad\nkey"
        cases.append((config, "TTS API key contains invalid characters"))
        config = speech_config()
        config.secrets["tts_api_key"] = "bad key"
        cases.append((config, "TTS API key contains invalid characters"))
        cases.append((speech_config(tts_volume=101), "tts_volume"))
        cases.append((speech_config(tts_max_chars=0), "tts_max_chars"))
        cases.append((speech_config(tts_max_duration_s=1801),
                      "tts_max_duration_s"))
        cases.append((speech_config(tts_timeout_s=1801), "tts_timeout_s"))
        for config, message in cases:
            with self.subTest(message=message):
                self.assertFalse(tts_available(config))
                with self.assertRaises(SpeechError) as raised:
                    require_tts_settings(config)
                self.assertIn(message, str(raised.exception))

    def test_pin_and_url_validation_helpers(self):
        self.assertEqual(-1, validate_i2s_pin(""))
        self.assertEqual(-1, validate_i2s_pin(None))
        self.assertEqual(-1, validate_i2s_pin(-1))
        self.assertEqual(48, validate_i2s_pin(48))
        for bad in (0, 3, 19, 20, 22, 25, 26, 37, 43, 44, 45, 46, 49, -2,
                    True, "abc"):
            with self.subTest(pin=bad):
                with self.assertRaises(ConfigError):
                    validate_i2s_pin(bad)
        self.assertEqual((-1, -1, -1, -1, -1),
                         validate_i2s_pins(-1, -1, -1, require=False))
        with self.assertRaises(ConfigError):
            validate_i2s_pins(7, 7, -1, require=False)
        self.assertEqual((4, 5, 6, 18, 8),
                         validate_i2s_pins(4, 5, 6, 18, 8))
        self.assertEqual((4, 5, 6, -1, 8),
                         validate_i2s_pins(4, 5, 6, -1, 8))
        with self.assertRaises(ConfigError):
            validate_i2s_pins(4, 5, 6, 4, -1, require=False)
        with self.assertRaises(ConfigError):
            validate_i2s_pins(4, 5, 6, 18, 18, require=False)
        with self.assertRaises(ConfigError):
            validate_tts_url("http://")
        with self.assertRaises(ConfigError):
            validate_tts_url("https://example.test/a b")
        with self.assertRaises(ConfigError):
            validate_tts_url("x" * 600)
        for bad in (
                "https://[::1]/v1/tools/tts",
                "https://host:99999/x",
                "https://host:abc/x",
                "https:///x"):
            with self.subTest(url=bad):
                with self.assertRaises(ConfigError):
                    validate_tts_url(bad)
        self.assertEqual("tide", normalize_tts_voice("TIDE"))
        self.assertEqual("stella", normalize_tts_voice("invalid"))
        self.assertEqual("", normalize_tts_voice("invalid", ""))
        self.assertEqual("float", normalize_i2s_gain_mode("FLOAT"))
        self.assertEqual("high", normalize_i2s_gain_mode("bogus"))
        self.assertEqual("", normalize_i2s_gain_mode("bogus", ""))

    def test_config_file_normalizes_tts_fields_without_exposing_key(self):
        with tempfile.TemporaryDirectory() as root:
            with open(root + "/config.json", "w", encoding="utf-8") as handle:
                json.dump({
                    "tts_enabled": "yes",
                    "tts_url": "ftp://bad",
                    "tts_voice_id": "bogus",
                    "tts_timeout_s": 99999,
                    "tts_max_chars": 99999,
                    "tts_max_duration_s": 0,
                    "tts_volume": 300,
                    "tts_normalize_text": "no",
                    "i2s_bclk_pin": 4,
                    "i2s_lrc_pin": 26,
                    "i2s_dout_pin": "bad",
                    "i2s_gain_pin": "18",
                    "i2s_sd_pin": 0,
                    "i2s_sd_active_low": 1,
                    "i2s_gain_mode": "LOUD",
                }, handle)
            with open(root + "/secrets.json", "w", encoding="utf-8") as handle:
                json.dump({"tts_api_key": "secret-file-key"}, handle)
            config = Config(root)
            self.assertFalse(config.get("tts_enabled"))
            self.assertEqual("https://api.deepseek.com/v1/tools/tts",
                             config.get("tts_url"))
            self.assertEqual("stella", config.get("tts_voice_id"))
            self.assertEqual(1800, config.get("tts_timeout_s"))
            self.assertEqual(10000, config.get("tts_max_chars"))
            self.assertEqual(1, config.get("tts_max_duration_s"))
            self.assertEqual(100, config.get("tts_volume"))
            self.assertEqual(4, config.get("i2s_bclk_pin"))
            self.assertEqual(-1, config.get("i2s_lrc_pin"))
            self.assertEqual(-1, config.get("i2s_dout_pin"))
            self.assertEqual(18, config.get("i2s_gain_pin"))
            self.assertEqual(-1, config.get("i2s_sd_pin"))
            self.assertIs(True, config.get("tts_normalize_text"))
            self.assertIs(False, config.get("i2s_sd_active_low"))
            self.assertEqual("high", config.get("i2s_gain_mode"))
            self.assertEqual("secret-file-key", config.secret("tts_api_key"))
            public = config.public_values()
            self.assertNotIn("tts_api_key", public)
            self.assertNotIn("secret-file-key", str(public))


class SpeechNormalizationTests(unittest.TestCase):
    def test_weather_numbers_units_and_symbols_become_spoken_mandarin(self):
        self.assertEqual(
            "气温零下一点七摄氏度，湿度百分之六十八，风速一点六公里每小时。",
            normalize_speech_text(
                "气温-1.7°C，湿度68%，风速1.6 km/h。"))
        cases = (
            ("0°C", "零摄氏度"),
            ("23.5℃", "二十三点五摄氏度"),
            ("-0.5°F", "零下零点五华氏度"),
            ("+2.0℉", "二点零华氏度"),
            ("30°", "三十度"),
            ("1013 hPa", "一千零一十三百帕"),
            ("2.5 mm", "二点五毫米"),
            ("8 km", "八公里"),
            ("10", "10"),
            ("-5%", "负百分之五"),
            ("0.25%", "百分之零点二五"),
            ("-2 kg", "负二千克"),
            ("is_day=0", "is_day=0"),
            ("Hello, world.", "Hello, world."),
            ("已经很自然的中文", "已经很自然的中文"),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(expected, normalize_speech_text(source))

    def test_integer_reading_covers_zero_tens_hundreds_and_ten_thousands(self):
        cases = (
            (0, "零"), (5, "五"), (10, "十"), (11, "十一"),
            (20, "二十"), (21, "二十一"), (105, "一百零五"),
            (110, "一百一十"), (1001, "一千零一"), (1015, "一千零一十五"),
            (10000, "一万"), (10005, "一万零五"), (12345, "一万二千三百四十五"),
            (100000000, "一亿"),
        )
        for number, expected in cases:
            with self.subTest(number=number):
                self.assertEqual(expected, speech_module._cn_integer(number))


class SpeechPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.sleep_calls = []
        original = speech_module._sleep_ms

        def fake_sleep(milliseconds):
            self.sleep_calls.append(milliseconds)

        speech_module._sleep_ms = fake_sleep
        self.addCleanup(setattr, speech_module, "_sleep_ms", original)

    def test_deepseek_request_body_and_fixed_buffer_streaming(self):
        # 6000 frames = 12000 mono bytes, longer than prebuffer + one chunk.
        samples = [((index * 137) % 20000) - 10000
                   for index in range(6000)]
        raw = pcm_bytes(samples)
        chunks = [raw[offset:offset + 2048]
                  for offset in range(0, len(raw), 2048)]
        events = []
        reader = FakeReader(chunks=chunks, events=events)
        http = FakeHttp(reader=reader, events=events)
        factory = FakeI2SFactory(events=events)
        pins = FakePinFactory(events=events)
        config = speech_config(tts_max_chars=100, tts_volume=50,
                               tts_filter_markdown=False)
        result = speak_text(
            config, http, "  你好，世界啊  ", i2s_factory=factory,
            pin_factory=pins)

        self.assertEqual(6, result["chars"])
        self.assertEqual(6, result["source_chars"])
        self.assertIs(False, result["text_normalized"])
        self.assertEqual(12000, result["audio_bytes"])
        self.assertEqual(250, result["played_ms"])
        self.assertEqual(24000, result["sample_rate_hz"])
        self.assertEqual(16, result["bits_per_sample"])
        self.assertEqual(1, result["source_channels"])
        self.assertEqual(2, result["wire_channels"])
        self.assertGreater(result["peak"], 0)
        self.assertIsNotNone(result["peak_dbfs"])
        self.assertIsNotNone(result["rms_dbfs"])
        self.assertEqual(0, result["clipped_samples"])
        self.assertEqual(24.0, result["chars_per_second"])
        self.assertEqual(
            {"headers", "first_pcm", "first_i2s_write", "drain", "total"},
            set(result["timings_ms"]))
        timings = result["timings_ms"]
        for name in ("headers", "first_pcm", "first_i2s_write", "drain", "total"):
            self.assertIsInstance(timings[name], int)
            self.assertGreaterEqual(timings[name], 0)
        self.assertLessEqual(timings["headers"], timings["first_pcm"])
        self.assertLessEqual(timings["first_pcm"], timings["first_i2s_write"])
        self.assertLessEqual(timings["first_i2s_write"], timings["total"])
        self.assertEqual({
            "sd_pin": -1,
            "sd_active_low": False,
            "sd_enabled_during_playback": False,
            "sd_muted_after": None,
            "gain_pin": -1,
            "gain_mode": None,
        }, result["amp"])
        # Both optional amplifier pins are unbound by default: never touched.
        self.assertEqual([], pins.calls)
        self.assertNotIn("audio", result)
        self.assertNotIn("tts-secret-key", str(result))
        self.assertEqual(1, len(http.calls))
        call = http.calls[0]
        self.assertEqual("https://api.deepseek.com/v1/tools/tts",
                         call["url"])
        self.assertEqual({
            "text": "你好，世界啊",
            "voice_id": "stella",
            "format": "pcm",
            "filter_markdown": False,
        }, json.loads(call["body"]))
        self.assertEqual("Bearer tts-secret-key",
                         call["headers"]["Authorization"])
        self.assertEqual("audio/pcm", call["headers"]["Accept"])
        self.assertEqual("application/json", call["headers"]["Content-Type"])
        options = call["kwargs"]
        self.assertEqual(30, options["timeout"])
        self.assertEqual(30, options["idle_timeout"])
        self.assertEqual(30, options["first_byte_timeout"])
        self.assertTrue(options["tls_verify"])
        self.assertEqual("/ca.pem", options["ca_file"])
        # 2 s limit + bounded transport slack.
        self.assertEqual(96000 + 2048 * 4, options["max_response"])

        self.assertEqual([(4, 5, 6, 24000, 16384)], factory.calls)
        self.assertEqual(1, len(factory.instances))
        i2s = factory.instances[0]
        self.assertTrue(i2s.deinited)
        self.assertFalse(i2s.closed)
        self.assertTrue(reader.closed)
        # Five full stereo blocks at 4096 bytes, one final partial stereo
        # block, then a 10 ms silence flush. No write retains the whole body.
        self.assertEqual(7, len(i2s.writes))
        self.assertTrue(all(len(data) <= 4096 for data in i2s.writes))
        self.assertTrue(all(limit == 2048 for limit in reader.limit_seen))
        self.assertEqual(expected_stereo(samples, 50),
                         b"".join(i2s.writes[:-1]))
        self.assertEqual(bytes(240 * 4), i2s.writes[-1])
        # Playback began after the fixed prebuffer and before all input was
        # consumed; later writes interleave with reads.
        first_write = next(i for i, event in enumerate(events)
                           if event[0] == "write")
        write_events = [event for event in events if event[0] == "write"]
        self.assertTrue(write_events)
        self.assertLess(first_write, len(events) - 1)
        self.assertGreaterEqual(
            sum(1 for event in events[:first_write] if event[0] == "read"), 5)
        self.assertGreater(reader.reads, 5)
        self.assertGreater(http.feed_count, 0)
        self.assertEqual(I2S_DRAIN_MS, sum(self.sleep_calls))
        self.assertTrue(all(step <= 20 for step in self.sleep_calls))
        self.assertEqual(30, config.get("tts_timeout_s"))

    def test_audio_metrics_peak_rms_clipping_and_silence(self):
        # 2400 frames = 100 ms. Values exercise positive/negative samples and
        # the volume scaling; RMS is reported from the scaled output samples.
        pattern = [1000, -2000, 3000, -4000]
        samples = pattern * 600
        reader = FakeReader(chunks=pcm_chunks(pcm_bytes(samples)))
        factory = FakeI2SFactory()
        result = speak_text(
            speech_config(tts_max_chars=20), FakeHttp(reader), "Hi",
            i2s_factory=factory)
        self.assertEqual(100, result["played_ms"])
        self.assertEqual(4000, result["peak"])
        self.assertAlmostEqual(
            20 * math.log10(4000 / 32768.0), result["peak_dbfs"], places=2)
        # True RMS is ~2738.6 (-21.56 dBFS); the Viper-safe quantized
        # accumulator stays within 0.1 dB at this normal speech level.
        true_rms = math.sqrt(sum(value * value for value in pattern) / 4.0)
        self.assertAlmostEqual(
            20 * math.log10(true_rms / 32768.0),
            result["rms_dbfs"], delta=0.15)
        self.assertEqual(0, result["clipped_samples"])
        self.assertEqual(20.0, result["chars_per_second"])

        # Volume zero produces digital silence; dB fields explicitly report
        # None rather than a fake numeric floor.
        reader = FakeReader(chunks=[pcm_bytes([1000, -1000, 2000, -2000])])
        result = speak_text(
            speech_config(tts_volume=0), FakeHttp(reader), "mute",
            i2s_factory=FakeI2SFactory())
        self.assertEqual(0, result["peak"])
        self.assertIsNone(result["peak_dbfs"])
        self.assertIsNone(result["rms_dbfs"])
        self.assertEqual(0, result["clipped_samples"])

        # The fallback converter counts samples that would have to be
        # clamped (gain is normally <= 256, so this is a defensive path).
        src = pcm_bytes([-32768, 32767, 100, -100])
        dst = bytearray(16)
        stats = array("i", [0, 0, 0])
        speech_module._pcm_to_stereo_python(src, dst, 4, 300, stats)
        self.assertEqual(2, stats[2])
        self.assertEqual(32768, stats[0])

    def test_optional_gain_and_sd_pins_cycle_without_mute_during_settle(self):
        samples = [1000, -1000, 2000, -2000] * 600  # 100 ms
        raw = pcm_bytes(samples)
        events = []
        reader = FakeReader(chunks=pcm_chunks(raw), events=events)
        http = FakeHttp(reader=reader, events=events)
        factory = FakeI2SFactory(events=events)
        pins = FakePinFactory(events=events)
        config = speech_config(
            i2s_gain_pin=18, i2s_sd_pin=8, i2s_gain_mode="high",
            tts_max_chars=100)
        result = speak_text(
            config, http, "amp pins", i2s_factory=factory, pin_factory=pins)
        self.assertEqual(
            [(18, "output", 1), (8, "output", 0)], pins.calls)
        i2s = factory.instances[0]
        self.assertTrue(i2s.deinited)
        self.assertTrue(reader.closed)
        # First I2S write is the 50 ms clock-settle silence, still muted;
        # SD then enables just before real audio. Final silence and drain
        # happen before SD is driven back to mute and I2S deinitialized.
        self.assertEqual(bytes(1200 * 4), i2s.writes[0])
        self.assertEqual(expected_stereo(samples, 100),
                         b"".join(i2s.writes[1:-1]))
        self.assertEqual(bytes(240 * 4), i2s.writes[-1])
        enable_index = events.index(("pin_write", 8, 1))
        self.assertEqual(("write", 1200 * 4, 1), events[enable_index - 1])
        mute_index = events.index(("pin_write", 8, 0))
        deinit_index = next(
            index for index, event in enumerate(events)
            if event[0] == "deinit")
        self.assertLess(enable_index, mute_index)
        self.assertLess(mute_index, deinit_index)
        amp = result["amp"]
        self.assertEqual(8, amp["sd_pin"])
        self.assertIs(False, amp["sd_active_low"])
        self.assertIs(True, amp["sd_enabled_during_playback"])
        self.assertIs(True, amp["sd_muted_after"])
        self.assertEqual(18, amp["gain_pin"])
        self.assertEqual("high", amp["gain_mode"])
        self.assertEqual(0, pins.pins[1].level)

    def test_active_low_sd_and_gain_modes(self):
        for mode, expected_mode, expected_level in (
                ("high", "output", 1),
                ("low", "output", 0),
                ("float", "input", None)):
            with self.subTest(gain_mode=mode):
                events = []
                pins = FakePinFactory(events=events)
                reader = FakeReader(chunks=[pcm_bytes([100, -100])],
                                    events=events)
                config = speech_config(
                    i2s_gain_pin=18, i2s_sd_pin=8, i2s_sd_active_low=True,
                    i2s_gain_mode=mode, tts_volume=0)
                result = speak_text(
                    config, FakeHttp(reader, events=events), "pin modes",
                    i2s_factory=FakeI2SFactory(events=events),
                    pin_factory=pins)
                self.assertEqual(
                    [(18, expected_mode, expected_level),
                     (8, "output", 1)], pins.calls)
                self.assertEqual(
                    [("pin_write", 8, 0), ("pin_write", 8, 1)],
                    [event for event in events
                     if event[0] == "pin_write" and event[1] == 8])
                self.assertEqual(1, pins.pins[1].level)  # active-low muted
                self.assertIs(True, result["amp"]["sd_active_low"])
                self.assertIs(True, result["amp"]["sd_muted_after"])
                self.assertEqual(mode, result["amp"]["gain_mode"])

    def test_optional_pin_setup_failure_never_calls_network(self):
        class BrokenPins:
            def __call__(self, number, mode, value):
                raise OSError("GPIO unavailable")

        http = FakeHttp(FakeReader(chunks=[pcm_bytes([1, 2])]))
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(
                speech_config(i2s_sd_pin=8), http, "cannot init",
                i2s_factory=factory, pin_factory=BrokenPins())
        self.assertIn("Could not configure amplifier pins", str(raised.exception))
        self.assertEqual([], http.calls)
        self.assertEqual([], factory.instances)

    def test_normalization_is_opt_in_and_limit_applies_to_spoken_text(self):
        source = "气温-1.7°C，湿度68%，风速1.6 km/h。"
        normalized = "气温零下一点七摄氏度，湿度百分之六十八，风速一点六公里每小时。"
        reader = FakeReader(chunks=pcm_chunks(
            pcm_bytes([1000, -1000] * 1200)))
        http = FakeHttp(reader)
        result = speak_text(
            speech_config(tts_max_chars=100), http, source,
            i2s_factory=FakeI2SFactory())
        self.assertTrue(result["text_normalized"])
        self.assertEqual(len(source), result["source_chars"])
        self.assertEqual(len(normalized), result["chars"])
        self.assertEqual(normalized, json.loads(http.calls[0]["body"])["text"])

        reader = FakeReader(chunks=pcm_chunks(
            pcm_bytes([1000, -1000] * 1200)))
        http = FakeHttp(reader)
        result = speak_text(
            speech_config(tts_max_chars=100, tts_normalize_text=False),
            http, source, i2s_factory=FakeI2SFactory())
        self.assertFalse(result["text_normalized"])
        self.assertEqual(source, json.loads(http.calls[0]["body"])["text"])

        # Raw "68%" is 3 chars, but spoken "百分之六十八" is 6 chars: the
        # configured limit applies to the normalized text actually sent.
        http = FakeHttp(FakeReader(chunks=[pcm_bytes([100, -100])]))
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(
                speech_config(tts_max_chars=3), http, "68%",
                i2s_factory=factory)
        message = str(raised.exception)
        self.assertIn("tts_max_chars=3", message)
        self.assertIn("6 characters after normalization", message)
        self.assertEqual([], http.calls)
        self.assertEqual([], factory.calls)

    def test_dma_drain_precedes_cleanup_and_stays_cancellable(self):
        samples = [100, -100, 200, -200]
        reader = FakeReader(chunks=[pcm_bytes(samples)])
        http = FakeHttp(reader)
        factory = FakeI2SFactory()
        seen = []

        def sleep_and_cancel_after_first_drain_step(milliseconds):
            self.sleep_calls.append(milliseconds)
            i2s = factory.instances[0]
            seen.append((milliseconds, i2s.deinited, reader.closed))
            if len(seen) == 1:
                def cancel():
                    raise LLMStreamCancelled()
                http.cancel_check = cancel

        speech_module._sleep_ms = sleep_and_cancel_after_first_drain_step
        with self.assertRaises(LLMStreamCancelled):
            speak_text(speech_config(), http, "drain", i2s_factory=factory)
        # Queued DMA frames are still live while waiting; cancellation then
        # runs cleanup without waiting for the full drain period.
        self.assertEqual((20, False, False), seen[0])
        self.assertEqual(1, len(seen))
        self.assertLess(sum(self.sleep_calls), I2S_DRAIN_MS)
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

    def test_short_audio_starts_at_eof_and_volume_is_software_scaled(self):
        samples = [-32768, -1, 0, 1, 32767]
        raw = pcm_bytes(samples)
        # 4 bytes in WAV-like? No, raw PCM may split a sample across reads.
        chunks = [raw[:1], raw[1:2], raw[2:5], raw[5:]]
        reader = FakeReader(chunks=chunks)
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        config = speech_config(tts_volume=25)
        result = speak_text(config, http, "small", i2s_factory=factory)
        self.assertEqual(len(raw), result["audio_bytes"])
        self.assertEqual(0, result["played_ms"])  # 5 frames < 1 ms
        i2s = factory.instances[0]
        self.assertEqual(expected_stereo(samples, 25),
                         b"".join(i2s.writes[:-1]))
        self.assertEqual(240 * 4, len(i2s.writes[-1]))
        self.assertTrue(i2s.deinited)
        self.assertTrue(reader.closed)
        self.assertFalse(reader.reads < len(chunks))  # EOF was observed

    def test_volume_zero_streams_stereo_silence(self):
        samples = [1234, -1234, 32767, -32768]
        raw = pcm_bytes(samples)
        reader = FakeReader(chunks=[raw])
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        config = speech_config(tts_volume=0)
        speak_text(config, http, "mute", i2s_factory=factory)
        output = b"".join(factory.instances[0].writes[:-1])
        self.assertEqual(len(samples) * 4, len(output))
        self.assertEqual(bytes(len(samples) * 4), output)

    def test_partial_pcm_and_premature_stream_error_release_resources(self):
        # A final odd byte is truncated PCM and is rejected after full blocks.
        reader = FakeReader(chunks=[b"\x00\x00\x01"])
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), http, "odd", i2s_factory=factory)
        self.assertIn("TTS PCM stream ended with a partial sample",
                      str(raised.exception))
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

        # A mid-stream HTTP error after prebuffer is reported as an
        # interrupted playback and still closes both resources.
        raw = bytes(2048 * 6)
        reader = FakeReader(chunks=[raw[:2048], raw[2048:4096],
                                    raw[4096:6144], raw[6144:8192],
                                    raw[8192:10240]],
                            error_after=6)
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), http, "interrupted",
                       i2s_factory=factory)
        text = str(raised.exception)
        self.assertIn("Speech interrupted after 0.213s", text)
        self.assertIn("Stream ended inside chunk", text)
        i2s = factory.instances[0]
        self.assertEqual(5, len(i2s.writes))
        self.assertTrue(i2s.deinited)
        self.assertTrue(reader.closed)

        # I2S write errors are also cleaned up.
        reader = FakeReader(chunks=[pcm_bytes([1, 2])])
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory(write_error=OSError("bus busy"))
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), http, "busy", i2s_factory=factory)
        self.assertIn("I2S playback failed: bus busy", str(raised.exception))
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

    def test_request_failures_release_reader_without_opening_i2s(self):
        for status, fragment in (
                (400, "HTTP 400"),
                (429, "HTTP 429"),
                (503, "HTTP 503"),
                (504, "HTTP 504"),
                (500, "HTTP 500")):
            reader = FakeReader(status=status)
            http = FakeHttp(reader=reader)
            factory = FakeI2SFactory()
            with self.subTest(status=status):
                with self.assertRaises(SpeechError) as raised:
                    speak_text(speech_config(), http, "hello",
                               i2s_factory=factory)
                self.assertIn(fragment, str(raised.exception))
                self.assertNotIn("tts-secret-key", str(raised.exception))
                self.assertTrue(reader.closed)
                self.assertEqual([], factory.calls)

        class TransportFailure(FakeHttp):
            pass
        http = FakeHttp(error=HTTPError("HTTP response headers timed out"))
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), http, "hello", i2s_factory=factory)
        self.assertIn("TTS request failed: HTTP response headers timed out",
                      str(raised.exception))
        self.assertEqual([], factory.calls)

    def test_response_type_and_empty_audio_rejected(self):
        for content_type, fragment in (
                ("audio/wav", "not raw PCM"),
                ("application/json", "not raw PCM"),
                ("", "(missing)")):
            reader = FakeReader(headers={"Content-Type": content_type})
            factory = FakeI2SFactory()
            with self.subTest(content_type=content_type):
                with self.assertRaises(SpeechError) as raised:
                    speak_text(speech_config(), FakeHttp(reader), "hello",
                               i2s_factory=factory)
                self.assertIn(fragment, str(raised.exception))
                self.assertTrue(reader.closed)
                self.assertEqual([], factory.calls)

        reader = FakeReader(headers={
            "content-type": "audio/pcm", "content-encoding": "gzip"})
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), FakeHttp(reader), "hello",
                       i2s_factory=factory)
        self.assertIn("compressed", str(raised.exception))
        self.assertNotIn("tts-secret-key", str(raised.exception))
        self.assertTrue(reader.closed)
        self.assertEqual([], factory.calls)

        reader = FakeReader(chunks=[])
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(), FakeHttp(reader), "hello",
                       i2s_factory=factory)
        self.assertIn("returned no audio", str(raised.exception))
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

    def test_empty_text_too_long_text_and_audio_duration_limit(self):
        factory = FakeI2SFactory()
        reader = FakeReader(chunks=[])
        http = FakeHttp(reader)
        with self.assertRaises(SpeechError):
            speak_text(speech_config(), http, "   ", i2s_factory=factory)
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(tts_max_chars=3), http, "four",
                       i2s_factory=factory)
        self.assertIn("tts_max_chars=3", str(raised.exception))
        with self.assertRaises(SpeechError):
            speak_text(speech_config(), http, 123, i2s_factory=factory)
        self.assertEqual([], http.calls)
        self.assertEqual([], factory.calls)

        # 1 s limit = 48000 raw bytes. The 24th 2048-byte chunk crosses it.
        reader = FakeReader(chunks=[bytes(2048) for _ in range(30)])
        http = FakeHttp(reader)
        factory = FakeI2SFactory()
        with self.assertRaises(SpeechError) as raised:
            speak_text(speech_config(tts_max_duration_s=1), http, "long",
                       i2s_factory=factory)
        self.assertIn("audio exceeds tts_max_duration_s=1s",
                      str(raised.exception))
        self.assertIn("Speech interrupted after", str(raised.exception))
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

    def test_request_body_limit_and_errors_hide_key(self):
        config = speech_config(tts_max_chars=10000)
        http = FakeHttp(FakeReader())
        with self.assertRaises(SpeechError) as raised:
            speak_text(config, http, "😀" * 6000)
        self.assertIn("64 KiB", str(raised.exception))
        self.assertEqual([], http.calls)
        # The key can never appear in a validation or HTTP error message.
        for config in (speech_config(tts_volume=101),):
            try:
                speak_text(config, http, "hello")
            except SpeechError as exc:
                self.assertNotIn("tts-secret-key", str(exc))

    def test_cancel_callback_propagates_after_closing_reader_and_i2s(self):
        class StopPlayback(LLMStreamCancelled):
            pass
        reader = FakeReader(chunks=[bytes(2048) for _ in range(8)])
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        counter = [0]

        def cancel():
            counter[0] += 1
            # Let the HTTP reader prefill and the first block play, then stop.
            if counter[0] >= 14:
                raise StopPlayback()

        http.cancel_check = cancel
        with self.assertRaises(StopPlayback):
            speak_text(speech_config(), http, "cancel me",
                       i2s_factory=factory)
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)

    def test_bounded_reader_consumes_binary_incrementally(self):
        class Stream:
            def __init__(self, parts):
                self.parts = list(parts)

            def settimeout(self, value):
                pass

            def recv(self, size):
                if not self.parts:
                    return b""
                return self.parts.pop(0)[:size]

        payload = bytes(range(10)) * 3
        # Chunked transfer split across both network fragments and chunk
        # boundaries, including arbitrary binary bytes.
        wire = b"5\r\n" + payload[:5] + b"\r\n" + \
               b"a\r\n" + payload[5:15] + b"\r\n" + \
               b"f\r\n" + payload[15:] + b"\r\n0\r\n\r\n"
        parts = [wire[i:i + 3] for i in range(0, len(wire), 3)]
        reader = HTTPBodyReader(
            Stream(parts),
            {"_status_line": "HTTP/1.1 200 OK",
             "transfer-encoding": "chunked"},
            b"",
            max_response=100,
            idle_timeout=5,
            feed=lambda: None,
            trace=lambda message: None,
        )
        received = bytearray()
        while True:
            chunk = reader.read_chunk(7)
            if not chunk:
                break
            self.assertLessEqual(len(chunk), 7)
            received.extend(chunk)
        self.assertEqual(payload, bytes(received))
        self.assertTrue(reader.eof)
        self.assertEqual(b"", reader.read_chunk(7))
        with self.assertRaises(HTTPError):
            reader.read_chunk(0)

        # A truncated chunked body must remain an HTTP error, not a clean EOF.
        premature = HTTPBodyReader(
            Stream([b"5\r\nabc"]),
            {"_status_line": "HTTP/1.1 200 OK",
             "transfer-encoding": "chunked"},
            b"",
            max_response=100,
            idle_timeout=5,
            feed=lambda: None,
            trace=lambda message: None,
        )
        self.assertEqual(b"abc", premature.read_chunk(7))
        with self.assertRaises(HTTPError):
            premature.read_chunk(7)

        # Content-Length responses yield bounded chunks and detect a short
        # body; close-delimited responses also stream before EOF.
        for headers, wire_parts, expected, truncated_body in (
                ({"_status_line": "HTTP/1.1 200 OK", "content-length": "6"},
                 [b"\x00\x01", b"\x02\x03\x04\x05"],
                 b"\x00\x01\x02\x03\x04\x05", False),
                ({"_status_line": "HTTP/1.1 200 OK", "content-length": "6"},
                 [b"\x00\x01\x02"], b"\x00\x01\x02", True),
                ({"_status_line": "HTTP/1.1 200 OK"},
                 [b"ab", b"cd", b"ef"], b"abcdef", False)):
            with self.subTest(headers=headers, parts=wire_parts):
                r = HTTPBodyReader(
                    Stream(wire_parts), headers, b"", max_response=100,
                    idle_timeout=5, feed=lambda: None,
                    trace=lambda message: None)
                got = bytearray()
                if truncated_body:
                    with self.assertRaises(HTTPError):
                        while True:
                            piece = r.read_chunk(2)
                            if not piece:
                                break
                            got.extend(piece)
                    self.assertEqual(expected, bytes(got))
                else:
                    while True:
                        piece = r.read_chunk(2)
                        if not piece:
                            break
                        self.assertLessEqual(len(piece), 2)
                        got.extend(piece)
                    self.assertEqual(expected, bytes(got))
                r.close()


class SpeechAgentIntegrationTests(unittest.TestCase):
    def test_native_schema_prompt_and_textual_tool_sync(self):
        disabled = DummyConfig()
        self.assertFalse(tts_available(disabled))
        names = [tool["name"]
                 for tool in native_tool_definitions(disabled)]
        self.assertNotIn("__speak", names)
        self.assertNotIn("__speak",
                         builtin_tool_prompt(disabled))
        self.assertNotIn("__speak",
                         _native_tool_prompt(disabled))

        config = speech_config()
        self.assertTrue(tts_available(config))
        tools = {tool["name"]: tool
                 for tool in native_tool_definitions(config)}
        self.assertIn("__speak", tools)
        schema = tools["__speak"]["parameters"]
        self.assertEqual(["text"], schema["required"])
        self.assertEqual({"text"}, set(schema["properties"]))
        self.assertEqual("string", schema["properties"]["text"]["type"])
        self.assertIn("tts_max_chars=20 normalized characters",
                      schema["properties"]["text"]["description"])
        self.assertIn("rejected, never truncated",
                      schema["properties"]["text"]["description"])
        self.assertIn("peak/RMS", tools["__speak"]["description"])
        self.assertIn("tts_max_chars=20", builtin_tool_prompt(config))
        self.assertIn("Text normalization is enabled",
                      builtin_tool_prompt(config))
        self.assertIn("is_day=0 -> dusk", builtin_tool_prompt(config))
        self.assertIn("tts_max_chars=20", _native_tool_prompt(config))
        self.assertIn('"name":"__speak"',
                      builtin_tool_prompt(config))
        self.assertIn(
            "- Available built-ins: __ask, __time, __background, "
            "__schedule, __http, __search, __speak.",
            builtin_tool_prompt(config))
        self.assertIn("__speak",
                      _native_tool_prompt(config))
        _, call = parse_tool_call(
            '```tool\n{"name":"__speak","args":{"text":"Hello"}}\n```')
        self.assertEqual("__speak", call["name"])
        self.assertEqual("Hello", call["args"]["text"])
        # The textual fallback accepts a full TTS-sized text field instead
        # of the default small tool-args limit.
        long_text = "a" * 5000
        _, long_call = parse_tool_call(
            '```tool\n{"name":"__speak","args":{"text":"%s"}}\n```'
            % long_text)
        self.assertEqual(long_text, long_call["args"]["text"])

    def test_agent_executes_speak_tool_and_returns_short_status(self):
        class FakeLLM:
            supports_native_tools = True

            def __init__(self):
                self.calls = []
                self.last_reasoning = ""
                self.last_tool_calls = []

            def complete(self, messages, **kwargs):
                self.calls.append(messages)
                if len(self.calls) == 1:
                    self.last_tool_calls = [{
                        "id": "call_1",
                        "name": "__speak",
                        "args": {"text": "Hello"},
                    }]
                    return ""
                self.last_tool_calls = []
                return "Played."

        raw = pcm_bytes([100, -100, 200, -200])
        reader = FakeReader(chunks=[raw])
        http = FakeHttp(reader=reader)
        factory = FakeI2SFactory()
        config = speech_config(tts_volume=50)
        agent = Agent(config, FakeLLM(), DummyBoard(), http=http,
                      i2s_factory=factory)
        explanation, has_code = agent.ask("say hello")
        self.assertEqual("Played.", explanation)
        self.assertFalse(has_code)
        self.assertEqual(1, len(factory.instances))
        self.assertTrue(factory.instances[0].deinited)
        self.assertTrue(reader.closed)
        self.assertGreaterEqual(len(agent.llm.calls), 2)
        tool_messages = [message for message in agent.llm.calls[1]
                         if message.get("role") == "tool"]
        self.assertEqual(1, len(tool_messages))
        observation = tool_messages[0]["content"]
        self.assertIn("Spoken 5 chars", observation)
        self.assertIn("24000 Hz/16-bit mono -> stereo", observation)
        self.assertIn("peak=", observation)
        self.assertIn("RMS", observation)
        self.assertIn("clipped=0 samples", observation)
        self.assertIn("Timings ms: headers=", observation)
        self.assertIn("first_pcm=", observation)
        self.assertIn("first_i2s_write=", observation)
        self.assertIn("Amp: SD pin unbound (not controlled); GAIN pin unbound",
                      observation)
        self.assertNotIn("tts-secret-key", observation)
        self.assertNotIn("Hello", observation)

        ok = agent._execute_tool({"name": "__speak", "args": {"text": ""}})
        self.assertFalse(ok.ok)
        self.assertIn("non-empty text", ok.error)
        too_long = agent._execute_tool({
            "name": "__speak", "args": {"text": "x" * 21}})
        self.assertFalse(too_long.ok)
        self.assertIn("tts_max_chars=20", too_long.error)

    def test_agent_propagates_cancel_and_cleans_up(self):
        class CancelReader(FakeReader):
            def read_chunk(self, limit=2048):
                raise LLMStreamCancelled()
        reader = CancelReader()
        http = FakeHttp(reader)
        factory = FakeI2SFactory()
        agent = Agent(speech_config(), object(), DummyBoard(), http=http,
                      i2s_factory=factory)
        with self.assertRaises(LLMStreamCancelled):
            agent._execute_tool({"name": "__speak", "args": {"text": "stop"}})
        self.assertTrue(reader.closed)
        self.assertTrue(factory.instances[0].deinited)


if __name__ == "__main__":
    unittest.main()
