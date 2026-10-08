"""CLI and MCP use the same local daemon as DevTools, never a remote IP."""

import httpx


class Client:
    def __init__(self, socket="/run/fixpi/fixpi.sock"):
        self.socket = socket

    def call(self, action, **arguments):
        with httpx.Client(transport=httpx.HTTPTransport(uds=self.socket), base_url="http://fixpi",
                          timeout=100, trust_env=False) as client:
            r = client.post("/api/v1/dsl", json={"entity": "network", "operation": "custom",
                            "customOperation": action, "arguments": arguments})
            r.raise_for_status()
            return r.json()
