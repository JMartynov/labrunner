"""Standalone ``labrunner`` Typer CLI."""

from __future__ import annotations

import asyncio
import shutil

import typer

from . import __version__
from .driver import Sandbox
from .errors import SandboxError
from .models import LimaSpec

__all__ = ["app"]

app = typer.Typer(
    help="labrunner: isolated CLI/TUI verification runner.",
    no_args_is_help=True,
)


@app.command()
def version() -> None:
    """Print the labrunner version."""
    typer.echo(f"labrunner {__version__}")


@app.command()
def check() -> None:
    """Check availability of required host tools."""
    ok = True
    limactl = shutil.which("limactl")
    typer.echo(f"limactl : {limactl or 'NOT FOUND'}")
    if not limactl:
        ok = False
    python_bin = shutil.which("python3") or shutil.which("python")
    typer.echo(f"python  : {python_bin or 'NOT FOUND'}")
    if not python_bin:
        ok = False
    try:
        import resvg_py  # noqa: F401

        typer.echo("resvg_py: available")
    except ImportError:
        typer.echo("resvg_py: MISSING (PNG screenshots unavailable)")
    if not ok:
        raise typer.Exit(code=1)


@app.command("run-cmd")
def run_cmd(
    command: str = typer.Argument(
        ..., help="Shell command to run inside the isolated VM."
    ),
    name: str = typer.Option("labrunner", help="Lima VM name."),
    arch: str = typer.Option("aarch64", help="Lima arch."),
    vm_type: str = typer.Option(
        "vz", help="Lima vmType (use 'vz' on macOS Apple Silicon)."
    ),
) -> None:
    """Run a single command inside a zero-mount isolated Lima VM."""
    spec = LimaSpec(name=name, arch=arch, vm_type=vm_type)

    async def _run() -> None:
        async with Sandbox.open(spec) as session:
            result = await session.run(command, check=False)
            typer.echo(result.stdout)
            if result.stderr:
                typer.echo(result.stderr, err=True)
            if result.returncode != 0:
                raise typer.Exit(code=result.returncode)

    try:
        asyncio.run(_run())
    except SandboxError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":  # pragma: no cover
    app()
