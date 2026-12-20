"""Password hashing, RAM sessions and login throttling for the web console."""

import os
import time

try:
    import _thread
except ImportError:
    _thread = None


class WebAuthError(Exception):
    status = 400
    code = "auth"
    retry_after = None


def auth_error(message, code="auth", status=400, retry_after=None):
    error = WebAuthError(message)
    error.code = code
    error.status = status
    error.retry_after = retry_after
    return error


def now_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def ticks_add(value, delta):
    if hasattr(time, "ticks_add"):
        return time.ticks_add(value, delta)
    return value + delta


def ticks_diff(later, earlier):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(later, earlier)
    return later - earlier


def sleep_ms(value):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(value)
    else:
        time.sleep(value / 1000.0)


def _hex(data):
    result = []
    for byte in data:
        if not isinstance(byte, int):
            byte = ord(byte)
        result.append("%02x" % byte)
    return "".join(result)


def _unhex(value):
    try:
        out = bytearray()
        for index in range(0, len(value), 2):
            out.append(int(value[index:index + 2], 16))
        return bytes(out)
    except (ValueError, TypeError):
        return None


def is_hex(value, length=None):
    if not isinstance(value, str):
        return False
    if length is not None and len(value) != length:
        return False
    for char in value:
        if char not in "0123456789abcdef":
            return False
    return True


def constant_time_equal(left, right):
    left = left if isinstance(left, bytes) else str(left).encode()
    right = right if isinstance(right, bytes) else str(right).encode()
    if len(left) != len(right):
        return False
    diff = 0
    for index in range(len(left)):
        diff |= left[index] ^ right[index]
    return diff == 0


def random_bytes(count, fallback_seed=None):
    try:
        data = os.urandom(count)
        if data:
            return bytes(data)
    except (AttributeError, OSError):
        pass
    try:
        import machine
        seed = bytes(machine.unique_id())
    except Exception:
        seed = b"esp32"
    if fallback_seed is not None:
        seed += str(fallback_seed).encode()
    seed += str(now_ms()).encode()
    out = bytearray()
    counter = 0
    while len(out) < count:
        try:
            import hashlib
            digest = hashlib.sha256(seed + str(counter).encode()).digest()
        except ImportError:
            digest = bytes((seed[index % len(seed)] ^ (counter + index)) % 256
                           for index in range(32))
        out.extend(digest)
        counter += 1
    return bytes(out[:count])


def _digest_hex(data):
    try:
        import hashlib
    except ImportError:
        raise auth_error("hashlib is unavailable; web login is disabled", "internal", 500)
    digest = hashlib.sha256(data).digest()
    return _hex(digest)


PASSWORD_ROUNDS = 10000
PASSWORD_HASH_PREFIX = "v2$"


def hash_password(password, salt):
    """Legacy single-round hash, kept to verify existing secrets.json files."""
    return _digest_hex((salt + ":" + password).encode())


def iterated_password_hash(password, salt, rounds=PASSWORD_ROUNDS):
    """Iterate SHA-256 to slow offline guessing if secrets.json leaks.

    MicroPython's hashlib has no PBKDF2 on this port, so this is a bounded
    iterated hash rather than a full KDF. The round count is stored in the
    hash so a later change can still verify old credentials.
    """
    try:
        import hashlib
    except ImportError:
        raise auth_error(
            "hashlib is unavailable; web login is disabled", "internal", 500)
    rounds = max(1, int(rounds))
    seed = (salt + ":" + password).encode()
    digest = seed
    # This loop allocates two short-lived objects per round. On the board the
    # application heap is large and fragmented, so automatic collection can
    # run dozens of times while scanning it and turn a ~0.5 s login into 10 s.
    # Pause cyclic GC only for the bounded default-sized loop (<= 20000
    # rounds); always restore its previous state, and retry with normal GC if
    # memory is tight so turning GC off can never turn into a login failure.
    gc_module = None
    gc_disabled = False
    if rounds <= 20000:
        try:
            import gc as gc_module
            is_enabled = getattr(gc_module, "isenabled", None)
            enabled = True if is_enabled is None else bool(is_enabled())
            if enabled:
                gc_module.disable()
                gc_disabled = True
        except Exception:
            gc_module = None
            gc_disabled = False
    try:
        try:
            for _ in range(rounds):
                digest = hashlib.sha256(digest).digest()
        except MemoryError:
            if not gc_disabled:
                raise
            try:
                gc_module.enable()
            except Exception:
                pass
            gc_disabled = False
            gc_module.collect()
            digest = seed
            for _ in range(rounds):
                digest = hashlib.sha256(digest).digest()
    finally:
        if gc_disabled:
            try:
                gc_module.enable()
            except Exception:
                pass
    return _hex(digest)


