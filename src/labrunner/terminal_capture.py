"""Render pyte VT100/ANSI screen buffers into crisp SVG & PNG screenshots."""

from __future__ import annotations

import html
from pathlib import Path

import pyte

from .errors import SandboxError

__all__ = ["TerminalCapture"]

_DEFAULT_BG = "#1e1e1e"
_DEFAULT_FG = "#d4d4d4"

_ANSI_COLORS: dict[str, str] = {
    "black": "#1c1c1c",
    "red": "#e06c75",
    "green": "#98c379",
    "brown": "#e5c07b",
    "blue": "#61afef",
    "magenta": "#c678dd",
    "cyan": "#56b6c2",
    "white": "#d4d4d4",
    "brightblack": "#7f7f7f",
    "brightred": "#ff7b86",
    "brightgreen": "#b5e890",
    "brightyellow": "#ffd07b",
    "brightblue": "#7cc0ff",
    "brightmagenta": "#e19cf5",
    "brightcyan": "#7fdce6",
    "brightwhite": "#ffffff",
    "default": _DEFAULT_FG,
}


class TerminalCapture:
    """Maintains a pyte screen and renders it to vector/raster screenshots."""

    def __init__(
        self,
        cols: int = 100,
        rows: int = 28,
        cell_w: int = 9,
        cell_h: int = 18,
        font_size: int = 15,
    ) -> None:
        self.cols = cols
        self.rows = rows
        self.cell_w = cell_w
        self.cell_h = cell_h
        self.font_size = font_size
        self.screen = pyte.Screen(cols, rows)
        self.stream = pyte.Stream(self.screen)

    def feed(self, data: str) -> None:
        """Feed raw terminal output into the VT100 parser."""
        if data:
            self.stream.feed(data)

    def text(self) -> str:
        """Return the current screen text (trailing whitespace stripped)."""
        return "\n".join(line.rstrip() for line in self.screen.display)

    def resize(self, cols: int, rows: int) -> None:
        """Resize the underlying screen while preserving content."""
        self.cols = cols
        self.rows = rows
        self.screen.resize(rows, cols)

    def render_svg(self) -> str:
        """Render the current screen buffer to a dark-theme SVG string."""
        pad = 10
        width = self.cols * self.cell_w + pad * 2
        height = self.rows * self.cell_h + pad * 2
        parts: list[str] = [
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
                f'height="{height}" viewBox="0 0 {width} {height}" '
                'font-family="\'Menlo\', \'Consolas\', \'DejaVu Sans Mono\', monospace" '
                f'font-size="{self.font_size}px">'
            ),
            f'<rect x="0" y="0" width="{width}" height="{height}" fill="{_DEFAULT_BG}"/>',
        ]
        for y in range(self.rows):
            row = self.screen.buffer.get(y, {})
            runs: list[list[object]] = []
            for x in range(self.cols):
                ch = row.get(x)
                data = ch.data if ch is not None and ch.data else " "
                fg = ch.fg if ch is not None else "default"
                bg = ch.bg if ch is not None else "default"
                if ch is not None and getattr(ch, "reverse", False):
                    fg, bg = bg, fg
                if bg != "default":
                    bx = pad + x * self.cell_w
                    by = pad + y * self.cell_h
                    parts.append(
                        f'<rect x="{bx}" y="{by}" width="{self.cell_w}" '
                        f'height="{self.cell_h}" fill="{_ANSI_COLORS.get(bg, _DEFAULT_BG)}"/>'
                    )
                fg_hex = _ANSI_COLORS.get(fg, _DEFAULT_FG)
                if runs and runs[-1][1] == fg_hex:
                    runs[-1][2].append(data)  # type: ignore[union-attr]
                else:
                    runs.append([x, fg_hex, [data]])
            baseline = pad + y * self.cell_h + self.cell_h - 4
            for start_x, fill, chars in runs:
                text = "".join(chars)  # type: ignore[arg-type]
                if not text.strip() and fill == _DEFAULT_FG:
                    continue
                tx = pad + int(start_x) * self.cell_w
                tlen = len(text) * self.cell_w
                parts.append(
                    f'<text x="{tx}" y="{baseline}" fill="{fill}" '
                    f'textLength="{tlen}" lengthAdjust="spacing" '
                    f'xml:space="preserve">{html.escape(text)}</text>'
                )
        parts.append("</svg>")
        return "\n".join(parts)

    def save_svg(self, path: str | Path) -> Path:
        """Write an SVG screenshot and return the written path."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.render_svg(), encoding="utf-8")
        return target

    def save_png(self, path: str | Path) -> Path:
        """Rasterize to PNG via ``resvg_py`` (optional dependency)."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            import resvg_py
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise SandboxError(
                "resvg_py is not installed; install labrunner[screenshots] to "
                "render PNG screenshots."
            ) from exc
        svg = self.render_svg()
        try:
            result = resvg_py.svg_to_bytes(svg_string=svg)
            data = result if isinstance(result, (bytes, bytearray)) else bytes(result)
        except Exception as exc:  # pragma: no cover - native renderer error
            raise SandboxError(f"PNG rendering failed: {exc}") from exc
        target.write_bytes(data)
        return target

    def save_svg_and_png(self, stem: str | Path) -> tuple[Path, Path]:
        """Save ``<stem>.svg`` and ``<stem>.png``; return both paths."""
        base = Path(stem)
        svg_path = self.save_svg(base.with_suffix(".svg"))
        png_path = self.save_png(base.with_suffix(".png"))
        return svg_path, png_path
