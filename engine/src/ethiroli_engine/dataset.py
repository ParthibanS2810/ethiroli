"""Dataset ingestion, WAV quality assessment, and readiness scoring for Ethiroli."""

from __future__ import annotations

import array
import json
import math
import shutil
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MIN_SAMPLE_RATE = 16_000
MIN_DURATION_BAD_S = 3.0
MIN_DURATION_WARN_S = 10.0
CLIP_BAD_PCT = 0.5
SNR_BAD_DB = 15.0
SILENCE_BAD_PCT = 75.0


@dataclass(frozen=True)
class RecordingMetrics:
    duration_s: float
    sample_rate: int
    channels: int
    peak: float
    clipping_pct: float
    rms_db: float
    noise_floor_db: float
    snr_db: float
    silence_pct: float
    verdict: str  # ok | warn | bad
    issues: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration_s": round(self.duration_s, 3),
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "peak": round(self.peak, 4),
            "clipping_pct": round(self.clipping_pct, 3),
            "rms_db": round(self.rms_db, 2),
            "noise_floor_db": round(self.noise_floor_db, 2),
            "snr_db": round(self.snr_db, 2),
            "silence_pct": round(self.silence_pct, 2),
            "verdict": self.verdict,
            "issues": self.issues,
        }


def _read_pcm16_mono(path: Path) -> tuple[int, int, list[float]]:
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if sw != 2:
        raise ValueError(f"Only 16-bit PCM WAV supported directly (got {sw * 8}-bit)")
    samples_i16 = array.array("h")
    samples_i16.frombytes(raw)
    scale = 1.0 / 32768.0
    if ch == 1:
        mono = [s * scale for s in samples_i16]
    else:
        mono = [
            sum(samples_i16[i : i + ch]) * scale / ch
            for i in range(0, len(samples_i16) - ch + 1, ch)
        ]
    return sr, ch, mono


