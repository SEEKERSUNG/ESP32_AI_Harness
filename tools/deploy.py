#!/usr/bin/env python3
"""Deploy device files with mpremote. Never invokes firmware flashing tools.

The full Mozilla CA bundle is copied to ``/ca.pem`` as part of a normal or
first incremental deployment. ``--changed`` refreshes it only when the local
bundle changed.
"""

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

try:
    from ports import add_port_argument, resolve_port
except ImportError:
    from tools.ports import add_port_argument, resolve_port


ROOT = pathlib.Path(__file__).resolve().parents[1]
DEVICE = ROOT / "device"
CA_BUNDLE = ROOT / "certs" / "ca-bundle.pem"
BUILD = ROOT / "build" / "mpy" / "harness"
# ESP32-S3 uses the Xtensa windowed ABI. mpy-cross needs an explicit target
# whenever a module contains @micropython.viper/@micropython.native code
# (harness/speech.py uses viper for per-sample software volume scaling).
MPY_CROSS_ARCH_FLAGS = ("-march=xtensawin",)
# Static web UI sources served directly from /harness at runtime. They are
# deliberately not Python modules: keeping these bytes on flash instead of
# importing them avoids ~193 KB of permanent MicroPython heap usage.
HARNESS_ASSETS = ("webui_index.html", "webui_app.css", "webui_app.js")
# Manifests are per port, deployment mode and compiler version. A host-global
# file made --changed skip a second board (or a factory-reset board) whose
# files were never deployed by this host.
MANIFEST_DIR = ROOT / "build" / "manifests"
BACKUPS = ROOT / "backups"

PREPARE_CODE = (
    "import os\n"
    "try:\n"
    "    os.mkdir('/harness')\n"
    "except OSError:\n"
    "    pass\n"
    "try:\n"
    "    os.remove('/harness/__init__.mpy')\n"
    "except OSError:\n"
    "    pass\n"
    "try:\n"
    "    for name in os.listdir('/harness/__pycache__'):\n"
    "        os.remove('/harness/__pycache__/' + name)\n"
    "    os.rmdir('/harness/__pycache__')\n"
    "except OSError:\n"
    "    pass\n"
    "for name in %s:\n"
    "    for ext in ('.py', '.mpy'):\n"
    "        try:\n"
    "            os.remove('/harness/' + name + ext)\n"
    "        except OSError:\n"
    "            pass\n"
)

CLEAN_CODE = (
    "import os\n"
    "def _clean(path):\n"
    "    for name in os.listdir(path):\n"
    "        p = path.rstrip('/') + '/' + name if path != '/' else '/' + name\n"
    "        try:\n"
    "            os.remove(p)\n"
    "        except OSError:\n"
    "            _clean(p)\n"
    "            os.rmdir(p)\n"
    "_clean('/')\n"
)

# A full deployment owns /harness. Remove modules that are no longer in the
# source tree; PREPARE_CODE only deletes names this run knows about, so an old
# helper could otherwise survive forever on a board restored from a backup.
HARNESS_CLEAN_CODE = (
    "import os\n"
    "keep = %s\n"
    "managed_assets = %s\n"
    "for name in os.listdir('/harness'):\n"
    "    if name.endswith('.py'):\n"
    "        key = name[:-3]\n"
    "    elif name.endswith('.mpy'):\n"
    "        key = name[:-4]\n"
    "    elif name in managed_assets:\n"
    "        key = name\n"
    "    else:\n"
    "        continue\n"
    "    if key in keep:\n"
    "        continue\n"
    "    try:\n"
    "        os.remove('/harness/' + name)\n"
    "    except OSError:\n"
    "        pass\n"
)


def run(port, *args, capture=False):
    # Use mpremote from the same Python environment as this script. Calling a
    # PATH executable could silently mix a virtualenv's mpy-cross with the
    # system Python's mpremote.
    command = [sys.executable, "-m", "mpremote", "connect", port, *args]
    print("+", " ".join(command))
    return subprocess.run(
        command,
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=capture,
    )


