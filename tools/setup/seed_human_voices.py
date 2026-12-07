"""Generate real human-sounding reference clips for all 6 sample voices using OmniVoice."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from omnivoice import OmniVoice

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "runtime" / "models" / "omnivoice"
VOICES_DIR = ROOT / "data" / "voices"

PRESETS = [
    {
        "id": "kural-ta",
        "name": "Kural (குரல்)",
        "lang": "ta",
        "age": 24,
        "age_group": "Young Adult",
        "gender": "Female",
        "pitch_hz": 215.0,
        "description": "Warm, clear Tamil studio narrator voice",
        "instruct": "female, young adult, moderate pitch, indian accent",
        "ref_text": "வணக்கம்! இது எதிரொலி, உங்கள் கணினியிலேயே இயங்கும் முழுமையான குரல் தளம்.",
    },
    {
        "id": "arjun-hi",
        "name": "Arjun (अर्जुन)",
        "lang": "hi",
        "age": 35,
        "age_group": "Adult",
        "gender": "Male",
        "pitch_hz": 122.0,
        "description": "Balanced Hindi documentary and dubbing voice",
        "instruct": "male, middle-aged, low pitch, indian accent",
        "ref_text": "नमस्ते! यह एतिरोली है, आपका स्थानीय और सुरक्षित वॉइस स्टूडियो।",
    },
    {
        "id": "kavya-te",
        "name": "Kavya (కావ్య)",
        "lang": "te",
        "age": 17,
        "age_group": "Teen",
        "gender": "Female",
        "pitch_hz": 240.0,
        "description": "Energetic Telugu youth conversational voice",
        "instruct": "female, teenager, high pitch, indian accent",
        "ref_text": "నమస్కారం! ఇది ఎతిరోలి, మీ కంప్యూటర్‌లోనే నడిచే స్థానిక వాయిస్ స్టూడియో.",
    },
    {
        "id": "thatha-ta",
        "name": "Thatha (தாத்தா)",
        "lang": "ta",
        "age": 68,
        "age_group": "Senior",
        "gender": "Male",
        "pitch_hz": 105.0,
        "description": "Deep, calm elder Tamil storyteller voice",
        "instruct": "male, elderly, very low pitch, indian accent",
        "ref_text": "வணக்கம் நண்பர்களே, இது நம் எதிரொலி குரல் தளம்.",
    },
    {
        "id": "maya-en",
        "name": "Maya",
        "lang": "en",
        "age": 9,
        "age_group": "Child",
        "gender": "Female",
        "pitch_hz": 285.0,
        "description": "Bright child voice for stories and animation",
        "instruct": "female, child, high pitch",
        "ref_text": "Hello! Welcome to Ethiroli, your local voice studio for stories and creative dubbing.",
    },
    {
        "id": "dev-ml",
        "name": "Dev (ദേവ്)",
        "lang": "ml",
        "age": 46,
        "age_group": "Mature Adult",
        "gender": "Male",
        "pitch_hz": 115.0,
        "description": "Rich Malayalam & English bilingual baritone",
        "instruct": "male, middle-aged, moderate pitch, indian accent",
        "ref_text": "നമസ്കാരം! എതിരോലിയിലേക്ക് സ്വാഗതം.",
    },
]


def main() -> int:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    print(f"Loading OmniVoice from {MODEL_DIR} on {device} ({dtype})...", flush=True)
    model = OmniVoice.from_pretrained(str(MODEL_DIR), device_map=device, dtype=dtype)
    sr = getattr(model, "sampling_rate", 24_000)
    now = int(time.time())

    for p in PRESETS:
        vdir = VOICES_DIR / p["id"]
        vdir.mkdir(parents=True, exist_ok=True)
        print(f"Generating human reference for {p['id']} ({p['lang']}, {p['age_group']})...", flush=True)
        audio = model.generate(
            text=p["ref_text"],
            language=p["lang"],
            instruct=p["instruct"],
            num_step=24,
        )
        arr = np.asarray(audio[0] if isinstance(audio, (list, tuple)) else audio, dtype=np.float32).squeeze()
        sf.write(str(vdir / "reference.wav"), arr, sr, subtype="PCM_16")
        (vdir / "reference.txt").write_text(p["ref_text"], encoding="utf-8")

        meta = {
            "id": p["id"],
            "name": p["name"],
            "lang": p["lang"],
            "age": p["age"],
            "age_group": p["age_group"],
            "gender": p["gender"],
            "pitch_hz": p["pitch_hz"],
            "description": p["description"],
            "sample": True,
            "created_at": now,
        }
        (vdir / "voice.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    print("All 6 human sample voices generated cleanly!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
