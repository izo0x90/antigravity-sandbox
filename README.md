```text
    ___   ________  __    _____                 ____                
   /   | / ____/\ \/ /   / ___/____ _____  ____/ / /_  ____  _  __
  / /| |/ / __   \  /    \__ \/ __ `/ __ \/ __  / __ \/ __ \| |/_/
 / ___ / /_/ /   / /    ___/ / /_/ / / / / /_/ / /_/ / /_/ />  <  
/_/  |_\____/   /_/    /____/\__,_/_/ /_/\__,_/_.___/\____/_/|_|  
```

# agy-sandbox

The quickest way to spin up sandboxed development environments for terminal AI coding agents on
Docker Sandboxes (`sbx`), with your project's toolchain and one or more agents pre-installed.

`agy-sandbox` turns one `agy.yaml` into a native `sbx` composition: a generated **workload kit**
built from your `Dockerfile.agy` (or the packaged default) and one **mixin kit** per agent, all in
the v3 kit format `sbx` builds and runs itself.

- **Project images without a pipeline**: `Dockerfile.agy` plus `build_args` become a v3 workload
  kit on `docker.io/sbx/shell-image`; `sbx` builds it when the sandbox is created. No `docker build`,
  no `docker save`, no template store.
- **Every agent, the same way**: Google Antigravity, Claude Code, OpenCode, Codex, Oh My Pi and
  Prime Agent are each a bundled v3 mixin that carries its own binary. Install one or five.
- **One login switch**: `auth_mode: sandbox-local` (log in inside the sandbox; nothing is
  intercepted) or `auth_mode: proxy-managed` (credentials stay on the host in `sbx secret`; a
  bundled `<agent>-credentials` kit lets the sandbox proxy inject them).
- **Files in and out**: `cp` copies between the host and the sandbox (`sbx cp` with the sandbox name
  filled in). A sandbox is rebuilt from `agy.yaml` with `up --rebuild`; copy out what you want first.
- **Ports, host browser, guardian**: publish sandbox ports, let agents drive a Chrome on your
  machine, and get warned before destroying a sandbox with unsaved work or live logins.

## What changed

0.8 adds SSH: a sandbox reachable from the host and from other sandboxes (`ssh:` in `agy.yaml`, below).
0.7 removes the in-place upgrade commands that 0.6.0 and 0.6.1 added (see the last breaking item).
0.5 was never tagged, so 0.6 carries both. Coming from 0.4 or 0.5, read all of this first.

### Breaking

- **sbx only.** The plain-Docker runtime is gone (`docker run`, host `~/.gemini` bind mounts, the
  keyring hack, `--sbx`, `sbx.enabled`). You need the Docker Sandboxes CLI `sbx` 0.50 or newer with
  its daemon running. In 0.6 Docker itself is not used at all: `sbx` builds the project image from the
  generated v3 workload kit, so there is no `docker build`, no `docker save` and no template store.
- **`update-base` is removed.** Base-image maintenance is `sbx`'s job now; `up --rebuild` rebuilds
  the project image.
- **Logins are one switch**, `auth_mode: sandbox-local | proxy-managed`. `use_native_login` is gone,
  `sbx_persistent` is now `sandbox-local`, `sbx_proxy` is now `proxy-managed`. Kits no longer guess
  the mode from whether a host secret happens to exist.
- **`agy.yaml` is flat.** The `sbx:` block, `workspace_path` and `runtime:` are gone (`runtime:`
  became `build_args`). Pre-0.5 files still load, every command prints exactly which keys changed,
  and `agy-sandbox config migrate` rewrites the file.
- **New sandboxes have new names and `agy.yaml` gets written to.** The first time a project creates
  a sandbox, agy-sandbox records a `sandbox_id` and `sandbox_version` in `agy.yaml` (only those two
  lines) and names the sandbox `agy-sandbox-<slug>-<20 hex of the id>-v<N>`. Commit the file. A
  project without an id keeps using its old `agy-sandbox-<slug>` sandbox as long as that exists.
- **Sandboxes made by 0.5 ran their sessions as root.** They still resume with `up`. A sandbox built
  by 0.6 or later runs as `agent`; to move to one, build the next version beside it (below) and copy
  what you want across with `cp`.
- **0.7: no in-place changes.** `upgrade`, `recreate` and `recreate --next` (0.6.0 and 0.6.1) are gone:
  every one of them copied the sandbox's changes into sbx's image store, doubling disk use. A change
  to `agy.yaml` other than `ports` or the host browser applies to the next sandbox you create, either
  `up --rebuild` (replaces the sandbox, contents lost) or a new version beside the old one.
- **Antigravity is a bundled kit** (`kits/agy`), no longer the remote shelajev/agy-sbx-kit. Its
  proxy-managed credentials kit declares the same single OAuth credential as upstream (`sbx secret
  set antigravity`).
- **Oh My Pi defaults to v19.2.1** (was pinned to v17.2.8); the omp kit takes a `version` argument.

### New

- 0.8.1: `disk:` in `agy.yaml` sizes the sandbox's root disk at creation (`disk: 30g`); sbx only
  takes it as an environment variable, which agy-sandbox now sets for you.
- 0.8: `ssh:` in `agy.yaml`. `ssh.server` makes the sandbox reachable over SSH on a host port, by the
  public keys in a file you own; `ssh.reach` lets it ssh into other projects' sandboxes by alias. Keys
  belong to the project identity and survive rebuilds. `ssh-key` prints the key another project's
  file takes. See [SSH](#ssh).
- `cp`: copy files between the host and the sandbox (`sbx cp`, with `:/path` meaning inside the sandbox).
- `versions` and `--version N` on `up`, `cp` and `down`.
- `ports` in `agy.yaml` and `up -p HOST:SANDBOX`, published with `sbx port publish` on every `up`.
- `--no-attach` and `--yes` on the lifecycle commands, for scripts.
- `env` and `setup_scripts` now work under sbx (they were silently ignored by the 0.4 sbx path):
  `env` goes to every session, `setup_scripts` run once at creation as the agent user.

## Prerequisites

- **Docker Sandboxes CLI** `sbx` 0.50 or newer with its daemon running (`brew install docker/tap/sbx`).
  Anything with v3 kit support (0.45+) works; 0.50 is what the live gates run against.
- **uv** for installing the CLI.
- Docker on the host is needed only if `sbx` on your machine builds local kits with the host
  engine; current releases build them in their own builder sandbox.

## Installation

```bash
uv tool install -e .
```

## Quick start

```bash
# Inspect the project read-only and write agy.yaml (falls back to an offline manifest scan)
agy-sandbox auto-init --agent claude,opencode

