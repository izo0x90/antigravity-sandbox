import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from agy_sandbox.cli import main
from agy_sandbox.cli_helpers import find_best_match, preprocess_unquoted_comma_args
from agy_sandbox.config import load_config
from agy_sandbox.errors import SandboxError

from tests.support import captured_console, messages_containing


class InTempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()


class TestInitAndAdd(InTempDir):
    def test_default_init(self):
        with captured_console():
            self.assertEqual(main(["init"]), 0)
        config = load_config("agy.yaml")
        self.assertEqual(config.agent, "agy")
        self.assertEqual(config.kits, ["agy"])
        self.assertEqual(config.auth_mode, "sandbox-local")
        self.assertNotIn("sbx", yaml.safe_load(Path("agy.yaml").read_text()))

    def test_multi_agent_init_with_kit_and_dockerfile(self):
        with captured_console():
            ret = main(["init", "--agent", "claude,opencode", "--clone", "--auth", "proxy-managed",
                        "--with-kit", "chrome-devtools", "--dockerfile"])
        self.assertEqual(ret, 0)
        config = load_config("agy.yaml")
        self.assertEqual(config.agent, "claude")
        self.assertEqual(config.kits, ["claude", "opencode", "chrome-devtools"])
        self.assertTrue(config.clone)
        self.assertEqual(config.auth_mode, "proxy-managed")
        self.assertIn("docker.io/sbx/shell-image", Path("Dockerfile.agy").read_text())

    def test_agents_add_and_kits_add_are_the_same(self):
        with captured_console():
            main(["init", "--agent", "claude"])
            self.assertEqual(main(["agents", "add", "codex"]), 0)
            self.assertEqual(main(["kits", "add", "omp"]), 0)
            self.assertEqual(main(["kits", "add", "omp"]), 0)
        config = load_config("agy.yaml")
        self.assertEqual(config.agent, "claude")
        self.assertEqual(config.kits, ["claude", "codex", "omp"])

    def test_add_shell_sets_primary_only(self):
        with captured_console():
            main(["init", "--agent", "claude"])
            self.assertEqual(main(["agents", "add", "shell"]), 0)
        config = load_config("agy.yaml")
        self.assertEqual(config.agent, "shell")
        self.assertEqual(config.kits, ["claude"])

    def test_credential_kits_cannot_be_added_by_hand(self):
        with captured_console():
            main(["init", "--agent", "claude"])
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["kits", "add", "claude-credentials"]), 1)
        self.assertIn("Unknown kit", err.getvalue())

    def test_add_without_config_reports_the_hint(self):
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["kits", "add", "omp"]), 1)
        self.assertIn("not found", err.getvalue())
        self.assertIn("💡", err.getvalue())

    def test_listings_hide_credential_kits(self):
        with captured_console() as out:
            self.assertEqual(main(["agents", "list"]), 0)
            self.assertEqual(main(["kits", "list"]), 0)
        text = "\n".join(m for _, m in out)
        for name in ("agy", "claude", "shell", "chrome-devtools", "mojo-stdlib", "chrome-host"):
            self.assertIn(name, text)
        self.assertFalse(re.search(r"^\s*\* \S+-credentials", text, re.MULTILINE), text)


class TestConfigMigrate(InTempDir):
    LEGACY = ("profile: default\nproject_name: old\nagent: claude\nauth_mode: sbx_proxy\nuse_native_login: false\n"
              "sbx:\n  enabled: true\n  agent: claude\n  clone: true\n  kits: [claude, omp]\n")

    def test_commands_warn_on_legacy_layout(self):
        Path("agy.yaml").write_text(self.LEGACY)
        with captured_console() as out:
            self.assertEqual(main(["kits", "add", "prime-agent"]), 0)
        warnings = messages_containing(out, "pre-0.5 layout")
        self.assertEqual(len(warnings), 1)
        self.assertIn("agy-sandbox config migrate", warnings[0])

    def test_migrate_rewrites_file(self):
        Path("agy.yaml").write_text(self.LEGACY)
        with captured_console() as out:
            self.assertEqual(main(["config", "migrate"]), 0)
            text = Path("agy.yaml").read_text()
            self.assertNotIn("sbx:", text)
            self.assertIn("auth_mode: proxy-managed", text)
            config = load_config("agy.yaml")
            self.assertEqual(config.kits, ["claude", "omp"])
            self.assertTrue(config.clone)
            main(["config", "migrate"])
        self.assertTrue(messages_containing(out, "already in the current layout"))


