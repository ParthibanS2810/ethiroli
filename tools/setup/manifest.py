"""Clean-room, license-tiered ML pack manifest for Ethiroli setup."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPack:
    id: str
    name: str
    venv: str
    python_version: str
    license_tier: str  # permissive | non_commercial | copyleft
    license_name: str
    source_repo: str
    description: str
    optional: bool = True


PACKS: tuple[ModelPack, ...] = (
    ModelPack(
        id="voxcpm",
        name="VoxCPM2 (48 kHz TTS & Design)",
        venv="voxcpm",
        python_version="3.14",
        license_tier="permissive",
        license_name="Apache-2.0",
        source_repo="openbmb/VoxCPM2",
        description="30-language 48 kHz voice cloning and text-guided voice design (includes Hindi).",
        optional=False,
    ),
    ModelPack(
        id="chatterbox",
        name="Chatterbox Multilingual",
        venv="chatterbox",
        python_version="3.14",
        license_tier="permissive",
        license_name="MIT",
        source_repo="ResembleAI/chatterbox",
        description="23-language expressive voice cloning with low-VRAM CUDA graph decoder.",
        optional=True,
    ),
    ModelPack(
        id="omnivoice",
        name="OmniVoice (Indic & 61-Lang TTS)",
        venv="engine",
        python_version="3.14",
        license_tier="non_commercial",
        license_name="CC BY-NC 4.0 + Boson Higgs Audio 2 Community License",
        source_repo="k2-fsa/OmniVoice",
        description="61-language voice cloning & design including Tamil, Hindi, Telugu, Malayalam, Kannada.",
        optional=True,
    ),
    ModelPack(
        id="whisper_turbo",
        name="Whisper large-v3-turbo (ASR)",
        venv="engine",
        python_version="3.14",
        license_tier="permissive",
        license_name="MIT",
        source_repo="openai/whisper",
        description="Multilingual speech recognition and word-level timestamps (fp16 mmap).",
        optional=False,
    ),
    ModelPack(
        id="nllb_1_3b",
        name="NLLB-200 Distilled 1.3B (Translation)",
        venv="engine",
        python_version="3.14",
        license_tier="non_commercial",
        license_name="CC BY-NC 4.0",
        source_repo="facebook/nllb-200-distilled-1.3B",
        description="200-language neural translation for audio/video redubbing (Tamil/Hindi/Telugu/etc.).",
        optional=True,
    ),
    ModelPack(
        id="demucs",
        name="Hybrid Demucs (Stem Separation)",
        venv="engine",
        python_version="3.14",
        license_tier="non_commercial",
        license_name="MUSDB18-HQ Non-Commercial",
        source_repo="torchaudio/hdemucs_high",
        description="Vocal vs background music/SFX separation for clean video redubbing.",
        optional=True,
    ),
    ModelPack(
        id="rvc_applio",
        name="Applio / RVC (Voice Training & VC)",
        venv="applio",
        python_version="3.12",
        license_tier="permissive",
        license_name="MIT",
        source_repo="IAHispano/Applio",
        description="Isolated Python 3.12 RVC voice model training and conversion.",
        optional=True,
    ),
    ModelPack(
        id="seed_vc",
        name="Seed-VC (Zero-Shot VC)",
        venv="engine",
        python_version="3.14",
        license_tier="copyleft",
        license_name="GPL-3.0",
        source_repo="Plachta/Seed-VC",
        description="Zero-shot voice conversion; fetched locally on opt-in only.",
        optional=True,
    ),
)


def packs_by_tier(tier: str) -> list[ModelPack]:
    return [p for p in PACKS if p.license_tier == tier]
