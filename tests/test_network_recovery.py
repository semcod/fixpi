import copy
import json
from pathlib import Path
import time
import pytest
from fixpi.network import NetworkRecovery, PROPERTIES, RecoveryError

PROFILE = "bd804be7-72aa-40e9-b530-dbd7ad7108d9"


class FakeNM:
    def __init__(self):
        self.commands = []
        self.properties = {key: "" for key in PROPERTIES}
        self.properties.update({"connection.interface-name": "enOLD",
                                "802-3-ethernet.mac-address": "aa:bb:cc:dd:ee:ff",
                                "ipv4.method": "manual", "ipv4.addresses": "10.40.0.7/24"})
        self.before = dict(self.properties)
        self.connected = False
        self.fail_activate = False
        self.phy_error = ""
        self.carrier = "1"
        self.changed_mac = False

    def run(self, args, timeout=8):
        self.commands.append(args)
        out = ""; ok = True
        if args == ["ip", "-j", "link", "show"]:
            out = json.dumps([{"ifname": "eth0", "address": "02:00:00:00:00:02" if self.changed_mac else "02:00:00:00:00:01", "flags": ["UP", "LOWER_UP"]}])
        elif args == ["ip", "-j", "address", "show"]:
            out = json.dumps([{"ifname": "eth0", "addr_info": [{"local": "10.90.0.20", "scope": "global"}]}] if self.connected else [])
        elif args == ["ip", "-j", "route", "show"]:
            out = json.dumps([{"dev": "eth0", "dst": "default", "gateway": "10.90.0.1"}] if self.connected else [])
        elif args[0] == "ip":
            out = "[]"
        elif args[0] == "getent":
            out = "10.90.0.20 STREAM displaynet.local" if self.connected else ""
        elif args[:3] == ["findmnt", "-n", "-o"]:
            out = "root-test-uuid"
        elif args[0] == "journalctl":
            out = self.phy_error
        elif args[0] == "systemctl":
            out = "active"
        elif args[:3] == ["nmcli", "--terse", "--escape"]:
            out = PROFILE + ":802-3-ethernet"
        elif args[:3] == ["nmcli", "--escape", "no"]:
            out = self.properties[args[4]]
        elif args[:3] == ["nmcli", "-g", "GENERAL.DBUS-PATH"]:
            out = "/org/freedesktop/NetworkManager/Devices/2"
        elif args[:3] == ["nmcli", "connection", "modify"]:
            self.properties.update(dict(zip(args[5::2], args[6::2])))
        elif args[:3] == ["nmcli", "--wait", "30"]:
            ok = not self.fail_activate
            self.connected = ok
        elif args[0] == "busctl":
            if "CheckpointCreate" in args:
                out = 'o "/org/freedesktop/NetworkManager/Checkpoint/1"'
        else:
            raise AssertionError(args)
        return {"ok": ok, "stdout": out, "stderr": "failed" if not ok else "", "returncode": 0 if ok else 1, "executed": True}


@pytest.fixture
def recovery(tmp_path, monkeypatch):
    for file, content in {"proc/device-tree/model": "Raspberry Pi 5 Model B", "etc/hostname": "displaynet",
                          "etc/machine-id": "test-machine", "proc/sys/kernel/random/boot_id": "test-boot",
                          "sys/class/net/eth0/carrier": "1"}.items():
        p = tmp_path / file; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content)
    (tmp_path / "sys/class/net/eth0/device").mkdir()
    runner = FakeNM(); engine = NetworkRecovery(tmp_path / "state", runner=runner, root=tmp_path)
    monkeypatch.setattr("fixpi.network.os.geteuid", lambda: 0)
    return engine, runner


def test_plan_is_readonly_and_apply_handles_subnet_and_mac(recovery):
    engine, runner = recovery
    plan = engine.plan()
    assert not plan["blockers"]
    assert runner.properties == runner.before
    assert not any("CheckpointCreate" in cmd or "modify" in cmd for cmd in runner.commands)
    assert plan["desired"]["ipv4.addresses"] == ""
    result = engine.apply(plan["plan_id"])
    assert result["state"] == "applied"
    assert result["after"]["mac"] == "02:00:00:00:00:01"
    assert runner.properties["802-3-ethernet.mac-address"] == ""
    assert runner.properties["ipv4.dhcp-client-id"] == "perm-mac"
    assert "CheckpointDestroy" in runner.commands[-1]
    assert (engine.state_dir / (plan["plan_id"] + ".json")).stat().st_mode & 0o777 == 0o600
    with pytest.raises(RecoveryError, match="already used"):
        engine.apply(plan["plan_id"])