def new_salt(random_fn=None):
    random_fn = random_fn or random_bytes
    return _hex(random_fn(16))


def new_token(random_fn=None):
    random_fn = random_fn or random_bytes
    return _hex(random_fn(16))


def parse_cookie(header, name="harness_session"):
    if not header:
        return None
    for part in header.split(";"):
        part = part.strip()
        if not part:
            continue
        key, separator, value = part.partition("=")
        if separator and key.strip() == name:
            token = value.strip()
            if is_hex(token, 32):
                return token
    return None


def cookie_header(token, max_age):
    return ("harness_session=%s; Path=/; Max-Age=%s; HttpOnly; SameSite=Strict"
            % (token, max_age))


def expired_cookie_header():
    return "harness_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"


class SessionStore:
    def __init__(self, max_sessions=8, ttl_s=43200, random_fn=None, clock=None):
        self.max_sessions = max(1, int(max_sessions))
        self.ttl_ms = max(1, int(ttl_s)) * 1000
        self.random_fn = random_fn or random_bytes
        self.clock = clock or now_ms
        self.sessions = {}
        self.lock = _thread.allocate_lock() if _thread is not None else None

    def _locked(self):
        if self.lock is None:
            return False
        self.lock.acquire()
        return True

    def _unlock(self, acquired):
        if acquired:
            self.lock.release()

    def _prune(self, now):
        expired = []
        for token, expiry in self.sessions.items():
            if ticks_diff(now, expiry) >= 0:
                expired.append(token)
        for token in expired:
            del self.sessions[token]

    def create(self):
        now = self.clock()
        acquired = self._locked()
        try:
            self._prune(now)
            while len(self.sessions) >= self.max_sessions:
                oldest = None
                oldest_expiry = None
                for token, expiry in self.sessions.items():
                    if oldest is None or ticks_diff(expiry, oldest_expiry) < 0:
                        oldest = token
                        oldest_expiry = expiry
                if oldest is None:
                    break
                del self.sessions[oldest]
            token = new_token(self.random_fn)
            self.sessions[token] = ticks_add(now, self.ttl_ms)
            return token
        finally:
            self._unlock(acquired)

    def valid(self, token):
        if not is_hex(token, 32):
            return False
        now = self.clock()
        acquired = self._locked()
        try:
            expiry = self.sessions.get(token)
            if expiry is None:
                return False
            if ticks_diff(now, expiry) >= 0:
                del self.sessions[token]
                return False
            return True
        finally:
            self._unlock(acquired)

    def remove(self, token):
        acquired = self._locked()
        try:
            self.sessions.pop(token, None)
        finally:
            self._unlock(acquired)

    def clear(self):
        acquired = self._locked()
        try:
            self.sessions.clear()
        finally:
            self._unlock(acquired)

    def count(self):
        acquired = self._locked()
        try:
            self._prune(self.clock())
            return len(self.sessions)
        finally:
            self._unlock(acquired)


