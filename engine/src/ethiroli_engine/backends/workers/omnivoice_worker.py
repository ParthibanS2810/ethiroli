"""Isolated OmniVoice worker subprocess (python -I) for natural multilingual TTS & cloning."""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

WORKER_KIT = Path(__file__).resolve().parents[2] / "worker_kit.py"
_spec = importlib.util.spec_from_file_location("worker_kit", WORKER_KIT)
assert _spec and _spec.loader
wk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wk)

worker = wk.Worker()
_STATE: dict[str, Any] = {"model": None, "device": "cpu", "model_dir": None}


def _load_model(model_dir: str, device: str) -> Any:
    if _STATE["model"] is not None:
        return _STATE["model"]
    import torch
    from omnivoice import OmniVoice

    wk.gpu_fence()
    dtype = torch.float16 if device in ("cuda", "mps") else torch.float32
    model = OmniVoice.from_pretrained(model_dir, device_map=device, dtype=dtype)
    _STATE["model"] = model
    _STATE["device"] = device
    _STATE["model_dir"] = model_dir
    return model


def _save_wav(audio: Any, out_path: Path, sample_rate: int = 24_000) -> None:
    import numpy as np
    import soundfile as sf

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(audio, "detach"):
        arr = audio.detach().cpu().float().squeeze().numpy()
    else:
        arr = np.asarray(audio, dtype=np.float32).squeeze()
    sf.write(str(out_path), arr, sample_rate, subtype="PCM_16")


@worker.op("load")
def op_load(params: dict[str, Any]) -> dict[str, Any]:
    model_dir = str(params.get("model_dir") or _STATE["model_dir"])
    device = str(params.get("device") or _STATE["device"])
    _load_model(model_dir, device)
    return {"loaded": True, "device": device}


@worker.op("synthesize")
def op_synthesize(params: dict[str, Any]) -> dict[str, Any]:
    worker.check_cancel()
    model = _load_model(str(_STATE["model_dir"]), str(_STATE["device"]))

    text = str(params["text"])
    lang = str(params.get("lang", "en"))
    ref_path = str(params["reference"])
    out_path = Path(str(params["out_path"]))
    duration_factor = float(params.get("duration_factor", 1.0))
    expr = max(0.1, min(1.5, float(params.get("expressiveness", 0.8))))
    steps = 16 if params.get("quality") == "fast" else 24

    pos_temp = round(5.0 * expr / 0.8, 3)
    cls_temp = round(max(0.0, expr - 0.8), 3)

    kwargs: dict[str, Any] = {
        "text": text,
        "language": lang,
        "ref_audio": ref_path,
        "num_step": steps,
        "speed": round(1.0 / max(0.5, duration_factor), 3),
        "position_temperature": pos_temp,
        "class_temperature": cls_temp,
    }
    if params.get("reference_text"):
        kwargs["ref_text"] = str(params["reference_text"])

    worker.check_cancel()
    audio = model.generate(**kwargs)
    if isinstance(audio, (list, tuple)):
        audio = audio[0]
    _save_wav(audio, out_path, getattr(model, "sampling_rate", 24_000))
    return {"path": str(out_path)}


@worker.op("design")
def op_design(params: dict[str, Any]) -> dict[str, Any]:
    worker.check_cancel()
    model = _load_model(str(_STATE["model_dir"]), str(_STATE["device"]))
    text = str(params["text"])
    lang = str(params.get("lang", "en"))
    instruct = str(params.get("description", "natural studio voice"))
    out_path = Path(str(params["out_path"]))

    audio = model.generate(text=text, language=lang, instruct=instruct, num_step=24)
    if isinstance(audio, (list, tuple)):
        audio = audio[0]
    _save_wav(audio, out_path, getattr(model, "sampling_rate", 24_000))
    return {"path": str(out_path)}


@worker.op("release")
def op_release(params: dict[str, Any]) -> dict[str, Any]:
    _STATE["model"] = None
    wk.gpu_cleanup()
    return {"released": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args(argv)
    _STATE["model_dir"] = args.model_dir
    _STATE["device"] = args.device
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    return worker.run()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
