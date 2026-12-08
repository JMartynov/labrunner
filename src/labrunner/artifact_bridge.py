"""Explicit, path-traversal-guarded remote report read/edit bridge."""

from __future__ import annotations

import contextlib
import posixpath
from pathlib import Path
from typing import Any, Callable

from .errors import GuardrailError

__all__ = ["ArtifactBridge"]


class ArtifactBridge:
    """Push/pull/edit remote files over an SFTP-like client with guardrails."""

    def __init__(
        self,
        sftp: Any,
        stage_dir: Path,
        remote_root: str = "/tmp/work",
        allowed_roots: tuple[str, ...] = ("/tmp/work",),
    ) -> None:
        self.sftp = sftp
        self.stage_dir = Path(stage_dir).resolve()
        self.remote_root = posixpath.normpath(remote_root)
        self.allowed_roots = tuple(posixpath.normpath(r) for r in allowed_roots)

    # ---- guardrails -------------------------------------------------
    def _validate_remote(self, remote_path: str) -> str:
        if not remote_path:
            raise GuardrailError("remote path is empty")
        raw_parts = remote_path.replace("\\", "/").split("/")
        if ".." in raw_parts:
            raise GuardrailError(f"remote path contains '..': {remote_path!r}")
        norm = posixpath.normpath(remote_path)
        if not norm.startswith("/"):
            raise GuardrailError(f"remote path must be absolute: {remote_path!r}")
        for root in self.allowed_roots:
            if norm == root or norm.startswith(root.rstrip("/") + "/"):
                return norm
        raise GuardrailError(
            f"remote path {remote_path!r} is outside allowed roots {self.allowed_roots}"
        )

    def _stage_path(self, stage_as: str | None, remote_path: str) -> Path:
        stem = Path(stage_as).name if stage_as else Path(remote_path).name
        stem = stem or "artifact.txt"
        target = (self.stage_dir / stem).resolve()
        try:
            target.relative_to(self.stage_dir)
        except ValueError as exc:
            raise GuardrailError(
                f"staging path escapes stage_dir: {target}"
            ) from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    async def _ensure_remote_parent(self, remote_path: str) -> None:
        parent = posixpath.dirname(remote_path)
        if parent:
            with contextlib.suppress(Exception):
                await self.sftp.makedirs(parent, exist_ok=True)

    # ---- byte/text transfers ---------------------------------------
    async def push_bytes(self, remote_path: str, data: bytes) -> None:
        rp = self._validate_remote(remote_path)
        await self._ensure_remote_parent(rp)
        async with self.sftp.open(rp, "wb") as fh:
            await fh.write(data)

    async def pull_bytes(self, remote_path: str) -> bytes:
        rp = self._validate_remote(remote_path)
        async with self.sftp.open(rp, "rb") as fh:
            data = await fh.read()
        return data if isinstance(data, bytes) else data.encode("utf-8")

    async def write_text(self, remote_path: str, text: str) -> None:
        await self.push_bytes(remote_path, text.encode("utf-8"))

    async def pull_text(self, remote_path: str) -> str:
        return (await self.pull_bytes(remote_path)).decode("utf-8")

    async def edit_text(
        self,
        remote_path: str,
        transform: Callable[[str], str],
        stage_as: str | None = None,
    ) -> tuple[str, Path]:
        """Pull, transform, stage locally, and push back a remote text file."""
        current = await self.pull_text(remote_path)
        updated = transform(current)
        staged = self._stage_path(stage_as, remote_path)
        staged.write_text(updated, encoding="utf-8")
        await self.write_text(remote_path, updated)
        return updated, staged
