"""Host-local API; the installed daemon listens on a permissioned Unix socket."""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from .dispatch import Dispatcher, manifest, nl_command, schema


def create_app(dispatcher=None):
    dispatch = dispatcher or Dispatcher()
    app = FastAPI(title="FixPi", version="0.1.0")

    @app.get("/healthz")
    def health():
        return {"status": "ok", "service": "fixpi", "execution_dependency": "fixos"}

    @app.get("/api/v1/schema")
    def catalog():
        return {"registry": manifest(), "command": schema("dsl-command.schema.json"),
                "result": schema("dsl-result.schema.json")}

    @app.post("/api/v1/dsl")
    def dsl(command: dict):
        if "uri" in command:
            if set(command) != {"uri"}:
                return JSONResponse({"detail": "Use URI query parameters or a canonical DSL envelope"}, status_code=422)
            command = command["uri"]
        return dispatch.execute(command)

    @app.post("/api/v1/query")
    def query(payload: dict):
        try:
            if set(payload) != {"query"} or not isinstance(payload["query"], str):
                raise ValueError("A single text query is required")
            command = nl_command(payload["query"])
        except Exception as e:
            return JSONResponse({"detail": str(e)}, status_code=422)
        return dispatch.execute(command, source="nl_fast_path")

    return app


app = create_app()
