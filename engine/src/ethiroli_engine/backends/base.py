"""Text-to-speech backend interfaces and isolated worker-backed implementation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from ..config import DataDir, RuntimeConfig
from ..registry import EngineError
from ..workerproc import WorkerClient, WorkerOutOfMemory, child_env, isolated_flags


class LicenseTier(str, Enum):
    PERMISSIVE = "permissive"
    NON_COMMERCIAL = "non_commercial"
    COPYLEFT = "copyleft"


@dataclass(frozen=True)
class SynthParams:
    out_path: Path
    temperature: float = 0.8
    expressiveness: float = 0.8
    duration_factor: float = 1.0
    quality: str = "best"
    reference_text: str | None = None


class TtsBackend(ABC):
    """Abstract interface for any speech synthesis / voice-cloning backend."""

    name: str
    label: str
    license_tier: LicenseTier
    license_name: str
    languages: frozenset[str]
    supports_design: bool = False

    @abstractmethod
    def status(self) -> str: ...

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def configure(self, runtime: RuntimeConfig, data: DataDir) -> None: ...

    @abstractmethod
    async def synthesize(self, text: str, lang: str, reference: Path, params: SynthParams) -> Path: ...

    @abstractmethod
    async def design(self, text: str, lang: str, description: str, out_path: Path) -> Path: ...

    @abstractmethod
    async def shutdown(self) -> None: ...


class WorkerTtsBackend(TtsBackend):
    """TtsBackend backed by a lazy-loaded isolated Python worker subprocess."""

    def __init__(
        self,
        *,
        name: str,
        label: str,
        license_tier: LicenseTier,
        license_name: str,
        languages: frozenset[str],
        worker_script: Path,
        required_files: tuple[str, ...],
        supports_design: bool = False,
        min_vram_gb: float = 0.0,
    ) -> None:
        self.name = name
        self.label = label
        self.license_tier = license_tier
        self.license_name = license_name
        self.languages = languages
        self.worker_script = worker_script
        self.required_files = required_files
        self.supports_design = supports_design
        self.min_vram_gb = min_vram_gb

        self._runtime = RuntimeConfig()
        self._data: DataDir | None = None
        self._status = "missing"
        self._client: WorkerClient | None = None
        self._force_cpu = False

    def status(self) -> str:
        return self._status

    def available(self) -> bool:
        return self._status in ("idle", "ready")

    def _installed(self) -> bool:
        if self._data and self.name in self._data.disabled_components():
            return False
        py = self._runtime.python_for(self.name)
        model_dir = self._runtime.model_dir(self.name)
        if not py or not model_dir or not py.is_file() or not model_dir.is_dir():
            return False
        if not (model_dir / ".ethiroli-setup-ok").is_file():
            return False
        return all((model_dir / f).is_file() for f in self.required_files)

    def _fits_device(self) -> bool:
        if self.min_vram_gb <= 0:
            return True
        if self._runtime.backend in ("mps", "cpu"):
            return True
        vram = self._runtime.vram_gb
        return vram == 0.0 or vram >= (self.min_vram_gb - 0.5)

    def configure(self, runtime: RuntimeConfig, data: DataDir) -> None:
        self._runtime = runtime
        self._data = data
        if not self._installed():
            self._status = "missing"
        elif not self._fits_device():
            self._status = "no_memory"
        elif self._client and self._client.alive:
            self._status = "ready"
        else:
            self._status = "idle"

    def _device(self) -> str:
        if self._force_cpu:
            return "cpu"
        b = self._runtime.backend
        return b if b in ("cuda", "mps", "cpu") else "cpu"

    def _ensure_client(self) -> WorkerClient:
        if self._client is None:
            py = self._runtime.python_for(self.name)
            model_dir = self._runtime.model_dir(self.name)
            if not py or not model_dir:
                raise EngineError("not_ready", f"Backend {self.name} is not configured")
            argv = [
                str(py),
                *isolated_flags(),
                str(self.worker_script),
                "--model-dir",
                str(model_dir),
                "--device",
                self._device(),
            ]
            self._client = WorkerClient(
                name=self.name,
                argv=argv,
                env=child_env(),
                on_exit=self._on_worker_exit,
            )
        return self._client

    def _on_worker_exit(self) -> None:
        if self._status == "ready":
            self._status = "idle"

    async def synthesize(self, text: str, lang: str, reference: Path, params: SynthParams) -> Path:
        if not self.available():
            raise EngineError("not_ready", f"Backend {self.label} is {self._status}")
        if lang not in self.languages:
            raise EngineError("bad_request", f"{self.label} does not support language '{lang}'")

        client = self._ensure_client()
        payload: dict[str, Any] = {
            "text": text,
            "lang": lang,
            "reference": str(reference),
            "out_path": str(params.out_path),
            "temperature": params.temperature,
            "expressiveness": params.expressiveness,
            "duration_factor": params.duration_factor,
            "quality": params.quality,
            "reference_text": params.reference_text,
        }
        try:
            self._status = "loading" if not client.alive else "ready"
            await client.call("synthesize", payload)
            self._status = "ready"
            return params.out_path
        except WorkerOutOfMemory as exc:
            if not self._force_cpu and self._device() != "cpu":
                self._force_cpu = True
                await self.shutdown()
                client = self._ensure_client()
                await client.call("synthesize", payload, retry_on_oom=False)
                self._status = "ready"
                return params.out_path
            self._status = "no_memory"
            raise EngineError("no_memory", f"{self.label} ran out of memory", str(exc)) from exc

    async def design(self, text: str, lang: str, description: str, out_path: Path) -> Path:
        if not self.supports_design:
            raise EngineError("bad_request", f"{self.label} does not support voice design")
        if not self.available():
            raise EngineError("not_ready", f"Backend {self.label} is {self._status}")
        client = self._ensure_client()
        await client.call(
            "design",
            {"text": text, "lang": lang, "description": description, "out_path": str(out_path)},
        )
        self._status = "ready"
        return out_path

    async def shutdown(self) -> None:
        if self._client is not None:
            await self._client.stop()
            self._client = None
        if self._status == "ready":
            self._status = "idle"
