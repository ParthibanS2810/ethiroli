"""Built-in local speech synthesizer using espeak-ng (with harmonic fallback)."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

from ..config import DataDir, RuntimeConfig
from ..presets import synthesize_harmonic_wav
from .base import LicenseTier, SynthParams, TtsBackend
from .catalog import OMNIVOICE_LANGS


def _espeak_pitch(meta: dict) -> int:
    age = int(meta.get("age") or 30)
    gender = str(meta.get("gender") or "").lower()
    if age < 14:
        return 78
    if gender == "female":
        return 66 if age < 25 else 58
    if age >= 60:
        return 30
    return 40


def _espeak_voice(lang: str, meta: dict) -> str:
    base = {
        "zh": "cmn",
        "ja": "ja",
        "ko": "ko",
        "uk": "uk",
        "ar": "ar",
    }.get(lang, lang)
    age = int(meta.get("age") or 30)
    gender = str(meta.get("gender") or "").lower()
    if age < 14:
        return f"{base}+f4"
    if gender == "female":
        return f"{base}+f3"
    if age >= 60:
        return f"{base}+m7"
    return f"{base}+m3"


class PreviewTtsBackend(TtsBackend):
    """Local espeak-ng synthesizer so real speech works immediately before neural downloads."""

    name = "preview"
    label = "Built-in Local Speech (espeak-ng)"
    license_tier = LicenseTier.PERMISSIVE
    license_name = "GPL-3.0 (System espeak-ng) / Apache-2.0"
    languages = OMNIVOICE_LANGS
    supports_design = True

    def status(self) -> str:
        return "ready"

    def available(self) -> bool:
        return True

    def configure(self, runtime: RuntimeConfig, data: DataDir) -> None:
        return None

    async def synthesize(self, text: str, lang: str, reference: Path, params: SynthParams) -> Path:
        meta: dict = {}
        meta_file = reference.parent / "voice.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass

        espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        if espeak:
            params.out_path.parent.mkdir(parents=True, exist_ok=True)
            voice = _espeak_voice(lang, meta)
            pitch = _espeak_pitch(meta)
            speed_wpm = max(90, min(280, int(round(165.0 / max(0.5, params.duration_factor)))))
            proc = await asyncio.create_subprocess_exec(
                espeak,
                "-v",
                voice,
                "-p",
                str(pitch),
                "-s",
                str(speed_wpm),
                "-w",
                str(params.out_path),
                text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, err = await proc.communicate()
            if proc.returncode == 0 and params.out_path.is_file() and params.out_path.stat().st_size > 44:
                return params.out_path
            # Retry with plain language code if voice variant isn't present
            proc2 = await asyncio.create_subprocess_exec(
                espeak,
                "-v",
                lang,
                "-p",
                str(pitch),
                "-s",
                str(speed_wpm),
                "-w",
                str(params.out_path),
                text,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc2.communicate()
            if proc2.returncode == 0 and params.out_path.is_file() and params.out_path.stat().st_size > 44:
                return params.out_path

        pitch_hz = float(meta.get("pitch_hz", 175.0))
        dur = max(1.2, min(8.0, len(text.strip()) * 0.055 * params.duration_factor))
        return synthesize_harmonic_wav(params.out_path, pitch_hz=pitch_hz, duration_s=dur)

    async def design(self, text: str, lang: str, description: str, out_path: Path) -> Path:
        return await self.synthesize(text, lang, out_path, SynthParams(out_path=out_path))

    async def shutdown(self) -> None:
        return None