def backup_directory(label):
    """Create a timestamped host directory under backups/."""
    base = BACKUPS
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = base / ("%s-%s" % (label, stamp))
    index = 1
    while path.exists():
        index += 1
        path = base / ("%s-%s-%d" % (label, stamp, index))
    path.mkdir(parents=True)
    return path


def warn_backup_secrets(directory):
    print(
        "WARNING: %s contains plaintext secrets (config.json, secrets.json, "
        "mcp.json, conversation state and workspace files). Keep it private "
        "and never commit it." % directory,
        file=sys.stderr,
    )
    try:
        directory.chmod(0o700)
    except OSError:
        pass


def prune_backups(label, keep, protect=None):
    """Keep only the newest ``keep`` backups for one label.

    Match the exact timestamp format instead of every directory that starts
    with ``<label>-`` (a user directory such as ``backups/harness-notes`` is
    not ours to delete). Sort by mtime, and never delete the backup created by
    this run even if the host clock moved backwards.
    """
    base = BACKUPS
    pattern = re.compile(
        r"^%s-\d{8}-\d{6}(?:-\d+)?$" % re.escape(label))
    try:
        entries = [
            path for path in base.iterdir()
            if path.is_dir() and pattern.match(path.name)
        ]
    except OSError:
        return
    protected = None
    if protect is not None:
        try:
            protected = protect.resolve()
        except OSError:
            protected = protect
    def age_key(path):
        try:
            stamp = path.stat().st_mtime
        except OSError:
            stamp = 0
        return (stamp, path.name)
    entries.sort(key=age_key, reverse=True)

    def resolved(path):
        try:
            return path.resolve()
        except OSError:
            return path

    resolved_entries = [(path, resolved(path)) for path in entries]
    protected_present = (
        protected is not None
        and any(path == protected for _, path in resolved_entries))
    keep_other = max(0, keep - (1 if protected_present else 0))
    remaining = 0
    for old, resolved_old in resolved_entries:
        if protected is not None and resolved_old == protected:
            continue
        if remaining < keep_other:
            remaining += 1
            continue
        try:
            shutil.rmtree(old)
        except OSError:
            pass


def list_device_dir(port, path):
    script = (
        "import json, os\n"
        "try:\n"
        "    names = os.listdir(%r)\n"
        "except OSError:\n"
        "    names = []\n"
        "print('HARNESS_LIST:' + json.dumps(names))\n" % path
    )
    result = run(port, "exec", script, capture=True)
    for line in (result.stdout or "").splitlines():
        if line.startswith("HARNESS_LIST:"):
            names = json.loads(line.split(":", 1)[1])
            return set(name for name in names if name)
    return set()


def backup_harness(port, modules, directory, all_files=False, assets=()):
    """Copy existing harness modules to the host before deleting them."""
    names = list_device_dir(port, "/harness")
    if not names:
        return []
    asset_names = set(assets)
    if all_files:
        # A full deploy cleans unknown modules; back them up too so a failed
        # deployment can restore the exact previous state.
        files = sorted(
            name for name in names
            if (name.endswith(".py") or name.endswith(".mpy")
                or name in asset_names))
    else:
        files = []
        for stem in sorted(set(modules)):
            for ext in (".py", ".mpy"):
                name = stem + ext
                if name in names:
                    files.append(name)
        for name in sorted(asset_names):
            if name in names and name not in files:
                files.append(name)
    saved = []
    for name in files:
        remote = ":harness/" + name
        local = directory / name
        run(port, "fs", "cp", remote, str(local), capture=True)
        if local.exists():
            saved.append((local, remote))
    return saved


def backup_named_files(port, names, directory):
    """Back up critical root files such as boot.py and main.py."""
    existing = list_device_dir(port, "/")
    saved = []
    for name in names:
        if name not in existing:
            continue
        remote = ":" + name
        local = directory / name
        run(port, "fs", "cp", remote, str(local), capture=True)
        if local.exists():
            saved.append((local, remote))
    return saved


def restore_files(port, saved):
    for local, remote in saved:
        try:
            run(port, "fs", "cp", str(local), remote)
        except subprocess.CalledProcessError as exc:
            print("Rollback failed for %s: %s" % (remote, exc),
                  file=sys.stderr)


