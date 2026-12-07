# Security Policy

## Local Sovereignty & Threat Model

Ethiroli is designed to run **100% locally** with zero telemetry, zero cloud accounts, and offline-enforced model weights (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).

### Built-In Protections
* **Non-Loopback Bind Guard**: `ethiroli-server` refuses to bind off-loopback (`0.0.0.0`) without a 32-byte random bearer token (`0o600` file permissions on Unix, constant-time `subtle::ConstantTimeEq` verification).
* **Browser Cross-Site Isolation**: Loopback mode validates `Host`, `Origin`, `Referer`, and `Sec-Fetch-Site` headers to prevent DNS-rebinding and cross-site browser attacks.
* **Path Traversal & UNC SSRF Prevention**: `/files` downloads validate paths lexically before filesystem access and re-verify via `canonicalize()`, rejecting relative paths, `..` escapes, symlink escapes, and Windows `\\?\` / `\\.\` / UNC paths.
* **Safe RVC Checkpoint Inspection**: `rvcfile.py` scans `.pth` pickle opcodes via `pickletools.genops` against a strict module allowlist without executing untrusted pickle code.

## Reporting a Vulnerability
Please report security issues privately via GitHub Security Advisories on this repository rather than opening a public issue.
