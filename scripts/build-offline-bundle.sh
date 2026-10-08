#!/bin/sh
# Build without altering the system Python. Supply a destination outside Git.
set -eu
bundle_dir=${1:?Usage: build-offline-bundle.sh ABSOLUTE_DEST [TARGET_PYTHON_VERSION]}
target_python=${2:-313}
case "$bundle_dir" in /*) ;; *) echo 'Use an absolute bundle path.' >&2; exit 1;; esac
mkdir -p "$bundle_dir/wheelhouse" "$bundle_dir/systemd"
python3 -m pip wheel --no-deps --wheel-dir "$bundle_dir/wheelhouse" .
python3 -m pip download --only-binary=:all: --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --implementation cp --python-version "$target_python" --dest "$bundle_dir/wheelhouse" "$bundle_dir"/wheelhouse/semcod_fixpi-*.whl
cp systemd/fixpi.service systemd/fixpi.socket systemd/fixpi-bootstrap.service "$bundle_dir/systemd/"
install -m 0755 scripts/install-local.sh "$bundle_dir/install-local.sh"
install -m 0755 scripts/bootstrap-local.sh "$bundle_dir/bootstrap-local.sh"
(cd "$bundle_dir" && find wheelhouse systemd -type f -print | sort | xargs sha256sum; cd "$bundle_dir" && sha256sum install-local.sh bootstrap-local.sh) > "$bundle_dir/SHA256SUMS"
echo "Offline Raspberry Pi bundle prepared: $bundle_dir"