def copy_to_device(port, local, remote, uploaded=None):
    """Copy one file and record its destination before touching the device.

    Recording first means a copy that fails halfway through is still removed
    by rollback; restore_files() runs afterwards for files we backed up.
    """
    if uploaded is not None and remote not in uploaded:
        uploaded.append(remote)
    run(port, "fs", "cp", str(local), remote)


def remove_device_files(port, remotes):
    """Best-effort removal of files uploaded during a failed deployment."""
    names = []
    for remote in remotes:
        name = remote[1:] if remote.startswith(":") else remote
        if name and name not in names:
            names.append(name)
    if not names:
        return
    script = (
        "import os\n"
        "for name in %r:\n"
        "    try:\n"
        "        os.remove(name)\n"
        "    except OSError:\n"
        "        pass\n"
    ) % (tuple(names),)
    try:
        run(port, "exec", script)
    except Exception as exc:
        print("Rollback cleanup failed: %s" % exc, file=sys.stderr)


def expected_device_files(entries, use_mpy):
    """Return (harness names, root names) a manifest should have installed."""
    harness = set()
    root = set()
    for key in entries:
        if key.startswith("harness/"):
            name = key[len("harness/"):]
            if name in HARNESS_ASSETS:
                harness.add(name)
            elif name.endswith(".py"):
                stem = name[:-3]
                if use_mpy and stem != "__init__":
                    harness.add(stem + ".mpy")
                else:
                    harness.add(name)
            else:
                harness.add(name)
        elif key in ("boot.py", "main.py"):
            # /ca.pem is installed by default, but a user may deliberately
            # point ca_file at a private CA and remove it. Its absence must
            # not turn every --changed run into a full deployment.
            root.add(key)
    return harness, root


def device_is_fully_installed(port, entries, use_mpy):
    """True when every manifest artifact is still present on the device."""
    expected_harness, expected_root = expected_device_files(entries, use_mpy)
    actual_harness = list_device_dir(port, "/harness")
    actual_root = list_device_dir(port, "/")
    return (not (expected_harness - actual_harness)
            and not (expected_root - actual_root))


def list_device_entries(port, path):
    """Return (kind, name) pairs for one device directory."""
    script = (
        "import json, os\n"
        "root = %r\n"
        "try:\n"
        "    names = os.listdir(root)\n"
        "except OSError:\n"
        "    names = []\n"
        "entries = []\n"
        "for name in names:\n"
        "    full = root.rstrip('/') + '/' + name\n"
        "    try:\n"
        "        os.listdir(full)\n"
        "        kind = 'D'\n"
        "    except OSError:\n"
        "        kind = 'F'\n"
        "    entries.append([kind, name])\n"
        "print('HARNESS_LIST:' + json.dumps(entries))\n" % path
    )
    result = run(port, "exec", script, capture=True)
    entries = []
    for line in (result.stdout or "").splitlines():
        if not line.startswith("HARNESS_LIST:"):
            continue
        for kind, name in json.loads(line.split(":", 1)[1]):
            if kind in ("D", "F") and name:
                entries.append((kind, name))
    return entries


def backup_vfs(port, directory):
    """Copy the VFS one file at a time.

    ``mpremote fs cp -r :`` is one long opaque operation and its progress is
    hard to observe over the serial REPL. Per-file copies are slower but give
    a checkpoint for every file and make failures easy to identify.
    """
    def walk(remote, local):
        local.mkdir(parents=True, exist_ok=True)
        for kind, name in sorted(list_device_entries(port, remote)):
            remote_path = remote.rstrip("/") + "/" + name
            local_path = local / name
            if kind == "D":
                walk(remote_path, local_path)
            else:
                run(port, "fs", "cp", ":" + remote_path,
                    str(local_path), capture=True)

    walk("/", directory)


