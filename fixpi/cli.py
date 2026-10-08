import json
from pathlib import Path
import click
from .client import Client
from .dispatch import Dispatcher, manifest
from .network import NetworkRecovery


@click.group()
@click.option("--socket", default="/run/fixpi/fixpi.sock", envvar="FIXPI_SOCKET")
@click.pass_context
def main(ctx, socket):
    """Local Raspberry Pi network diagnosis and recovery, powered by fixos."""
    ctx.obj = Client(socket)


@main.group()
def network():
    """Inspect Ethernet, plan a portable DHCP profile, apply or roll back."""


def output(result):
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["success"]:
        raise click.exceptions.Exit(1)


@network.command()
@click.option("--interface")
@click.option("--profile-uuid")
@click.option("--local", is_flag=True, help="Read-only inspection without the daemon.")
@click.pass_obj
def diagnose(client, interface, profile_uuid, local):
    params = {k: v for k, v in {"interface": interface, "profile_uuid": profile_uuid}.items() if v}
    if local:
        result = Dispatcher(NetworkRecovery()).execute({"entity": "network", "operation": "custom",
                    "customOperation": "diagnose", "arguments": params})
    else:
        result = client.call("diagnose", **params)
    output(result)


@network.command()
@click.option("--interface")
@click.option("--profile-uuid")
@click.pass_obj
def plan(client, interface, profile_uuid):
    params = {k: v for k, v in {"interface": interface, "profile_uuid": profile_uuid}.items() if v}
    output(client.call("plan", **params))


@network.command()
@click.argument("plan_id")
@click.pass_obj
def apply(client, plan_id):
    """Apply an existing, fresh, identity-bound plan."""
    output(client.call("apply", plan_id=plan_id))


@network.command()
@click.argument("plan_id")
@click.pass_obj
def rollback(client, plan_id):
    output(client.call("rollback", plan_id=plan_id))


@main.command("schema")
def show_schema():
    click.echo(json.dumps(manifest(), ensure_ascii=False, indent=2))


@network.command()
@click.argument("plan_id")
@click.pass_obj
def status(client, plan_id):
    """Read a recorded outcome without replaying the network mutation."""
    output(client.call("status", plan_id=plan_id))


@main.command()
@click.option("--fd", type=int, required=True, help="Permissioned Unix socket descriptor supplied by systemd.")
def serve(fd):
    """Run the host daemon behind systemd's permissioned Unix socket."""
    import uvicorn
    uvicorn.run("fixpi.api:app", fd=fd, workers=1)


if __name__ == "__main__":
    main()