# Build the workload, create the sandbox and attach
agy-sandbox up

# Later: resume, publishing a port and using a Chrome on the host
agy-sandbox up -p 3000:3000 --host-browser

# Copy files in and out (":/path" is inside the sandbox)
agy-sandbox cp ./notes.md :/home/agent/notes.md
agy-sandbox cp :/home/agent/.claude ./claude-backup

# Changed kits, agents, build args or setup scripts in agy.yaml? Rebuild (contents are lost; cp out first)
agy-sandbox up --rebuild

# Stop and remove (the guardian checks for unsaved work first)
agy-sandbox down
```

## Configuration (`agy.yaml`)

```yaml
profile: default
project_name: my_app           # any name you like; it only shapes the sandbox name
sandbox_id: 3f9a2c1e8b7d4f60a1c2d3e4f5a6b7c8   # written by agy-sandbox on the first `up`; do not edit
sandbox_version: 1             # which version of the sandbox agy.yaml points at (see `versions`)
agent: claude                  # primary agent; its kit is always attached
kits:                          # agent kits and mixin kits (bundled names, local kit dirs, git+/oci/docker.io refs)
  - claude
  - opencode
  - chrome-devtools
auth_mode: sandbox-local       # or proxy-managed
clone: true                    # work on a private in-VM clone instead of a bind mount
disk: 30g                      # root disk size, fixed at creation (sbx's default, 20g, when omitted)
ports:                         # published to the host (sbx port spec)
  - "3000:3000"
host_browser:                  # optional; `up --host-browser` turns it on for one run
  enabled: false
  port: 9222
  headless: false
ssh:                           # optional; see "SSH" below
  server:                      # this sandbox is reachable over SSH...
    port: 22022                # ...on this host port (inside it listens on 2222)
    authorized_keys: ./sandbox-keys   # by the public keys in this file (ssh's format, one per line)
  reach:                       # sandboxes this one may ssh into: `ssh registry` inside
    registry: ../registry      # that project's folder; its agy.yaml says the port
