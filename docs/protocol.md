# Ethiroli Engine Protocol Specification

Source of truth: [`contract/protocol.json`](../contract/protocol.json)

---

## 1. Transport & Framing

* **Process**: `<engine_python> -m ethiroli_engine serve --runtime <runtime.toml> --data-dir <data_dir>`
* **Channel**: UTF-8 **NDJSON** (one JSON object per `\n`-terminated line) over `stdin` (requests) and `stdout` (responses & events).
* **Isolation**:
  * All engine/library logs go strictly to `stderr`.
  * On startup, the Python engine duplicates FD 1 for its private NDJSON writer and redirects `sys.stdout` → `sys.stderr` so C/CUDA prints cannot corrupt framing.
  * Audio and media are **never** sent inline; only absolute filesystem paths are exchanged.
  * Maximum line size enforced by the Rust supervisor: **16 MiB** (`16,777,216` bytes).

---

## 2. Message Shapes

### Request (Client → Engine)
```json
{"id": "1", "method": "tts.generate", "params": {"voice": "kural", "text": "வணக்கம்", "lang": "ta"}}
```

### Success Response (Engine → Client)
```json
{"id": "1", "result": {"job": "job-42"}}
```

### Error Response (Engine → Client)
```json
{"id": "1", "error": {"code": "no_memory", "message": "Insufficient VRAM", "detail": "CUDA OOM on device 0"}}
```

Standard error codes:
`bad_request`, `not_found`, `busy`, `not_ready`, `paused`, `cancelled`, `no_memory`, `internal`.

### Event (Engine → Client)
```json
{"event": "tts.chunk", "job": "job-42", "data": {"index": 0, "path": "/abs/path/seg_000.wav", "duration_s": 2.4}}
```

---

## 3. Lifecycle & Cancellation

1. Engine emits `{"event": "ready", "job": null, "data": {...}}` once the event loop is listening.
2. Long-running operations return `{"job": "job-N"}` immediately and stream progress/chunk events tagged with `job`.
3. Cancellation is cooperative via `*.cancel` methods (`tts.cancel`, `train.cancel`, `redub.cancel`, `book.cancel`, `video.cancel`, etc.).
4. Graceful shutdown sends `{"id": "0", "method": "shutdown"}` (or closes `stdin`), draining in-flight requests and terminating all child worker processes.
