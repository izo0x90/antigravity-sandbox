#!/usr/bin/env bash
# Live gates for agy-sandbox 0.6 (docs/plans/0.6-native-v3.md §11). Runs against a
# real sbx daemon using ONLY a throwaway project and a sandbox named
# agy-sandbox-probe-<pid>. It never touches any other sandbox. Needs sbx >= 0.50.
#
# Every step is an assertion: the first failure stops the script with a non-zero
# exit, and the EXIT trap removes the probe sandbox and the scratch directory
# either way.
#
# Usage: scripts/live-check.sh                      (repo root, CLI installed in .venv)
#        KEEP_PROBE=1 scripts/live-check.sh         keep the probe sandbox when a step fails
set -euo pipefail
cd "$(dirname "$0")/.."
AGY="$PWD/.venv/bin/agy-sandbox"
PROBE="probe-$$"
NAME="agy-sandbox-$PROBE"      # the prefix; the created sandbox is agy-sandbox-<probe>-<20 hex of its id>-v1 (set after up)
WORK=$(mktemp -d)
export AGY_SANDBOX_STATE_DIR="$WORK/state"
STATUS=1

cleanup() {
  echo; echo "== cleanup"
  if [ "${KEEP_PROBE:-}" = 1 ] && [ "$STATUS" -ne 0 ]; then
    echo "KEEP_PROBE=1: leaving $NAME and $WORK for inspection (remove with: sbx rm -f $NAME; rm -rf $WORK)"
    return
  fi
  for probe in $(sbx ls 2>/dev/null | awk -v p="$NAME" 'index($1, p) == 1 {print $1}'); do sbx rm -f "$probe" >/dev/null 2>&1 || true; done
  rm -rf "$WORK"
  if sbx ls 2>/dev/null | grep -c "$NAME" >/dev/null; then echo "!! probe sandbox still present: sbx ls | grep $NAME"; else echo "probe sandbox gone"; fi
  if [ "$STATUS" -eq 0 ]; then echo "LIVE CHECK PASSED"; else echo "LIVE CHECK FAILED (see the last step above)"; fi
}
trap cleanup EXIT

step()   { printf '\n== %s\n' "$*"; }
fail()   { echo "!! $*" >&2; exit 1; }
inside() { sbx exec "$NAME" sh -c "$1"; }
# assert_inside DESCRIPTION SCRIPT: the script must exit 0 inside the sandbox
assert_inside() {
  echo "-- $1"
  if ! inside "$2"; then
    echo "-- diagnostics:"
    inside 'echo "user=$(id -un) home=$HOME pwd=$PWD"; echo "PATH=$PATH"; for d in /usr/local/bin /home/agent/.local/bin; do echo "## $d"; ls -la "$d" 2>&1 | head -20; done; ls -la /home/agent 2>&1 | head -30' || true
    fail "$1"
  fi
}
# agy ARGS...: the CLI on the scratch project, without attaching; the terminal (if any)
# stays connected so sbx's own prompts reach the person running this.
agy() { (cd "$WORK/proj" && "$AGY" "$@" --no-attach) || fail "agy-sandbox $* exited non-zero"; }
SSH_PORT=28999   # the probe's SSH server on the host (well above anything a project uses)
# write_config "KITS" AUTH_MODE: the scratch project's agy.yaml (with an SSH server, let in by one key made here)
write_config() {
  cat > "$WORK/proj/agy.yaml" <<EOF
profile: default
project_name: $PROBE
agent: claude
kits: [$1]
auth_mode: $2
clone: true
build_args: {PYTHON_VERSION: "3.12"}
setup_scripts: ["echo setup-ran > /home/agent/setup-marker", "id -un > /home/agent/setup-user"]
env: [PROBE_ENV=1]
ssh:
  server: {port: $SSH_PORT, authorized_keys: ./probe-keys}
EOF
  [ -f "$WORK/probe_key" ] || ssh-keygen -q -t ed25519 -N "" -C probe -f "$WORK/probe_key"
  cp "$WORK/probe_key.pub" "$WORK/proj/probe-keys"
}

