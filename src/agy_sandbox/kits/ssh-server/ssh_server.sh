#!/bin/sh
# The sandbox's SSH server, run as the agent user by the ssh-server kit on every start:
#   sh ssh_server.sh [PORT]
# Everything it owns is under ~/.ssh/agy-sshd: the host key, its config, its pid. The host
# key is the project's, written there by agy-sandbox on every `up` (ssh.py); until the
# first `up` has done that (a sandbox that was just created), a stand-in key is made so the
# server runs, and `kill -HUP` makes it re-read the key and config once they are written.
# Who may log in is ~/.ssh/authorized_keys, also agy-sandbox's to write. It listens on
# every address: traffic from a published port never arrives on loopback.
set -eu
port="${1:-2222}"
ssh_dir="$HOME/.ssh"
dir="$ssh_dir/agy-sshd"
mkdir -p "$ssh_dir" "$dir"
chmod 700 "$ssh_dir" "$dir"
[ -f "$dir/host_key" ] || ssh-keygen -q -t ed25519 -N "" -C "stand-in until agy-sandbox up" -f "$dir/host_key"
[ -f "$ssh_dir/authorized_keys" ] || { : > "$ssh_dir/authorized_keys"; chmod 600 "$ssh_dir/authorized_keys"; }
cat > "$dir/sshd_config" <<EOF
Port $port
ListenAddress 0.0.0.0
HostKey $dir/host_key
PidFile $dir/pid
AuthorizedKeysFile $ssh_dir/authorized_keys
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
# (Debian's sshd wants its privilege-separation directory to exist even when it does not run as root.)
[ -d /run/sshd ] || sudo -n mkdir -p /run/sshd 2>/dev/null || true
exec /usr/sbin/sshd -D -e -f "$dir/sshd_config"
