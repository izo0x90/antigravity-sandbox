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
- **Upgrade without losing anything**: `upgrade` adds kits, env and ports to a running sandbox in
  place; `recreate` rebuilds it from a snapshot of itself for the changes `sbx` cannot apply in place.
- **Ports, host browser, guardian**: publish sandbox ports, let agents drive a Chrome on your
  machine, and get warned before destroying a sandbox with unsaved work or live logins.

## What changed since 0.4

0.5 was never tagged, so the 0.6 release carries both. Coming from 0.4 or 0.5, read this first.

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
- **Sandboxes made by 0.5 ran their sessions as root.** They still resume with `up`, but `upgrade`
  refuses them (no build record). `recreate --next` builds a copy beside them on the agent user, see
  [Upgrading](#upgrading-a-sandbox-without-losing-its-contents); the original stays until you remove it.
- **Antigravity is a bundled kit** (`kits/agy`), no longer the remote shelajev/agy-sbx-kit. Its
  proxy-managed credentials kit declares the same single OAuth credential as upstream (`sbx secret
  set antigravity`).
- **Oh My Pi defaults to v19.2.1** (was pinned to v17.2.8); the omp kit takes a `version` argument.

### New

- `upgrade`: apply agy.yaml additions (kits, env, ports, host browser) to a running sandbox in place.
- `recreate`: rebuild from a snapshot of the sandbox's own filesystem for the changes `sbx` cannot
  apply in place; `recreate --next` builds the next version beside the current one and points
  `agy.yaml` at it, converting a root-session sandbox to the agent user along the way.
- `versions` and `--version N` on `up`, `upgrade`, `recreate` and `down`.
- `ports` in `agy.yaml` and `up -p HOST:SANDBOX`, published with `sbx port publish` on every `up`.
- `--no-attach` and `--yes` on the lifecycle commands, for scripts.
- `env` and `setup_scripts` now work under sbx (they were silently ignored by the 0.4 sbx path):
  `env` goes to every session, `setup_scripts` run once at creation as the agent user.
- The build record (what a sandbox was built with) lives inside the sandbox at
  `/etc/agy-sandbox/plan.json`; nothing about a sandbox is kept on the host.

## Prerequisites

- **Docker Sandboxes CLI** `sbx` 0.50 or newer with its daemon running (`brew install docker/tap/sbx`).
  `upgrade` needs 0.48 or newer; everything else works on any `sbx` with v3 kit support (0.45+).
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

# Added a kit or an agent to agy.yaml? Apply it without touching what is inside
agy-sandbox upgrade

# Stop and remove (the guardian checks for unsaved work first)
agy-sandbox down
```

## Configuration (`agy.yaml`)

```yaml
profile: default
project_name: my_app           # any name you like; it only shapes the sandbox name
sandbox_id: 3f9a2c1e8b7d4f60a1c2d3e4f5a6b7c8   # written by agy-sandbox on the first `up`; do not edit
sandbox_version: 1             # bumped by `recreate --next`; which version of the sandbox agy.yaml points at
agent: claude                  # primary agent; its kit is always attached
kits:                          # agent kits and mixin kits (bundled names, local kit dirs, git+/oci/docker.io refs)
  - claude
  - opencode
  - chrome-devtools
auth_mode: sandbox-local       # or proxy-managed
clone: true                    # work on a private in-VM clone instead of a bind mount
ports:                         # published to the host (sbx port spec)
  - "3000:3000"
host_browser:                  # optional; `up --host-browser` turns it on for one run
  enabled: false
  port: 9222
  headless: false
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

`env` is passed to every session, so changing it takes effect on the next `up`. `build_args` and
`setup_scripts` are part of the generated workload kit, so changing them needs `up --rebuild` (or
`recreate`, which keeps the sandbox's contents but not a new image).

Files from 0.5 need no changes. Pre-0.5 files (with an `sbx:` block, `use_native_login`,
`workspace_path`, `sbx_persistent`/`sbx_proxy`) still load; every command prints what changed and
`agy-sandbox config migrate` rewrites them.

### Which sandbox is mine

`agy.yaml` is the only record of which sandbox a project means. The first time a sandbox has to be
created, agy-sandbox writes a random `sandbox_id` (a UUID) and `sandbox_version: 1` into the file,
touching nothing else in it. The sandbox is then named
`agy-sandbox-<project slug>-<first 20 hex of the id>-v<version>`: the slug is there so `sbx ls` reads
well, the id is what makes the name unique (two projects can never share a sandbox, whatever they are
called), and the version is bumped by `recreate --next`. Commit the file and the same sandbox name
follows the project to every machine.

A project whose file has no `sandbox_id` keeps using its pre-identity sandbox, `agy-sandbox-<slug>`,
for as long as that exists (every sandbox made by 0.5 or an earlier 0.6). `recreate --next` is how it
gets an identity: the copy it builds is version 2, and the old sandbox stays until you remove it.
`agy-sandbox versions` lists every version that exists and which one the file points at; `--version N`
on `up`, `upgrade`, `recreate` and `down` acts on another existing version (a version that does not
exist is simply not found, nothing creates one by number).

## How a sandbox is composed

```
agy.yaml ──> ~/.agy-sandbox/kits/<sandbox>/workload/      the generated v3 workload kit
             (workload.yaml + workload.dockerfile)        FROM base_image + your Dockerfile.agy
         ──> sbx create --name <sandbox> [--clone] (-e ..)* (-p ..)* (--kit <mixin>)* <workload> <workspace>
         ──> /etc/agy-sandbox/plan.json  (inside the sandbox)   what the sandbox was built with
```

The mixins, in order: the primary agent's kit, every kit in `kits`, each followed by its
`<kit>-credentials` kit when `auth_mode` is `proxy-managed`, then `chrome-host` when the host browser
is on. The build record is written into the sandbox itself, so it is exactly as durable as the
sandbox and travels with every snapshot of it; later runs read it to know what changed (see
Upgrading). Nothing about a sandbox is kept on the host.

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
  On resume it reports how `agy.yaml` differs from the sandbox and which command applies it. A project
  creating its first sandbox is given a `sandbox_id` in `agy.yaml`.
- `agy-sandbox upgrade [--version N] [--host-browser] [-p HOST:SANDBOX] [--no-attach]`
  Applies additions in place: new kits or agents (`sbx kit add`, binaries included), env, ports, the
  host browser. Refuses anything else and names the command to use.
- `agy-sandbox recreate [--next] [--version N] [--host-browser] [-p HOST:SANDBOX] [--no-attach] [-y]`
  Rebuilds the sandbox from a snapshot of its own filesystem, carrying kit volumes and the clone
  workspace across, for removed kits, changed kit arguments and a changed login mode.
  With `--next` it builds the next version of the sandbox beside this one, leaves the current one
  untouched, and points `agy.yaml` at the new one once all the data is in, so you can check the copy
  and remove the old one (`sbx rm`) when satisfied. A sandbox built by agy-sandbox 0.5 ran its
  sessions as root; the copy is converted to the agent user and the old root home is moved into
  `/home/agent`. Afterwards a full file-by-file comparison of the two sandboxes is written to
  `~/.agy-sandbox/recreate-<name>-<timestamp>.txt` and summarised, so you can confirm nothing was
  lost before you delete the original. The snapshot template the new sandbox was built from is
  kept: `sbx` needs it to add kits to that sandbox later.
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
- **`mojo-stdlib`**: Bazelisk and LLVM `lit` for `modularml/mojo` standard library work.
- The agent kits above, and their `*-credentials` kits (attached by the tool, not listed by `kits list`).

Any other v3 kit works too: a local kit directory, `git+https://...#dir=...`, or an image reference
such as `docker.io/sbx/playwright:latest` in `kits:`.

### Host browser

`agy-sandbox up --host-browser` starts Chrome on the host (or reuses one listening on the port) with
a dedicated profile under `~/.agy-sandbox/host-browser/<sandbox>/` and attaches the `chrome-host`
kit, so every harness reaches it at the same `127.0.0.1:9222` address as the in-sandbox Chromium.
Requires the `chrome-devtools` kit. On an existing sandbox, `agy-sandbox upgrade --host-browser` adds it.

## Upgrading a sandbox without losing its contents

A long-running sandbox accumulates state that is not in any config: packages the agent installed,
tools it built, dotfiles it wrote. `up --rebuild` throws all of that away. The two commands below do not.

| Change in `agy.yaml` | Command | How |
| :-- | :-- | :-- |
| kit or agent added, `env`, `ports`, host browser turned on | `upgrade` | `sbx kit add` on the running sandbox; env on the session; `sbx port publish` |
| kit removed, kit argument changed, `auth_mode` changed, host browser turned off | `recreate` | snapshot the filesystem (`sbx template save`), copy kit volumes and the clone workspace out, remove, create from the snapshot, copy back |
| `Dockerfile.agy`, `build_args`, `setup_scripts`, `clone` | `up --rebuild` | a new image cannot be merged into an existing filesystem |

`recreate` keeps the snapshot as `<sandbox>:recreate-<timestamp>` until the next recreate, and prints
the exact `sbx create` command to restore from it if anything fails half way.

### Where snapshots live and how they go away

Snapshots are template images in `sbx`'s own image store (on macOS under
`~/Library/Application Support/com.docker.sandboxes`), not in Docker Desktop. `sbx template ls` lists
them. A sandbox built from a snapshot needs that snapshot for as long as it exists: `sbx` rebuilds the
sandbox's image from it every time a kit is added, so agy-sandbox never removes a snapshot a sandbox
still stands on. `agy-sandbox down` removes the sandbox's own templates together with the sandbox (its
0.5 build image and its recreate snapshots). A pre-identity sandbox you retire by hand leaves its
`agy-sandbox-<slug>:latest` image behind; `sbx template rm -f <name:tag>` removes it.