class LoginLimiter:
    def __init__(self, limit=5, lock_ms=30000, max_ips=8, clock=None):
        self.limit = max(1, int(limit))
        self.lock_ms = max(1, int(lock_ms))
        self.max_ips = max(1, int(max_ips))
        self.clock = clock or now_ms
        self.entries = {}

    def _entry(self, ip):
        now = self.clock()
        entry = self.entries.get(ip)
        if entry is None:
            if len(self.entries) >= self.max_ips:
                oldest_ip = None
                oldest = None
                for key, value in self.entries.items():
                    locked_until = value.get("locked_until")
                    if (locked_until is not None
                            and ticks_diff(locked_until, now) > 0):
                        # Evicting a still-locked record would let an
                        # attacker clear a victim's lockout with a new IP.
                        continue
                    if oldest is None or ticks_diff(value["seen"], oldest) < 0:
                        oldest_ip = key
                        oldest = value["seen"]
                if oldest_ip is None:
                    return None
                del self.entries[oldest_ip]
            entry = {"count": 0, "locked_until": None, "level": 0, "seen": now}
            self.entries[ip] = entry
        entry["seen"] = now
        return entry

    def retry_after(self, ip):
        # Do not create an entry for an unknown IP. Otherwise a scan from
        # many source addresses can evict a victim's lockout record.
        entry = self.entries.get(ip)
        if entry is None:
            return 0
        now = self.clock()
        if entry["locked_until"] is None:
            return 0
        remaining = ticks_diff(entry["locked_until"], now)
        if remaining > 0:
            return (remaining + 999) // 1000
        return 0

    def failure(self, ip):
        entry = self._entry(ip)
        now = self.clock()
        if entry is None:
            # The table is full of active locks. Do not create an entry or
            # evict one; report the shortest remaining lock instead.
            waits = []
            for value in self.entries.values():
                locked_until = value.get("locked_until")
                if locked_until is None:
                    continue
                remaining = ticks_diff(locked_until, now)
                if remaining > 0:
                    waits.append(remaining)
            return max(1, (min(waits) + 999) // 1000) if waits else 1
        if entry["locked_until"] is not None:
            remaining = ticks_diff(entry["locked_until"], now)
            if remaining > 0:
                return max(1, (remaining + 999) // 1000)
        entry["count"] += 1
        if entry["count"] >= self.limit:
            delay = self.lock_ms * (2 ** min(entry["level"], 4))
            entry["locked_until"] = ticks_add(now, delay)
            entry["count"] = 0
            entry["level"] += 1
            return (delay + 999) // 1000
        return 0

    def success(self, ip):
        self.entries.pop(ip, None)


class WebAuth:
    def __init__(self, config, random_fn=None, clock=None, sleep_fn=None):
        self.config = config
        self.random_fn = random_fn or random_bytes
        self.clock = clock or now_ms
        self.sleep_fn = sleep_fn or sleep_ms
        self.sessions = SessionStore(
            config.get("web_max_sessions", 8),
            config.get("web_session_ttl_s", 43200),
            self.random_fn,
            self.clock,
        )
        try:
            max_ips = int(config.get("web_login_max_ips", 16))
        except (TypeError, ValueError):
            max_ips = 16
        self.limiter = LoginLimiter(
            config.get("web_login_fail_limit", 5),
            config.get("web_login_lock_ms", 30000),
            max(1, min(max_ips, 64)),
            self.clock,
        )
        # Login hashes 10000 SHA-256 rounds in Python. Run it on a detached
        # worker when the web app supports one, and allow only one attempt at
        # a time so failed logins cannot create an unbounded thread pile.
        self.login_lock = (
            _thread.allocate_lock() if _thread is not None else None)
        # Serialize credential changes with login/session creation. Without
        # this, a login that verified the previous password can create a
        # session after a password rotation cleared every session.
        self.password_lock = (
            _thread.allocate_lock() if _thread is not None else None)

    def lock_password(self):
        if self.password_lock is not None:
            self.password_lock.acquire()

    def unlock_password(self):
        if self.password_lock is not None:
            self.password_lock.release()

    def configured(self):
        return bool(self.config.secret("web_password_hash")
                    and self.config.secret("web_password_salt"))

    def password_credentials(self, password):
        self._validate_password(password)
        salt = new_salt(self.random_fn)
        digest = "%s%d$%s" % (
            PASSWORD_HASH_PREFIX, PASSWORD_ROUNDS,
            iterated_password_hash(password, salt))
        return salt, digest

    def password_saved(self):
        self.lock_password()
        try:
            return self._password_saved_locked()
        finally:
            self.unlock_password()

    def _password_saved_locked(self):
        self.sessions.clear()
        return self.sessions.create()

    def set_password(self, password):
        salt, digest = self.password_credentials(password)
        self.lock_password()
        try:
            self.config.set_secret("web_password_salt", salt, save=False)
            self.config.set_secret("web_password_hash", digest, save=False)
            self.config.save_secrets()
            return self._password_saved_locked()
        finally:
            self.unlock_password()

    def clear_password(self):
        self.lock_password()
        try:
            self.config.set_secret("web_password_hash", "", save=False)
            self.config.set_secret("web_password_salt", "", save=False)
            self.config.save_secrets()
            self.sessions.clear()
        finally:
            self.unlock_password()

    def verify(self, password):
        salt = self.config.secret("web_password_salt")
        digest = self.config.secret("web_password_hash")
        if not salt or not digest:
            return False
        if digest.startswith(PASSWORD_HASH_PREFIX):
            parts = digest.split("$")
            if len(parts) != 3:
                return False
            try:
                rounds = int(parts[1])
            except (TypeError, ValueError):
                return False
            if rounds < 1 or rounds > 100000:
                return False
            return constant_time_equal(
                iterated_password_hash(password, salt, rounds), parts[2])
        return constant_time_equal(hash_password(password, salt), digest)

    def login(self, password, ip):
        if not self.configured():
            raise auth_error("Web setup is required", "setup_required", 409)
        retry = self.limiter.retry_after(ip)
        if retry:
            raise auth_error("Too many login failures", "rate_limited", 429, retry)
        self.lock_password()
        try:
            if not self.verify(password):
                # The limiter, not a blocking sleep, provides the delay. A sleep
                # here ran on the single HTTP accept thread and let failed logins
                # stall status/stop requests.
                retry = self.limiter.failure(ip)
                if retry:
                    raise auth_error("Too many login failures", "rate_limited", 429, retry)
                raise auth_error("Invalid password", "auth", 401)
            digest = self.config.secret("web_password_hash")
            if not digest.startswith(PASSWORD_HASH_PREFIX):
                # Transparently upgrade a legacy single-round hash after a
                # successful login. Keep RAM and disk consistent: if the write
                # fails, restore the legacy value so a later login can retry
                # against the hash that is actually on disk.
                try:
                    salt = self.config.secret("web_password_salt")
                    upgraded = "%s%d$%s" % (
                        PASSWORD_HASH_PREFIX, PASSWORD_ROUNDS,
                        iterated_password_hash(password, salt))
                    self.config.set_secret(
                        "web_password_hash", upgraded, save=False)
                    try:
                        self.config.save_secrets()
                    except Exception:
                        self.config.set_secret(
                            "web_password_hash", digest, save=False)
                        raise
                except Exception:
                    pass
            self.limiter.success(ip)
            return self.sessions.create()
        finally:
            self.unlock_password()

    def logout(self, token):
        self.sessions.remove(token)

    def valid(self, token):
        return self.sessions.valid(token)

    def clear_sessions(self):
        self.sessions.clear()

    def session_count(self):
        return self.sessions.count()

    @staticmethod
    def _validate_password(password):
        if not isinstance(password, str):
            raise auth_error("Password must be text", "invalid", 400)
        if len(password) < 8 or len(password) > 128:
            raise auth_error("Password must be 8-128 characters", "invalid", 400)
