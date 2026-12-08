"""Pydantic v2 data models and terminal key constants."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from .errors import GuardrailError

__all__ = ["Keys", "SessionSpec", "LimaSpec", "ExecResult"]


class Keys:
    """Common terminal keystroke byte sequences."""

    ENTER: str = "\r"
    TAB: str = "\t"
    CTRL_C: str = "\x03"
    CTRL_D: str = "\x04"
    ESC: str = "\x1b"
    UP: str = "\x1b[A"
    DOWN: str = "\x1b[B"
    RIGHT: str = "\x1b[C"
    LEFT: str = "\x1b[D"


class SessionSpec(BaseModel):
    """Base specification understood by every sandbox driver."""

    name: str
    ephemeral: bool = True
    work_dir: str = "/tmp/work"
    stage_dir: Path = Path("artifacts")


class LimaSpec(SessionSpec):
    """Zero-mount Lima VM specification (Ubuntu on macOS Apple Silicon)."""

    driver: Literal["lima"] = "lima"
    image: str = "template:_images/ubuntu-24.04"
    arch: str = "aarch64"
    vm_type: str = "vz"
    cpus: int = 2
    memory: str = "4GiB"
    disk: str = "20GiB"
    mounts: list[str] = Field(default_factory=list)

    @field_validator("mounts")
    @classmethod
    def _enforce_zero_mounts(cls, value: list[str]) -> list[str]:
        if value:
            raise GuardrailError(
                "labrunner forbids host mounts: `mounts` must be empty to "
                "guarantee zero host filesystem leakage."
            )
        return value

    def to_lima_yaml(self) -> str:
        """Serialize this spec into a clean Lima YAML document (mounts: [])."""
        config: dict[str, object] = {
            "vmType": self.vm_type,
            "arch": self.arch,
            "os": "Linux",
            "cpus": self.cpus,
            "memory": self.memory,
            "disk": self.disk,
            "mounts": [],
            "containerd": {"system": False, "user": False},
        }
        if self.image.startswith("template://"):
            tpl_name = self.image.removeprefix("template://")
            config["base"] = [f"template:_images/{tpl_name}"]
        elif self.image.startswith("template:"):
            config["base"] = [self.image]
        else:
            config["images"] = [{"location": self.image}]
        return yaml.safe_dump(config, sort_keys=False, default_flow_style=False)


class ExecResult(BaseModel):
    """Result of a non-interactive command execution."""

    returncode: int
    stdout: str = ""
    stderr: str = ""