**Disk cost.** A sandbox's image is small; what grows is everything the agent changes inside it
(builds, caches, installed tools). A snapshot freezes those changes into an image layer, so each
`recreate` or `recreate --next` adds roughly that much to the image store, and the recreated sandbox
keeps that layer for as long as it exists. Converting a root-session sandbox moves its whole home,
which writes those files once more into the new sandbox. Budget for about two extra copies of the
old sandbox's changes while both sandboxes exist, one after the old one is removed.

Sandboxes created by agy-sandbox 0.5 keep running and `up` resumes them, but they have no saved plan,
so `upgrade` refuses them. They also ran their sessions as root. To move one to 0.6 on the agent user
without losing its contents, use `recreate --next`: it builds the upgraded sandbox beside the old one
(as version 2, under a fresh `sandbox_id`), converts the user, migrates the old root home, verifies
the result and points `agy.yaml` at the copy, so you keep the original until you have checked it.
`recreate` without `--next` refuses a sandbox whose sessions start as root (it would replace the
sandbox in place and strand the root home) and points at `--next`.

## Code Guardian

Before `up --rebuild`, `recreate` or `down`, one `sbx exec` inside the sandbox reports login/session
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
kit directories sbx builds from, host-browser profiles, and recreate staging and reports. Which
sandbox a project means is in `agy.yaml`; what a sandbox was built with is inside the sandbox.

## License

MIT License - see [LICENSE](LICENSE) for details.
