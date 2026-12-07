# Contributing to Ethiroli (எதிரொலி)

Thank you for contributing to **Ethiroli**, a 100% local, sovereign voice-cloning, speech-synthesis, and dubbing studio licensed under **Apache-2.0**.

---

## Development Setup

1. **Rust Control Plane**:
   ```bash
   cargo test --workspace
   cargo clippy --workspace --all-targets -- -D warnings
   ```
2. **Python ML Engine**:
   ```bash
   uv venv .venv --python 3.14
   PYTHONPATH=engine/src .venv/bin/python -m unittest discover -s engine/tests -v
   ```
3. **Studio UI (Next.js)**:
   ```bash
   cd ui && npm ci && npm run lint && npm run build
   ```

---

## Contract-First Rule

* All RPC methods, error codes, and events are defined in [`contract/protocol.json`](contract/protocol.json).
* Both `crates/ethiroli-protocol` (`contract_json_parity`) and `engine/tests/test_protocol_contract.py` enforce 1:1 parity with `contract/protocol.json`. Update the contract and both test suites together.
* Keep third-party model license tiers (`permissive`, `non_commercial`, `copyleft`) accurately tagged in [`tools/setup/manifest.py`](tools/setup/manifest.py) and [`docs/licensing.md`](docs/licensing.md).