kit_args:                      # optional; passed through as `--kit-arg`
  agy-credentials.auth_method: gcp
base_image: docker.io/sbx/shell-image:latest   # optional; the workload's FROM
build_args:                    # ARGs of Dockerfile.agy / the default Dockerfile
  PYTHON_VERSION: "3.12"
  NODE_VERSION: "20"
setup_scripts:                 # run once at creation, as the agent user, in a login shell, in the workspace
  - uv sync
env:                           # applied to every session
  - ENVIRONMENT=development
```

`env`, `ports`, `ssh.reach` and the SSH key files are applied on every `up`, so changing them takes
effect on the next `up`. Everything else (`agent`, `kits`, `auth_mode`, `build_args`, `setup_scripts`,
`clone`, `disk`, turning `ssh.server` on or off) is fixed when the sandbox is created and needs `up --rebuild`,
which throws the sandbox's contents away: copy out what you want to keep first with `cp`.

`disk` sizes the sandbox's root disk, where the agent's home, caches and builds live. sbx has no flag
or setting for it: it reads `DOCKER_SANDBOXES_ROOT_SIZE` from the environment of `sbx create`, so
agy-sandbox sets that variable from `disk` when it creates the sandbox (the echoed command shows it).
Whole gigabytes or megabytes (`30g`, `512m`); a disk is never resized once the sandbox exists.

Files from 0.5 need no changes. Pre-0.5 files (with an `sbx:` block, `use_native_login`,
`workspace_path`, `sbx_persistent`/`sbx_proxy`) still load; every command prints what changed and
`agy-sandbox config migrate` rewrites them.

### Which sandbox is mine

`agy.yaml` is the only record of which sandbox a project means. The first time a sandbox has to be
created, agy-sandbox writes a random `sandbox_id` (a UUID) and `sandbox_version: 1` into the file,
touching nothing else in it. The sandbox is then named
`agy-sandbox-<project slug>-<first 20 hex of the id>-v<version>`: the slug is there so `sbx ls` reads
well, the id is what makes the name unique (two projects can never share a sandbox, whatever they are
called), and the version lets more than one sandbox of a project exist side by side. Commit the file
and the same sandbox name follows the project to every machine.

A project whose file has no `sandbox_id` keeps using its pre-identity sandbox, `agy-sandbox-<slug>`,
for as long as that exists (every sandbox made by 0.5 or an earlier 0.6); it gets an identity the
first time a sandbox has to be created. `agy-sandbox versions` lists every version that exists and
which one the file points at; `--version N` on `up`, `cp` and `down` acts on another existing version
(a version that does not exist is simply not found, nothing creates one by number).

**Rebuilding without losing the old sandbox.** Raise `sandbox_version` in `agy.yaml` by one and run
`up`: the new version is created from scratch beside the old one, which stays exactly as it was. Copy
what you need across with `cp` (`--version N` picks the old one as the source), check the new one, and
remove the old one with `down --version N` when you are done. If the new one is wrong, set the number
back and you are in the old sandbox again. Nothing is snapshotted or copied by the tool.

## How a sandbox is composed

```
agy.yaml ──> ~/.agy-sandbox/kits/<sandbox>/workload/      the generated v3 workload kit
             (workload.yaml + workload.dockerfile)        FROM base_image + your Dockerfile.agy
         ──> sbx create --name <sandbox> [--clone] (-e ..)* (-p ..)* (--kit <mixin>)* <workload> <workspace>
