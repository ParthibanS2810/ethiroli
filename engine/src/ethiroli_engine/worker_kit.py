"""Stdlib-only worker harness for isolated ML subprocesses (python -I).

Workers import this module by file path so they require zero third-party
dependencies from the parent engine environment.
"""

from __future__ import annotations

import gc
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

IDLE_EXIT_S = float(os.environ.get("ETHIROLI_IDLE_EXIT_S", "600"))
DEFAULT_VRAM_RESERVE_GB = 1.5
TIGHT_VRAM_RESERVE_GB = 0.5
LAST_RESORT_VRAM_RESERVE_GB = 0.15


class WorkerCancelled(Exception):
    """Raised inside a worker op when cooperative cancellation is requested."""


class WorkerOutOfMemory(Exception):
    """Raised when GPU VRAM or host RAM is exhausted."""


def is_oom_error(exc: BaseException) -> bool:
    """Detect CUDA/MPS/CPU out-of-memory exceptions without importing torch."""
    if isinstance(exc, (MemoryError, WorkerOutOfMemory)):
        return True
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if "outofmemory" in name or "out of memory" in msg:
        return True
    return "cuda error: out of memory" in msg or "mps backend out of memory" in msg


def gpu_cleanup() -> None:
    """Best-effort garbage collection and CUDA/MPS cache release."""
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is None:
        return
    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass
    try:
        if hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass


def gpu_fence(reserve_gb: float | None = None) -> None:
    """Cap per-process CUDA memory fraction so desktop compositor stays responsive."""
    torch = sys.modules.get("torch")
    if torch is None:
        return
    try:
        if not torch.cuda.is_available():
            return
        total = torch.cuda.get_device_properties(0).total_memory
        if total <= 0:
            return
        total_gb = total / (1024**3)
        if reserve_gb is None:
            reserve_gb = TIGHT_VRAM_RESERVE_GB if total_gb <= 6.0 else DEFAULT_VRAM_RESERVE_GB
        frac = max(0.1, min(0.99, (total_gb - reserve_gb) / total_gb))
        torch.cuda.set_per_process_memory_fraction(frac, 0)
    except Exception:
        pass