def restore_vfs(port, directory):
    directories = [path for path in directory.rglob("*") if path.is_dir()]
    for local in sorted(directories, key=lambda path: len(path.parts)):
        relative = local.relative_to(directory).as_posix()
        try:
            run(port, "fs", "mkdir", ":" + relative)
        except subprocess.CalledProcessError:
            pass
    files = [path for path in directory.rglob("*") if path.is_file()]
    for local in sorted(files):
        relative = local.relative_to(directory).as_posix()
        try:
            run(port, "fs", "cp", str(local), ":" + relative)
        except subprocess.CalledProcessError as exc:
            print("Rollback failed for %s: %s" % (relative, exc),
                  file=sys.stderr)


def confirm_clean(port, assume_yes, auto_port=False):
    info = run(
        port, "exec",
        "import os, sys\n"
        "print(os.uname() if hasattr(os, 'uname') else sys.implementation)\n"
        "try:\n"
        "    s = os.statvfs('/')\n"
        "    print('free=%d total=%d' % (s[0] * s[3], s[0] * s[2]))\n"
        "except Exception as exc:\n"
        "    print('statvfs: %s' % exc)\n",
        capture=True,
    )
    print("Clean target: %s%s" % (
        port, " (auto-detected)" if auto_port else ""))
    print(info.stdout or "")
    if assume_yes:
        print("Skipping interactive CLEAN confirmation because --yes was supplied.")
        return
    if not sys.stdin.isatty():
        raise SystemExit(
            "--clean requires --yes when stdin is not interactive")
    answer = input("Type CLEAN to erase all files on this device: ")
    if answer != "CLEAN":
        raise SystemExit("--clean cancelled")