class TestLifecycleCommands(InTempDir):
    def setUp(self):
        super().setUp()
        with captured_console():
            main(["init", "--agent", "claude", "--with-kit", "chrome-devtools"])

    def test_up_applies_flags_and_exits_with_session_code(self):
        with patch("agy_sandbox.cli.engine.up", return_value=0) as up:
            self.assertEqual(main(["up", "-p", "3000:3000", "--host-browser"]), 0)
        config, kwargs = up.call_args[0][0], up.call_args[1]
        self.assertEqual(config.ports, ["3000:3000"])
        self.assertTrue(config.host_browser.enabled)
        self.assertFalse(kwargs["rebuild"])
        self.assertEqual(kwargs["cwd"], Path.cwd())
        with patch("agy_sandbox.cli.engine.up", return_value=3), self.assertRaises(SystemExit) as cm:
            main(["up"])
        self.assertEqual(cm.exception.code, 3)

    def test_version_flag_pins_an_existing_version_or_says_which_exist(self):
        ident = "c" * 32
        with open("agy.yaml", "a") as f:
            f.write(f"sandbox_id: {ident}\nsandbox_version: 2\n")
        with patch("agy_sandbox.sandbox.exists", return_value=True), patch("agy_sandbox.cli.engine.up", return_value=0) as up:
            self.assertEqual(main(["up", "--version", "1"]), 0)
        self.assertEqual(up.call_args[0][0].sandbox_version, 1)
        self.assertTrue(up.call_args[0][0].sandbox_name.endswith("-v1"))
        v1 = up.call_args[0][0].sandbox_name
        with patch("agy_sandbox.sandbox.exists", return_value=False), \
             patch("agy_sandbox.sandbox.list_sandboxes", return_value=[{"name": v1}, {"name": v1[:-1] + "2"}]), \
             patch("agy_sandbox.cli.engine.down") as down, patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["down", "--version", "3"]), 1)
        down.assert_not_called()
        self.assertIn("Version 3 of", err.getvalue())
        self.assertIn("Existing versions: 1, 2", err.getvalue())

    def test_version_flag_on_a_pre_identity_project_is_an_error(self):
        with patch("agy_sandbox.cli.engine.up") as up, patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["up", "--version", "1"]), 1)
        up.assert_not_called()
        self.assertIn("no versioned sandboxes yet", err.getvalue())

    def test_versions_lists_each_version_marks_the_current_one_and_the_legacy_box(self):
        ident = "d" * 32
        with open("agy.yaml", "a") as f:
            f.write(f"sandbox_id: {ident}\nsandbox_version: 2\n")
        cfg = load_config()
        names = [cfg.with_version(1).sandbox_name, cfg.sandbox_name]
        with patch("agy_sandbox.sandbox.require"), patch("agy_sandbox.sandbox.exists", return_value=True), \
             patch("agy_sandbox.sandbox.list_sandboxes", return_value=[{"name": n, "state": "stopped"} for n in names]), \
             captured_console() as out:
            self.assertEqual(main(["versions"]), 0)
        self.assertTrue(messages_containing(out, f"id {ident}"))
        self.assertEqual(len(messages_containing(out, "<- agy.yaml")), 1)
        self.assertTrue(messages_containing(out, "v2 "))
        self.assertTrue(messages_containing(out, "pre-identity; remove with 'sbx rm agy-sandbox-"))

    def test_rebuild_and_down_ask_when_guardian_finds_work(self):
        with patch("agy_sandbox.cli.check_for_unsaved_sandbox_work", return_value=True), \
             patch("builtins.input", return_value="n"), patch("agy_sandbox.cli.engine.up") as up, \
             patch("agy_sandbox.cli.engine.down") as down, patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(main(["up", "--rebuild"]), 1)
            self.assertEqual(main(["down"]), 1)
        up.assert_not_called()
        down.assert_not_called()
        with patch("agy_sandbox.cli.check_for_unsaved_sandbox_work", return_value=True), \
             patch("builtins.input", return_value="y"), patch("agy_sandbox.cli.engine.down") as down:
            self.assertEqual(main(["down"]), 0)
        down.assert_called_once()

    def test_yes_skips_the_prompt_and_no_attach_reaches_the_engine(self):
        with patch("agy_sandbox.cli.check_for_unsaved_sandbox_work", return_value=True), \
             patch("builtins.input", side_effect=AssertionError("must not prompt")), \
             patch("agy_sandbox.cli.engine.down") as down, patch("agy_sandbox.cli.engine.up", return_value=0) as up, \
             patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(main(["down", "-y"]), 0)
            self.assertEqual(main(["up", "--rebuild", "--yes", "--no-attach"]), 0)
        down.assert_called_once()
        self.assertFalse(up.call_args.kwargs["attach"])
        with patch("agy_sandbox.cli.engine.up", return_value=0) as up:
            self.assertEqual(main(["up"]), 0)
        self.assertTrue(up.call_args.kwargs["attach"])

    def test_cp_fills_in_the_sandbox_name_and_passes_the_rest_to_sbx(self):
        with patch("agy_sandbox.sandbox.require"), patch("agy_sandbox.cli.sandbox.copy") as copy:
            self.assertEqual(main(["cp", "./notes.md", ":/home/agent/notes.md"]), 0)
            self.assertEqual(main(["cp", "-L", ":/home/agent/out", "./backup"]), 0)
        name = load_config().sandbox_name
        self.assertEqual(copy.call_args_list[0][0], ("./notes.md", f"{name}:/home/agent/notes.md"))
        self.assertEqual(copy.call_args_list[0][1], {"follow_links": False})
        self.assertEqual(copy.call_args_list[1][0], (f"{name}:/home/agent/out", "./backup"))
        self.assertEqual(copy.call_args_list[1][1], {"follow_links": True})

    def test_cp_refuses_relative_sandbox_paths_and_host_to_host(self):
        with patch("agy_sandbox.sandbox.require"), patch("agy_sandbox.cli.sandbox.copy") as copy, \
             patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["cp", "./a", ":relative/path"]), 1)
            self.assertEqual(main(["cp", "./a", "./b"]), 1)
            self.assertEqual(main(["cp", ":/a", ":/b"]), 1)
        copy.assert_not_called()
        self.assertIn("absolute path", err.getvalue())
        self.assertIn("Exactly one of SRC and DST", err.getvalue())

    def test_sandbox_errors_are_rendered_with_hint_not_raised(self):
        with patch("agy_sandbox.cli.engine.up", side_effect=SandboxError("sandboxd is down", hint="sbx daemon start")), \
             patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["up"]), 1)
        self.assertIn("❌ sandboxd is down", err.getvalue())
        self.assertIn("💡 sbx daemon start", err.getvalue())

    def test_update_base_is_gone(self):
        with patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as cm:
            main(["update-base"])
        self.assertEqual(cm.exception.code, 2)


