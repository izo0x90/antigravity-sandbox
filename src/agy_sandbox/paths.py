"""
Host-side state lives under one directory (default ~/.agy-sandbox). Every path
is derived here so tests redirect all of it with AGY_SANDBOX_STATE_DIR.
"""
import os
from pathlib import Path

from .constants import STATE_DIR

STATE_DIR_ENV = "AGY_SANDBOX_STATE_DIR"


def state_dir() -> Path:
    return Path(os.environ.get(STATE_DIR_ENV) or STATE_DIR).expanduser()


def kits_dir(sandbox: str) -> Path:
    """Everything generated for one sandbox's kits; removed with the sandbox."""
    return state_dir() / "kits" / sandbox


def workload_dir(sandbox: str) -> Path:
    """The generated v3 workload kit for a sandbox."""
    return kits_dir(sandbox) / "workload"


def host_browser_dir(sandbox: str) -> Path:
    return state_dir() / "host-browser" / sandbox


def ssh_dir(sandbox_id: str) -> Path:
    """A project identity's SSH keys (host key and client key); shared by all its sandbox versions."""
    return state_dir() / "ssh" / sandbox_id
