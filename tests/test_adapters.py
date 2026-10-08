import hashlib
import json
from pathlib import Path
from click.testing import CliRunner
from fastapi.testclient import TestClient
from jsonschema import validate
from fixpi.api import create_app
from fixpi.cli import main
from fixpi.dispatch import Dispatcher, manifest, schema, uri_command, nl_command


class Engine:
    def snapshot(self, **args): return {"interface": args.get("interface", "eth0")}
    def blockers(self, state): return []
    def plan(self, **args): return {"plan_id": "bd804be7-72aa-40e9-b530-dbd7ad7108d9", "blockers": []}
    def apply(self, **args): return {"success": True, "state": "applied"}
    def rollback(self, **args): return {"success": True, "state": "rolled_back"}


def test_contract_digests_and_registry():
    root = Path(__file__).parents[1] / "fixpi/contracts"
    lock = json.loads((root / "adoption.lock.json").read_text())
    for s in lock["sources"]:
        assert hashlib.sha256((root / s["adopted_path"]).read_bytes()).hexdigest() == s["sha256"]
        assert len(s["revision"]) == 40
    validate(manifest(), schema("api-registry.schema.json"))
    assert len(manifest()["endpoints"]) == 15


def test_uri_nl_and_rest_share_dispatch_without_shell():
    dispatcher = Dispatcher(Engine())
    for command in [uri_command("fixpi://network/diagnose?interface=eth0"), nl_command("sprawdź sieć")]:
        validate(command, schema("dsl-command.schema.json"))
        result = dispatcher.execute(command); validate(result, schema("dsl-result.schema.json"))
        assert result["success"]
    with TestClient(create_app(dispatcher)) as client:
        assert client.post("/api/v1/dsl", json={"uri": "fixpi://network/diagnose"}).json()["success"]
        assert client.post("/api/v1/query", json={"query": "napraw sieć"}).json()["data"]["plan_id"]
        assert client.post("/api/v1/query", json={"query": "rm -rf /"}).status_code == 422
        assert not client.post("/api/v1/dsl", json={"entity": "shell", "operation": "custom", "customOperation": "run"}).json()["success"]
        assert not client.post("/api/v1/dsl", json=uri_command("fixpi://network/diagnose?interface=eth0%3Brm")).json()["success"]


def test_cli_and_mcp_use_same_daemon(monkeypatch):
    calls = []
    class Client:
        def __init__(self, *args): pass
        def call(self, action, **args):
            calls.append((action, args)); return {"success": True, "data": {"action": action}}
    monkeypatch.setattr("fixpi.cli.Client", Client)
    result = CliRunner().invoke(main, ["network", "plan", "--interface", "eth0"])
    assert result.exit_code == 0 and calls[-1] == ("plan", {"interface": "eth0"})
    from fixpi.mcp_server import create_server
    from mcp import Client as MCPClient
    import asyncio
    async def probe():
        async with MCPClient(create_server(Client())) as client:
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {"network_diagnose", "network_plan", "network_apply", "network_rollback", "network_status"}
            r = await client.call_tool("network_diagnose", {"interface": "eth0"})
            assert not r.is_error
            assert calls[-1] == ("diagnose", {"interface": "eth0"})
    asyncio.run(probe())


def test_real_unix_socket_cli_transport(tmp_path):
    import socket
    import threading
    import time
    import os
    import uvicorn
    from fixpi.client import Client
    path = tmp_path / 'fixpi.sock'
    sock = socket.socket(socket.AF_UNIX); sock.bind(str(path)); sock.listen(8)
    os.chmod(path, 0o600)
    server = uvicorn.Server(uvicorn.Config(create_app(Dispatcher(Engine())), fd=sock.fileno(), log_level='error'))
    thread = threading.Thread(target=server.run, daemon=True); thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline: time.sleep(0.01)
        assert server.started
        assert Client(str(path)).call('plan', interface='eth0')['data']['plan_id']
        result = CliRunner().invoke(main, ['--socket', str(path), 'network', 'diagnose'])
        assert result.exit_code == 0
        assert json.loads(result.output)['data']['interface'] == 'eth0'
        assert path.stat().st_mode & 0o777 == 0o600
    finally:
        server.should_exit = True; thread.join(timeout=5); sock.close()
