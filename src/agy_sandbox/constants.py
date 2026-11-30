import re

# Files
DEFAULT_CONFIG_FILE = "agy.yaml"
LOCAL_DOCKERFILE_NAME = "Dockerfile.agy"
DEFAULT_DOCKERFILE_NAME = "Dockerfile.default"

# Host-side state; see paths.py for everything derived from it
STATE_DIR = "~/.agy-sandbox"

# The image every project workload builds on unless agy.yaml says otherwise:
# Docker's agentless sandbox base (Debian, bash, git, curl, gh, jq, python, uv, docker).
DEFAULT_BASE_IMAGE = "docker.io/sbx/shell-image:latest"

# Login modes. sbx's own terms: a sandbox-local login is held by the agent
# inside the VM; a proxy-managed one lives in `sbx secret` on the host and the
# sandbox proxy injects it. The switch is which kits are attached: a bundled
# `<kit>-credentials` kit is attached next to `<kit>` only in proxy-managed mode.
AUTH_MODE_SANDBOX_LOCAL = "sandbox-local"
AUTH_MODE_PROXY_MANAGED = "proxy-managed"
AUTH_MODES = (AUTH_MODE_SANDBOX_LOCAL, AUTH_MODE_PROXY_MANAGED)
LEGACY_AUTH_MODES = {
    "sbx_persistent": AUTH_MODE_SANDBOX_LOCAL,
    "sbx_proxy": AUTH_MODE_PROXY_MANAGED,
}
CREDENTIALS_KIT_SUFFIX = "-credentials"

# v3 kit descriptors
KIT_DESCRIPTOR_SYNTAX = "# syntax=docker/sandbox-kit:3"
KIT_SCHEMA_VERSION = "3"
WORKLOAD_KIT_NAME = "workload"
REMOTE_KIT_SCHEMES = ("git+", "git@", "https://", "http://", "oci://", "docker.io/", "ghcr.io/")

# Bundled kit names referenced by code
KIT_CHROME_DEVTOOLS = "chrome-devtools"
KIT_CHROME_HOST = "chrome-host"
KIT_SSH_SERVER = "ssh-server"

# The sandbox's root disk. sbx (0.54) has no create flag or setting for it: the size is read from
# this variable in the environment of `sbx create`, once, and the disk is never resized after.
# agy.yaml's `disk` is passed this way (sandbox.create); unset, sbx's default applies (20 GB).
ROOT_DISK_ENV = "DOCKER_SANDBOXES_ROOT_SIZE"

SBX_INSTALL_HINT = "Install it with 'brew install docker/tap/sbx' (macOS) or from https://github.com/docker/sbx-releases."

# Host browser (Chrome on the host, driven from the sandbox via kits/chrome-host)
DEFAULT_HOST_BROWSER_PORT = 9222
HOST_BROWSER_STARTUP_TIMEOUT = 15

# SSH: a sandbox reachable over SSH (kits/ssh-server), and the sandboxes it may reach (ssh.py)
SSH_SANDBOX_PORT = 2222                      # where the server listens inside; agy.yaml names the host port
SSH_SERVER_APT_PACKAGE = "openssh-server"    # joins the workload's apt packages when the server is on
SSH_SANDBOX_USER = "agent"
SSH_HOST_ALIAS = "localhost"                 # how the sandbox proxy names the host machine

# Timeouts (seconds)
DEFAULT_CMD_TIMEOUT = 10
# Stopping a VM can take a while; removal of a stopped one is quick
STOP_CMD_TIMEOUT = 60
REMOVE_CMD_TIMEOUT = 30
# `sbx exec` starts a stopped sandbox first, which runs every kit's startup hooks
SANDBOX_EXEC_TIMEOUT = 300
# Builds and copies scale with the sandbox; no timeout, only stdin closed
LONG_TIMEOUT = None
DAEMON_PREFLIGHT_TIMEOUT = 5
EXIT_CODE_INTERRUPTED = 130

# Default config values
SUPPORTED_BUILD_ARGS = ("PYTHON_VERSION", "NODE_VERSION", "RUST_VERSION", "MOJO_VERSION")
APT_PACKAGES_ARG = "APT_PACKAGES"
DEFAULT_BUILD_ARGS: dict = {}
DEFAULT_SETUP_SCRIPTS: list = []
DEFAULT_ENV_VARS = ["ENVIRONMENT=development"]

def slugify_project_name(name: str) -> str:
    """Turns an arbitrary project name into a Docker/DNS-safe slug."""
    if not name:
        return "default-project"
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return slug or "default-project"
