"""
SSH for a project's sandboxes. The keys belong to the project's identity and live on the
host under the state dir (paths.ssh_dir): the sandbox's host key, so a rebuilt sandbox is
the same machine to every client, and its client key, so other sandboxes can let it in by
that one public key. Every `up` writes them into the sandbox (engine.sync_ssh) together
with who may log in (an authorized_keys file the project owns) and how to reach the
sandboxes agy.yaml names under `ssh.reach`: an ssh config entry per alias, through the
sandbox proxy (the only way out, and it names the host `localhost`), and their host keys.
Pure apart from ssh-keygen and reading files; nothing here calls sbx.
"""
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

from . import console, paths
from .config import AgyConfig, load_config
from .constants import DEFAULT_CONFIG_FILE, SSH_HOST_ALIAS, SSH_SANDBOX_USER
from .errors import ConfigError

SSH_DIR = f"/home/{SSH_SANDBOX_USER}/.ssh"
SERVER_DIR = f"{SSH_DIR}/agy-sshd"            # the ssh-server kit's: host key, config, pid (kits/ssh-server/ssh_server.sh)
AUTHORIZED_KEYS = f"{SSH_DIR}/authorized_keys"
CLIENT_CONFIG = f"{SSH_DIR}/agy-sandbox.conf"  # included from ~/.ssh/config
PROXY_SCRIPT = f"{SSH_DIR}/agy-proxy.sh"
KNOWN_HOSTS = f"{SSH_DIR}/known_hosts"
HOST_KEY = "host_key"
CLIENT_KEY = "client_key"
_EOF = "AGY_SANDBOX_EOF"

PROXY_SCRIPT_TEXT = """#!/bin/sh
# Written by agy-sandbox: the way out of the sandbox to a port on the host machine, through
# the sandbox proxy (the only route out; it names the host `localhost`). ~/.ssh/agy-sandbox.conf
# uses it to reach other sandboxes by their published ports.
proxy="${HTTP_PROXY:-${http_proxy:-http://gateway.docker.internal:3128}}"
proxy="${proxy#http://}"; proxy="${proxy%/}"
exec socat - "PROXY:${proxy%%:*}:$1:$2,proxyport=${proxy##*:}"
"""


@dataclass(frozen=True)
class Keys:
    host_private: str
    host_public: str
    client_private: str
    client_public: str


@dataclass(frozen=True)
class Target:
    """A sandbox this one may ssh into, as `ssh <alias>`: its port on the host and its host key."""
    alias: str
    port: int
    host_public: Optional[str]   # None until that project's first `up` made its keys