def assess_recording(path: Path) -> RecordingMetrics:
    """Measure SNR, clipping, silence, and duration of a WAV recording."""
    sr, ch, mono = _read_pcm16_mono(path)
    if not mono or sr <= 0:
        return RecordingMetrics(0.0, sr, ch, 0.0, 0.0, -120.0, -120.0, 0.0, 100.0, "bad", ["Empty audio"])

    dur = len(mono) / sr
    peak = max(abs(s) for s in mono)
    clip_thresh = max(0.95, 0.999 * peak) if peak >= 0.95 else 1.1
    clipped = sum(1 for s in mono if abs(s) >= clip_thresh)
    clipping_pct = 100.0 * clipped / len(mono)

    rms = math.sqrt(sum(s * s for s in mono) / len(mono))
    rms_db = -120.0 if rms <= 1e-6 else 20.0 * math.log10(rms)

    # 20 ms frame energies for noise floor / speech SNR / silence %
    frame_len = max(1, int(sr * 0.02))
    frame_dbs: list[float] = []
    silent_frames = 0
    for i in range(0, len(mono), frame_len):
        chunk = mono[i : i + frame_len]
        f_rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        db = -120.0 if f_rms <= 1e-6 else 20.0 * math.log10(f_rms)
        if db < -45.0:
            silent_frames += 1
        if db > -90.0:
            frame_dbs.append(db)

    total_frames = max(1, (len(mono) + frame_len - 1) // frame_len)
    silence_pct = 100.0 * silent_frames / total_frames

    if frame_dbs:
        frame_dbs.sort()
        noise_floor_db = frame_dbs[max(0, int(0.10 * (len(frame_dbs) - 1)))]
        speech_db = frame_dbs[max(0, int(0.90 * (len(frame_dbs) - 1)))]
        snr_db = max(0.0, speech_db - noise_floor_db)
    else:
        noise_floor_db = -120.0
        snr_db = 0.0

    issues: list[str] = []
    verdict = "ok"
    if sr < MIN_SAMPLE_RATE:
        issues.append(f"Sample rate {sr} Hz < {MIN_SAMPLE_RATE} Hz")
        verdict = "bad"
    if dur < MIN_DURATION_BAD_S:
        issues.append(f"Too short ({dur:.1f}s < {MIN_DURATION_BAD_S}s)")
        verdict = "bad"
    elif dur < MIN_DURATION_WARN_S and verdict == "ok":
        issues.append(f"Short clip ({dur:.1f}s < {MIN_DURATION_WARN_S}s)")
        verdict = "warn"
    if peak < 0.006:
        issues.append("Audio level too quiet")
        verdict = "bad"
    if clipping_pct > CLIP_BAD_PCT:
        issues.append(f"Clipping detected ({clipping_pct:.2f}%)")
        verdict = "bad"
    if snr_db < SNR_BAD_DB:
        issues.append(f"Low SNR ({snr_db:.1f} dB < {SNR_BAD_DB} dB)")
        if verdict == "ok":
            verdict = "warn"
    if silence_pct > SILENCE_BAD_PCT:
        issues.append(f"Mostly silence ({silence_pct:.1f}%)")
        verdict = "bad"

    return RecordingMetrics(
        duration_s=dur,
        sample_rate=sr,
        channels=ch,
        peak=peak,
        clipping_pct=clipping_pct,
        rms_db=rms_db,
        noise_floor_db=noise_floor_db,
        snr_db=snr_db,
        silence_pct=silence_pct,
        verdict=verdict,
        issues=issues,
    )


def readiness_tier(total_seconds: float) -> str:
    mins = total_seconds / 60.0
    if mins < 0.5:
        return "too_short"
    if mins < 3.0:
        return "zero_shot"
    if mins < 10.0:
        return "trainable"
    return "great"


def dataset_summary(voice_dir: Path) -> dict[str, Any]:
    ds_dir = voice_dir / "dataset"
    meta_file = ds_dir / "meta.json"
    parts: list[dict[str, Any]] = []
    if meta_file.is_file():
        try:
            parts = json.loads(meta_file.read_text(encoding="utf-8")).get("parts", [])
        except (OSError, json.JSONDecodeError):
            parts = []
    total_s = sum(float(p.get("duration_s", 0.0)) for p in parts)
    return {
        "parts": parts,
        "count": len(parts),
        "total_seconds": round(total_s, 2),
        "tier": readiness_tier(total_s),
    }


def add_part(voice_dir: Path, src_wav: Path) -> dict[str, Any]:
    metrics = assess_recording(src_wav)
    if metrics.duration_s < 0.3 or metrics.sample_rate < MIN_SAMPLE_RATE:
        raise ValueError("Recording too short or sample rate below 16 kHz")

    ds_dir = voice_dir / "dataset"
    ds_dir.mkdir(parents=True, exist_ok=True)
    summary = dataset_summary(voice_dir)
    existing = summary["parts"]
    next_idx = max((int(p.get("index", 0)) for p in existing), default=0) + 1
    dest = ds_dir / f"part{next_idx:03d}.wav"
    shutil.copy2(src_wav, dest)

    # First good part becomes default reference.wav if missing
    ref = voice_dir / "reference.wav"
    if not ref.is_file():
        shutil.copy2(dest, ref)

    entry = {
        "index": next_idx,
        "file": dest.name,
        "duration_s": round(metrics.duration_s, 3),
        "verdict": metrics.verdict,
        "snr_db": round(metrics.snr_db, 2),
    }
    existing.append(entry)
    (ds_dir / "meta.json").write_text(json.dumps({"parts": existing}, indent=2), encoding="utf-8")
    return {"part": entry, "summary": dataset_summary(voice_dir)}


def remove_part(voice_dir: Path, file_name: str) -> dict[str, Any]:
    ds_dir = voice_dir / "dataset"
    meta_file = ds_dir / "meta.json"
    if not meta_file.is_file():
        return dataset_summary(voice_dir)
    parts = json.loads(meta_file.read_text(encoding="utf-8")).get("parts", [])
    kept = [p for p in parts if p.get("file") != file_name]
    target = ds_dir / Path(file_name).name
    if target.is_file():
        target.unlink()
    meta_file.write_text(json.dumps({"parts": kept}, indent=2), encoding="utf-8")
    return dataset_summary(voice_dir)
