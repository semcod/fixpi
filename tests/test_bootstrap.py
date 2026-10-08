"""Execute the shell bootstrap without root privileges or host mutations."""
import hashlib
import os
from pathlib import Path
import subprocess
import pytest


@pytest.mark.parametrize("tampered", [False, True])
def test_bootstrap_verifies_offline_bundle_before_native_install(tmp_path, tampered):
    bundle = tmp_path / "offline bundle"
    bundle.mkdir()
    receipt = tmp_path / "installer-called"
    installer = bundle / "install-local.sh"
    # A deliberate installer failure ends execution before any daemon, /opt,
    # group, service or network action. The real bootstrap is unmodified.
    installer.write_text('#!/bin/sh\nset -eu\nprintf "%s\\n" "$1" "$2" > "$FIXPI_TEST_RECEIPT"\nexit 23\n')
    installer.chmod(0o644)  # Copying through another filesystem may lose +x.
    wheel = bundle / "fixture.whl"
    wheel.write_bytes(b"offline test artifact")
    (bundle / "SHA256SUMS").write_text("".join(
        hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.name + "\n"
        for f in [installer, wheel]))
    if tampered:
        wheel.write_bytes(b"changed after manifest")
    env = dict(os.environ, FIXPI_TEST_RECEIPT=str(receipt), FIXPI_LOCAL_USER="pi")
    result = subprocess.run(["sh", str(Path(__file__).parents[1] / "scripts/bootstrap-local.sh"),
                             str(bundle)], env=env, capture_output=True, text=True, timeout=10)
    if tampered:
        assert result.returncode == 1
        assert not receipt.exists()
    else:
        assert result.returncode == 23, result.stderr
        assert receipt.read_text().splitlines() == [str(bundle), "pi"]
