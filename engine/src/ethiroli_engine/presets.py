"""Built-in multilingual sample voices across all ages for immediate out-of-the-box studio use."""

from __future__ import annotations

import json
import math
import struct
import time
import wave
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SampleVoicePreset:
    id: str
    name: str
    lang: str
    age: int
    age_group: str
    gender: str
    pitch_hz: float
    description: str


SAMPLE_VOICES: tuple[SampleVoicePreset, ...] = (
    SampleVoicePreset(
        id="kural-ta",
        name="Kural (குரல்)",
        lang="ta",
        age=24,
        age_group="Young Adult",
        gender="Female",
        pitch_hz=215.0,
        description="Warm, clear Tamil studio narrator voice",
    ),
    SampleVoicePreset(
        id="arjun-hi",
        name="Arjun (अर्जुन)",
        lang="hi",
        age=35,
        age_group="Adult",
        gender="Male",
        pitch_hz=122.0,
        description="Balanced Hindi documentary and dubbing voice",
    ),
    SampleVoicePreset(
        id="kavya-te",
        name="Kavya (కావ్య)",
        lang="te",
        age=17,
        age_group="Teen",
        gender="Female",
        pitch_hz=240.0,
        description="Energetic Telugu youth conversational voice",
    ),
    SampleVoicePreset(
        id="thatha-ta",
        name="Thatha (தாத்தா)",
        lang="ta",
        age=68,
        age_group="Senior",
        gender="Male",
        pitch_hz=105.0,
        description="Deep, calm elder Tamil storyteller voice",
    ),
    SampleVoicePreset(
        id="maya-en",
        name="Maya",
        lang="en",
        age=9,
        age_group="Child",
        gender="Female",
        pitch_hz=285.0,
        description="Bright child voice for stories and animation",
    ),
    SampleVoicePreset(
        id="dev-ml",
        name="Dev (ദേവ്)",
        lang="ml",
        age=46,
        age_group="Mature Adult",
        gender="Male",
        pitch_hz=115.0,
        description="Rich Malayalam & English bilingual baritone",
    ),
)


def synthesize_harmonic_wav(
    out_path: Path,
    *,
    pitch_hz: float = 165.0,
    duration_s: float = 2.5,
    sample_rate: int = 24_000,
) -> Path:
    """Generate a clean 16-bit PCM WAV with speech-like syllable envelopes."""
    n_samples = max(1, int(sample_rate * duration_s))
    frames = bytearray()
    for i in range(n_samples):
        t = i / sample_rate
        # Syllable cadence (~4 Hz) + natural vibrato
        syllable = 0.5 + 0.5 * math.sin(2.0 * math.pi * 3.8 * t)
        env = min(1.0, t / 0.04) * min(1.0, (duration_s - t) / 0.05) * (0.25 + 0.75 * syllable)
        f0 = pitch_hz * (1.0 + 0.015 * math.sin(2.0 * math.pi * 5.2 * t))
        sig = (
            0.55 * math.sin(2.0 * math.pi * f0 * t)
            + 0.25 * math.sin(2.0 * math.pi * 2.0 * f0 * t)
            + 0.12 * math.sin(2.0 * math.pi * 3.0 * f0 * t)
        )
        val = max(-0.95, min(0.95, 0.35 * env * sig))
        frames.extend(struct.pack("<h", int(val * 32767.0)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return out_path


def seed_sample_voices(voices_dir: Path) -> int:
    """Populate 6 multi-age multilingual sample voices when voices_dir is empty."""
    voices_dir.mkdir(parents=True, exist_ok=True)
    existing = [p for p in voices_dir.iterdir() if p.is_dir()]
    if existing:
        return 0

    now = int(time.time())
    created = 0
    for preset in SAMPLE_VOICES:
        vdir = voices_dir / preset.id
        vdir.mkdir(parents=True, exist_ok=True)
        meta = {
            "id": preset.id,
            "name": preset.name,
            "lang": preset.lang,
            "age": preset.age,
            "age_group": preset.age_group,
            "gender": preset.gender,
            "pitch_hz": preset.pitch_hz,
            "description": preset.description,
            "sample": True,
            "created_at": now,
        }
        (vdir / "voice.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        synthesize_harmonic_wav(vdir / "reference.wav", pitch_hz=preset.pitch_hz, duration_s=3.2)
        created += 1
    return created
