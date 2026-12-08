"""Interactive PTY controller over a :class:`PtyTransport`."""

from __future__ import annotations

import asyncio
import re
import time

from .driver import PtyTransport
from .errors import WaitTimeoutError
from .models import Keys
from .terminal_capture import TerminalCapture

__all__ = ["PtyController"]


class PtyController:
    """Drive an interactive terminal: keys, lines, regex waits and snapshots."""

    def __init__(
        self,
        transport: PtyTransport,
        capture: TerminalCapture | None = None,
    ) -> None:
        self.transport = transport
        self.capture = capture or TerminalCapture()

    async def _pump(self, timeout: float = 0.2) -> str:
        """Read a chunk from the transport (if any) and feed it to pyte."""
        try:
            data = await asyncio.wait_for(self.transport.read(), timeout=timeout)
        except (asyncio.TimeoutError, Exception):
            return ""
        if data:
            self.capture.feed(data)
        return data or ""

    async def send_keys(self, *keys: str) -> None:
        """Write raw keystroke sequences (see :class:`~labrunner.models.Keys`)."""
        for key in keys:
            await self.transport.write(key)

    async def send_line(self, text: str) -> None:
        """Type ``text`` followed by ENTER."""
        await self.transport.write(text + Keys.ENTER)

    async def wait_for(self, pattern: str, timeout: float = 15.0) -> str:
        """Poll the pyte screen until ``pattern`` matches; return screen text."""
        regex = re.compile(pattern)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            data = await self._pump()
            text = self.capture.text()
            if regex.search(text):
                return text
            if not data:
                await asyncio.sleep(0.01)
        raise WaitTimeoutError(
            f"timed out after {timeout:.1f}s waiting for {pattern!r}"
        )

    async def read_until_idle(
        self,
        idle_ms: int = 300,
        max_wait: float = 5.0,
    ) -> str:
        """Read until the terminal is idle for ``idle_ms`` (or ``max_wait``)."""
        idle = idle_ms / 1000.0
        start = time.monotonic()
        last = start
        while time.monotonic() - start < max_wait:
            data = await self._pump()
            now = time.monotonic()
            if data:
                last = now
            if now - last >= idle:
                break
        return self.capture.text()

    async def resize(self, cols: int, rows: int) -> None:
        """Resize the PTY and its capture surface."""
        await self.transport.resize(cols, rows)
        self.capture.resize(cols, rows)

    async def close(self) -> None:
        """Close the underlying transport."""
        await self.transport.close()
