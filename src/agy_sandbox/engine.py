"""
Sandbox lifecycle: `up` and `down`. Orchestration only; the pieces live in
workload (the generated kit), compose (the plan), sandbox (sbx), guardian and
host_browser.
"""
from pathlib import Path
from typing import Optional, Set

from . import compose, console, sandbox, ssh, workload
from .compose import SandboxPlan
from .config import AgyConfig, new_sandbox_id, write_identity
from .constants import AUTH_MODE_PROXY_MANAGED, SSH_HOST_ALIAS, SSH_SANDBOX_USER
from .errors import ConfigError, SandboxError
from .host_browser import HostBrowser


def host_browser_for(config: AgyConfig) -> HostBrowser:
    settings = config.host_browser
    return HostBrowser.for_sandbox(config.sandbox_name, settings.port, settings.headless)


def missing_proxy_secrets(config: AgyConfig) -> Set[str]:
    """In proxy-managed mode, the services the attached agents use that have no stored secret."""
    if config.auth_mode != AUTH_MODE_PROXY_MANAGED:
        return set()
    wanted: Set[str] = set()
    for spec in config.requested_agent_specs():
        wanted.update(spec.secret_services)
    return wanted - sandbox.stored_secret_services(config.sandbox_name)


def report_missing_secrets(config: AgyConfig) -> None:
    missing = missing_proxy_secrets(config)
    if not missing:
        return
    console.warn("auth_mode is proxy-managed but no sbx secret is stored for: " + ", ".join(sorted(missing)))
    for service in sorted(missing):
        console.info(f"   sbx secret set {service} --sandbox {config.sandbox_name}")
    console.info("   Agents using these services will have no credential until a secret is stored.")


def desired_plan(config: AgyConfig, cwd: Path) -> SandboxPlan:
    """The plan agy.yaml asks for; the workload kit directory is written so sbx can build it."""
    return compose.plan(config, workspace=str(cwd), workload=workload.write(config, cwd))


def sync_ssh(config: AgyConfig, cwd: Path) -> None:
    """
    On every `up`, once the sandbox exists: the identity's keys, who may log in and how to reach
    other sandboxes are written into it (ssh.py), and each reach target's host port is allowed
    through the sandbox's network policy. Nothing is ever removed here.
    """
    if config.ssh.server is None and not config.ssh.reach:
        return
    if config.sandbox_id is None:
        raise ConfigError("ssh in agy.yaml needs a sandbox with an identity (sandbox_id).",
                          hint="This pre-identity sandbox predates ids; 'up --rebuild' creates one with an id (copy out what you need first).")
    name = config.sandbox_name
    keys = ssh.ensure_keys(config.sandbox_id)
    targets = ssh.reach_targets(config, cwd)
    console.step("Writing SSH keys and settings into the sandbox...")
    res = sandbox.exec_script(name, ssh.install_script(config, cwd, keys, targets), user=SSH_SANDBOX_USER)
    if res.returncode != 0:
        raise SandboxError(f"Could not write the SSH files into '{name}' (sbx exec exit {res.returncode}).",
                           stderr=res.stderr or "", returncode=res.returncode)
    for target in targets:
        resource = f"{SSH_HOST_ALIAS}:{target.port}"
        if not sandbox.network_allowed(name, resource):
            sandbox.allow_network(name, resource)
            console.step(f"Allowed the sandbox to reach {resource} ('ssh {target.alias}').")


# ---------------------------------------------------------------------------
# up
# ---------------------------------------------------------------------------
def _session(name: str, env, attach: bool) -> int:
    """Attaches to the sandbox, or says how to when the caller only wanted the work done."""
    if not attach:
        console.hint(f"Sandbox '{name}' is ready. Attach with: agy-sandbox up")
        return 0
    return sandbox.attach(name, env=env)


def resume(config: AgyConfig, cwd: Path, *, attach: bool = True) -> int:
    """
    An existing sandbox is resumed as it is. agy.yaml changes other than ports, the host browser
    and the SSH files apply only to a new sandbox: `up --rebuild`, after copying out what you want to keep.
    """
    name = config.sandbox_name
    sandbox.publish_ports(name, compose.ports_for(config))
    if config.host_browser.enabled:
        host_browser_for(config).start()
    sync_ssh(config, cwd)
    console.step(f"Resuming sandbox '{name}'...")
    return _session(name, config.env, attach)


def create(config: AgyConfig, cwd: Path, *, attach: bool = True) -> int:
    plan = desired_plan(config, cwd)
    report_missing_secrets(config)
    console.step(f"Creating sandbox '{plan.name}' ({config.auth_mode} logins); sbx builds the project image first...")
    sandbox.create(plan)
    if config.host_browser.enabled:
        host_browser_for(config).start()
    sync_ssh(config, cwd)
    return _session(plan.name, plan.env, attach)


def up(config: AgyConfig, *, rebuild: bool = False, cwd: Path, attach: bool = True,
       config_path: Optional[str] = None) -> int:
    """
    Creates or resumes the sandbox and attaches. Returns the exit code of the attached session
    (0 without attach). A project without a sandbox id keeps using its pre-identity sandbox while
    that exists; the moment one has to be created it is given an id, recorded in `config_path`.
    """
    compose.validate_host_browser(config)
    compose.validate_ssh(config)
    sandbox.require()
    name = config.sandbox_name
    if sandbox.exists(name):
        if not rebuild:
            return resume(config, cwd, attach=attach)
        sandbox.remove(name)
        workload.delete(name)
    if config.sandbox_id is None:
        config.sandbox_id = new_sandbox_id()
        config.sandbox_version = 1
        if config_path:
            write_identity(config, config_path)
            console.step(f"Gave this project a sandbox id (recorded in {config_path}); its sandboxes are named '{config.sandbox_name}' and up.")
    return create(config, cwd, attach=attach)


# ---------------------------------------------------------------------------
# down
# ---------------------------------------------------------------------------
def down(config: AgyConfig) -> None:
    name = config.sandbox_name
    try:
        sandbox.require()
        if not sandbox.exists(name):
            console.info(f"Sandbox '{name}' does not exist.")
        else:
            sandbox.remove(name)
            console.step("Done.")
        workload.delete(name)
    finally:
        host_browser_for(config).stop()
