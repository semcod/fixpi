"""Bounded NetworkManager recovery on the local Raspberry Pi only."""

import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import time
import uuid
from .runner import Runner

PROPERTIES = ("connection.interface-name", "connection.autoconnect",
              "connection.autoconnect-priority", "connection.autoconnect-retries",
              "match.interface-name", "802-3-ethernet.mac-address",
              "802-3-ethernet.cloned-mac-address", "ipv4.method",
              "ipv4.dhcp-client-id", "ipv4.dhcp-hostname", "ipv6.method",
              "ipv6.addr-gen-mode", "ipv6.dhcp-duid", "ipv6.dhcp-iaid",
              "ipv6.dhcp-hostname", "ipv4.addresses", "ipv4.gateway", "ipv4.dns",
              "ipv4.ignore-auto-dns", "ipv6.addresses", "ipv6.gateway", "ipv6.dns",
              "ipv6.ignore-auto-dns")
NM = ["busctl", "call", "org.freedesktop.NetworkManager",
      "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager"]
IFACE = re.compile(r"(?:eth|en)[A-Za-z0-9_.-]{0,30}\Z")
DEVICE_PATH = re.compile(r"/org/freedesktop/NetworkManager/Devices/[0-9]+\Z")
CHECKPOINT_PATH = re.compile(r"/org/freedesktop/NetworkManager/Checkpoint/[0-9]+\Z")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class RecoveryError(RuntimeError):
    pass


