import os
import tempfile
import unittest
from pathlib import Path

from agy_sandbox import ssh
from agy_sandbox.config import AgyConfig, SshConfig, SshServerConfig, save_config
from agy_sandbox.errors import ConfigError

from tests.support import captured_console, isolated_state, messages_containing

ID = "0123456789abcdef0123456789abcdef"
OTHER_ID = "fedcba9876543210fedcba9876543210"


def server_config(**overrides) -> AgyConfig:
    base = dict(project_name="demo", sandbox_id=ID, ssh=SshConfig(server=SshServerConfig(port=22022, authorized_keys="./keys")))
    base.update(overrides)
    return AgyConfig(**base)


def other_project(cwd: Path, name: str, **config) -> Path:
    """Another project's folder beside this one, with an agy.yaml."""
    folder = cwd / name
    folder.mkdir()
    save_config(AgyConfig(project_name=name, **config), str(folder / "agy.yaml"))
    return folder


class TestKeys(unittest.TestCase):
    def test_keys_are_made_once_under_the_identity_and_read_back(self):
        with isolated_state() as state:
            first = ssh.ensure_keys(ID)
            second = ssh.ensure_keys(ID)
            where = state / "ssh" / ID
            self.assertEqual(sorted(p.name for p in where.iterdir()), ["client_key", "client_key.pub", "host_key", "host_key.pub"])
            self.assertEqual(oct(where.stat().st_mode & 0o777), "0o700")
        self.assertEqual(first, second)
        self.assertTrue(first.host_private.startswith("-----BEGIN OPENSSH PRIVATE KEY-----"))
        self.assertTrue(first.host_public.startswith("ssh-ed25519 "))
        self.assertTrue(first.client_public.endswith(f"agy-sandbox client {ID}"))
        self.assertNotEqual(first.host_public, first.client_public)

    def test_host_public_key_is_none_until_the_keys_exist(self):
        with isolated_state():
            self.assertIsNone(ssh.host_public_key(ID))
            made = ssh.ensure_keys(ID)
            self.assertEqual(ssh.host_public_key(ID), made.host_public)


class TestAuthorizedKeys(unittest.TestCase):
    def test_reads_the_projects_file_and_refuses_a_missing_or_empty_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            with self.assertRaises(ConfigError):
                ssh.authorized_keys(server_config(), cwd)
            (cwd / "keys").write_text("# nobody yet\n\n")
            with self.assertRaises(ConfigError):
                ssh.authorized_keys(server_config(), cwd)
            (cwd / "keys").write_text("# me\nssh-ed25519 AAAA me@mac\n")
            self.assertEqual(ssh.authorized_keys(server_config(), cwd), "# me\nssh-ed25519 AAAA me@mac\n")


class TestReach(unittest.TestCase):
    def test_targets_come_from_the_other_projects_agy_yaml_and_its_host_key(self):
        with isolated_state(), tempfile.TemporaryDirectory() as tmp, captured_console() as out:
            cwd = Path(tmp)
            other_project(cwd, "registry", sandbox_id=OTHER_ID, ssh=SshConfig(server=SshServerConfig(port=22023, authorized_keys="./k")))
            other_project(cwd, "fresh", ssh=SshConfig(server=SshServerConfig(port=22024, authorized_keys="./k")))   # never up: no id, no keys
            theirs = ssh.ensure_keys(OTHER_ID)
            cfg = AgyConfig(project_name="cockpit", sandbox_id=ID, ssh=SshConfig(reach={"registry": "./registry", "fresh": "./fresh"}))
            targets = ssh.reach_targets(cfg, cwd)
        self.assertEqual(targets, [ssh.Target("registry", 22023, theirs.host_public), ssh.Target("fresh", 22024, None)])
        self.assertTrue(messages_containing(out, "ssh.reach.fresh"))

    def test_a_target_without_an_ssh_server_or_without_a_config_is_refused(self):
        with isolated_state(), tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            other_project(cwd, "plain")
            for reach in ({"plain": "./plain"}, {"gone": "./gone"}):
                with self.assertRaises(ConfigError):
                    ssh.reach_targets(AgyConfig(project_name="c", sandbox_id=ID, ssh=SshConfig(reach=reach)), cwd)


