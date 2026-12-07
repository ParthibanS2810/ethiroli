"""RVC voice model training manager with safe pause/resume and VRAM batch sizing."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def pick_batch_size(vram_gb: float) -> tuple[int, bool]:
    """Select (batch_size, cache_in_gpu) based on available GPU VRAM."""
    if vram_gb >= 12.0:
        return 8, True
    if vram_gb >= 8.0:
        return 6, True
    if vram_gb >= 6.0:
        return 4, False
    return 2, False


@dataclass
class TrainState:
    voice_id: str
    status: str  # idle | running | paused | completed | cancelled | failed
    stage: str  # preprocess | extract | train | index | done
    epoch: int
    total_epochs: int
    confirmed_epoch: int
    batch_size: int
    updated_at: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "voice_id": self.voice_id,
            "status": self.status,
            "stage": self.stage,
            "epoch": self.epoch,
            "total_epochs": self.total_epochs,
            "confirmed_epoch": self.confirmed_epoch,
            "batch_size": self.batch_size,
            "updated_at": self.updated_at,
        }


def state_path(voice_dir: Path) -> Path:
    return voice_dir / "train_state.json"


def load_train_state(voice_dir: Path) -> dict[str, Any] | None:
    p = state_path(voice_dir)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def save_train_state(voice_dir: Path, state: TrainState) -> None:
    p = state_path(voice_dir)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")
    tmp.replace(p)


class TrainingCoordinator:
    """Coordinates one exclusive RVC training run with cooperative pause/cancel."""

    def __init__(self) -> None:
        self.active_job: str | None = None
        self.active_voice: str | None = None
        self.pause_requested = False
        self.cancel_requested = False
        self.task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        return self.task is not None and not self.task.done()

    def request_pause(self) -> bool:
        if not self.is_running:
            return False
        self.pause_requested = True
        return True

    def request_cancel(self) -> bool:
        if not self.is_running:
            return False
        self.cancel_requested = True
        if self.task:
            self.task.cancel()
        return True


def confirm_checkpoint_epoch(prev_epoch: int, current_epoch: int) -> int:
    """Confirm epoch `e` checkpoint only after epoch `e + 1` starts safely."""
    if current_epoch > prev_epoch:
        return current_epoch - 1
    return prev_epoch
