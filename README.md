<p align="center">
  <img src="assets/brand/ethiroli-social-banner.svg" alt="Ethiroli (எதிரொலி)" width="100%" />
</p>

# Ethiroli (எதிரொலி) — Sovereign Local Voice & Dubbing Studio

> **Ethiroli** (*எதிரொலி* — *echo / mirrored voice*) is a 100% local, zero-telemetry voice-cloning, speech-synthesis, audiobook narration, and video dubbing studio supporting **Tamil, Hindi, Telugu, Malayalam, Kannada**, and **55+ global languages**.

---

## Key Capabilities

* **Zero-Shot Voice Cloning & Design**: Clone voices from short reference clips or design synthetic voices via **OmniVoice** (`ta`, `hi`, `te`, `ml`, `kn`, 61 langs), **VoxCPM2** (Apache-2.0), and **Chatterbox Multilingual** (MIT).
* **Custom Voice Training (RVC)**: Isolated Python 3.12 **Applio/RVC** training with VRAM-aware batch sizing, safe `pickletools` `.pth` opcode validation, and pause/resume checkpoints.
* **Native Audio DSP (`ethiroli-audio`)**: 16-bit/float WAV I/O, linear resampling, dBFS metering, and pitch-preserving **WSOLA** time-stretching (`0.25–4.0×`).
* **Video & Audio Redubbing**: NLLB-200 Flores-200 translation, adaptive background ducking, `-1 dBFS` peak limiting, and ASS/SRT subtitle formatting.
* **Audiobook & Multi-Speaker Casting**: Import `TXT`/`MD`/`HTML`/`SRT`/`VTT`/`EPUB` (zip-bomb capped), split chapters (English/Tamil/Hindi), and manage synthesis state.
* **OpenAI-Compatible API & MCP Server**: Local `/v1/audio/speech`, `/rpc`, `/events?replay=true` (SSE), `/files` (with UNC/symlink traversal guards), `0o600` bearer tokens, and **MCP** stdio bridge.

---

## Quickstart

```bash
# 1. Run Rust control plane tests
cargo test --workspace

# 2. Run Python ML engine tests
PYTHONPATH=engine/src .venv/bin/python -m unittest discover -s engine/tests -v

# 3. Build Studio UI
cd ui && npm ci && npm run build

# 4. (Optional) Install OmniVoice GPU worker + 6 human sample voices
.venv/bin/python tools/setup/install_omnivoice.py
runtime/omnivoice/.venv/bin/python tools/setup/seed_human_voices.py

# 5. Launch API server + Studio UI together
./scripts/dev.sh
```

---

## Documentation

* [System Architecture](docs/architecture.md)
* [Operational Runbook (Markdown)](docs/runbook.md)
* [Architecture & Runbook (Designed DOCX)](docs/Ethiroli_Architecture_and_Runbook.docx)
* [Engine Protocol Specification](docs/protocol.md) & [Protocol Contract](contract/protocol.json)
* [Licensing & Model Tiers](docs/licensing.md) & [Apache-2.0 License](LICENSE)
* [Contributing Guide](CONTRIBUTING.md) & [Security Policy](SECURITY.md)

---

## Build Status

* **Phase 0**: Foundation, Branding, Contract & Docs — **Complete**
* **Phase 1**: Rust Core (`protocol`, `supervisor`, `api`, `server`, `mcp`) — **Complete**
* **Phase 2**: Python ML Engine Core, VRAM Guard & TTS Catalog — **Complete**
* **Phase 3**: Next.js Bento Studio UI (Glassmorphism / Claymorphism / 3D Tilt) — **Complete**
* **Phase 4**: Native Audio DSP (`ethiroli-audio`), Dataset Quality & RVC Training — **Complete**
* **Phase 5**: Redub & Book Narration Pipelines — **Complete**
* **Phase 6**: CI/CD, Launcher & Final Clean-Room Audit — **Complete**