def mpy_cross_info():
    """Return ``(command, version)`` for mpy-cross in this interpreter.

    Only ``sys.executable -m mpy_cross`` is used. A PATH or .venv binary can
    silently be a different release than the interpreter that deploys, and a
    mismatched .mpy is rejected by the board at import time.
    """
    command = [sys.executable, "-m", "mpy_cross"]
    result = subprocess.run(
        command + ["--version"], capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise FileNotFoundError(
            "mpy-cross is not importable by this Python interpreter%s. "
            "Activate the project environment and install the pinned "
            "compiler:\n"
            "  .venv\\Scripts\\python -m pip install "
            "mpy-cross==1.29.0.post2"
            % ((": " + detail) if detail else ""))
    text = ((result.stdout or "") + " " + (result.stderr or "")).strip()
    version = "unknown"
    for token in text.split():
        if token.startswith("v") and len(token) > 1 and token[1:2].isdigit():
            version = token
            break
    return command, version


def _safe_tag(value, limit=48):
    text = []
    for char in str(value or ""):
        text.append(
            char if (char.isalnum() or char in "._-") else "_")
    return "".join(text)[:limit] or "unknown"


def manifest_path(port, use_mpy=True, version_tag=None):
    """Return the manifest path for one port, mode and compiler version."""
    mode = "mpy" if use_mpy else "src"
    name = "%s-%s" % (_safe_tag(port, 40), mode)
    if use_mpy and version_tag:
        name += "-" + _safe_tag(version_tag, 40)
    return MANIFEST_DIR / (name + ".json")


def compiler_mpy_version(command):
    """Return the bytecode version byte emitted by an mpy-cross command."""
    with tempfile.TemporaryDirectory() as directory:
        source = pathlib.Path(directory) / "probe.py"
        target = pathlib.Path(directory) / "probe.mpy"
        source.write_text("pass\n", encoding="utf-8")
        subprocess.run(
            command + ["-o", str(target), str(source)],
            check=True, capture_output=True)
        data = target.read_bytes()
    if len(data) < 3 or data[0:1] != b"M":
        return None
    return data[1]


def device_mpy_value(port, attempts=2):
    """Read sys.implementation._mpy from the connected board.

    Retry once: the first mpremote exec after a reset or after entering the
    maintenance REPL can occasionally race the prompt and produce no output.
    A board whose console is still running the app will fail every attempt;
    the caller then applies the normal fail-closed policy.
    """
    script = (
        "import sys\n"
        "print('HARNESS_MPY:' + str(getattr(sys.implementation, "
        "'_mpy', '')))\n"
    )
    tries = max(1, int(attempts or 1))
    for attempt in range(tries):
        try:
            result = run(port, "exec", script, capture=True)
        except Exception:
            result = None
        if result is not None:
            for line in (result.stdout or "").splitlines():
                if not line.startswith("HARNESS_MPY:"):
                    continue
                value = line.split(":", 1)[1].strip()
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None
        if attempt + 1 < tries:
            time.sleep(0.3)
    return None


def check_mpy_compatibility(port, command, allow_unverified=False):
    """Abort when the compiler's bytecode version differs from the board."""
    host_version = compiler_mpy_version(command)
    device_mpy = device_mpy_value(port)
    if host_version is None or device_mpy is None:
        message = (
            "Could not verify mpy-cross bytecode compatibility with the "
            "device (compiler=%s, device _mpy=%s). Refusing to deploy .mpy "
            "files. Re-run with:\n"
            "  python tools/deploy.py --port <PORT> --allow-unverified-mpy\n"
            "Only use that flag when the board or compiler intentionally "
            "does not expose this information."
            % (host_version, device_mpy)
        )
        if not allow_unverified:
            raise SystemExit(message)
        print("WARNING: " + message + " Continuing because "
              "--allow-unverified-mpy was supplied.", file=sys.stderr)
        return
    device_version = device_mpy & 0xFF
    if device_version != host_version:
        raise SystemExit(
            "mpy-cross emits bytecode v%s, but the device reports "
            "_mpy=%s (bytecode v%s). Install the matching mpy-cross "
            "release before deploying."
            % (host_version, device_mpy, device_version))


def build_mpy(sources, command=None):
    if command is None:
        command, _ = mpy_cross_info()
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    for source in sources:
        target = BUILD / (source.stem + ".mpy")
        subprocess.run(
            command + list(MPY_CROSS_ARCH_FLAGS)
            + ["-o", str(target), str(source)], check=True)
        try:
            shown = target.relative_to(ROOT)
        except ValueError:
            shown = target
        print(f"compiled {source.name} -> {shown}")
    return BUILD


def source_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current_entries():
    entries = {}
    for source in sorted((DEVICE / "harness").glob("*.py")):
        # __init__.py is small but carries __version__; track it so --changed
        # does not silently skip a version-only update.
        entries["harness/" + source.name] = source_hash(source)
    for name in HARNESS_ASSETS:
        path = DEVICE / "harness" / name
        if not path.is_file():
            raise FileNotFoundError("Static web asset not found: %s" % path)
        entries["harness/" + name] = source_hash(path)
    for name in ("boot.py", "main.py"):
        entries[name] = source_hash(DEVICE / name)
    if not CA_BUNDLE.exists():
        raise FileNotFoundError(
            "CA bundle not found: %s. Restore certs/ca-bundle.pem before "
            "deploying." % CA_BUNDLE)
    entries["ca.pem"] = source_hash(CA_BUNDLE)
    return entries


def load_manifest(path):
    """Read a manifest, treating anything but a JSON object as unusable."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(value, dict):
        print(
            "WARNING: ignoring deployment manifest %s because it is not a "
            "JSON object; running a full deployment." % path,
            file=sys.stderr,
        )
        return None
    return value


def save_manifest(path, entries):
    """Replace the manifest atomically so a reset cannot leave a torn file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(entries, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(str(temporary), str(path))
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise


def deploy(port, clean=False, reset=True, use_mpy=True, changed=False,
           assume_yes=False, auto_port=False, allow_unverified_mpy=False):
    if clean and changed:
        raise SystemExit("--clean and --changed cannot be combined")
    compiler = None
    version_tag = None
    if use_mpy:
        # Resolve the compiler before looking at the manifest: its version is
        # part of the manifest identity, and a mismatched tool must fail
        # before any device access.
        compiler, version_tag = mpy_cross_info()
    manifest = manifest_path(port, use_mpy, version_tag)
    previous = load_manifest(manifest)
    entries = current_entries()
    if changed and previous is not None:
        selected = sorted(
            key for key in entries if previous.get(key) != entries[key])
        removed = sorted(key for key in previous if key not in entries)
    else:
        selected = sorted(entries)
        removed = sorted(key for key in previous if key not in entries) \
            if previous else []
    if changed and previous is not None and not selected and not removed:
        if device_is_fully_installed(port, entries, use_mpy):
            print("No source changes since the last deployment.")
            # A board may have been put in maintenance mode for this deploy
            # (or left there by an earlier failure). Leaving the flag behind
            # makes the harness look bricked until a full deploy, so clear it
            # even on a no-op run.
            run(port, "exec",
                "import os\n"
                "try:\n"
                "    os.remove('/maintenance.flag')\n"
                "except OSError:\n"
                "    pass")
            return
        print(
            "The manifest matches the source, but the device is missing "
            "deployed files (board swapped or reflashed); running a full "
            "deploy.")
        previous = None
        selected = sorted(entries)
        removed = []
    partial = changed and previous is not None
    if partial:
        print("Changed files: " + ", ".join(selected))

    sources = sorted((DEVICE / "harness").glob("*.py"))
    selected_sources = [
        source for source in sources
        if not partial or "harness/" + source.name in selected
    ]
    modules = [source.stem for source in selected_sources
               if source.name != "__init__.py"]
    selected_assets = [
        name for name in HARNESS_ASSETS
        if not partial or "harness/" + name in selected
    ]
    removed_modules = [
        key[len("harness/"):].rsplit(".", 1)[0]
        for key in removed
        if key.startswith("harness/") and key.endswith(".py")
    ]
    removed_assets = [
        key[len("harness/"):]
        for key in removed
        if key.startswith("harness/")
        and key[len("harness/"):] in HARNESS_ASSETS
    ]
    # Remove replaced modules (and modules deleted from the source tree) so no
    # stale .py/.mpy survives next to the new file.
    modules = tuple(modules + removed_modules + ([] if partial else ["tools"]))

    # Build and verify every artifact before touching the device. A missing
    # mpy-cross or a compile failure must leave the running harness intact.
    mpy_dir = None
    if use_mpy and selected_sources:
        mpy_dir = build_mpy(selected_sources, compiler)
        for source in selected_sources:
            if source.name == "__init__.py":
                continue
            artifact = mpy_dir / (source.stem + ".mpy")
            if not artifact.exists() or artifact.stat().st_size <= 0:
                raise FileNotFoundError(
                    "mpy-cross did not produce %s" % artifact)
        # The device reports sys.implementation._mpy; compare its bytecode
        # version with what this compiler emits before touching any files.
        check_mpy_compatibility(port, compiler, allow_unverified_mpy)

    listing = run(port, "fs", "ls", ":", capture=True)
    print("Existing device files:\n" + listing.stdout)

    backup_dir = None
    saved = []
    uploaded = []
    device_touched = False
    try:
        if clean:
            confirm_clean(port, assume_yes, auto_port)
            backup_dir = backup_directory("vfs")
            warn_backup_secrets(backup_dir)
            backup_vfs(port, backup_dir)
            print("VFS backup: %s" % backup_dir)
            print("Cleaning only the MicroPython VFS; firmware is not modified.")
            device_touched = True
            run(port, "exec", CLEAN_CODE)
        else:
            backup_dir = backup_directory("harness")
            backup_stems = list(modules)
            if not partial or "harness/__init__.py" in selected:
                backup_stems.append("__init__")
            saved = backup_harness(
                port, backup_stems, backup_dir, all_files=not partial,
                assets=tuple(selected_assets) + tuple(removed_assets))
            saved += backup_named_files(
                port, ("boot.py", "main.py", "maintenance.flag", "ca.pem"),
                backup_dir)
            if saved:
                print("Harness backup: %s (%d files)" % (
                    backup_dir, len(saved)))
            else:
                try:
                    backup_dir.rmdir()
                    backup_dir = None
                except OSError:
                    pass

        # From here on the device is modified; only now may a failure trigger
        # a rollback. Backup/confirmation failures must leave it untouched.
        device_touched = True
        if modules:
            run(port, "exec", PREPARE_CODE % (repr(modules),))
        if removed_assets:
            run(port, "exec",
                "import os\nfor name in %r:\n    try:\n        os.remove('/harness/' + name)\n    except OSError:\n        pass\n"
                % (tuple(removed_assets),))
        if not partial:
            # Full deploys own /harness: drop modules that no longer exist in
            # the source tree so an old .py cannot outlive an upgrade.
            keep = ["__init__"]
            for source in sources:
                if source.name != "__init__.py":
                    keep.append(source.stem)
            keep.extend(HARNESS_ASSETS)
            run(port, "exec", HARNESS_CLEAN_CODE % (
                repr(tuple(keep)), repr(tuple(HARNESS_ASSETS))))
        if not partial or "harness/__init__.py" in selected:
            copy_to_device(
                port, DEVICE / "harness" / "__init__.py",
                ":harness/__init__.py", uploaded)

        if use_mpy:
            for source in selected_sources:
                if source.name == "__init__.py":
                    continue
                artifact = mpy_dir / (source.stem + ".mpy")
                copy_to_device(
                    port, artifact, ":harness/" + artifact.name, uploaded)
        else:
            for source in selected_sources:
                if source.name == "__init__.py":
                    continue
                copy_to_device(
                    port, source, ":harness/" + source.name, uploaded)

        for name in selected_assets:
            copy_to_device(
                port, DEVICE / "harness" / name,
                ":harness/" + name, uploaded)

        if not partial or "boot.py" in selected:
            copy_to_device(port, DEVICE / "boot.py", ":boot.py", uploaded)
        if not partial or "main.py" in selected:
            copy_to_device(port, DEVICE / "main.py", ":main.py", uploaded)
        if not partial or "ca.pem" in selected:
            copy_to_device(port, CA_BUNDLE, ":ca.pem", uploaded)
        if not partial:
            run(port, "fs", "ls", ":")
        # Remove the maintenance flag last. If any earlier step fails, the
        # board stays in maintenance mode instead of booting a partial deploy.
        run(port, "exec", "import os\ntry:\n    os.remove('/maintenance.flag')\nexcept OSError:\n    pass")
    except BaseException:
        if device_touched:
            try:
                if uploaded:
                    remove_device_files(port, uploaded)
                if clean and backup_dir is not None:
                    print("Deployment failed; restoring the VFS from %s"
                          % backup_dir, file=sys.stderr)
                    restore_vfs(port, backup_dir)
                elif saved:
                    print("Deployment failed; restoring harness files from %s"
                          % backup_dir, file=sys.stderr)
                    restore_files(port, saved)
            except Exception as rollback_exc:
                print("Rollback also failed: %s" % rollback_exc,
                      file=sys.stderr)
        raise

    save_manifest(manifest, entries)
    prune_backups(
        "vfs" if clean else "harness", 3 if clean else 5,
        protect=backup_dir)
    if reset:
        run(port, "reset")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_port_argument(parser)
    parser.add_argument(
        "--clean", action="store_true",
        help="Back up, confirm, then delete all VFS files before deployment")
    parser.add_argument(
        "--yes", action="store_true",
        help="Skip the interactive CLEAN confirmation (non-interactive use)")
    parser.add_argument("--no-reset", action="store_true", help="Do not reset after copying files")
    parser.add_argument(
        "--changed",
        action="store_true",
        help="Deploy only files whose content changed since the last deploy",
    )
    parser.add_argument(
        "--source",
        action="store_true",
        help="Deploy .py sources instead of precompiled .mpy (may break TLS on classic ESP32)",
    )
    parser.add_argument(
        "--allow-unverified-mpy",
        action="store_true",
        help="Deploy .mpy files even when the compiler or device bytecode "
             "version probe is unavailable",
    )
    args = parser.parse_args()
    auto_port = not (args.port or os.environ.get("HARNESS_PORT", "").strip())
    port = resolve_port(parser, args.port)
    try:
        deploy(port, args.clean, not args.no_reset,
               use_mpy=not args.source, changed=args.changed,
               assume_yes=args.yes, auto_port=auto_port,
               allow_unverified_mpy=args.allow_unverified_mpy)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"Deployment failed: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError):
            print("If the Harness console is running, use /repl first to enter maintenance mode.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