# ---------------------------------------------------------------------------
# keys on the host
# ---------------------------------------------------------------------------
def _keygen(path: Path, comment: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    res = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", str(path)],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if res.returncode != 0:
        raise ConfigError(f"ssh-keygen could not write {path}: {(res.stderr or '').strip()}")


def ensure_keys(sandbox_id: str) -> Keys:
    """The identity's two key pairs, made with ssh-keygen the first time they are needed."""
    where = paths.ssh_dir(sandbox_id)
    for name, kind in ((HOST_KEY, "host"), (CLIENT_KEY, "client")):
        if not (where / name).is_file():
            _keygen(where / name, f"agy-sandbox {kind} {sandbox_id}")

    def read(name: str) -> str:
        return (where / name).read_text(encoding="utf-8")

    return Keys(read(HOST_KEY), read(f"{HOST_KEY}.pub").strip(), read(CLIENT_KEY), read(f"{CLIENT_KEY}.pub").strip())


def host_public_key(sandbox_id: str) -> Optional[str]:
    """The public half of an identity's host key, when its keys have been made."""
    path = paths.ssh_dir(sandbox_id) / f"{HOST_KEY}.pub"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


# ---------------------------------------------------------------------------
# what agy.yaml says
# ---------------------------------------------------------------------------
def authorized_keys(config: AgyConfig, cwd: Path) -> str:
    """The project's file of public keys allowed in, as text."""
    assert config.ssh.server is not None
    path = (Path(cwd) / config.ssh.server.authorized_keys).expanduser()
    if not path.is_file():
        raise ConfigError(f"ssh.server.authorized_keys: no file at {path}.",
                          hint="One public key per line, ssh's own format; 'agy-sandbox ssh-key' in another project prints its key.")
    text = path.read_text(encoding="utf-8")
    if not any(line.strip() and not line.lstrip().startswith("#") for line in text.splitlines()):
        raise ConfigError(f"ssh.server.authorized_keys: {path} holds no public key.")
    return text


def reach_targets(config: AgyConfig, cwd: Path) -> List[Target]:
    """Each `ssh.reach` alias resolved through the other project's agy.yaml: its SSH port and host key."""
    targets: List[Target] = []
    for alias, folder in config.ssh.reach.items():
        path = (Path(cwd) / folder).expanduser()
        file = path / DEFAULT_CONFIG_FILE
        if not file.is_file():
            raise ConfigError(f"ssh.reach.{alias}: no {DEFAULT_CONFIG_FILE} in {path}.")
        other = load_config(str(file))
        if other.ssh.server is None:
            raise ConfigError(f"ssh.reach.{alias}: {file} has no ssh.server, so that sandbox cannot be reached over SSH.")
        public = host_public_key(other.sandbox_id) if other.sandbox_id else None
        if public is None:
            console.warn(f"ssh.reach.{alias}: '{other.project_name}' has had no 'up' yet, so its host key is not known; "
                         f"'ssh {alias}' will ask about it until this sandbox's next 'up'.")
        targets.append(Target(alias=alias, port=other.ssh.server.port, host_public=public))
    return targets


# ---------------------------------------------------------------------------
# the files a sandbox gets
# ---------------------------------------------------------------------------
def client_config_text(targets: Sequence[Target]) -> str:
    lines = ["# Written by agy-sandbox on every `up` from agy.yaml's ssh.reach; do not edit."]
    for target in targets:
        lines += [
            f"Host {target.alias}",
            f"    HostName {SSH_HOST_ALIAS}",
            f"    Port {target.port}",
            f"    User {SSH_SANDBOX_USER}",
            f"    IdentityFile {SSH_DIR}/{CLIENT_KEY}",
            "    IdentitiesOnly yes",
            f"    ProxyCommand {PROXY_SCRIPT} %h %p",
            "",
        ]
    return "\n".join(lines)


def known_hosts_lines(targets: Sequence[Target]) -> List[str]:
    return [f"[{SSH_HOST_ALIAS}]:{t.port} {t.host_public}" for t in targets if t.host_public]


def install_script(config: AgyConfig, cwd: Path, keys: Keys, targets: Sequence[Target]) -> str:
    """
    The shell script `up` runs inside the sandbox as the agent user: every SSH file, from the
    identity's keys and agy.yaml. Idempotent; the running server is told to re-read its key.
    """
    parts = ["set -eu", "umask 077", f"mkdir -p {SSH_DIR}", f"chmod 700 {SSH_DIR}"]

    def put(path: str, text: str, mode: str) -> None:
        parts.extend([f"cat > {path} <<'{_EOF}'", text.rstrip("\n"), _EOF, f"chmod {mode} {path}"])

    if config.ssh.server:
        parts.append(f"mkdir -p {SERVER_DIR} && chmod 700 {SERVER_DIR}")
        put(f"{SERVER_DIR}/{HOST_KEY}", keys.host_private, "600")
        put(f"{SERVER_DIR}/{HOST_KEY}.pub", keys.host_public, "644")
        put(AUTHORIZED_KEYS, authorized_keys(config, cwd), "600")
        # The server re-reads its config and host key on SIGHUP (a just-created sandbox served on a stand-in key until now).
        parts.append(f'[ -f {SERVER_DIR}/pid ] && kill -HUP "$(cat {SERVER_DIR}/pid)" 2>/dev/null || true')
    if targets:
        put(f"{SSH_DIR}/{CLIENT_KEY}", keys.client_private, "600")
        put(f"{SSH_DIR}/{CLIENT_KEY}.pub", keys.client_public, "644")
        put(PROXY_SCRIPT, PROXY_SCRIPT_TEXT, "700")
        put(CLIENT_CONFIG, client_config_text(targets), "600")
        include = f"Include {CLIENT_CONFIG}"
        parts.append(f"touch {SSH_DIR}/config && chmod 600 {SSH_DIR}/config")
        parts.append(f"grep -qxF {shlex.quote(include)} {SSH_DIR}/config || "
                     f"{{ printf '%s\\n' {shlex.quote(include)} | cat - {SSH_DIR}/config > {SSH_DIR}/config.agy && mv {SSH_DIR}/config.agy {SSH_DIR}/config; }}")
        parts.append(f"touch {KNOWN_HOSTS} && chmod 600 {KNOWN_HOSTS}")
        for line in known_hosts_lines(targets):
            parts.append(f"grep -qxF {shlex.quote(line)} {KNOWN_HOSTS} || printf '%s\\n' {shlex.quote(line)} >> {KNOWN_HOSTS}")
    return "\n".join(parts) + "\n"
