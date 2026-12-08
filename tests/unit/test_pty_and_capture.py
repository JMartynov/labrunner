"""Offline unit tests for PTY control and terminal screenshot capture."""

from __future__ import annotations

import asyncio

import pytest

from labrunner.errors import WaitTimeoutError
from labrunner.models import Keys
from labrunner.pty_controller import PtyController
from labrunner.terminal_capture import TerminalCapture


class _MockTransport:
    def __init__(self, chunks: list[str] | None = None) -> None:
        self._chunks = list(chunks or [])
        self.written: list[str] = []
        self.sizes: list[tuple[int, int]] = []
        self.closed = False

    async def write(self, data: str) -> None:
        self.written.append(data)

    async def read(self, size: int = 4096) -> str:
        return self._chunks.pop(0) if self._chunks else ""

    async def resize(self, cols: int, rows: int) -> None:
        self.sizes.append((cols, rows))

    async def close(self) -> None:
        self.closed = True


# ---- TerminalCapture -----------------------------------------------


def test_capture_feeds_ansi_and_reads_text() -> None:
    capture = TerminalCapture(cols=40, rows=10)
    capture.feed("\x1b[31mHello\x1b[0m\r\nWorld")
    text = capture.text()
    assert "Hello" in text
    assert "World" in text


def test_capture_renders_valid_svg() -> None:
    capture = TerminalCapture(cols=40, rows=10)
    capture.feed("\x1b[32mREADY\x1b[0m")
    svg = capture.render_svg()
    assert svg.startswith("<svg")
    assert svg.rstrip().endswith("</svg>")
    assert "<rect" in svg


def test_capture_saves_svg_and_png(tmp_path) -> None:
    pytest.importorskip("resvg_py")
    capture = TerminalCapture(cols=40, rows=10)
    capture.feed("\x1b[36mSCREENSHOT\x1b[0m")
    svg_path, png_path = capture.save_svg_and_png(tmp_path / "shot")
    assert svg_path.exists()
    assert svg_path.read_text(encoding="utf-8").startswith("<svg")
    assert png_path.exists()
    assert png_path.stat().st_size > 0
    assert png_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


# ---- PtyController -------------------------------------------------


def test_send_keys_and_send_line() -> None:
    transport = _MockTransport()
    controller = PtyController(transport)

    async def scenario() -> None:
        await controller.send_keys(Keys.DOWN, Keys.ENTER, Keys.CTRL_C)
        await controller.send_line("ls -la")

    asyncio.run(scenario())
    assert transport.written == [
        Keys.DOWN,
        Keys.ENTER,
        Keys.CTRL_C,
        "ls -la" + Keys.ENTER,
    ]


def test_wait_for_regex_matches_screen_text() -> None:
    transport = _MockTransport(["\x1b[32mREADY\x1b[0m\r\n"])
    controller = PtyController(transport)

    text = asyncio.run(controller.wait_for(r"READY", timeout=1.0))
    assert "READY" in text


def test_wait_for_raises_wait_timeout_error() -> None:
    controller = PtyController(_MockTransport())
    with pytest.raises(WaitTimeoutError):
        asyncio.run(controller.wait_for(r"NEVER", timeout=0.05))


def test_resize_and_close_delegate_to_transport() -> None:
    transport = _MockTransport()
    controller = PtyController(transport)

    async def scenario() -> None:
        await controller.resize(132, 43)
        await controller.close()

    asyncio.run(scenario())
    assert transport.sizes == [(132, 43)]
    assert transport.closed is True
