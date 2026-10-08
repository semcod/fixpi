"""One typed dispatcher shared by shell, REST, MCP and DevTools."""

import json
from importlib.resources import files
import time
import unicodedata
from urllib.parse import urlsplit, parse_qs
import uuid
from jsonschema import validate, ValidationError
from .network import NetworkRecovery, RecoveryError

ACTIONS = ("diagnose", "plan", "apply", "rollback", "status")


def schema(name):
    return json.loads(files("fixpi").joinpath("contracts", "wellmanifest", name).read_text())


def arguments(action):
    if action in ("apply", "rollback", "status"):
        return {"type": "object", "additionalProperties": False,
                "required": ["plan_id"], "properties": {"plan_id": {"type": "string", "format": "uuid"}}}
    return {"type": "object", "additionalProperties": False, "properties": {
        "interface": {"type": "string", "pattern": "^(eth|en)[A-Za-z0-9_.-]{0,30}$"},
        "profile_uuid": {"type": "string", "format": "uuid"}}}


def manifest():
    endpoints = []
    services = [{"id": "fixpi-" + p, "name": "FixPi " + p, "protocol": p}
                for p in ("rest", "cli", "mcp")]
    for action in ACTIONS:
        for protocol in ("rest", "cli", "mcp"):
            e = {"id": f"network.{action}.{protocol}", "service": "fixpi-" + protocol,
                 "protocol": protocol, "title": "Network " + action,
                 "readOnly": action in ("diagnose", "plan", "status"),
                 "roles": ["system"], "tags": ["network", "raspberry-pi"],
                 "actionUri": "fixpi://network/" + action, "inputSchema": arguments(action)}
            if protocol == "rest":
                e["rest"] = {"method": "POST", "path": "/api/v1/dsl"}
                e["menuBinding"] = {"category": "DevTools", "group": "Sieć RPi",
                    "label": "Sieć RPi · " + action, "interactionType": "view_navigate",
                    "viewRoute": "/connect-devtools-network"}
            elif protocol == "cli":
                e["cli"] = {"binary": "fixpi", "commandTemplate": "fixpi network " + action}
            else:
                e["mcp"] = {"tool": "network_" + action}
            endpoints.append(e)
    return {"schema": "wellmanifest.api-registry/v1", "version": "1.0.0",
            "metadata": {"title": "FixPi local network repair"},
            "services": services, "endpoints": endpoints}


def uri_command(uri):
    p = urlsplit(uri)
    if p.scheme != "fixpi" or p.netloc != "network" or p.fragment or p.username:
        raise RecoveryError("Unknown action URI")
    action = p.path.lstrip("/")
    params = parse_qs(p.query, keep_blank_values=True, strict_parsing=True)
    if any(len(v) != 1 for v in params.values()):
        raise RecoveryError("Repeated URI parameter")
    return {"entity": "network", "operation": "custom", "customOperation": action,
            "arguments": {k: v[0] for k, v in params.items()}}


def nl_command(text):
    normalized = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    normalized = " ".join("".join(c for c in normalized if not unicodedata.combining(c)).split())
    lookup = {"diagnose network": "diagnose", "sprawdz siec": "diagnose",
              "diagnozuj siec": "diagnose", "plan network repair": "plan",
              "napraw siec": "plan", "repair network": "plan", "autonaprawa sieci": "plan"}
    if normalized not in lookup:
        raise RecoveryError("Unknown request. Use 'sprawdź sieć' or 'napraw sieć'; repair produces a plan first.")
    return uri_command("fixpi://network/" + lookup[normalized])


class Dispatcher:
    def __init__(self, engine=None):
        self.engine = engine or NetworkRecovery()

    def execute(self, command, source="direct_dsl"):
        started = time.monotonic(); trace = str(uuid.uuid4())
        try:
            if isinstance(command, str):
                command = uri_command(command)
            validate(command, schema("dsl-command.schema.json"))
            action = command.get("customOperation")
            if command["entity"] != "network" or command["operation"] != "custom" or action not in ACTIONS:
                raise RecoveryError("Unknown network action")
            params = command.get("arguments", {})
            validate(params, arguments(action))
            if action == "diagnose":
                data = self.engine.snapshot(**params)
                data["blockers"] = self.engine.blockers(data)
            else:
                data = getattr(self.engine, action)(**params)
            success = data.get("success", True)
            result = {"success": success, "status": "OK" if success else "EXECUTION_ERROR",
                      "data": data, "errors": [] if success else [{"code": "FIXPI_REPAIR_FAILED",
                      "message": data.get("error", "Repair failed")}], "meta": {}}
        except Exception as e:
            result = {"success": False, "status": "VALIDATION_ERROR" if isinstance(e, (ValueError, RecoveryError, ValidationError))
                      else "EXECUTION_ERROR", "data": None,
                      "errors": [{"code": "FIXPI_REQUEST_FAILED", "message": str(e)[:800]}], "meta": {}}
        result["meta"] = {"executionTimeMs": (time.monotonic() - started) * 1000,
                          "sourceLayer": source, "traceId": trace,
                          "resourceUrn": "urn:fixpi:receipt:" + trace}
        validate(result, schema("dsl-result.schema.json"))
        return result
