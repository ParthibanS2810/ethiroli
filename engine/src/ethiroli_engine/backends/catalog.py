"""Built-in TTS backend catalog and language-aware backend selection."""

from __future__ import annotations

from pathlib import Path

from ..config import DataDir, RuntimeConfig
from ..registry import EngineError
from .base import LicenseTier, TtsBackend, WorkerTtsBackend

WORKERS_DIR = Path(__file__).resolve().parent / "workers"

# OmniVoice: 61 languages with strong Indic coverage (Tamil, Hindi, Telugu, Malayalam, Kannada, etc.)
OMNIVOICE_LANGS = frozenset(
    {
        "en", "zh", "ja", "es", "fr", "de", "ru", "pt", "yue", "th", "it", "ko", "vi", "id",
        "no", "ca", "hr", "lt", "sk", "sv", "el", "nl", "bg", "sr", "uk", "be", "da", "kk",
        "lv", "sl", "ar", "et", "pl", "bs", "is", "mt", "eu", "fi", "ta", "sw", "fa", "bn",
        "as", "mn", "hu", "ba", "te", "ur", "gl", "ml", "ka", "mr", "cs", "pa", "cy", "kn",
        "tr", "hi", "uz", "ne", "ro",
    }
)

# VoxCPM2: Apache-2.0, 30 languages (includes Hindi, excludes Tamil/Telugu)
VOXCPM_LANGS = frozenset(
    {
        "ar", "zh", "da", "nl", "en", "fi", "fr", "de", "el", "he", "hi", "id", "it", "ja",
        "km", "ko", "lo", "ms", "no", "pl", "pt", "ru", "es", "sw", "sv", "tl", "th", "tr", "vi",
    }
)

# Chatterbox Multilingual: MIT, 23 languages (includes Hindi, excludes Tamil/Telugu)
CHATTERBOX_LANGS = frozenset(
    {
        "ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms",
        "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh",
    }
)


def default_backends() -> list[TtsBackend]:
    """Instantiate the default clean-room TTS backend catalog."""
    from .preview import PreviewTtsBackend

    return [
        WorkerTtsBackend(
            name="omnivoice",
            label="OmniVoice",
            license_tier=LicenseTier.NON_COMMERCIAL,
            license_name="CC BY-NC 4.0 + Boson Higgs Audio 2 Community License",
            languages=OMNIVOICE_LANGS,
            worker_script=WORKERS_DIR / "omnivoice_worker.py",
            required_files=("config.json",),
            supports_design=True,
            min_vram_gb=4.0,
        ),
        WorkerTtsBackend(
            name="voxcpm",
            label="VoxCPM2",
            license_tier=LicenseTier.PERMISSIVE,
            license_name="Apache-2.0",
            languages=VOXCPM_LANGS,
            worker_script=WORKERS_DIR / "voxcpm_worker.py",
            required_files=("model.safetensors", "audiovae.pth", "config.json"),
            supports_design=True,
            min_vram_gb=8.0,
        ),
        WorkerTtsBackend(
            name="chatterbox",
            label="Chatterbox Multilingual",
            license_tier=LicenseTier.PERMISSIVE,
            license_name="MIT",
            languages=CHATTERBOX_LANGS,
            worker_script=WORKERS_DIR / "chatterbox_worker.py",
            required_files=("t3_mtl23ls_v2.safetensors", "s3gen.pt", "ve.pt", "conds.pt"),
            supports_design=False,
            min_vram_gb=4.0,
        ),
        PreviewTtsBackend(),
    ]


class BackendRegistry:
    """Selects and manages TTS backends for synthesis and voice design."""

    def __init__(self, backends: list[TtsBackend] | None = None) -> None:
        self._backends: list[TtsBackend] = backends if backends is not None else default_backends()

    def configure(self, runtime: RuntimeConfig, data: DataDir) -> None:
        for b in self._backends:
            b.configure(runtime, data)

    def all(self) -> list[TtsBackend]:
        return list(self._backends)

    def get(self, name: str) -> TtsBackend | None:
        for b in self._backends:
            if b.name == name:
                return b
        return None

    def supported_languages(self) -> list[str]:
        langs: set[str] = set()
        for b in self._backends:
            if b.status() != "missing":
                langs.update(b.languages)
        return sorted(langs)

    def select(self, lang: str, preferred: str | None = None) -> TtsBackend:
        """Select the best available backend for `lang`, honoring `preferred` if specified."""
        if preferred:
            b = self.get(preferred)
            if b is None:
                raise EngineError("not_found", f"Unknown speech model: {preferred}")
            if not b.available():
                raise EngineError("not_ready", f"Speech model {b.label} is {b.status()}")
            if lang not in b.languages:
                raise EngineError("bad_request", f"{b.label} does not support language '{lang}'")
            return b

        for b in self._backends:
            if b.available() and lang in b.languages:
                return b

        # Check if any installed (but unavailable) or non-supporting backend explains why
        installed = [b for b in self._backends if b.status() != "missing"]
        if not installed:
            raise EngineError("not_ready", "No speech synthesis models are installed")
        if any(lang in b.languages for b in installed):
            raise EngineError("not_ready", f"No available model for '{lang}' (check VRAM/status)")
        raise EngineError("bad_request", f"No installed model supports language '{lang}'")

    def status_summary(self) -> list[dict[str, object]]:
        return [
            {
                "name": b.name,
                "label": b.label,
                "status": b.status(),
                "license_tier": b.license_tier.value,
                "license_name": b.license_name,
                "supports_design": b.supports_design,
                "languages": sorted(b.languages),
            }
            for b in self._backends
        ]

    async def shutdown(self) -> None:
        for b in self._backends:
            await b.shutdown()