class TestFiles(unittest.TestCase):
    def test_client_config_and_known_hosts_name_the_host_alias_the_proxy_knows(self):
        targets = [ssh.Target("registry", 22023, "ssh-ed25519 AAAA agy-sandbox host x"), ssh.Target("fresh", 22024, None)]
        text = ssh.client_config_text(targets)
        self.assertIn("Host registry\n    HostName localhost\n    Port 22023\n    User agent\n", text)
        self.assertIn("    ProxyCommand /home/agent/.ssh/agy-proxy.sh %h %p\n", text)
        self.assertIn("Host fresh\n", text)
        self.assertEqual(ssh.known_hosts_lines(targets), ["[localhost]:22023 ssh-ed25519 AAAA agy-sandbox host x"])

    def test_install_script_writes_the_server_side_and_reloads_the_server(self):
        with isolated_state(), tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            (cwd / "keys").write_text("ssh-ed25519 AAAA me@mac\n")
            keys = ssh.ensure_keys(ID)
            script = ssh.install_script(server_config(), cwd, keys, targets=[])
        self.assertTrue(script.startswith("set -eu\numask 077\n"))
        self.assertIn(keys.host_private.rstrip("\n"), script)
        self.assertIn("cat > /home/agent/.ssh/authorized_keys <<'AGY_SANDBOX_EOF'\nssh-ed25519 AAAA me@mac\nAGY_SANDBOX_EOF\nchmod 600 /home/agent/.ssh/authorized_keys", script)
        self.assertIn("chmod 600 /home/agent/.ssh/agy-sshd/host_key\n", script)
        self.assertIn('kill -HUP "$(cat /home/agent/.ssh/agy-sshd/pid)"', script)
        self.assertNotIn("client_key", script)
        self.assertNotIn("known_hosts", script)

    def test_install_script_writes_the_client_side_once_and_only_adds_lines(self):
        with isolated_state(), tempfile.TemporaryDirectory() as tmp:
            keys = ssh.ensure_keys(ID)
            cfg = AgyConfig(project_name="cockpit", sandbox_id=ID, ssh=SshConfig(reach={"registry": "./registry"}))
            targets = [ssh.Target("registry", 22023, "ssh-ed25519 AAAA agy-sandbox host x")]
            script = ssh.install_script(cfg, Path(tmp), keys, targets)
        self.assertIn(keys.client_private.rstrip("\n"), script)
        self.assertIn("chmod 700 /home/agent/.ssh/agy-proxy.sh", script)
        self.assertIn("grep -qxF 'Include /home/agent/.ssh/agy-sandbox.conf' /home/agent/.ssh/config ||", script)
        self.assertIn("grep -qxF '[localhost]:22023 ssh-ed25519 AAAA agy-sandbox host x' /home/agent/.ssh/known_hosts || printf", script)
        self.assertNotIn("authorized_keys", script)
        self.assertNotIn("kill -HUP", script)
        self.assertIn("socat - \"PROXY:${proxy%%:*}:$1:$2,proxyport=${proxy##*:}\"", script)

    def test_install_script_runs_in_a_posix_shell(self):
        """The script, run with /bin/sh against a scratch HOME, lays the files out as the sandbox will see them."""
        import subprocess
        with isolated_state(), tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            (cwd / "keys").write_text("ssh-ed25519 AAAA me@mac\n")
            keys = ssh.ensure_keys(ID)
            targets = [ssh.Target("registry", 22023, "ssh-ed25519 AAAA agy-sandbox host x")]
            cfg = server_config(ssh=SshConfig(server=SshServerConfig(22022, "./keys"), reach={"registry": "./registry"}))
            script = ssh.install_script(cfg, cwd, keys, targets).replace("/home/agent", tmp + "/home")
            (cwd / "home").mkdir()
            res = subprocess.run(["sh", "-c", script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            home = cwd / "home" / ".ssh"
            self.assertEqual((home / "authorized_keys").read_text(), "ssh-ed25519 AAAA me@mac\n")
            self.assertEqual((home / "agy-sshd" / "host_key").read_text(), keys.host_private)
            self.assertEqual((home / "config").read_text(), f"Include {tmp}/home/.ssh/agy-sandbox.conf\n")
            self.assertEqual((home / "known_hosts").read_text(), "[localhost]:22023 ssh-ed25519 AAAA agy-sandbox host x\n")
            self.assertEqual(oct((home / "client_key").stat().st_mode & 0o777), "0o600")
            self.assertTrue(os.access(home / "agy-proxy.sh", os.X_OK))
            # Run again: nothing doubled.
            subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=True)
            self.assertEqual((home / "config").read_text().count("Include"), 1)
            self.assertEqual((home / "known_hosts").read_text().count("\n"), 1)
