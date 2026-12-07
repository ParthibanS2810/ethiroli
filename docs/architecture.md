# Ethiroli (எதிரொலி) — System Architecture

Ethiroli is a **100% local, sovereign** voice-cloning, speech-synthesis, audiobook narration, and audio/video dubbing studio. It is built clean-room under **Apache-2.0** with zero telemetry, zero cloud dependencies at runtime, and strict process/VRAM isolation.

---

## High-Level Topology

```mermaid
flowchart LR
    UI["Tauri v2 + Next.js Studio UI<br/>(Desktop & WebView / Browser)"]
    MCP["MCP Clients<br/>(stdio / Streamable HTTP)"]
    OAI["OpenAI API Clients<br/>(/v1/audio/speech)"]

    subgraph Rust["Rust Control Plane (Tokio + Axum)"]
        API["ethiroli-api<br/>REST / SSE / /v1 / Scalar"]
        SUP["ethiroli-supervisor<br/>flock / JobObject / Rotating Logs"]
        AUDIO["Native Audio I/O<br/>cpal + hound + WSOLA"]
    end

    subgraph Engine["Python ML Engine (Isolated Multi-Venv via uv)"]
        CORE["ethiroli_engine<br/>NDJSON Router & MemGuard"]
        W_OV["OmniVoice + Seed-VC Worker<br/>(Py 3.14, TA/HI/TE/60+ langs)"]
        W_VC["VoxCPM2 / Chatterbox Workers<br/>(Py 3.14, Apache-2.0 / MIT)"]
        W_SP["Speech Worker<br/>(Whisper turbo / NLLB / Demucs)"]
        W_RVC["Applio / RVC Worker<br/>(Py 3.12, Training & VC)"]
    end

    UI <-->|"HTTP + SSE + Tauri IPC"| API
    UI <-->|"Native Mic / Playback"| AUDIO
    MCP <-->|"HTTP + SSE"| API
    OAI <-->|"HTTP"| API
    API <-->|"NDJSON (stdin/stdout)"| SUP
    SUP <-->|"NDJSON (stdin/stdout)"| CORE
    CORE <-->|"python -I FD Pipes"| W_OV
    CORE <-->|"python -I FD Pipes"| W_VC
    CORE <-->|"python -I FD Pipes"| W_SP
    CORE <-->|"python -I FD Pipes"| W_RVC
```

---

## Core Design Principles

1. **Tauri v2 + Next.js Unified Studio**:
   - One static-exported React/Next.js UI serves both the native Tauri desktop application and the headless web studio.
   - Native desktop audio capture, dB metering, streaming playback, and pitch-preserving WSOLA time-stretching run in Rust (`cpal` + `hound`) with WebAudio fallback in browser mode.
2. **Rust Control Plane (`crates/`)**:
   - **Single-instance locking**: Unix `flock` FD inheritance and Windows `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`.
   - **Local security**: 32-byte bearer tokens (`0o600`), constant-time verification, `Host`/`Origin`/`Sec-Fetch-Site` browser-isolation, and two-stage `lexical` + `canonicalize` path/UNC-SSRF validation.
   - **Reliability**: Rotating engine logs (`engine.<pid>.log`), bounded NDJSON line framing (16 MiB cap), unified speech queue across `/rpc` and `/v1/audio/speech`, chunked `/v1/audio/speech` streaming, and SSE event replay buffers.
3. **Isolated Multi-Venv Python ML Workers (`engine/`)**:
   - Conflicting ML stacks (`OmniVoice`, `VoxCPM2`, `Chatterbox`, `HolosTTS`, `Applio/RVC`) run in separate `uv`-managed virtualenvs and `python -I` subprocesses.
   - Runtime strictly enforces `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`; weights are SHA-256 or commit-verified during setup.
   - **VRAM & Memory Guard**: Cgroup `memory.max` (Linux) / Win32 Job Objects (Windows), `torch.cuda.set_per_process_memory_fraction` reserves, `fp16 mmap` Whisper loading, `CUDAGraph` replay, and 3-tier OOM recovery (lower reserve → release idle → kill idle workers → CPU fallback).
4. **Indic & Global Language Coverage**:
   - **Tamil (`ta`), Hindi (`hi`), Telugu (`te`), Malayalam (`ml`), Kannada (`kn`), Marathi (`mr`), Bengali (`bn`), Punjabi (`pa`)** and 50+ global languages supported end-to-end across TTS (`OmniVoice`), ASR (`Whisper large-v3-turbo`), Translation (`NLLB-200`), and RVC voice conversion.