class TestSmartErrors(unittest.TestCase):
    def test_preprocess_unquoted_comma_args(self):
        self.assertEqual(
            preprocess_unquoted_comma_args(["auto-init", "--agent", "omp,", "prime-agent"]),
            ["auto-init", "--agent", "omp,prime-agent"],
        )

    def test_find_best_match(self):
        choices = ["agy", "claude", "opencode", "codex", "omp", "prime-agent"]
        self.assertEqual(find_best_match("claud", choices), "claude")
        self.assertIsNone(find_best_match("completely_unrelated_string_12345", choices))

    def test_unknown_command(self):
        with patch("sys.stderr", new_callable=io.StringIO) as err, self.assertRaises(SystemExit) as cm:
            main(["autoinit"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("Did you mean 'auto-init'?", err.getvalue())

    def test_unknown_add_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with captured_console():
                    main(["init"])
                for argv, hint in ((["agents", "add", "claud"], "claude"), (["kits", "add", "devtools"], "chrome-devtools")):
                    with patch("sys.stderr", new_callable=io.StringIO) as err:
                        self.assertEqual(main(argv), 1)
                    self.assertIn(f"Did you mean '{hint}'?", err.getvalue())
            finally:
                os.chdir(cwd)


class TestSshKey(InTempDir):
    def test_prints_the_client_key_or_the_host_key_once_the_project_has_an_id(self):
        from tests.support import isolated_state
        Path("agy.yaml").write_text("project_name: demo\nagent: claude\n")
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(main(["ssh-key"]), 1)
        self.assertIn("no sandbox id", err.getvalue())
        Path("agy.yaml").write_text("project_name: demo\nsandbox_id: " + "a" * 32 + "\nagent: claude\n")
        with isolated_state(), patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["ssh-key"]), 0)
            self.assertEqual(main(["ssh-key", "--host"]), 0)
        client, host = out.getvalue().splitlines()
        self.assertTrue(client.startswith("ssh-ed25519 ") and client.endswith("agy-sandbox client " + "a" * 32))
        self.assertTrue(host.startswith("ssh-ed25519 ") and host.endswith("agy-sandbox host " + "a" * 32))