def test_activation_failure_restores_original_and_records_rollback(recovery):
    engine, runner = recovery; plan = engine.plan(); runner.fail_activate = True
    result = engine.apply(plan["plan_id"])
    assert result["state"] == "rolled_back" and not result["success"]
    assert runner.properties == runner.before
    assert any("CheckpointRollback" in cmd for cmd in runner.commands)


def test_portable_plan_roundtrips_actual_nmcli_offline_parser(recovery):
    """Check the real parser without a daemon, root access or NIC changes."""
    import shutil
    import subprocess
    import configparser
    if not shutil.which("nmcli"):
        pytest.skip("NetworkManager nmcli required for its offline parser check")
    engine, _ = recovery
    args = ["nmcli", "--offline", "connection", "add", "type", "ethernet",
            "con-name", "fixpi-parser-check"]
    for key, value in engine.plan()["desired"].items():
        args.extend([key, value])
    result = subprocess.run(args, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    profile = configparser.ConfigParser(interpolation=None)
    profile.read_string(result.stdout)
    assert profile["match"]["interface-name"] == "eth*;en*;"
    assert profile["ipv4"]["method"] == "auto"
    assert profile["ipv4"]["dhcp-client-id"] == "perm-mac"
    assert "mac-address" not in profile["ethernet"]
    assert "interface-name" not in profile["connection"]


@pytest.mark.parametrize("reason", ["mac", "phy", "expired", "carrier"])
def test_changed_target_phy_or_stale_plan_cannot_mutate(recovery, reason):
    engine, runner = recovery; p = engine.plan()
    if reason == "mac": runner.changed_mac = True
    elif reason == "phy": runner.phy_error = "macb: Could not attach PHY (-19)"
    elif reason == "carrier": (engine.root / "sys/class/net/eth0/carrier").write_text("0")
    else:
        p["expires_at"] = time.time() - 1; engine.save(p["plan_id"], p)
    with pytest.raises(RecoveryError): engine.apply(p["plan_id"])
    assert not any("modify" in cmd or "CheckpointCreate" in cmd for cmd in runner.commands)


def test_rollback_refuses_changed_profile(recovery):
    engine, runner = recovery; p = engine.plan(); engine.apply(p["plan_id"])
    runner.properties["ipv4.method"] = "manual"
    with pytest.raises(RecoveryError, match="changed"):
        engine.rollback(p["plan_id"])


def test_rollback_preserves_original_profile(recovery):
    engine, runner = recovery; p = engine.plan(); engine.apply(p["plan_id"])
    result = engine.rollback(p["plan_id"])
    assert result["state"] == "rolled_back"
    assert runner.properties == runner.before


def test_malicious_interface_and_path_are_rejected_before_execution(recovery):
    engine, runner = recovery
    with pytest.raises(RecoveryError): engine.snapshot("eth0; touch /bad")
    with pytest.raises(ValueError): engine.load("../../bad")
    assert runner.commands == []


def test_checkpoint_failure_prevents_any_profile_mutation(recovery, monkeypatch):
    engine, runner = recovery; p = engine.plan(); original_run = runner.run
    def run(args, timeout=8):
        if 'CheckpointCreate' in args:
            return {"ok": False, "stdout": "", "stderr": "D-Bus denied", "returncode": 1, "executed": True}
        return original_run(args, timeout)
    monkeypatch.setattr(runner, 'run', run)
    with pytest.raises(RecoveryError, match='D-Bus denied'): engine.apply(p['plan_id'])
    assert runner.properties == runner.before
    assert not any('modify' in cmd for cmd in runner.commands)


def test_empty_matching_kernel_journal_is_not_missing_permission(recovery, monkeypatch):
    engine, runner = recovery; original_run = runner.run
    def run(args, timeout=8):
        if args[0] == 'journalctl':
            return {"ok": False, "stdout": "-- No entries --", "stderr": "", "returncode": 1, "executed": True}
        return original_run(args, timeout)
    monkeypatch.setattr(runner, 'run', run)
    assert 'kernel_diagnostics_unavailable' not in engine.plan()['blockers']


def test_unprivileged_client_cannot_apply_locally(recovery, monkeypatch):
    engine, runner = recovery; p = engine.plan()
    monkeypatch.setattr('fixpi.network.os.geteuid', lambda: 1000)
    with pytest.raises(RecoveryError, match='privileged'): engine.apply(p['plan_id'])
    assert not any('modify' in cmd for cmd in runner.commands)


def test_status_reads_durable_outcome_without_mutation(recovery):
    engine, runner = recovery; p = engine.plan(); engine.apply(p['plan_id'])
    commands = list(runner.commands)
    assert engine.status(p['plan_id'])['state'] == 'applied'
    assert runner.commands == commands
