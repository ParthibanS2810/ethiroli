"""Host memory guard and system RAM introspection for Ethiroli."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def physical_memory() -> tuple[int, int] | None:
    """Return (total_bytes, available_bytes) of host physical RAM, or None if unavailable."""
    if sys.platform.startswith("linux"):
        meminfo = Path("/proc/meminfo")
        if not meminfo.is_file():
            return None
        total = avail = 0
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1]) * 1024
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) * 1024
        if total > 0:
            return total, avail or total
        return None

    if sys.platform == "win32":
        import ctypes

        class _MemStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = _MemStatus()
        status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys), int(status.ullAvailPhys)
        return None

    return None


def adjust_oom_score(score: int = 500) -> bool:
    """Raise Linux oom_score_adj so the engine is killed before the desktop compositor."""
    if not sys.platform.startswith("linux"):
        return False
    target = Path("/proc/self/oom_score_adj")
    try:
        target.write_text(str(max(-1000, min(1000, score))), encoding="utf-8")
        return True
    except OSError:
        return False


def cgroup_oom_events() -> int:
    """Read Linux cgroup v2 oom_kill counter if running inside a scoped cgroup."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        cg_line = Path("/proc/self/cgroup").read_text(encoding="utf-8").strip().splitlines()[0]
        rel = cg_line.split(":", 2)[-1].lstrip("/")
        events_file = Path("/sys/fs/cgroup") / rel / "memory.events"
        if not events_file.is_file():
            return 0
        for line in events_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("oom_kill "):
                return int(line.split()[1])
    except (OSError, IndexError, ValueError):
        pass
    return 0


def setup_host_guard() -> None:
    """Apply non-fatal host OOM protection on engine startup."""
    adjust_oom_score(500)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("USE_HUB_KERNELS", "0")