class Worker:
    """NDJSON stdin/stdout worker loop with cooperative cancel and OOM retry."""

    def __init__(self, idle_exit_s: float = IDLE_EXIT_S) -> None:
        self._ops: dict[str, Callable[[dict[str, Any]], Any]] = {}
        self._idle_exit_s = idle_exit_s
        self._write_lock = threading.Lock()
        self._cancel_lock = threading.Lock()
        self._active_id: str | None = None
        self._cancelled_ids: set[str] = set()
        self._in_stream: Any = None
        self._out_stream: Any = None
        self._last_activity = time.monotonic()

    def op(self, name: str) -> Callable[[Callable[[dict[str, Any]], Any]], Callable[[dict[str, Any]], Any]]:
        def decorator(fn: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], Any]:
            self._ops[name] = fn
            return fn

        return decorator

    def open_channels(self) -> None:
        """Duplicate FD 0/1 for private NDJSON IPC and route stdout -> stderr."""
        sys.stdout.flush()
        in_fd = os.dup(0)
        out_fd = os.dup(1)
        devnull = os.open(os.devnull, os.O_RDONLY)
        os.dup2(devnull, 0)
        os.close(devnull)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self._in_stream = os.fdopen(in_fd, "rb", buffering=0)
        self._out_stream = os.fdopen(out_fd, "wb", buffering=0)

    def _send(self, payload: dict[str, Any]) -> None:
        if self._out_stream is None:
            return
        line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        with self._write_lock:
            self._out_stream.write(line)
            self._out_stream.flush()

    def progress(self, req_id: str, **data: Any) -> None:
        """Emit an intermediate progress event for an active request."""
        self._last_activity = time.monotonic()
        self._send({"event": "progress", "id": req_id, "data": data})

    def check_cancel(self, req_id: str | None = None) -> None:
        """Raise WorkerCancelled if the current request was cancelled."""
        target = req_id or self._active_id
        if target is None:
            return
        with self._cancel_lock:
            if target in self._cancelled_ids:
                raise WorkerCancelled(f"Request {target} cancelled")

    def _reader_loop(self, queue: list[dict[str, Any]], cond: threading.Condition, stop_flag: list[bool]) -> None:
        assert self._in_stream is not None
        buf = b""
        while not stop_flag[0]:
            chunk = self._in_stream.read(65536)
            if not chunk:
                with cond:
                    stop_flag[0] = True
                    cond.notify_all()
                return
            buf += chunk
            while b"\n" in buf:
                raw_line, buf = buf.split(b"\n", 1)
                if not raw_line.strip():
                    continue
                try:
                    msg = json.loads(raw_line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue
                if msg.get("op") == "cancel":
                    cid = str(msg.get("id", ""))
                    with self._cancel_lock:
                        self._cancelled_ids.add(cid)
                    continue
                with cond:
                    queue.append(msg)
                    cond.notify_all()

    def _run_op(self, req_id: str, op_name: str, params: dict[str, Any]) -> Any:
        fn = self._ops.get(op_name)
        if fn is None:
            raise KeyError(f"Unknown worker op: {op_name}")
        try:
            return fn(params)
        except Exception as exc:
            if not is_oom_error(exc):
                raise
            # Last-resort OOM recovery inside worker: lower VRAM reserve & retry once
            gpu_cleanup()
            gpu_fence(LAST_RESORT_VRAM_RESERVE_GB)
            try:
                return fn(params)
            except Exception as retry_exc:
                if is_oom_error(retry_exc):
                    raise WorkerOutOfMemory(str(retry_exc)) from retry_exc
                raise

    def run(self) -> int:
        """Start the worker IPC loop."""
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        os.environ.setdefault("USE_HUB_KERNELS", "0")
        self.open_channels()
        self._send({"event": "ready"})

        queue: list[dict[str, Any]] = []
        cond = threading.Condition()
        stop_flag = [False]
        reader = threading.Thread(
            target=self._reader_loop, args=(queue, cond, stop_flag), name="worker-reader", daemon=True
        )
        reader.start()

        while True:
            with cond:
                while not queue and not stop_flag[0]:
                    timeout = max(0.5, self._idle_exit_s - (time.monotonic() - self._last_activity))
                    cond.wait(timeout=timeout)
                    if not queue and not stop_flag[0] and (time.monotonic() - self._last_activity) >= self._idle_exit_s:
                        self._send({"event": "idle_exit"})
                        return 0
                if not queue and stop_flag[0]:
                    return 0
                msg = queue.pop(0)

            self._last_activity = time.monotonic()
            req_id = str(msg.get("id", ""))
            op_name = str(msg.get("op", ""))
            params = msg.get("params") or {}

            if op_name == "quit":
                self._send({"id": req_id, "result": {}})
                return 0
            if op_name == "release":
                if "release" in self._ops:
                    try:
                        self._ops["release"](params)
                    except Exception:
                        pass
                gpu_cleanup()
                self._send({"id": req_id, "result": {"released": True}})
                continue

            self._active_id = req_id
            try:
                self.check_cancel(req_id)
                result = self._run_op(req_id, op_name, params)
                self._send({"id": req_id, "result": result if result is not None else {}})
            except WorkerCancelled as exc:
                self._send({"id": req_id, "error": {"code": "cancelled", "message": str(exc)}})
            except WorkerOutOfMemory as exc:
                self._send({"id": req_id, "error": {"code": "no_memory", "message": str(exc)}})
            except KeyError as exc:
                self._send({"id": req_id, "error": {"code": "not_found", "message": str(exc)}})
            except Exception as exc:
                code = "no_memory" if is_oom_error(exc) else "internal"
                self._send({"id": req_id, "error": {"code": code, "message": str(exc)}})
            finally:
                self._active_id = None
                with self._cancel_lock:
                    self._cancelled_ids.discard(req_id)
                self._last_activity = time.monotonic()
