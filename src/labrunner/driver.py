"""Driver protocols and the public :class:`Sandbox` entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, AsyncIterator, Protocol

from .errors import DriverNotAvailableError
from .models import ExecResult, LimaSpec, SessionSpec

if TYPE_CHECKING:
    from .artifact_bridge import ArtifactBridge
    from .pty_controller import PtyController

__all__ = [
    "PtyTransport",
    "SandboxSession",
    "SandboxDriver",
    "Sandbox",
]


class PtyTransport(Protocol):
    """Low-level pseudoterminal transport (local or remote)."""

    async def write(self, data: str) -> None: ...

    async def read(self, size: int = 4096) -> str: ...

    async def resize(self, cols: int, rows: int) -> None: ...

    async def close(self) -> None: ...


class SandboxSession(Protocol):
    """A running, isolated execution environment."""

    @property
    def artifacts(self) -> "ArtifactBridge": ...

    async def run(
        self,
        command: str,
        check: bool = False,
        timeout: float | None = None,
    ) -> ExecResult: ...

    async def open_pty(
        self,
        command: str,
        cols: int = 100,
        rows: int = 28,
    ) -> "PtyController": ...

    async def close(self) -> None: ...


class SandboxDriver(Protocol):
    """Factory that boots a :class:`SandboxSession` from a spec."""

    async def start_session(self, spec: SessionSpec) -> SandboxSession: ...


class Sandbox:
    """Public entry point: ``async with Sandbox.open(spec) as session``."""

    @classmethod
    @asynccontextmanager
    async def open(cls, spec: SessionSpec) -> AsyncIterator[SandboxSession]:
        driver = cls._resolve_driver(spec)
        session = await driver.start_session(spec)
        try:
            yield session
        finally:
            await session.close()

    @staticmethod
    def _resolve_driver(spec: SessionSpec) -> SandboxDriver:
        if isinstance(spec, LimaSpec):
            from .drivers.lima import LimaDriver

            return LimaDriver()
        raise DriverNotAvailableError(
            f"No sandbox driver registered for {type(spec).__name__}. "
            "Currently supported: LimaSpec (lima). "
            "Planned drivers: Tart, WSL2, WindowsSandbox, QEMU."
        )
