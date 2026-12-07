# Ethiroli (எதிரொலி) — Operational Runbook

## 1. Prerequisites
* **Rust**: `rustc` / `cargo` 1.85+ (verified on `1.100.1`)
* **Python**: `3.12+` / `3.14` + `uv` (`0.12.18+`)
* **Node.js**: `22+` + `npm`
* **Optional Media**: `ffmpeg` on `PATH` for video/audio transcoding & muxing

---

## 2. Running Ethiroli Locally

### Install Neural GPU Voice Cloning (OmniVoice — Tamil, Hindi, Telugu, 60+ Langs)
```bash
# Installs CUDA PyTorch + omnivoice==0.2.1 + k2-fsa/OmniVoice weights and writes runtime.toml
.venv/bin/python tools/setup/install_omnivoice.py

# Generate 6 multi-age human sample reference voices in data/voices/
runtime/omnivoice/.venv/bin/python tools/setup/seed_human_voices.py
```

### Start the Headless API, Engine & Studio UI Together
```bash
./scripts/dev.sh
# Starts:
#   ethiroli-server -> http://127.0.0.1:8765 (auto-loads ./runtime.toml if present)
#   Studio UI       -> http://localhost:3000
```

### Non-Loopback / LAN Binding (Requires Token)
`ethiroli-server` refuses to bind non-loopback addresses (`0.0.0.0`) without a bearer token:
```bash
# Generate a 32-byte 0o600 token in ./data/api/token
cargo run -p ethiroli-server -- --data-dir ./data token new

# Start server with token enforcement
cargo run -p ethiroli-server -- --bind 0.0.0.0:8765 --require-token --data-dir ./data
```

### Launch Studio UI
```bash
cd ui
npm run dev   # http://localhost:3000 (or serve ui/out/ statically)
```

### Launch MCP Bridge (for AI Clients)
```bash
cargo run -p ethiroli-mcp -- --api-url http://127.0.0.1:8765
```

---

## 3. Verification & Test Commands

| Stack | Command | Expected |
| :--- | :--- | :--- |
| **Rust Workspace** | `cargo test --workspace` | 12 / 12 passed |
| **Python Engine** | `PYTHONPATH=engine/src .venv/bin/python -m unittest discover -s engine/tests -v` | 21 / 21 passed |
| **Next.js UI** | `cd ui && npm run lint && npm run build` | 0 errors, static export |

---

## 4. Troubleshooting & Diagnostics

* **Engine Logs**: Check `<data_dir>/logs/engine.<timestamp>.<pid>.log` (up to 5 most recent logs are retained; never truncated on restart).
* **Lock Contention (`AlreadyLocked`)**: Only one `ethiroli-server` may own `<data_dir>/engine.lock`. Stop the existing instance before restarting.
* **CUDA / VRAM OOM**: `WorkerClient` automatically triggers Tier-1 (`release` idle workers) → Tier-2 (`stop` idle workers) → CPU fallback. Check `models.status` via `POST /rpc`.
* **Path Traversal / `403 Forbidden` on `/files`**: Downloads are restricted to `<data_dir>/outputs`, `<data_dir>/tmp`, and `<data_dir>/api/uploads`. Relative paths, `..`, symlinks escaping roots, and Windows UNC/verbatim paths are blocked.