step "0. sbx version, login and builder"
sbx version
sbx ls >/dev/null || fail "sbx is not signed in; run: sbx login"
sbx kit builder status || true

step "1. scratch project: claude + chrome-devtools, PYTHON_VERSION, one setup script"
mkdir -p "$WORK/proj"
(cd "$WORK/proj" && git init -q && echo hello > README.md && git add . && git -c user.name=p -c user.email=p@x commit -qm init)
write_config "claude, chrome-devtools" sandbox-local

step "2. up: sbx builds the workload (gate 1), hooks run as agent, no proxy placeholders"
agy up
listed() { sbx ls | grep -c "$1" >/dev/null; }   # grep -c reads to EOF, so pipefail stays honest
# The first up gave the project an id; the sandbox's full name is agy.yaml's to say.
NAME="$(cd "$WORK/proj" && "$AGY" versions | awk '/<- agy.yaml/ {print $2}')"
[ -n "$NAME" ] || fail "no sandbox listed by 'versions' after up"
listed "$NAME" || fail "sandbox $NAME not listed after up"
assert_inside "session user is agent"            '[ "$(id -un)" = agent ] && [ "$HOME" = /home/agent ]'
assert_inside "setup script ran, as agent"       '[ "$(cat /home/agent/setup-marker)" = setup-ran ] && [ "$(cat /home/agent/setup-user)" = agent ]'
assert_inside "python from the workload build"   'python --version'
assert_inside "claude is the agent's native install" '[ "$(command -v claude)" = /home/agent/.local/bin/claude ] && [ -L /home/agent/.local/bin/claude ] && readlink -f /home/agent/.local/bin/claude | grep -q ^/home/agent/.local/share/claude/versions/ && [ "$(stat -c %U /home/agent/.local/bin/claude)" = agent ] && claude --version'
assert_inside "no API key placeholders"          '! env | grep -qE "_API_KEY="'
assert_inside "marker for the cp gate"           'echo rootfs-marker > /home/agent/rootfs-marker'

step "3. cp: out of the sandbox and back in"
echo host-marker > "$WORK/host-marker"
(cd "$WORK/proj" && "$AGY" cp "$WORK/host-marker" :/home/agent/host-marker) || fail "cp into the sandbox failed"
assert_inside "file copied in"                   '[ "$(cat /home/agent/host-marker)" = host-marker ]'
(cd "$WORK/proj" && "$AGY" cp :/home/agent/rootfs-marker "$WORK/") || fail "cp out of the sandbox failed"
[ "$(cat "$WORK/rootfs-marker")" = rootfs-marker ] || fail "file copied out does not match"

step "3b. ssh: the host reaches the sandbox on its published port, as agent, by the key in authorized_keys"
assert_inside "ssh server runs as agent"           'pgrep -u agent -f "sshd -D" >/dev/null'
assert_inside "the project's host key is in place" '[ -s /home/agent/.ssh/agy-sshd/host_key ] && grep -q agy-sandbox /home/agent/.ssh/agy-sshd/host_key.pub'
SSH_OPTS=(-p "$SSH_PORT" -i "$WORK/probe_key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=10 -o UserKnownHostsFile="$WORK/known_hosts" -o StrictHostKeyChecking=no)
[ "$(ssh "${SSH_OPTS[@]}" agent@localhost id -un)" = agent ] || fail "ssh into the sandbox as agent failed"
HOST_KEY="$(cd "$WORK/proj" && "$AGY" ssh-key --host | awk '{print $1" "$2}')"
grep -q "$HOST_KEY" "$WORK/known_hosts" || fail "the sandbox did not present the project's host key (ssh-key --host)"
(cd "$WORK/proj" && "$AGY" ssh-key | grep -q '^ssh-ed25519 ') || fail "ssh-key did not print a client key"

step "4. down removes the sandbox"
(cd "$WORK/proj" && "$AGY" down -y) || fail "down exited non-zero"
if listed "$NAME"; then fail "sandbox still present after down"; fi
STATUS=0
echo; echo "all live gates passed"
