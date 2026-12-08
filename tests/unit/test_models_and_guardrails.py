"""Offline unit tests for models, guardrails, and the artifact bridge."""

from __future__ import annotations

import asyncio

import pytest
import yaml

from labrunner.artifact_bridge import ArtifactBridge
from labrunner.errors import GuardrailError
from labrunner.models import LimaSpec


# ---- LimaSpec -------------------------------------------------------


def test_lima_spec_defaults() -> None:
    spec = LimaSpec(name="labrunner-test")
    assert spec.driver == "lima"
    assert spec.mounts == []
    assert spec.vm_type == "vz"
    assert spec.arch == "aarch64"


def test_lima_spec_rejects_non_empty_mounts() -> None:
    with pytest.raises(GuardrailError):
        LimaSpec(name="labrunner-test", mounts=["/host:/guest"])


def test_to_lima_yaml_contains_zero_mounts_and_vm_type() -> None:
    spec = LimaSpec(name="labrunner-test")
    text = spec.to_lima_yaml()
    assert "mounts: []" in text
    assert "vmType: vz" in text
    doc = yaml.safe_load(text)
    assert doc["mounts"] == []
    assert doc["vmType"] == "vz"


# ---- Fake async SFTP ------------------------------------------------


class _FakeHandle:
    def __init__(self, store: dict[str, bytes], path: str) -> None:
        self._store = store
        self._path = path

    async def __aenter__(self) -> "_FakeHandle":
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    async def write(self, data: bytes | str) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8")
        self._store[self._path] = data

    async def read(self) -> bytes:
        return self._store.get(self._path, b"")


class _FakeSFTP:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.dirs: list[str] = []

    async def makedirs(self, path: str, exist_ok: bool = False) -> None:
        self.dirs.append(path)

    def open(self, path: str, mode: str = "rb") -> _FakeHandle:
        return _FakeHandle(self.files, path)


def _bridge(tmp_path) -> ArtifactBridge:
    return ArtifactBridge(
        sftp=_FakeSFTP(), stage_dir=tmp_path, allowed_roots=("/tmp/work",)
    )


# ---- ArtifactBridge guardrails -------------------------------------


def test_bridge_rejects_parent_traversal(tmp_path) -> None:
    bridge = _bridge(tmp_path)
    with pytest.raises(GuardrailError):
        asyncio.run(bridge.write_text("/tmp/work/../etc/passwd", "x"))


def test_bridge_rejects_paths_outside_allowed_roots(tmp_path) -> None:
    bridge = _bridge(tmp_path)
    with pytest.raises(GuardrailError):
        asyncio.run(bridge.pull_text("/etc/passwd"))


def test_bridge_rejects_empty_remote_path(tmp_path) -> None:
    bridge = _bridge(tmp_path)
    with pytest.raises(GuardrailError):
        asyncio.run(bridge.pull_text(""))


def test_bridge_stage_path_stays_within_stage_dir(tmp_path) -> None:
    bridge = _bridge(tmp_path)
    staged = bridge._stage_path("../escape.md", "/tmp/work/report.md")
    assert staged.resolve().parent == bridge.stage_dir.resolve()


# ---- ArtifactBridge transfers --------------------------------------


def test_bridge_write_pull_edit(tmp_path) -> None:
    bridge = _bridge(tmp_path)

    async def scenario() -> None:
        await bridge.write_text("/tmp/work/report.md", "alpha\n")
        assert await bridge.pull_text("/tmp/work/report.md") == "alpha\n"

        updated, staged = await bridge.edit_text(
            "/tmp/work/report.md",
            lambda text: text + "beta\n",
            stage_as="report.md",
        )
        assert updated == "alpha\nbeta\n"
        assert staged.read_text(encoding="utf-8") == updated
        assert await bridge.pull_text("/tmp/work/report.md") == updated
        assert staged.resolve().parent == bridge.stage_dir.resolve()

    asyncio.run(scenario())