class NetworkRecovery:
    def __init__(self, state_dir=Path("/var/lib/fixpi"), runner=None, root=Path("/")):
        self.state_dir = Path(state_dir)
        self.runner = runner or Runner()
        self.root = Path(root)

    def read(self, path):
        try:
            return (self.root / path.lstrip("/")).read_text().strip().strip("\x00")
        except OSError:
            return ""

    def command(self, argv, required=False, timeout=8):
        r = self.runner.run(argv, timeout=timeout)
        if required and not r["ok"]:
            raise RecoveryError(f"{argv[0]}: {r.get('stderr') or 'command failed'}")
        return r

    def json_command(self, argv):
        r = self.command(argv)
        try:
            return json.loads(r["stdout"]) if r["ok"] else []
        except ValueError:
            return []

    def snapshot(self, interface=None, profile_uuid=None):
        if interface is not None and not IFACE.fullmatch(interface):
            raise RecoveryError("Invalid Ethernet interface")
        if profile_uuid is not None:
            profile_uuid = str(uuid.UUID(profile_uuid))
        links = self.json_command(["ip", "-j", "link", "show"])
        links = [l for l in links if IFACE.fullmatch(l.get("ifname", ""))
                 and (self.root / f"sys/class/net/{l['ifname']}/device").exists()]
        candidates = [l for l in links if interface is None or l["ifname"] == interface]
        link = candidates[0] if len(candidates) == 1 else None
        interface = link["ifname"] if link else interface
        profile_rows = self.command(["nmcli", "--terse", "--escape", "no", "--fields",
                                     "UUID,TYPE", "connection", "show"])
        profiles = []
        for row in profile_rows["stdout"].splitlines() if profile_rows["ok"] else []:
            raw, _, kind = row.partition(":")
            if kind in ("802-3-ethernet", "ethernet"):
                try:
                    profiles.append(str(uuid.UUID(raw)))
                except ValueError:
                    pass
        if profile_uuid is not None and profile_uuid not in profiles:
            raise RecoveryError("Profile is not an existing Ethernet connection")
        selected = profile_uuid or (profiles[0] if len(profiles) == 1 else None)
        properties = {}
        for key in PROPERTIES if selected else ():
            r = self.command(["nmcli", "--escape", "no", "--get-values", key,
                              "connection", "show", "uuid", selected], required=True)
            properties[key] = "" if r["stdout"] == "--" else r["stdout"]
        kernel = self.command(["journalctl", "-k", "-b", "--no-pager", "-n", "40",
                               "--grep", "MDIO device at address|Could not attach PHY"])
        # Publish only relevant kernel evidence, never the complete journal.
        phy = [l[-400:] for l in kernel["stdout"].splitlines()
               if "Could not attach PHY" in l or "MDIO device at address" in l]
        services = {}
        for service in ("NetworkManager", "avahi-daemon", "ssh"):
            services[service] = self.command(["systemctl", "is-active", service])["stdout"]
        hostname = self.read("/etc/hostname")
        named = self.command(["getent", "ahosts", hostname + ".local"])["stdout"] if hostname else ""
        return {"schema": "fixpi.network-snapshot/v1", "hostname": hostname,
                "model": self.read("/proc/device-tree/model"),
                "machine_id": self.read("/etc/machine-id"),
                "boot_id": self.read("/proc/sys/kernel/random/boot_id"),
                "root_uuid": self.command(["findmnt", "-n", "-o", "UUID", "/"])["stdout"],
                "interfaces": [{"name": l["ifname"], "mac": l.get("address"),
                                "flags": l.get("flags", [])} for l in links],
                "interface": interface, "mac": link.get("address") if link else None,
                "carrier": self.read(f"/sys/class/net/{interface}/carrier") if link else "",
                "addresses": self.json_command(["ip", "-j", "address", "show"]),
                "routes": self.json_command(["ip", "-j", "route", "show"]) + self.json_command(["ip", "-6", "-j", "route", "show"]),
                "mdns_addresses": list(dict.fromkeys(row.split()[0] for row in named.splitlines() if row.split())),
                "profiles": profiles, "profile_uuid": selected, "properties": properties,
                "services": services, "phy_errors": phy,
                "kernel_evidence_available": kernel["ok"] or (kernel["returncode"] == 1
                    and kernel["stdout"].strip() == "-- No entries --" and not kernel["stderr"].strip()),
                "networkmanager_available": profile_rows["ok"]}

    @staticmethod
    def blockers(s):
        reasons = []
        if not s["model"].startswith("Raspberry Pi"):
            reasons.append("not_a_raspberry_pi")
        if not s["interface"] or not s["mac"]:
            reasons.append("select_one_physical_ethernet_interface")
        if not s["networkmanager_available"] or s["services"]["NetworkManager"] != "active":
            reasons.append("networkmanager_unavailable")
        if not s["profile_uuid"]:
            reasons.append("select_one_existing_ethernet_profile")
        if s["phy_errors"]:
            reasons.append("phy_missing_cold_power_or_hardware_check_required")
        if s["carrier"] != "1":
            reasons.append("no_ethernet_carrier_check_cable_power_and_phy")
        if not s["kernel_evidence_available"]:
            reasons.append("kernel_diagnostics_unavailable")
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", s["hostname"]):
            reasons.append("invalid_current_hostname")
        if not s["machine_id"] or not s["boot_id"]:
            reasons.append("target_identity_unavailable")
        return reasons

    @staticmethod
    def binding(s):
        return {k: s[k] for k in ("hostname", "machine_id", "boot_id", "root_uuid",
                                  "interface", "mac", "profile_uuid", "properties")}

    def save(self, name, value):
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.state_dir / (name + ".json")
        temp = path.with_suffix(".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(value, f, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
            os.replace(temp, path)
            directory = os.open(self.state_dir, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temp.unlink(missing_ok=True)

    def load(self, plan_id):
        plan_id = str(uuid.UUID(plan_id))
        return json.loads((self.state_dir / (plan_id + ".json")).read_text())

    def status(self, plan_id):
        return self.load(plan_id)

    def plan(self, interface=None, profile_uuid=None):
        s = self.snapshot(interface, profile_uuid)
        desired = {"connection.interface-name": "", "connection.autoconnect": "yes",
                   "connection.autoconnect-priority": "100", "connection.autoconnect-retries": "0",
                   "match.interface-name": "eth*,en*", "802-3-ethernet.mac-address": "",
                   "802-3-ethernet.cloned-mac-address": "permanent", "ipv4.method": "auto",
                   "ipv4.dhcp-client-id": "perm-mac", "ipv4.dhcp-hostname": s["hostname"],
                   "ipv6.method": "auto", "ipv6.addr-gen-mode": "eui64",
                   "ipv6.dhcp-duid": "ll", "ipv6.dhcp-iaid": "perm-mac",
                   "ipv6.dhcp-hostname": s["hostname"],
                   "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": "",
                   "ipv4.ignore-auto-dns": "no", "ipv6.addresses": "", "ipv6.gateway": "",
                   "ipv6.dns": "", "ipv6.ignore-auto-dns": "no"}
        p = {"schema": "fixpi.network-plan/v1", "plan_id": str(uuid.uuid4()),
             "created_at": time.time(), "expires_at": time.time() + 300,
             "binding": self.binding(s), "binding_sha256": digest(self.binding(s)),
             "desired": desired, "blockers": self.blockers(s), "snapshot": s,
             "state": "planned", "steps": ["Checkpoint Ethernet (automatic rollback 120s)",
                "Save original profile properties", "Remove old interface/MAC binding and static addresses/gateway/DNS; use DHCP",
                "Activate on selected Ethernet", "Start installed local mDNS service if inactive",
                "Check global address, route and local mDNS",
                "Keep successful change or restore original profile"]}
        self.save(p["plan_id"], p)
        return p

    @contextlib.contextmanager
    def lock(self):
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.state_dir / "repair.lock").open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def modify(self, profile, properties):
        argv = ["nmcli", "connection", "modify", "uuid", profile]
        for key, value in properties.items():
            if key not in PROPERTIES:
                raise RecoveryError("Property outside repair scope")
            argv.extend([key, value])
        self.command(argv, required=True)

    def checkpoint(self, interface):
        device = self.command(["nmcli", "-g", "GENERAL.DBUS-PATH", "device", "show", interface], required=True)["stdout"]
        if not DEVICE_PATH.fullmatch(device):
            raise RecoveryError("Invalid NetworkManager device path")
        raw = self.command(NM + ["CheckpointCreate", "aouu", "1", device, "120", "0"], required=True)["stdout"]
        parts = shlex.split(raw)
        checkpoint = parts[1] if len(parts) == 2 and parts[0] == "o" else ""
        if not CHECKPOINT_PATH.fullmatch(checkpoint):
            raise RecoveryError("Invalid NetworkManager checkpoint")
        return checkpoint

    @staticmethod
    def connected(s):
        addresses = [a for device in s["addresses"] if device.get("ifname") == s["interface"]
                     for a in device.get("addr_info", []) if a.get("scope") == "global"
                     and not ipaddress.ip_address(a["local"]).is_link_local]
        local_addresses = {a["local"] for a in addresses}
        mdns_matches = bool(local_addresses.intersection(s["mdns_addresses"]))
        return bool(addresses and mdns_matches and s["carrier"] == "1"
                    and any(r.get("dev") == s["interface"] and r.get("dst") == "default" for r in s["routes"])
                    and s["services"].get("avahi-daemon") == "active" and not s["phy_errors"])

    def apply(self, plan_id):
        if os.geteuid() != 0:
            raise RecoveryError("Use the privileged local FixPi service to apply a repair")
        with self.lock():
            p = self.load(plan_id)
            if p["state"] != "planned" or time.time() > p["expires_at"]:
                raise RecoveryError("Plan expired or already used; diagnose again")
            before = self.snapshot(p["binding"]["interface"], p["binding"]["profile_uuid"])
            if digest(self.binding(before)) != p["binding_sha256"]:
                raise RecoveryError("Target or profile changed; create a fresh plan")
            if self.blockers(before):
                raise RecoveryError("Repair blocked: " + ", ".join(self.blockers(before)))
            checkpoint = self.checkpoint(before["interface"])
            p.update(state="applying", checkpoint=checkpoint)
            self.save(p["plan_id"], p)  # durable backup before mutation
            try:
                self.modify(before["profile_uuid"], p["desired"])
                self.command(["nmcli", "--wait", "30", "connection", "up", "uuid",
                              before["profile_uuid"], "ifname", before["interface"]], required=True, timeout=35)
                if before["services"].get("avahi-daemon") != "active":
                    self.command(["systemctl", "start", "avahi-daemon"], required=True)
                after = self.snapshot(before["interface"], before["profile_uuid"])
                if not self.connected(after):
                    raise RecoveryError("No verified Ethernet address/route/mDNS after repair")
                self.command(NM + ["CheckpointDestroy", "o", checkpoint], required=True)
                p.update(state="applied", after=after, success=True)
            except Exception as e:
                p.update(state="rollback_required", success=False, error=str(e))
                try:
                    self.modify(before["profile_uuid"], before["properties"])
                    self.command(NM + ["CheckpointRollback", "o", checkpoint], required=True)
                    if before["services"].get("avahi-daemon") != "active":
                        self.command(["systemctl", "stop", "avahi-daemon"], required=True)
                    p["state"] = "rolled_back"
                except Exception as undo:
                    p["rollback_error"] = str(undo)
                finally:
                    self.save(p["plan_id"], p)
                return p
            self.save(p["plan_id"], p)
            return p

    def rollback(self, plan_id):
        if os.geteuid() != 0:
            raise RecoveryError("Rollback requires the privileged local FixPi service")
        with self.lock():
            p = self.load(plan_id)
            if p["state"] != "applied":
                raise RecoveryError("Only an applied repair can be rolled back")
            current = self.snapshot(p["binding"]["interface"], p["binding"]["profile_uuid"])
            expected = dict(p["binding"], properties=p["after"]["properties"])
            if self.binding(current) != expected:
                raise RecoveryError("Target/profile changed since repair; refuse stale rollback")
            checkpoint = self.checkpoint(current["interface"])
            self.modify(current["profile_uuid"], p["binding"]["properties"])
            r = self.command(["nmcli", "--wait", "30", "connection", "up", "uuid",
                              current["profile_uuid"], "ifname", current["interface"]], timeout=35)
            if not r["ok"]:
                self.modify(current["profile_uuid"], p["after"]["properties"])
                self.command(NM + ["CheckpointRollback", "o", checkpoint], required=True)
                raise RecoveryError("Rollback activation failed; NetworkManager restored prior state")
            self.command(NM + ["CheckpointDestroy", "o", checkpoint], required=True)
            if p["snapshot"]["services"].get("avahi-daemon") != "active":
                self.command(["systemctl", "stop", "avahi-daemon"], required=True)
            p.update(state="rolled_back", success=True)
            self.save(p["plan_id"], p)
            return p
