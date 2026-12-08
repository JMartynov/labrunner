"""Offline-install PyPI integration scenarios inside a zero-mount Lima VM."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

import pytest

from labrunner.driver import Sandbox
from labrunner.models import LimaSpec

limactl = shutil.which("limactl")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(limactl is None, reason="limactl is not installed"),
]

VENV = "/tmp/work/venv"
FINGERPRINTS = f"{VENV}/bin/mcp-fingerprints"
VULN = f"{VENV}/bin/mcp-vuln"
REPORT = "/tmp/work/mcp_pypi_report.md"


async def _provision(session: object) -> None:
    await session.run(
        "sudo DEBIAN_FRONTEND=noninteractive apt-get update && "
        "sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv",
        check=True,
        timeout=300,
    )
    await session.run("python3 -m venv /tmp/work/venv", check=True, timeout=300)
    await session.run(f"{VENV}/bin/pip install --upgrade pip", check=True, timeout=600)
    await session.run(
        f"{VENV}/bin/pip install --no-input mcp-fingerprints mcp-vulnerabilities",
        check=True,
        timeout=1200,
    )


async def _scenario(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    spec = LimaSpec(
        name="labrunner-mcp-pypi-test",
        ephemeral=True,
        stage_dir=artifacts_dir,
    )

    async with Sandbox.open(spec) as session:
        await _provision(session)

        # (a) Both CLIs are installed and runnable.
        fingerprints_help = await session.run(
            f"{FINGERPRINTS} --help", check=True, timeout=120
        )
        assert fingerprints_help.returncode == 0
        assert fingerprints_help.stdout.strip()

        vuln_help = await session.run(f"{VULN} --help", check=True, timeout=120)
        assert vuln_help.returncode == 0
        assert vuln_help.stdout.strip()

        inspection = await session.run(
            f"{VENV}/bin/pip show mcp-fingerprints mcp-vulnerabilities",
            check=True,
            timeout=120,
        )
        assert "Name: mcp-fingerprints" in inspection.stdout
        assert "Name: mcp-vulnerabilities" in inspection.stdout

        basic_commands = (
            f"{FINGERPRINTS} --version",
            f"{FINGERPRINTS} list --help",
            f"{VULN} --version",
            f"{VULN} stats --help",
            f"{VULN} check --help",
        )
        successes = 0
        failures: list[str] = []
        for command in basic_commands:
            result = await session.run(command, timeout=120)
            if result.returncode == 0:
                successes += 1
            else:
                failures.append(f"{command}: {result.stderr.strip()}")
        assert successes >= 1, failures

        # (b) Drive an interactive PTY and save SVG + PNG screenshots.
        pty = await session.open_pty(
            f"{FINGERPRINTS} --help", cols=120, rows=40
        )
        try:
            await pty.wait_for(r"(?i)usage|options|command", timeout=60)
            svg_path, png_path = pty.capture.save_svg_and_png(
                artifacts_dir / "mcp_fingerprints_help"
            )
        finally:
            await pty.close()

        assert svg_path.exists()
        assert png_path.exists()
        assert artifacts_dir.resolve() in svg_path.resolve().parents
        assert artifacts_dir.resolve() in png_path.resolve().parents

        # (c) Write, edit, and verify a report without any host mounts.
        initial_report = (
            "# MCP PyPI Verification\n\n"
            "- mcp-fingerprints: installed from PyPI\n"
            "- mcp-vulnerabilities: installed from PyPI\n"
        )
        await session.artifacts.write_text(REPORT, initial_report)

        def _annotate(text: str) -> str:
            return text + "- verified via ArtifactBridge.edit_text\n"

        updated, staged = await session.artifacts.edit_text(
            REPORT, _annotate, stage_as="mcp_pypi_report.md"
        )
        assert "verified via ArtifactBridge.edit_text" in updated
        assert staged.read_text(encoding="utf-8") == updated
        assert staged.resolve().parent == artifacts_dir.resolve()
        assert await session.artifacts.pull_text(REPORT) == updated

        remote_check = await session.run(f"test -f {REPORT}")
        assert remote_check.returncode == 0

        assert (artifacts_dir / "mcp_pypi_report.md").exists()
        assert svg_path.exists()
        assert png_path.exists()


def test_mcp_pypi_isolated_scenarios(tmp_path: Path) -> None:
    asyncio.run(_scenario(tmp_path))
