"""Official MCP SDK v2 stdio adapter. Diagnostics also use the local daemon."""

from mcp.server import MCPServer
from .client import Client


def create_server(client=None):
    client = client or Client()
    server = MCPServer("fixpi", version="0.1.0")

    @server.tool()
    def network_diagnose(interface: str | None = None, profile_uuid: str | None = None) -> dict:
        """Inspect local Pi Ethernet, DHCP, mDNS and PHY; no network changes."""
        return client.call("diagnose", **{k: v for k, v in locals().items() if k != "client" and v is not None})

    @server.tool()
    def network_plan(interface: str | None = None, profile_uuid: str | None = None) -> dict:
        """Prepare portable DHCP repair; return blockers and an identity-bound plan id."""
        return client.call("plan", **{k: v for k, v in {"interface": interface, "profile_uuid": profile_uuid}.items() if v is not None})

    @server.tool()
    def network_apply(plan_id: str) -> dict:
        """Apply a fresh plan to this Pi only, with checkpoint and post-change verification."""
        return client.call("apply", plan_id=plan_id)

    @server.tool()
    def network_rollback(plan_id: str) -> dict:
        """Restore properties from an applied repair; refuse a changed target or profile."""
        return client.call("rollback", plan_id=plan_id)

    @server.tool()
    def network_status(plan_id: str) -> dict:
        """Read the durable plan/repair outcome after a lost response; never replay the repair."""
        return client.call("status", plan_id=plan_id)

    return server


def main():
    create_server().run(transport="stdio")
