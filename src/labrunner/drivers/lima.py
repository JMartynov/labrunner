"""Lima driver: zero-mount Ubuntu VM via limactl + asyncssh."""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
from pathlib import Path

import asyncssh

from ..artifact_bridge import ArtifactBridge
from ..driver import PtyTransport
from ..errors import (
    DriverNotAvailableError,
    GuardrailError,
    SandboxError,
    WaitTimeoutError,
)
from ..models import ExecResult, LimaSpec, SessionSpec
from ..pty_controller import PtyController
from ..terminal_capture import TerminalCapture

__all__ = ["LimaDriver", "LimaSession"]


async def _cleanup_vm(name: str) -> None:
    """Best-effort ``limactl stop/delete`` of an ephemeral VM."""
    for args in (("stop", "--force", name), ("delete", "--force", name)):
        with contextlib.suppress(Exception):
            proc = await asyncio.create_subprocess_exec(
                "limactl",
                *args,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()


def _parse_ssh_config(text: str) -> dict[str, str]:
    """Parse the output of ``limactl show-ssh --format=config``."""
    cfg: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            cfg.setdefault(parts[0].lower(), parts[1].strip())
    return cfg


class _SshPtyTransport(PtyTransport):
    """Expose an asyncssh process channel as a :class:`PtyTransport`."""

    def __init__(self, process: asyncssh.SSHClientProcess) -> None:
        self._process = process
        self._buffer = ""
        self._lock = asyncio.Lock()
        self._notify = asyncio.Event()
        self._eof = False
        self._closed = False
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        try:
            while True:
                data = await self._process.stdout.read(4096)
                if not data:
                    break
                if isinstance(data, bytes):
                    data = data.decode("utf-8", errors="replace")
                async with self._lock:
                    self._buffer += data
                self._notify.set()
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        finally:
            self._eof = True
            self._notify.set()

    async def read(self, size: int = 4096) -> str:
        if not self._buffer and not self._eof:
            self._notify.clear()
            try:
                await asyncio.wait_for(self._notify.wait(), timeout=0.1)
            except asyncio.TimeoutError:
                pass
        async with self._lock:
            if not self._buffer:
                return ""
            out = self._buffer[:size]
            self._buffer = self._buffer[size:]
            return out

    async def write(self, data: str) -> None:
        self._process.stdin.write(data)
        await self._process.stdin.drain()

    async def resize(self, cols: int, rows: int) -> None:
        self._process.change_terminal_size(cols, rows)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await self._reader
        with contextlib.suppress(Exception):
            self._process.terminate()
        with contextlib.suppress(Exception):
            await self._process.wait_closed()


class LimaSession:
    """Live session against an isolated Lima VM."""

    def __init__(
        self,
        spec: LimaSpec,
        connection: asyncssh.SSHClientConnection,
        sftp: asyncssh.SFTPClient,
        artifacts: ArtifactBridge,
    ) -> None:
        self.spec = spec
        self._conn = connection
        self._sftp = sftp
        self._artifacts = artifacts

    @property
    def artifacts(self) -> ArtifactBridge:
        return self._artifacts

    @staticmethod
    async def _drain(
        proc: asyncssh.SSHClientProcess,
    ) -> tuple[str, str]:
        stderr_coro = (
            proc.stderr.read() if proc.stderr is not None else asyncio.sleep(0, result="")
        )
        stdout, stderr = await asyncio.gather(proc.stdout.read(), stderr_coro)
        await proc.wait()
        return stdout or "", stderr or ""

    async def run(
        self,
        command: str,
        check: bool = False,
        timeout: float | None = None,
    ) -> ExecResult:
        proc = await self._conn.create_process(command, encoding="utf-8")
        try:
            stdout, stderr = await asyncio.wait_for(self._drain(proc), timeout=timeout)
        except asyncio.TimeoutError as exc:
            proc.terminate()
            with contextlib.suppress(Exception):
                await proc.wait_closed()
            raise WaitTimeoutError(
                f"command timed out after {timeout}s: {command!r}"
            ) from exc
        returncode = proc.exit_status if proc.exit_status is not None else -1
        result = ExecResult(
            returncode=returncode, stdout=stdout, stderr=stderr
        )
        if check and result.returncode != 0:
            raise SandboxError(
                f"command failed ({result.returncode}): {command!r}\n{result.stderr}"
            )
        return result

    async def open_pty(
        self,
        command: str,
        cols: int = 100,
        rows: int = 28,
    ) -> PtyController:
        process = await self._conn.create_process(
            command,
            term_type="xterm-256color",
            term_size=(cols, rows),
            encoding="utf-8",
        )
        transport = _SshPtyTransport(process)
        return PtyController(transport, TerminalCapture(cols=cols, rows=rows))

    async def close(self) -> None:
        if self._sftp is not None:
            with contextlib.suppress(Exception):
                self._sftp.exit()
            self._sftp = None  # type: ignore[assignment]
        if self._conn is not None:
            self._conn.close()
            with contextlib.suppress(Exception):
                await self._conn.wait_closed()
            self._conn = None  # type: ignore[assignment]
        if self.spec.ephemeral:
            await _cleanup_vm(self.spec.name)


class LimaDriver:
    """Boot zero-mount Lima VMs and connect to them over asyncssh."""

    async def start_session(self, spec: SessionSpec) -> LimaSession:
        if not isinstance(spec, LimaSpec):
            raise DriverNotAvailableError(
                f"LimaDriver cannot handle {type(spec).__name__}"
            )
        if spec.mounts:
            raise GuardrailError("LimaSpec.mounts must be empty (zero host leakage)")
        started = False
        try:
            await self._start_vm(spec.name, spec.to_lima_yaml())
            started = True
            cfg = await self._show_ssh(spec.name)
            conn = await self._connect(cfg)
            sftp = await conn.start_sftp_client()
            bridge = ArtifactBridge(
                sftp=sftp,
                stage_dir=spec.stage_dir,
                remote_root=spec.work_dir,
                allowed_roots=(spec.work_dir,),
            )
            return LimaSession(
                spec=spec, connection=conn, sftp=sftp, artifacts=bridge
            )
        except Exception:
            if started and spec.ephemeral:
                await _cleanup_vm(spec.name)
            raise

    @staticmethod
    async def _start_vm(name: str, yaml_text: str) -> None:
        with tempfile.NamedTemporaryFile(
            "w",
            suffix=".yaml",
            prefix=f"labrunner-{name}-",
            delete=False,
            encoding="utf-8",
        ) as fh:
            fh.write(yaml_text)
            path = Path(fh.name)
        try:
            proc = await asyncio.create_subprocess_exec(
                "limactl",
                "start",
                "--name",
                name,
                "--tty=false",
                str(path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _out, err = await proc.communicate()
            if proc.returncode != 0:
                raise SandboxError(
                    f"limactl start failed for {name!r} ({proc.returncode}): "
                    f"{err.decode('utf-8', errors='replace').strip()}"
                )
        finally:
            with contextlib.suppress(Exception):
                path.unlink()

    @staticmethod
    async def _show_ssh(name: str) -> dict[str, str]:
        proc = await asyncio.create_subprocess_exec(
            "limactl",
            "show-ssh",
            "--format=config",
            name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate()
        if proc.returncode != 0:
            raise SandboxError(
                f"limactl show-ssh failed for {name!r} ({proc.returncode}): "
                f"{err.decode('utf-8', errors='replace').strip()}"
            )
        cfg = _parse_ssh_config(out.decode("utf-8", errors="replace"))
        for key in ("hostname", "port", "user"):
            if key not in cfg:
                raise SandboxError(
                    f"limactl show-ssh config missing {key!r}: {cfg!r}"
                )
        return cfg

    @staticmethod
    async def _connect(
        cfg: dict[str, str],
        attempts: int = 60,
        delay: float = 1.0,
    ) -> asyncssh.SSHClientConnection:
        host = cfg["hostname"].strip('"')
        port = int(cfg["port"].strip('"'))
        user = cfg["user"].strip('"')
        client_keys = None
        identity = cfg.get("identityfile")
        if identity:
            client_keys = [str(Path(identity.strip('"')).expanduser())]
        last: Exception | None = None
        for _ in range(attempts):
            try:
                return await asyncssh.connect(
                    host,
                    port=port,
                    username=user,
                    client_keys=client_keys,
                    known_hosts=None,
                    encoding="utf-8",
                )
            except (OSError, asyncssh.Error) as exc:
                last = exc
                await asyncio.sleep(delay)
        raise SandboxError(
            f"could not connect to Lima VM at {host}:{port} after "
            f"{attempts} attempts: {last}"
        )