```

The mixins, in order: the primary agent's kit, every kit in `kits`, each followed by its
`<kit>-credentials` kit when `auth_mode` is `proxy-managed`, then `chrome-host` when the host browser
is on, then `ssh-server` when `ssh.server` is set. Nothing about a sandbox is kept on the host except
its SSH keys (`~/.agy-sandbox/ssh/<sandbox_id>/`), which belong to the project identity, not the sandbox.

## Login modes

**`sandbox-local`** (default). You log in inside the sandbox (`agy`, `claude /login`, `codex`,
`opencode auth login`), exactly as on a normal machine. No kit declares a credential, so nothing is
intercepted and no `*_API_KEY` placeholder exists. GCP / Gemini Enterprise logins for Antigravity
work because the kit's network policy includes the license and Vertex hosts.

**`proxy-managed`**. Credentials live on the host in `sbx secret`; the sandbox only ever sees a
placeholder that the `sbx` proxy swaps for the real value on outbound requests. The wrapper attaches
the bundled `<agent>-credentials` kit next to each agent kit; they are declaration-only and vendored
from Docker's own kits. `up` tells you which secrets are missing:

```bash
sbx secret set anthropic --sandbox agy-sandbox-my-app
sbx secret set antigravity --sandbox agy-sandbox-my-app   # Antigravity's Google OAuth session
```

`sbx` allows one owner per credential service in a sandbox, so two agents that both own a provider
(Claude Code and OpenCode both own `anthropic`) cannot share a proxy-managed sandbox; `agy-sandbox`
says so before creating anything. Use `sandbox-local` for that combination.

## CLI reference

- `agy-sandbox init [--agent a,b] [--clone] [--auth MODE] [--dockerfile] [--with-kit KIT]`
  Writes a template `agy.yaml`. The first agent is primary; all listed agents are added as kits.
- `agy-sandbox auto-init [--analyzer AGENT] [same options as init]`
  Runs a host agent in read-only mode to infer `build_args`, `setup_scripts`, `env` and kits, falling
  back to an offline manifest scanner. Flags you pass win over what the analyzer inferred.
- `agy-sandbox up [--rebuild] [--version N] [--host-browser] [-p HOST:SANDBOX] [--no-attach] [-y]`
  Writes the workload kit, creates the sandbox (sbx builds the image) or resumes it, and attaches.
  `--rebuild` removes the sandbox and creates it again from `agy.yaml`; its contents are lost. A project
  creating its first sandbox is given a `sandbox_id` in `agy.yaml`.
- `agy-sandbox cp [--version N] [-L] SRC DST`
  `sbx cp` with this project's sandbox filled in: an argument starting with `:` is an absolute path
  inside the sandbox, anything else is a host path. One side must be inside, the other outside. A
  stopped sandbox is started for the copy; `-L` follows symbolic links in SRC.
- `agy-sandbox ssh-key [--host]`
  Prints this project's SSH client public key, the line another project's `authorized_keys` file
  takes; `--host` prints the sandbox's host public key instead. Needs a `sandbox_id` (one `up`).
- `agy-sandbox versions`
  Lists this project's sandbox versions, which one `agy.yaml` points at, and a pre-identity sandbox
  if one is still around.
- `agy-sandbox down [--version N] [-y]`
  Removes the sandbox after the guardian check, and stops a host browser it started.

`--no-attach` does the work and returns instead of opening the session; `-y` answers the guardian's
prompt. Both exist for scripts such as `scripts/live-check.sh`.
- `agy-sandbox agents list` / `agy-sandbox kits list`
- `agy-sandbox agents add NAME` / `agy-sandbox kits add NAME`
  The same operation: an agent is a kit named after it. Adding `shell` only sets the primary agent.
- `agy-sandbox config migrate`
  Rewrites a pre-0.5 `agy.yaml` in the current layout.

## Agent harnesses

| Identifier    | Display name            | Kit (overlay)                                      | Credentials kit (proxy-managed) |
| :------------ | :---------------------- | :------------------------------------------------- | :------------------------------ |
| `agy`         | Google Antigravity      | `agy` on `docker.io/sbx/antigravity-mixin`         | `agy-credentials`: `google`, `antigravity` (OAuth) |
| `claude`      | Anthropic Claude Code   | `claude` on `docker.io/sbx/claude-mixin`           | `claude-credentials`: `anthropic` (API key or OAuth) |
| `codex`       | OpenAI Codex CLI        | `codex` on `docker.io/sbx/codex-mixin`             | `codex-credentials`: `openai` (API key or OAuth) |
| `opencode`    | OpenCode CLI            | `opencode` on `docker.io/sbx/opencode-mixin`       | `opencode-credentials`: `anthropic`, `openai`, `google`, `groq`, `openrouter`, `xai`, `github` |
| `omp`         | Oh My Pi Harness        | `omp` (own overlay)                                | none |
| `prime-agent` | Prime Agent (RLM)       | `prime-agent` (own overlay)                        | none |
| `shell`       | Interactive Shell       | none                                               | none |

Agent kits never declare credentials themselves. Claude Code is installed by Anthropic's native
installer as the `agent` user, so `claude update` and auto-updates work inside the sandbox; codex,
opencode and agy are copied out of Docker's published mixin images at build time, so they track
Docker's releases without a build pipeline here. Pin Claude Code with `--kit-arg claude.version=x.y.z`
(sbx) or the kit's `version` argument.

## Bundled mixin kits

- **`chrome-devtools`**: headless Chromium plus the `chrome-devtools-mcp` server for browser automation.
- **`chrome-host`**: added by `up --host-browser`; relays `127.0.0.1:9222` in the sandbox to a Chrome on the host.
- **`ssh-server`**: added by `ssh.server`; runs an SSH server as the agent user on every start.
- **`mojo-stdlib`**: Bazelisk and LLVM `lit` for `modularml/mojo` standard library work.
- The agent kits above, and their `*-credentials` kits (attached by the tool, not listed by `kits list`).

Any other v3 kit works too: a local kit directory, `git+https://...#dir=...`, or an image reference
such as `docker.io/sbx/playwright:latest` in `kits:`.

