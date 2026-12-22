import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

from tools import deploy


class DeployManifestTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = pathlib.Path(self.directory.name)
        device = root / "device"
        harness = device / "harness"
        harness.mkdir(parents=True)
        (harness / "__init__.py").write_text("", encoding="utf-8")
        (harness / "agent.py").write_text("value = 1\n", encoding="utf-8")
        for name in deploy.HARNESS_ASSETS:
            (harness / name).write_text("/* asset */\n", encoding="utf-8")
        (device / "boot.py").write_text("# boot\n", encoding="utf-8")
        (device / "main.py").write_text("# main\n", encoding="utf-8")
        certs = root / "certs"
        certs.mkdir()
        self.ca_bundle = certs / "ca-bundle.pem"
        self.ca_bundle.write_text("# test CA bundle\n", encoding="utf-8")
        self.device = device
        self.manifest_dir = root / "build" / "manifests"
        self.backups = root / "backups"
        for name, value in (
            ("DEVICE", device),
            ("CA_BUNDLE", self.ca_bundle),
            ("MANIFEST_DIR", self.manifest_dir),
            ("BACKUPS", self.backups),
        ):
            patcher = mock.patch.object(deploy, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_run_uses_mpremote_from_the_current_python_environment(self):
        completed = mock.Mock(stdout="")
        with mock.patch.object(deploy.subprocess, "run",
                               return_value=completed) as run, \
                mock.patch("builtins.print"):
            result = deploy.run("COM0", "fs", "ls", ":", capture=True)
        command = run.call_args.args[0]
        self.assertEqual(
            [deploy.sys.executable, "-m", "mpremote", "connect", "COM0",
             "fs", "ls", ":"], command)
        self.assertIs(result, completed)

    def test_current_entries_tracks_harness_boot_and_ca_files(self):
        entries = deploy.current_entries()
        self.assertEqual(
            {"harness/__init__.py", "harness/agent.py", "boot.py", "main.py",
             "ca.pem"}
            | {"harness/" + name for name in deploy.HARNESS_ASSETS},
            set(entries))

    def test_changed_deploy_tracks_init_version_file(self):
        entries = deploy.current_entries()
        (self.device / "harness" / "__init__.py").write_text(
            '__version__ = "0.5.0"\n', encoding="utf-8")
        updated = deploy.current_entries()
        self.assertNotEqual(
            entries["harness/__init__.py"], updated["harness/__init__.py"])

    def test_changed_deploy_copies_changed_init_file(self):
        deploy.save_manifest(
            deploy.manifest_path("COM0", use_mpy=False),
            deploy.current_entries())
        init = self.device / "harness" / "__init__.py"
        init.write_text('__version__ = "0.5.0"\n', encoding="utf-8")
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertIn(
            ("COM0", ("fs", "cp", str(init), ":harness/__init__.py"), False),
            calls)
        self.assertFalse(any(
            args[:2] == ("fs", "cp") and ":harness/agent.py" in args
            for _, args, _ in calls))

    def test_changed_deploy_copies_changed_static_asset_only(self):
        deploy.save_manifest(
            deploy.manifest_path("COM0", use_mpy=False),
            deploy.current_entries())
        asset = self.device / "harness" / "webui_app.js"
        asset.write_bytes(asset.read_bytes() + b"// changed\n")
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertIn(
            ("COM0", ("fs", "cp", str(asset), ":harness/webui_app.js"), False),
            calls)
        self.assertFalse(any(
            args[:2] == ("fs", "cp") and ":harness/agent.py" in args
            for _, args, _ in calls))

    def test_expected_device_files_keep_static_assets_uncompiled(self):
        entries = deploy.current_entries()
        harness, root = deploy.expected_device_files(entries, use_mpy=True)
        self.assertEqual(set(deploy.HARNESS_ASSETS), harness
                         - {"__init__.py", "agent.mpy"})
        self.assertEqual({"boot.py", "main.py"}, root)

    def test_changed_noop_clears_the_maintenance_flag(self):
        entries = deploy.current_entries()
        deploy.save_manifest(
            deploy.manifest_path("COM0", use_mpy=False), entries)
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        def installed(port, path):
            if path == "/harness":
                return ({"__init__.py", "agent.py"}
                        | set(deploy.HARNESS_ASSETS))
            return {"boot.py", "main.py", "ca.pem"}

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "list_device_dir", side_effect=installed), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertTrue(any(
            args[:1] == ("exec",) and "maintenance.flag" in args[1]
            for args in calls))
        self.assertFalse(any(
            args[:2] == ("fs", "cp") for args in calls))

    def test_changed_noop_verifies_the_board_and_forces_a_full_deploy(self):
        entries = deploy.current_entries()
        deploy.save_manifest(
            deploy.manifest_path("COM0", use_mpy=False), entries)
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        def missing_agent(port, path):
            return ({"__init__.py"} | set(deploy.HARNESS_ASSETS)
                    if path == "/harness" else {
                "boot.py", "main.py", "ca.pem"}
            )

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "list_device_dir", side_effect=missing_agent), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertTrue(any(
            args[:2] == ("fs", "cp") and ":harness/agent.py" in args
            for args in calls))

    def test_changed_noop_does_not_require_a_deleted_ca_file(self):
        entries = deploy.current_entries()
        deploy.save_manifest(
            deploy.manifest_path("COM0", use_mpy=False), entries)
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        def installed(port, path):
            if path == "/harness":
                return ({"__init__.py", "agent.py"}
                        | set(deploy.HARNESS_ASSETS))
            return {"boot.py", "main.py"}

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "list_device_dir", side_effect=installed), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertFalse(any(
            args[:2] == ("fs", "cp") for args in calls))

    def test_expected_device_files_only_requires_boot_and_main(self):
        harness, root = deploy.expected_device_files({
            "harness/agent.py": "h",
            "boot.py": "b",
            "main.py": "m",
            "ca.pem": "c",
        }, True)
        self.assertEqual({"agent.mpy"}, harness)
        self.assertEqual({"boot.py", "main.py"}, root)

    def test_deploy_copies_full_ca_bundle(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(deploy, "load_manifest", return_value=None), \
                mock.patch.object(deploy, "save_manifest"), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False)
        self.assertIn(
            ("COM0", ("fs", "cp", str(self.ca_bundle), ":ca.pem"), False),
            calls)

    def test_manifest_round_trip_and_change_detection(self):
        entries = deploy.current_entries()
        path = deploy.manifest_path("COM0", use_mpy=False)
        deploy.save_manifest(path, entries)
        self.assertEqual(entries, deploy.load_manifest(path))
        (self.device / "harness" / "agent.py").write_text(
            "value = 2\n", encoding="utf-8")
        updated = deploy.current_entries()
        changed = [key for key in updated if entries.get(key) != updated[key]]
        self.assertEqual(["harness/agent.py"], changed)

    def test_non_object_manifest_is_ignored(self):
        path = self.manifest_dir / "bad.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[1, 2]", encoding="utf-8")
        with mock.patch("builtins.print"):
            self.assertIsNone(deploy.load_manifest(path))

    def test_non_object_manifest_falls_back_to_a_full_deploy(self):
        path = deploy.manifest_path("COM0", use_mpy=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[1, 2]", encoding="utf-8")
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "backup_harness", return_value=[]), \
                mock.patch.object(
                    deploy, "backup_named_files", return_value=[]), \
                mock.patch.object(deploy, "prune_backups"), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False, changed=True)
        self.assertTrue(any(
            args[:2] == ("fs", "cp") and ":harness/agent.py" in args
            for args in calls))

    def test_save_manifest_failure_keeps_the_previous_file(self):
        path = self.manifest_dir / "atomic.json"
        deploy.save_manifest(path, {"a": "old"})
        old = path.read_text(encoding="utf-8")
        with mock.patch.object(
                deploy.os, "replace", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                deploy.save_manifest(path, {"a": "new"})
        self.assertEqual(old, path.read_text(encoding="utf-8"))
        self.assertFalse(path.with_name(path.name + ".tmp").exists())

    def test_ca_bundle_change_is_detected(self):
        entries = deploy.current_entries()
        self.ca_bundle.write_text("# updated CA bundle\n", encoding="utf-8")
        updated = deploy.current_entries()
        self.assertNotEqual(entries["ca.pem"], updated["ca.pem"])

    def test_clean_and_changed_cannot_be_combined(self):
        with self.assertRaises(SystemExit):
            deploy.deploy("COM0", clean=True, changed=True)

    def test_build_failure_never_touches_the_device(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "mpy_cross_info",
                    return_value=([sys.executable, "-m", "mpy_cross"],
                                  "v1.29.0")), \
                mock.patch.object(
                    deploy, "build_mpy",
                    side_effect=FileNotFoundError("mpy-cross missing")), \
                mock.patch("builtins.print"):
            with self.assertRaises(FileNotFoundError):
                deploy.deploy("COM0", reset=False)
        self.assertEqual([], calls)

    def test_default_mpy_deploy_builds_and_copies_artifacts(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        def fake_build(sources, command=None):
            deploy.BUILD.mkdir(parents=True, exist_ok=True)
            for source in sources:
                target = deploy.BUILD / (source.stem + ".mpy")
                target.write_bytes(b"M\x06\x00")
            return deploy.BUILD

        with tempfile.TemporaryDirectory() as build_dir, \
                mock.patch.object(
                    deploy, "BUILD", pathlib.Path(build_dir)), \
                mock.patch.object(
                    deploy, "mpy_cross_info",
                    return_value=([sys.executable, "-m", "mpy_cross"],
                                  "v1.29.0")), \
                mock.patch.object(
                    deploy, "build_mpy", side_effect=fake_build), \
                mock.patch.object(
                    deploy, "check_mpy_compatibility") as check, \
                mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(deploy, "save_manifest"), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=True)
        check.assert_called_once()
        self.assertTrue(any(
            args[:2] == ("fs", "cp") and ":harness/agent.mpy" in args
            for args in calls))

    def test_clean_requires_yes_when_stdin_is_not_interactive(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch("sys.stdin.isatty", return_value=False), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit):
                deploy.deploy(
                    "COM0", clean=True, reset=False, use_mpy=False)
        self.assertFalse(any(
            args[:2] == ("exec", deploy.CLEAN_CODE)
            for _, args, _ in calls))

    def test_clean_backs_up_vfs_before_cleaning(self):
        events = []

        def fake_run(port, *args, capture=False):
            events.append(("run", args))
            return mock.Mock(stdout="")

        with mock.patch.object(
                    deploy, "confirm_clean",
                    side_effect=lambda *a, **k: events.append("confirm")), \
                mock.patch.object(
                    deploy, "backup_vfs",
                    side_effect=lambda *a, **k: events.append("backup")), \
                mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch("builtins.print"):
            deploy.deploy(
                "COM0", clean=True, reset=False, use_mpy=False,
                assume_yes=True)
        backup_index = events.index("backup")
        clean_index = next(
            index for index, event in enumerate(events)
            if event[0] == "run" and event[1][:2] == ("exec", deploy.CLEAN_CODE))
        self.assertLess(backup_index, clean_index)

    def test_backup_vfs_walks_directories_and_copies_files(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        def fake_entries(port, path):
            return {
                "/": [("F", "boot.py"), ("D", "harness")],
                "/harness": [("F", "agent.mpy")],
            }.get(path, [])

        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "list_device_entries", side_effect=fake_entries), \
                mock.patch("builtins.print"):
            deploy.backup_vfs("COM0", pathlib.Path(root) / "backup")
            self.assertTrue((pathlib.Path(root) / "backup" / "harness").is_dir())
        self.assertIn(
            ("COM0", ("fs", "cp", ":/boot.py",
                      str(pathlib.Path(root) / "backup" / "boot.py")), True),
            calls)
        self.assertIn(
            ("COM0", ("fs", "cp", ":/harness/agent.mpy",
                      str(pathlib.Path(root) / "backup" / "harness" /
                          "agent.mpy")), True),
            calls)

    def test_restore_vfs_creates_directories_and_copies_files(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch("builtins.print"):
            backup = pathlib.Path(root) / "backup"
            (backup / "harness").mkdir(parents=True)
            (backup / "harness" / "agent.mpy").write_bytes(b"mpy")
            deploy.restore_vfs("COM0", backup)
            local = str(backup / "harness" / "agent.mpy")
        self.assertIn(("COM0", ("fs", "mkdir", ":harness"), False), calls)
        self.assertIn(
            ("COM0", ("fs", "cp", local, ":harness/agent.mpy"), False),
            calls)

    def test_backup_failure_does_not_rollback_an_untouched_device(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append((port, args, capture))
            return mock.Mock(stdout="")

        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(
                    deploy, "backup_harness",
                    side_effect=OSError("backup read failed")), \
                mock.patch.object(deploy, "restore_files") as restore_files, \
                mock.patch.object(deploy, "restore_vfs") as restore_vfs, \
                mock.patch("builtins.print"):
            with self.assertRaises(OSError):
                deploy.deploy("COM0", reset=False, use_mpy=False)
        restore_files.assert_not_called()
        restore_vfs.assert_not_called()

    def test_maintenance_flag_and_ca_are_included_in_the_root_backup(self):
        recorded = []

        def fake_backup_named(port, names, directory):
            recorded.extend(names)
            return []

        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(deploy, "run",
                                  return_value=mock.Mock(stdout="")), \
                mock.patch.object(deploy, "backup_harness", return_value=[]), \
                mock.patch.object(
                    deploy, "backup_named_files",
                    side_effect=fake_backup_named), \
                mock.patch.object(deploy, "prune_backups"), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False)
        self.assertIn("maintenance.flag", recorded)
        self.assertIn("ca.pem", recorded)

    def test_failed_deploy_removes_files_uploaded_before_the_failure(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            if args[:2] == ("fs", "cp") and args[-1] == ":boot.py":
                raise OSError("serial link lost")
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(deploy, "backup_harness", return_value=[]), \
                mock.patch.object(deploy, "backup_named_files", return_value=[]), \
                mock.patch.object(deploy, "prune_backups"), \
                mock.patch("builtins.print"):
            with self.assertRaises(OSError):
                deploy.deploy("COM0", reset=False, use_mpy=False)
        cleanup = [
            args[1] for args in calls
            if (args[:1] == ("exec",)
                and "for name in (" in args[1]
                and "harness/agent.py" in args[1])
        ]
        self.assertTrue(cleanup)
        self.assertIn("os.remove", cleanup[0])

    def test_device_listing_uses_json_so_names_can_contain_pipes(self):
        with mock.patch.object(
                deploy, "run",
                return_value=mock.Mock(
                    stdout='HARNESS_LIST:["a|b.py", "line\\nname"]\n')):
            names = deploy.list_device_dir("COM0", "/")
        self.assertEqual({"a|b.py", "line\nname"}, names)

    def test_device_entries_use_json_so_names_can_contain_pipes(self):
        with mock.patch.object(
                deploy, "run",
                return_value=mock.Mock(
                    stdout='HARNESS_LIST:[["D", "a|b"], '
                           '["F", "line\\nname"]]\n')):
            entries = deploy.list_device_entries("COM0", "/")
        self.assertEqual(
            [("D", "a|b"), ("F", "line\nname")], entries)

    def test_prune_backups_keeps_the_newest_entries(self):
        base = self.backups
        base.mkdir(exist_ok=True)
        for name in ("harness-20260101-000000",
                     "harness-20260102-000000",
                     "harness-20260103-000000"):
            (base / name).mkdir()
        deploy.prune_backups("harness", 2)
        self.assertFalse((base / "harness-20260101-000000").exists())
        self.assertTrue((base / "harness-20260102-000000").exists())
        self.assertTrue((base / "harness-20260103-000000").exists())

    def test_prune_backups_does_not_touch_user_directories(self):
        base = self.backups
        base.mkdir(exist_ok=True)
        (base / "harness-notes").mkdir()
        for name in ("harness-20260101-000000",
                     "harness-20260102-000000",
                     "harness-20260103-000000"):
            (base / name).mkdir()
        deploy.prune_backups("harness", 1)
        self.assertTrue((base / "harness-notes").exists())

    def test_prune_backups_protects_the_backup_from_this_run(self):
        base = self.backups
        base.mkdir(exist_ok=True)
        protected = base / "harness-20260101-000000"
        protected.mkdir()
        for name in ("harness-20260102-000000",
                     "harness-20260103-000000"):
            (base / name).mkdir()
        # Simulate a host clock rollback: the new backup has an older mtime
        # than the pre-existing backups.
        for name in ("harness-20260102-000000", "harness-20260103-000000"):
            path = base / name
            os.utime(path, (2000000000, 2000000000))
        deploy.prune_backups("harness", 1, protect=protected)
        self.assertTrue(protected.exists())

    @unittest.skipUnless(os.name == "nt", "Windows 8.3 path test")
    def test_prune_backups_protects_a_short_path_backup(self):
        import ctypes
        with tempfile.TemporaryDirectory(
                prefix="harness-prune-long-") as root:
            base = pathlib.Path(root)
            buf = ctypes.create_unicode_buffer(1024)
            length = ctypes.windll.kernel32.GetShortPathNameW(
                str(base), buf, len(buf))
            if not length:
                self.skipTest("GetShortPathNameW unavailable")
            short = pathlib.Path(buf.value)
            if short == base:
                self.skipTest("8.3 short names are unavailable")
            names = [
                "harness-20260101-000000",
                "harness-20260102-000000",
                "harness-20260103-000000",
            ]
            for name in names:
                (short / name).mkdir()
            with mock.patch.object(deploy, "BACKUPS", short):
                deploy.prune_backups(
                    "harness", 2, protect=base / names[0])
            self.assertEqual(2, len(list(short.iterdir())))

    def test_manifest_path_is_per_port_mode_and_compiler(self):
        first = deploy.manifest_path("COM3", True, "v1.29.0")
        other_port = deploy.manifest_path("COM4", True, "v1.29.0")
        source_mode = deploy.manifest_path("COM3", False)
        other_compiler = deploy.manifest_path("COM3", True, "v1.30.0")
        self.assertNotEqual(first, other_port)
        self.assertNotEqual(first, source_mode)
        self.assertNotEqual(first, other_compiler)
        self.assertIn("COM3", first.name)
        self.assertIn("v1.29.0", first.name)

    def test_mpy_cross_info_uses_the_current_interpreter_module(self):
        completed = mock.Mock(
            returncode=0,
            stdout="MicroPython v1.29.0 on 2026-08-29; "
                   "mpy-cross emitting mpy v6.3\n",
            stderr="",
        )
        with mock.patch.object(
                deploy.subprocess, "run", return_value=completed) as run:
            command, version = deploy.mpy_cross_info()
        self.assertEqual([sys.executable, "-m", "mpy_cross"], command)
        self.assertEqual("v1.29.0", version)
        self.assertEqual(
            [sys.executable, "-m", "mpy_cross", "--version"],
            run.call_args.args[0])

    def test_build_mpy_passes_esp32s3_arch_flags(self):
        source = pathlib.Path(self.directory.name) / "example.py"
        source.write_text("pass\n", encoding="utf-8")
        output = pathlib.Path(self.directory.name) / "out"
        with mock.patch.object(deploy, "BUILD", output), \
                mock.patch.object(deploy.subprocess, "run") as run, \
                mock.patch("builtins.print"):
            deploy.build_mpy([source], ["mpy-cross"])
        self.assertEqual(
            ["mpy-cross", "-march=xtensawin",
             "-o", str(output / "example.mpy"), str(source)],
            run.call_args.args[0])
        self.assertTrue(run.call_args.kwargs["check"])

    def test_build_mpy_compiles_viper_speech_module(self):
        try:
            command, _ = deploy.mpy_cross_info()
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        output = pathlib.Path(self.directory.name) / "mpy-speech"
        source = (pathlib.Path(__file__).resolve().parents[1]
                  / "device" / "harness" / "speech.py")
        with mock.patch.object(deploy, "BUILD", output), \
                mock.patch("builtins.print"):
            target = deploy.build_mpy(
                [source], command)
        artifact = target / "speech.mpy"
        self.assertTrue(artifact.is_file())
        self.assertGreater(artifact.stat().st_size, 2048)

    def test_mpy_compatibility_mismatch_aborts(self):
        with mock.patch.object(
                    deploy, "compiler_mpy_version", return_value=7), \
                mock.patch.object(
                    deploy, "device_mpy_value", return_value=11014), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit):
                deploy.check_mpy_compatibility("COM0", ["mpy-cross"])
        with mock.patch.object(
                    deploy, "compiler_mpy_version", return_value=6), \
                mock.patch.object(
                    deploy, "device_mpy_value", return_value=11014), \
                mock.patch("builtins.print"):
            deploy.check_mpy_compatibility("COM0", ["mpy-cross"])

    def test_device_mpy_probe_retries_a_transient_failure(self):
        with mock.patch.object(
                    deploy, "run",
                    side_effect=[OSError("not ready"),
                                 mock.Mock(stdout="HARNESS_MPY:11014\n")]) as run, \
                mock.patch.object(deploy.time, "sleep") as sleep:
            self.assertEqual(11014, deploy.device_mpy_value("COM0"))
        self.assertEqual(2, run.call_count)
        sleep.assert_called_once()

    def test_unverified_mpy_compatibility_is_closed_by_default(self):
        with mock.patch.object(
                    deploy, "compiler_mpy_version", return_value=None), \
                mock.patch.object(
                    deploy, "device_mpy_value", return_value=None), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit) as raised:
                deploy.check_mpy_compatibility("COM0", ["mpy-cross"])
            self.assertIn("--allow-unverified-mpy", str(raised.exception))
            self.assertIn("python tools/deploy.py", str(raised.exception))
            deploy.check_mpy_compatibility(
                "COM0", ["mpy-cross"], allow_unverified=True)

    def test_full_deploy_cleans_unknown_harness_modules(self):
        calls = []

        def fake_run(port, *args, capture=False):
            calls.append(args)
            return mock.Mock(stdout="")

        with mock.patch.object(deploy, "run", side_effect=fake_run), \
                mock.patch.object(deploy, "save_manifest"), \
                mock.patch("builtins.print"):
            deploy.deploy("COM0", reset=False, use_mpy=False)
        cleanup = [
            args[1] for args in calls
            if args[:1] == ("exec",) and "key = name[:-3]" in args[1]]
        self.assertEqual(1, len(cleanup))
        self.assertIn("'agent'", cleanup[0])
        self.assertIn("'__init__'", cleanup[0])
        for name in deploy.HARNESS_ASSETS:
            self.assertIn("'%s'" % name, cleanup[0])

    def test_restore_files_replays_saved_device_copies(self):
        with tempfile.TemporaryDirectory() as root:
            local = pathlib.Path(root) / "agent.py"
            local.write_text("old = 1\n", encoding="utf-8")
            with mock.patch.object(deploy, "run") as run:
                deploy.restore_files(
                    "COM0", [(local, ":harness/agent.py")])
            run.assert_called_once_with(
                "COM0", "fs", "cp", str(local), ":harness/agent.py")


if __name__ == "__main__":
    unittest.main()
