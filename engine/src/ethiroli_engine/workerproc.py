"""Asyncio subprocess client and 3-tier OOM eviction for isolated ML workers."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

MAX_WORKER_LINE = 16 * 1024 * 1024


class WorkerError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class WorkerCancelled(WorkerError):
    def __init__(self, message: str = "Cancelled") -> None:
        super().__init__("cancelled", message)


class WorkerOutOfMemory(WorkerError):
    def __init__(self, message: str = "Out of memory") -> None:
        super().__init__("no_memory", message)


class WorkerDied(WorkerError):
    def __init__(self, message: str = "Worker exited unexpectedly") -> None:
        super().__init__("internal", message)


def isolated_flags() -> list[str]:
    """Return Python isolation flags (-I)."""
    return ["-I"]


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build sanitized environment for isolated ML worker subprocesses."""
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONUTF8"] = "1"
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    env["USE_HUB_KERNELS"] = "0"
    if extra:
        env.update(extra)
    return env


class WorkerClient:
    """Manages a single persistent isolated worker subprocess over NDJSON pipes."""

    _registry: list[WorkerClient] = []

    def __init__(
        self,
        name: str,
        argv: list[str],
        env: dict[str, str] | None = None,
        on_exit: Callable[[], None] | None = None,
    ) -> None:
        self.name = name
        self.argv = [str(a) for a in argv]
        self.env = env or child_env()
        self.on_exit = on_exit
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._progress_cb: dict[str, Callable[[dict[str, Any]], None]] = {}
        self._last_progress: dict[str, float] = {}
        self._seq = 0
        self._busy = False
        self._ready_fut: asyncio.Future[None] | None = None
        self._start_lock = asyncio.Lock()
        if self not in WorkerClient._registry:
            WorkerClient._registry.append(self)

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    @property
    def busy(self) -> bool:
        return self._busy

    async def start(self, timeout: float = 30.0) -> None:
        async with self._start_lock:
            if self.alive:
                return
            loop = asyncio.get_running_loop()
            self._ready_fut = loop.create_future()
            self._proc = await asyncio.create_subprocess_exec(
                *self.argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=sys.stderr,
                env=self.env,
                limit=MAX_WORKER_LINE,
            )
            self._reader_task = asyncio.create_task(self._read_loop(self._proc), name=f"worker-read-{self.name}")
            await asyncio.wait_for(self._ready_fut, timeout=timeout)

    async def _read_loop(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        try:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue

                if msg.get("event") == "ready":
                    if self._ready_fut and not self._ready_fut.done():
                        self._ready_fut.set_result(None)
                    continue
                if msg.get("event") == "progress":
                    req_id = str(msg.get("id", ""))
                    self._last_progress[req_id] = time.monotonic()
                    cb = self._progress_cb.get(req_id)
                    if cb:
                        cb(msg.get("data") or {})
                    continue
                if msg.get("event") == "idle_exit":
                    break

                req_id = str(msg.get("id", ""))
                fut = self._pending.pop(req_id, None)
                if fut is None or fut.done():
                    continue
                if "error" in msg:
                    err = msg["error"]
                    code = err.get("code", "internal")
                    message = err.get("message", "Worker error")
                    if code == "cancelled":
                        fut.set_exception(WorkerCancelled(message))
                    elif code == "no_memory":
                        fut.set_exception(WorkerOutOfMemory(message))
                    else:
                        fut.set_exception(WorkerError(code, message))
                else:
                    fut.set_result(msg.get("result") or {})
        finally:
            if self._ready_fut and not self._ready_fut.done():
                self._ready_fut.set_exception(WorkerDied(f"Worker {self.name} exited before ready"))
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(WorkerDied(f"Worker {self.name} exited"))
            self._pending.clear()
            if proc.returncode is None:
                try:
                    await proc.wait()
                except Exception:
                    pass
            if self.on_exit:
                self.on_exit()

    async def _send_raw(self, payload: dict[str, Any]) -> None:
        if not self.alive or self._proc is None or self._proc.stdin is None:
            raise WorkerDied(f"Worker {self.name} is not running")
        raw = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        self._proc.stdin.write(raw)
        await self._proc.stdin.drain()

    async def _call_once(
        self,
        op: str,
        params: dict[str, Any],
        timeout: float,
        stall_timeout: float | None,
        on_progress: Callable[[dict[str, Any]], None] | None,
    ) -> Any:
        await self.start()
        self._seq += 1
        req_id = str(self._seq)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._pending[req_id] = fut
        self._last_progress[req_id] = time.monotonic()
        if on_progress:
            self._progress_cb[req_id] = on_progress

        self._busy = True
        try:
            await self._send_raw({"id": req_id, "op": op, "params": params})
            if stall_timeout is None:
                return await asyncio.wait_for(fut, timeout=timeout)

            deadline = time.monotonic() + timeout
            while not fut.done():
                now = time.monotonic()
                if now >= deadline:
                    await self.cancel(req_id)
                    raise TimeoutError(f"Worker {self.name} op {op} timed out after {timeout}s")
                if (now - self._last_progress[req_id]) >= stall_timeout:
                    await self.cancel(req_id)
                    raise TimeoutError(f"Worker {self.name} op {op} stalled for {stall_timeout}s")
                done, _ = await asyncio.wait({fut}, timeout=0.5)
                if done:
                    break
            return fut.result()
        finally:
            self._busy = False
            self._pending.pop(req_id, None)
            self._progress_cb.pop(req_id, None)
            self._last_progress.pop(req_id, None)

    async def call(
        self,
        op: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = 300.0,
        stall_timeout: float | None = None,
        on_progress: Callable[[dict[str, Any]], None] | None = None,
        retry_on_oom: bool = True,
    ) -> Any:
        """Invoke a worker op with crash retry and 3-tier OOM eviction."""
        payload = params or {}
        try:
            return await self._call_once(op, payload, timeout, stall_timeout, on_progress)
        except WorkerDied:
            # Restart once on unexpected non-OOM worker crash
            await self.stop()
            return await self._call_once(op, payload, timeout, stall_timeout, on_progress)
        except WorkerOutOfMemory:
            if not retry_on_oom:
                raise
            # Tier 1: ask all other idle workers to release caches
            await release_idle_workers(exclude=self)
            try:
                return await self._call_once(op, payload, timeout, stall_timeout, on_progress)
            except WorkerOutOfMemory:
                # Tier 2: terminate all other idle worker processes to reclaim CUDA contexts
                await stop_idle_workers(exclude=self)
                return await self._call_once(op, payload, timeout, stall_timeout, on_progress)

    async def cancel(self, req_id: str | None = None) -> None:
        if not self.alive:
            return
        targets = [req_id] if req_id else list(self._pending.keys())
        for tid in targets:
            try:
                await self._send_raw({"op": "cancel", "id": tid})
            except Exception:
                pass

    async def release(self) -> None:
        if self.alive and not self._busy:
            try:
                await self._call_once("release", {}, timeout=10.0, stall_timeout=None, on_progress=None)
            except Exception:
                pass

    async def stop(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if proc.returncode is None:
            try:
                if proc.stdin:
                    proc.stdin.write(b'{"id":"0","op":"quit"}\n')
                    await proc.stdin.drain()
                await asyncio.wait_for(proc.wait(), timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                    await proc.wait()
                except Exception:
                    pass
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
        self._reader_task = None


async def release_idle_workers(exclude: WorkerClient | None = None) -> None:
    """Tier-1 OOM recovery: ask idle workers to free cached VRAM/RAM."""
    for w in list(WorkerClient._registry):
        if w is not exclude and w.alive and not w.busy:
            await w.release()


async def stop_idle_workers(exclude: WorkerClient | None = None) -> None:
    """Tier-2 OOM recovery: terminate idle workers to reclaim full CUDA contexts."""
    for w in list(WorkerClient._registry):
        if w is not exclude and w.alive and not w.busy:
            await w.stop()