### Host browser

`agy-sandbox up --host-browser` starts Chrome on the host (or reuses one listening on the port) with
a dedicated profile under `~/.agy-sandbox/host-browser/<sandbox>/` and attaches the `chrome-host`
kit, so every harness reaches it at the same `127.0.0.1:9222` address as the in-sandbox Chromium.
Requires the `chrome-devtools` kit, so it has to be in `agy.yaml` when the sandbox is created.

### SSH

A sandbox has no address of its own: the only ways in are the ports it publishes, and the only way
out is the sandbox proxy, which names the host machine `localhost`. `ssh:` in `agy.yaml` builds SSH
on exactly that, nothing else.

**Being reachable (`ssh.server`).** The sandbox gets the `ssh-server` kit (an SSH server run as
`agent` on every start, inside on port 2222) and `openssh-server` in its image, and `port` is
published like any port. Who may log in is `authorized_keys`: a file in your project, ssh's own
format, one public key per line; it is copied into the sandbox on every `up`, so editing it and
running `up` is how you add or remove a key. From the host: `ssh -p 22022 agent@localhost`.

**Reaching others (`ssh.reach`).** Each alias names another project's folder; its `agy.yaml` says
which host port its sandbox listens on, and its identity says which host key to expect. On every
`up` the sandbox gets an ssh config entry per alias (host, port, user, the proxy hop), that
project's host key in `known_hosts`, and a network rule allowing that one host port. Inside the
sandbox, `ssh registry` logs in, and port forwards work. To be let in, the other project's
`authorized_keys` file needs this project's client key: `agy-sandbox ssh-key` prints it.

**Keys.** Both key pairs are made by `ssh-keygen` on the host the first time they are needed and
kept under `~/.agy-sandbox/ssh/<sandbox_id>/`: the host key (so a rebuilt sandbox, or its next
version, is the same machine to every client) and the client key. Nothing is generated inside a
sandbox except a stand-in host key for the seconds between creation and the first `up` writing the
real one. Turning `ssh.server` on or off is a kit change (`up --rebuild`); everything else about
SSH is applied on every `up`.

## Copying files in and out

```bash
agy-sandbox cp ./notes.md :/home/agent/notes.md      # host -> sandbox
agy-sandbox cp :/home/agent/.claude ./claude-backup   # sandbox -> host
```

This is `sbx cp` with the sandbox name filled in. Paths inside the sandbox are absolute, a
directory lands inside the destination when that already exists, and a stopped sandbox is started
for the copy. There is no sandbox-to-sandbox copy: go through the host.

## Code Guardian

Before `up --rebuild` or `down`, one `sbx exec` inside the sandbox reports login/session
files for every agent, and for clone-mode sandboxes any uncommitted files, unpushed commits and
sandbox-only branches. You are asked to confirm before anything is destroyed.

## Development

```bash
uv sync --group dev
.venv/bin/ruff check src tests
.venv/bin/python -m unittest discover -s tests -t .   # sbx and docker are mocked
scripts/validate-kits.sh                               # builds every kit descriptor through the v3 frontend (needs Docker)
scripts/live-check.sh                                  # live gates on a throwaway sandbox (needs sbx >= 0.50)
```

Host-side state lives under `~/.agy-sandbox` (`AGY_SANDBOX_STATE_DIR` overrides it): the generated
kit directories sbx builds from and host-browser profiles. Which sandbox a project means is in
`agy.yaml`.

## License

MIT License - see [LICENSE](LICENSE) for details.
