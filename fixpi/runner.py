"""The single execution adapter; no copied executor or remote shell."""

import shlex
from fixos.orchestrator.executor import CommandExecutor


class Runner:
    def __init__(self):
        self.executor = CommandExecutor(default_timeout=8, require_confirmation=False)

    def run(self, argv: list[str], timeout: int = 8) -> dict:
        # Only engine-owned argv reaches this adapter. Quote every argument,
        # including the empty property values required by NetworkManager.
        r = self.executor.execute_sync(shlex.join(argv), timeout=timeout,
                                       add_sudo=False, check_idempotent=False)
        return {"ok": r.success, "stdout": r.stdout, "stderr": r.stderr,
                "returncode": r.returncode, "executed": r.executed}
