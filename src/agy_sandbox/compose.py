"""
From agy.yaml to the exact sbx composition: which workload, which mixins in
which order, which kit arguments. Pure: no sbx calls.
"""
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import __version__
from .config import AgyConfig
from .constants import AUTH_MODE_PROXY_MANAGED, KIT_CHROME_DEVTOOLS, KIT_CHROME_HOST, KIT_SSH_SERVER, SSH_SANDBOX_PORT
from .errors import ConfigError
from .kits import KitRef, credential_services, credentials_bundled_kit, resolve
from .workload import WorkloadRef


@dataclass(frozen=True)
class SandboxPlan:
    name: str
    workspace: str
    clone: bool
    auth_mode: str
    workload: WorkloadRef
    mixins: Tuple[KitRef, ...]
    kit_args: Tuple[str, ...]
    env: Tuple[str, ...]
    ports: Tuple[str, ...]
    disk: Optional[str] = None     # root disk size for `sbx create`; None leaves sbx's default
    agy_version: str = __version__

    def mixin_names(self) -> List[str]:
        return [m.name for m in self.mixins]


def host_browser_kit_args(config: AgyConfig) -> List[str]:
    return [f"{KIT_CHROME_HOST}.host_port={config.host_browser.port}"]


def validate_host_browser(config: AgyConfig) -> None:
    if config.host_browser.enabled and KIT_CHROME_DEVTOOLS not in config.all_kits():
        raise ConfigError(
            f"--host-browser needs the '{KIT_CHROME_DEVTOOLS}' kit, which registers the browser MCP server.",
            hint=f"Run: agy-sandbox kits add {KIT_CHROME_DEVTOOLS}",
        )


def validate_ssh(config: AgyConfig) -> None:
    """The SSH server's host port must not be one `ports` already publishes."""
    server = config.ssh.server
    if server is None:
        return
    taken = {spec.split(":")[0] for spec in config.ports if spec.count(":") >= 1}
    if str(server.port) in taken:
        raise ConfigError(f"ssh.server.port {server.port} is already published under `ports`.",
                          hint="Give the SSH server a host port of its own.")


def ports_for(config: AgyConfig) -> Tuple[str, ...]:
    """Every port published to the host: agy.yaml's, then the SSH server's when it is on."""
    ports = list(config.ports)
    if config.ssh.server:
        ports.append(f"{config.ssh.server.port}:{SSH_SANDBOX_PORT}")
    return tuple(ports)


def mixins_for(config: AgyConfig) -> Tuple[KitRef, ...]:
    """
    Mixin order: the primary agent's kit, the configured kits, each followed by its
    `-credentials` kit in proxy-managed mode, then chrome-host when the host browser is on,
    then ssh-server when the sandbox is to be reachable over SSH.

    sbx allows one owner per credential (service, phase) in a composition, so two
    agents that both declare a provider (claude and opencode both use `anthropic`)
    cannot share a proxy-managed sandbox; that is reported here, before sbx is called.
    """
    chosen: List[KitRef] = []
    owners: Dict[Tuple[str, str], str] = {}

    def add(ref: Optional[KitRef]) -> None:
        if ref and all(ref.source != c.source for c in chosen):
            chosen.append(ref)

    def add_credentials(kit: KitRef) -> None:
        creds = credentials_bundled_kit(kit)
        if not creds:
            return
        for service, phase in credential_services(creds.descriptor):
            owner = owners.setdefault((service, phase), creds.name)
            if owner != creds.name:
                raise ConfigError(
                    f"auth_mode: proxy-managed cannot attach both {owner} and {creds.name}: "
                    f"both declare the '{service}' credential, and sbx allows one owner per service.",
                    hint="Keep one of those agents in this sandbox, or use auth_mode: sandbox-local.",
                )
        add(creds.ref())

    for name in config.all_kits():
        kit = resolve(name)
        add(kit)
        if config.auth_mode == AUTH_MODE_PROXY_MANAGED:
            add_credentials(kit)
    if config.host_browser.enabled:
        add(resolve(KIT_CHROME_HOST))
    if config.ssh.server:
        add(resolve(KIT_SSH_SERVER))
    return tuple(chosen)


def kit_args_for(config: AgyConfig) -> Tuple[str, ...]:
    """
    agy.yaml kit_args, plus chrome-host's port when the host browser is on (host_browser.port
    wins) and ssh-server's inside port when the SSH server is on.
    """
    port_arg = f"{KIT_CHROME_HOST}.host_port"
    args = [f"{key}={value}" for key, value in config.kit_args.items()
            if not (config.host_browser.enabled and key == port_arg)]
    if config.host_browser.enabled:
        args += host_browser_kit_args(config)
    if config.ssh.server:
        args.append(f"{KIT_SSH_SERVER}.port={SSH_SANDBOX_PORT}")
    return tuple(args)


def plan(config: AgyConfig, *, workspace: str, workload: WorkloadRef) -> SandboxPlan:
    validate_host_browser(config)
    validate_ssh(config)
    return SandboxPlan(
        name=config.sandbox_name,
        workspace=os.path.abspath(workspace),
        clone=config.clone,
        auth_mode=config.auth_mode,
        workload=workload,
        mixins=mixins_for(config),
        kit_args=kit_args_for(config),
        env=tuple(config.env),
        ports=ports_for(config),
        disk=config.disk,
    )


# ---------------------------------------------------------------------------
# drift: what changed between the plan a sandbox was built with and the plan agy.yaml asks for
# ---------------------------------------------------------------------------
