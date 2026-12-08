"""labrunner public API."""

from __future__ import annotations

try:
    from importlib.metadata import version as _pkg_version

    __version__ = _pkg_version("labrunner")
except Exception:  # pragma: no cover - source tree fallback
    __version__ = "0.1.0"

from .artifact_bridge import ArtifactBridge
from .driver import (
    PtyTransport,
    Sandbox,
    SandboxDriver,
    SandboxSession,
)
from .drivers.lima import LimaDriver
from .errors import (
    DriverNotAvailableError,
    GuardrailError,
    SandboxError,
    WaitTimeoutError,
)
from .models import ExecResult, Keys, LimaSpec, SessionSpec
from .pty_controller import PtyController
from .terminal_capture import TerminalCapture

__all__ = [
    "__version__",
    "Sandbox",
    "SandboxDriver",
    "SandboxSession",
    "PtyTransport",
    "Keys",
    "SessionSpec",
    "LimaSpec",
    "ExecResult",
    "TerminalCapture",
    "PtyController",
    "ArtifactBridge",
    "LimaDriver",
    "SandboxError",
    "GuardrailError",
    "WaitTimeoutError",
    "DriverNotAvailableError",
]
