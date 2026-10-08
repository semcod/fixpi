#!/bin/sh
# Native first boot installation from a verified, offline bundle on the Pi.
set -eu
bundle_dir=${1:-/opt/fixpi/bundle}
case "$bundle_dir" in /*) ;; *) echo 'Use an absolute bundle path.' >&2; exit 1;; esac
test -f "$bundle_dir/SHA256SUMS"
cd "$bundle_dir"
sha256sum --check --strict SHA256SUMS
sh "$bundle_dir/install-local.sh" "$bundle_dir" "${FIXPI_LOCAL_USER:-}"
/opt/fixpi/venv/bin/python - <<'PY'
import httpx
with httpx.Client(transport=httpx.HTTPTransport(uds='/run/fixpi/fixpi.sock'),
                  base_url='http://fixpi', timeout=30, trust_env=False) as client:
    result = client.get('/healthz')
    result.raise_for_status()
    assert result.json()['service'] == 'fixpi'
PY
install -d -o root -g root -m 0700 /var/lib/fixpi
/opt/fixpi/venv/bin/fixpi network diagnose > /var/lib/fixpi/first-boot-diagnosis.json
date -u +%FT%TZ > /opt/fixpi/install-complete
