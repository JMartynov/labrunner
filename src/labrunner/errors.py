"""Exception hierarchy for labrunner."""

from __future__ import annotations

__all__ = [
    "SandboxError",
    "GuardrailError",
    "WaitTimeoutError",
    "DriverNotAvailableError",
]


class SandboxError(RuntimeError):
    """Base error for every labrunner sandbox failure."""


class GuardrailError(SandboxError):
    """Raised when a safety guardrail (e.g. zero host mounts) is violated."""


class WaitTimeoutError(SandboxError):
    """Raised when waiting on a terminal/process condition times out."""


class DriverNotAvailableError(SandboxError):
    """Raised when no driver exists for a given ``SessionSpec``."""
