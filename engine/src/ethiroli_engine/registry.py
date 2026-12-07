"""Contract-driven RPC registry, error types, and NDJSON framing."""

from __future__ import annotations

import asyncio
import inspect
import json
import sys
import threading
from collections.abc import Callable, Coroutine
from pathlib import Path, PurePath
from typing import Any, BinaryIO

MAX_LINE_BYTES = 16 * 1024 * 1024  # 16 MiB

ERROR_CODES = frozenset(
    {
        "bad_request",
        "not_found",
        "busy",
        "not_ready",
        "paused",
        "cancelled",
        "no_memory",
        "internal",
    }
)


class EngineError(Exception):
    """Structured error mapped directly to the NDJSON protocol error object."""

    def __init__(self, code: str, message: str, detail: str | None = None) -> None:
        if code not in ERROR_CODES:
            code = "internal"
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.detail:
            err["detail"] = self.detail
        return err


def json_default(obj: Any) -> Any:
    """JSON serializer helper for Path objects."""
    if isinstance(obj, PurePath):
        return str(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def load_contract(contract_path: Path | None = None) -> dict[str, Any]:
    """Load contract/protocol.json from repository root or explicit path."""
    if contract_path is None:
        # engine/src/ethiroli_engine/registry.py -> repo root is 3 parents up
        contract_path = Path(__file__).resolve().parents[3] / "contract" / "protocol.json"
    return json.loads(contract_path.read_text(encoding="utf-8"))


HandlerFn = Callable[..., Any] | Callable[..., Coroutine[Any, Any, Any]]


class MethodRegistry:
    """Registry for NDJSON RPC handlers."""

    def __init__(self) -> None:
        self._methods: dict[str, HandlerFn] = {}

    def method(self, name: str) -> Callable[[HandlerFn], HandlerFn]:
        def decorator(fn: HandlerFn) -> HandlerFn:
            if name in self._methods:
                raise ValueError(f"Duplicate RPC method registration: {name}")
            self._methods[name] = fn
            return fn

        return decorator

    def has(self, name: str) -> bool:
        return name in self._methods

    def names(self) -> list[str]:
        return sorted(self._methods.keys())

    async def dispatch(self, name: str, ctx: Any, params: dict[str, Any]) -> Any:
        fn = self._methods.get(name)
        if fn is None:
            raise EngineError("not_found", f"Unknown method: {name}")
        if inspect.iscoroutinefunction(fn):
            return await fn(ctx, params)
        return await asyncio.to_thread(fn, ctx, params)


class NdjsonWriter:
    """Thread-safe, line-bounded NDJSON writer bound to a private binary stream."""

    def __init__(self, stream: BinaryIO) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def write(self, payload: dict[str, Any]) -> None:
        raw = (json.dumps(payload, default=json_default, separators=(",", ":")) + "\n").encode("utf-8")
        if len(raw) > MAX_LINE_BYTES:
            raise EngineError("internal", f"Outbound NDJSON line exceeded {MAX_LINE_BYTES} bytes")
        with self._lock:
            self._stream.write(raw)
            self._stream.flush()

    def emit_event(self, event: str, data: dict[str, Any] | None = None, job: str | None = None) -> None:
        self.write({"event": event, "job": job, "data": data or {}})

    def send_result(self, req_id: str, result: Any) -> None:
        self.write({"id": req_id, "result": result if result is not None else {}})

    def send_error(self, req_id: str, err: EngineError) -> None:
        self.write({"id": req_id, "error": err.to_dict()})


def redirect_stdout_to_stderr() -> NdjsonWriter:
    """Duplicate FD 1 for exclusive NDJSON output and route sys.stdout to stderr."""
    import os

    sys.stdout.flush()
    proto_fd = os.dup(1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    proto_stream = os.fdopen(proto_fd, "wb", buffering=0)
    return NdjsonWriter(proto_stream)
