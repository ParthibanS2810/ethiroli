# Ethiroli Licensing & Sovereignty Policy

Ethiroli's original source code (Rust crates, Next.js/Tauri UI, Python engine orchestrator, brand assets, and documentation) is licensed under the **Apache License, Version 2.0** ([LICENSE](../LICENSE)).

---

## Model License Tiers

Because Ethiroli integrates third-party open-weights ML models with varying licenses, setup and UI model selectors classify every downloadable pack into one of three explicit tiers:

### 1. Permissive Core (`permissive` — Commercial-OK)
| Component | Model / Tool | License |
| :--- | :--- | :--- |
| **TTS / Cloning** | VoxCPM2 (`openbmb/VoxCPM2`) | Apache-2.0 |
| **TTS / Cloning** | Chatterbox Multilingual (`ResembleAI/chatterbox`) | MIT *(optional `pykakasi` for Japanese is GPL-3.0+)* |
| **ASR / Language ID** | Whisper `large-v3-turbo` (`openai/whisper`) | MIT |
| **Voice Conversion & Training** | Applio / RVC | MIT |
| **Book Character Casting** | `llama.cpp` + Gemma 4 12B GGUF | MIT / Apache-2.0 |

### 2. Optional Research / Non-Commercial Packs (`non_commercial` — Opt-In)
| Component | Model / Tool | License | Notes |
| :--- | :--- | :--- | :--- |
| **Indic & 60+ Lang TTS** | OmniVoice (`k2-fsa/OmniVoice`) | **CC BY-NC 4.0** + Boson Higgs Audio 2 Community License | Required for Tamil (`ta`), Telugu (`te`), Malayalam (`ml`), Kannada (`kn`), etc. |
| **Translation (Redub)** | Meta NLLB-200 (`600M` / `1.3B`) | **CC BY-NC 4.0** | Non-commercial research/personal use |
| **Stem Separation** | Hybrid Demucs (`hdemucs_high`) | MUSDB18-HQ Non-Commercial | Educational/research only |
| **Ukrainian Exact Stress** | HolosTTS + Stanza (`stanza-uk`) | MIT / **CC BY-NC-SA 4.0** | Stanza Ukrainian treebank license |

### 3. Optional Copyleft Packs (`copyleft` — Local User Fetch Only)
| Component | Model / Tool | License | Notes |
| :--- | :--- | :--- | :--- |
| **Zero-Shot Accent VC** | Seed-VC (`Plachta/Seed-VC`) | **GPL-3.0** | Never bundled in release archives; fetched locally on user opt-in |

---

## Ethical Use
Ethiroli is designed for creative dubbing, accessibility, localization, and personal voice preservation. Never clone or synthesize another person's voice without their explicit informed consent.
