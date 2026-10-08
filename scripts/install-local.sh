#!/bin/sh
# Install a built release on the RPi host. Never run from a C2004 container.
set -eu
if [ "$(id -u)" != 0 ]; then
    echo 'Run as root on the Raspberry Pi host.' >&2; exit 1
fi
bundle_dir=${1:?Usage: install-local.sh BUNDLE_DIRECTORY [LOCAL_USER]}
case "$bundle_dir" in /*) ;; *) echo 'Use an absolute bundle path.' >&2; exit 1;; esac
local_user=${2:-}
if [ -n "$local_user" ]; then
    case "$local_user" in *[!a-zA-Z0-9_-]*) echo 'Invalid local username' >&2; exit 1;; esac
    id "$local_user" >/dev/null
fi
test -f "$bundle_dir/systemd/fixpi.service"
test -f "$bundle_dir/systemd/fixpi.socket"
test -d "$bundle_dir/wheelhouse"
grep -q 'Raspberry Pi' /proc/device-tree/model
command -v nmcli >/dev/null
command -v busctl >/dev/null
for binary in fixpi fixpi-mcp; do
    if [ -e "/usr/local/bin/$binary" ] || [ -L "/usr/local/bin/$binary" ]; then
        if [ "$(readlink "/usr/local/bin/$binary" || true)" != "/opt/fixpi/venv/bin/$binary" ]; then
            echo "Existing /usr/local/bin/$binary belongs to another installation; preserve it." >&2
            exit 1
        fi
    fi
done
getent group fixpi >/dev/null || groupadd --system fixpi
install -d -o root -g root -m 0755 /opt/fixpi
python3 -m venv /opt/fixpi/venv
/opt/fixpi/venv/bin/python -m pip install --force-reinstall --no-index --find-links="$bundle_dir/wheelhouse" semcod-fixpi
install -o root -g root -m 0644 "$bundle_dir/systemd/fixpi.service" /etc/systemd/system/fixpi.service
install -o root -g root -m 0644 "$bundle_dir/systemd/fixpi.socket" /etc/systemd/system/fixpi.socket
if [ -n "$local_user" ]; then usermod -a -G fixpi "$local_user"; fi
systemctl daemon-reload
systemctl enable --now fixpi.socket
ln -sfn /opt/fixpi/venv/bin/fixpi /usr/local/bin/fixpi
ln -sfn /opt/fixpi/venv/bin/fixpi-mcp /usr/local/bin/fixpi-mcp
echo 'FixPi installed. Add the C2004 compose.fixpi.yml overlay and reopen the local session for group membership.'
