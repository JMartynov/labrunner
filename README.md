# labrunner

**Isolated cross-platform CLI/TUI test scenario runner, terminal screenshotter, and reproducible verification report library.**

Created by **J. Martynov** as a standalone, reusable verification library for technical security/engineering articles and automated CLI testing. Other repositories (such as article/book repositories) can `git clone` or install `labrunner` to run clean, reproducible, zero-host-FS scenarios without polluting the host machine.

---

## Repository Goal

Technical writing and security tooling tutorials need **verified, reproducible evidence**:
1. **Zero Host Filesystem Leakage:** Scenarios execute inside an isolated guest VM/sandbox (`mounts: []` in Lima) with no implicit access to host home directories, SSH keys, or source trees.
2. **Real CLI & Interactive Keyboard Emulation:** Programmatically install packages (`apt`, `pip`, `npm`), run commands, send interactive keystrokes (`Ctrl+C`, arrow keys, `Tab`, `Enter`), and wait deterministically on terminal screen state (`pyte`).
3. **Publication-Ready Terminal Screenshots:** Render the VT100/ANSI screen buffer directly into crisp **SVG** and **PNG** figures—free of OS window chrome or desktop noise.
4. **Controlled Report Read/Edit (`ArtifactBridge`):** Pull, inspect, transform, and push reports across an explicit, path-traversal-guarded SFTP staging channel.
5. **Pluggable Cross-Platform Architecture:** Built around a unified `SandboxDriver` / `PtyTransport` protocol—starting with **`LimaDriver`** (Ubuntu on macOS Apple Silicon via `vz`), and structured for `TartDriver`, `Wsl2Driver` / `WindowsSandboxDriver` (`pywinpty`), and `QemuDriver` (`qemu.qmp`).

---

## Architecture

```text
labrunner/
├── pyproject.toml
├── src/labrunner/
│   ├── __init__.py          # Public API: Sandbox, Keys, TerminalCapture, ArtifactBridge
│   ├── models.py            # SessionSpec, LimaSpec, ExecResult, ArtifactSpec
│   ├── errors.py            # SandboxError, GuardrailError, WaitTimeoutError
│   ├── driver.py            # SandboxDriver, SandboxSession, PtyTransport protocols + router
│   ├── pty_controller.py    # Interactive keystrokes, Ctrl+C, arrows, pyte wait_for()
│   ├── terminal_capture.py  # pyte VT100/ANSI screen buffer -> SVG & PNG (resvg-py)
│   ├── artifact_bridge.py   # Zero-mount SFTP push/pull/read/edit + path guardrails
│   ├── cli.py               # Standalone `labrunner` Typer CLI
│   └── drivers/
│       ├── __init__.py
│       └── lima.py          # LimaDriver (vmType: vz, mounts: [], asyncssh + SFTP)
└── tests/
    ├── unit/                # Offline unit tests (Lima YAML, guardrails, PTY, SVG/PNG)
    └── integration/         # Real Lima VM PyPI verification tests (mcp-fingerprints, mcp-vulnerabilities)
```

---

## Installation

```bash
git clone https://github.com/JMartynov/labrunner.git
cd labrunner
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

On macOS, ensure [Lima](https://lima-vm.io/) is installed (`brew install lima`).

---

## Quick Usage (Python API)

```python
import asyncio
from labrunner import Keys, LimaSpec, Sandbox

async def main() -> None:
    spec = LimaSpec(name="ubuntu-lab", arch="aarch64", vm_type="vz")
    async with Sandbox.open(spec) as session:
        await session.run("python3 -m venv /tmp/venv && /tmp/venv/bin/pip install mcp-fingerprints")

        pty = await session.open_pty("/tmp/venv/bin/mcp-fingerprints --help", cols=100, rows=28)
        await pty.wait_for("mcp-fingerprints", timeout=15.0)
        await pty.capture.save_svg_and_png("artifacts/mcp_fingerprints_help")

        await session.artifacts.write_text("/tmp/work/report.md", "# Status: PENDING\n")
        await session.artifacts.edit_text(
            "/tmp/work/report.md",
            lambda s: s.replace("PENDING", "VERIFIED"),
        )

asyncio.run(main())
```

---

## Verification Tests (including PyPI MCP Packages)

### 1. Offline Unit Tests
```bash
pytest tests/unit
```

### 2. Isolated Lima Integration Tests (`mcp-fingerprints` & `mcp-vulnerabilities` from PyPI)
Runs a real zero-mount (`mounts: []`) Ubuntu Lima VM, installs **`mcp-fingerprints`** and **`mcp-vulnerabilities`** directly from **PyPI**, verifies basic CLI scenarios, captures SVG/PNG terminal screenshots, and edits a verification report via `ArtifactBridge`:

```bash
pytest tests/integration -m integration -v
```
