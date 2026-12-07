"""Configuration, runtime discovery, and safe data-directory layout for Ethiroli."""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")

CORE_SPEECH_MODELS = ("voxcpm", "chatterbox", "omnivoice")


def validate_id(value: str, kind: str = "id") -> str:
    """Validate an identifier to prevent path traversal or invalid filenames."""
    if not value or not SAFE_ID_RE.match(value) or ".." in value:
        raise ValueError(f"Invalid {kind}: {value!r}")
    return value


@dataclass
class DataDir:
    """Manages Ethiroli's local data directory structure."""

    root: Path

    def __post_init__(self) -> None:
        self.root = self.root.expanduser().resolve()

    @property
    def voices(self) -> Path:
        return self.root / "voices"

    @property
    def outputs(self) -> Path:
        return self.root / "outputs"

    @property
    def books(self) -> Path:
        return self.root / "books"

    @property
    def tmp(self) -> Path:
        return self.root / "tmp"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def components_file(self) -> Path:
        return self.root / "components.json"

    def ensure_dirs(self) -> None:
        for d in (self.voices, self.outputs, self.books, self.tmp, self.logs, self.cache):
            d.mkdir(parents=True, exist_ok=True)

    def voice_dir(self, voice_id: str) -> Path:
        validate_id(voice_id, "voice_id")
        return self.voices / voice_id

    def disabled_components(self) -> set[str]:
        if not self.components_file.is_file():
            return set()
        try:
            data = json.loads(self.components_file.read_text(encoding="utf-8"))
            disabled = data.get("disabled", [])
            return {str(x) for x in disabled}
        except (OSError, json.JSONDecodeError):
            return set()

    def set_component_enabled(self, name: str, enabled: bool) -> set[str]:
        disabled = self.disabled_components()
        if enabled:
            disabled.discard(name)
        else:
            if name in CORE_SPEECH_MODELS:
                remaining = [m for m in CORE_SPEECH_MODELS if m != name and m not in disabled]
                if not remaining:
                    raise ValueError("Cannot disable the last active speech model")
            disabled.add(name)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp_path = self.components_file.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps({"disabled": sorted(disabled)}, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.components_file)
        return disabled


@dataclass
class RuntimeConfig:
    """Parsed runtime.toml configuration for Python interpreters and model paths."""

    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None) -> RuntimeConfig:
        if path is None or not path.is_file():
            return cls({})
        with path.open("rb") as f:
            return cls(tomllib.load(f))

    @property
    def backend(self) -> str:
        device = self.raw.get("device", {})
        return str(device.get("backend", "cpu")).lower()

    @property
    def vram_gb(self) -> float:
        device = self.raw.get("device", {})
        return float(device.get("vram_gb") or 0.0)

    @property
    def vendor(self) -> str:
        device = self.raw.get("device", {})
        return str(device.get("vendor", "")).lower()

    @property
    def runtime_root(self) -> Path | None:
        p = self.raw.get("paths", {}).get("runtime_root")
        return Path(p) if p else None

    def python_for(self, component: str) -> Path | None:
        p = self.raw.get("python", {}).get(component)
        return Path(p) if p else None

    def model_dir(self, name: str) -> Path | None:
        p = self.raw.get("paths", {}).get(f"{name}_model")
        if p:
            return Path(p)
        root = self.runtime_root
        return (root / "models" / name) if root else None
