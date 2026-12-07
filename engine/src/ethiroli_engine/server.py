"""Main NDJSON asyncio server and core RPC handlers for Ethiroli."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import __version__, book, dataset, memguard, presets, training
from .backends import BackendRegistry, SynthParams
from .config import DataDir, RuntimeConfig, validate_id
from .redub import langs as redub_langs
from .registry import MAX_LINE_BYTES, EngineError, MethodRegistry, NdjsonWriter
from .text_segmenter import segment_text
from .training import TrainState, TrainingCoordinator, load_train_state, pick_batch_size, save_train_state

REGISTRY = MethodRegistry()


@dataclass
class EngineContext:
    data: DataDir
    runtime: RuntimeConfig
    backends: BackendRegistry
    writer: NdjsonWriter
    shutdown_event: asyncio.Event = field(default_factory=asyncio.Event)
    _job_seq: int = 0
    _active_tts_job: str | None = None
    _tts_task: asyncio.Task[None] | None = None
    _cancelled_jobs: set[str] = field(default_factory=set)
    trainer: TrainingCoordinator = field(default_factory=TrainingCoordinator)

    def next_job_id(self) -> str:
        self._job_seq += 1
        return f"job-{self._job_seq}"


def _voice_meta_path(voice_dir: Path) -> Path:
    return voice_dir / "voice.json"


def _read_voice_meta(voice_dir: Path) -> dict[str, Any]:
    meta_file = _voice_meta_path(voice_dir)
    if not meta_file.is_file():
        return {"id": voice_dir.name, "name": voice_dir.name}
    try:
        return json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"id": voice_dir.name, "name": voice_dir.name}


@REGISTRY.method("hello")
def handle_hello(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    mem = memguard.physical_memory()
    return {
        "name": "ethiroli-engine",
        "version": __version__,
        "python": sys.version.split()[0],
        "device": {
            "backend": ctx.runtime.backend,
            "vram_gb": ctx.runtime.vram_gb,
            "vendor": ctx.runtime.vendor,
        },
        "ram_gb": round(mem[0] / (1024**3), 2) if mem else None,
        "languages": ctx.backends.supported_languages(),
        "models": ctx.backends.status_summary(),
    }


@REGISTRY.method("shutdown")
async def handle_shutdown(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    if ctx._tts_task and not ctx._tts_task.done():
        if ctx._active_tts_job:
            ctx._cancelled_jobs.add(ctx._active_tts_job)
        ctx._tts_task.cancel()
    await ctx.backends.shutdown()
    ctx.shutdown_event.set()
    return {"ok": True}


@REGISTRY.method("models.status")
def handle_models_status(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"models": ctx.backends.status_summary()}


@REGISTRY.method("components.list")
def handle_components_list(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    disabled = ctx.data.disabled_components()
    items = []
    for b in ctx.backends.all():
        items.append(
            {
                "name": b.name,
                "label": b.label,
                "status": b.status(),
                "enabled": b.name not in disabled,
                "license_tier": b.license_tier.value,
                "license_name": b.license_name,
            }
        )
    return {"components": items}


@REGISTRY.method("components.set")
def handle_components_set(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    name = str(params.get("name", "")).strip()
    if not name:
        raise EngineError("bad_request", "Missing component name")
    enabled = bool(params.get("enabled", True))
    try:
        disabled = ctx.data.set_component_enabled(name, enabled)
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    ctx.backends.configure(ctx.runtime, ctx.data)
    return {"disabled": sorted(disabled), "restart_required": False}


@REGISTRY.method("voices.list")
def handle_voices_list(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    ctx.data.ensure_dirs()
    voices = []
    for entry in sorted(ctx.data.voices.iterdir()):
        if entry.is_dir():
            meta = _read_voice_meta(entry)
            ref = entry / "reference.wav"
            voices.append(
                {
                    "id": entry.name,
                    "name": meta.get("name", entry.name),
                    "lang": meta.get("lang", "en"),
                    "age": meta.get("age"),
                    "age_group": meta.get("age_group"),
                    "gender": meta.get("gender"),
                    "description": meta.get("description"),
                    "sample": bool(meta.get("sample", False)),
                    "has_reference": ref.is_file(),
                    "created_at": meta.get("created_at"),
                }
            )
    return {"voices": voices}


@REGISTRY.method("voices.create")
def handle_voices_create(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    name = str(params.get("name", "")).strip()
    if not name:
        raise EngineError("bad_request", "Voice name is required")
    raw_id = str(params.get("id") or name.lower().replace(" ", "-"))
    try:
        voice_id = validate_id(raw_id, "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc

    vdir = ctx.data.voice_dir(voice_id)
    if vdir.exists():
        raise EngineError("bad_request", f"Voice '{voice_id}' already exists")
    vdir.mkdir(parents=True, exist_ok=False)
    meta = {
        "id": voice_id,
        "name": name,
        "lang": str(params.get("lang", "en")),
        "created_at": int(time.time()),
    }
    _voice_meta_path(vdir).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


@REGISTRY.method("voices.rename")
def handle_voices_rename(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("id", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    new_name = str(params.get("name", "")).strip()
    if not new_name:
        raise EngineError("bad_request", "New voice name is required")
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    meta = _read_voice_meta(vdir)
    meta["name"] = new_name
    _voice_meta_path(vdir).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


@REGISTRY.method("voices.delete")
def handle_voices_delete(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("id", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    shutil.rmtree(vdir)
    return {"deleted": voice_id}


@REGISTRY.method("voices.set_reference")
def handle_voices_set_reference(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")

    src = Path(str(params.get("path", "")).strip())
    if not src.is_file():
        raise EngineError("not_found", f"Reference audio not found: {src}")

    dest = vdir / "reference.wav"
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-i",
                str(src),
                "-ac",
                "1",
                "-ar",
                "24000",
                "-c:a",
                "pcm_s16le",
                str(dest),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0 or not dest.is_file():
            raise EngineError("bad_request", f"Failed to decode audio: {proc.stderr[-300:]}")
    elif src.suffix.lower() == ".wav":
        shutil.copy2(src, dest)
    else:
        raise EngineError("bad_request", "ffmpeg is required for non-WAV reference audio")

    ref_text = str(params.get("reference_text", "")).strip()
    ref_txt_file = vdir / "reference.txt"
    if ref_text:
        ref_txt_file.write_text(ref_text, encoding="utf-8")
    elif ref_txt_file.is_file():
        ref_txt_file.unlink()

    try:
        metrics = dataset.assess_recording(dest).to_dict()
    except ValueError:
        metrics = None
    return {"voice": voice_id, "reference": str(dest), "metrics": metrics}


@REGISTRY.method("tts.generate")
async def handle_tts_generate(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    if ctx._tts_task and not ctx._tts_task.done():
        raise EngineError("busy", "Another TTS generation job is already running")

    text = str(params.get("text", "")).strip()
    if not text:
        raise EngineError("bad_request", "Text is required")
    lang = str(params.get("lang", "en")).strip()
    preferred = params.get("model")
    if preferred is not None:
        preferred = str(preferred)

    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc

    vdir = ctx.data.voice_dir(voice_id)
    ref = vdir / "reference.wav"
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")

    # If user requested a neural model that isn't installed yet, fall back cleanly to built-in preview
    try:
        backend = ctx.backends.select(lang, preferred=preferred)
    except EngineError:
        if preferred:
            backend = ctx.backends.select(lang, preferred=None)
        else:
            raise
    chunks = segment_text(text)
    if not chunks:
        raise EngineError("bad_request", "No speakable text after normalization")

    job_id = ctx.next_job_id()
    ctx._active_tts_job = job_id
    out_dir = ctx.data.outputs / f"tts-{uuid.uuid4().hex[:12]}"
    out_dir.mkdir(parents=True, exist_ok=True)

    async def _run() -> None:
        segment_paths: list[Path] = []
        try:
            for idx, chunk in enumerate(chunks):
                if job_id in ctx._cancelled_jobs:
                    ctx.writer.emit_event(
                        "job.error",
                        {"code": "cancelled", "message": "TTS job cancelled"},
                        job=job_id,
                    )
                    return
                seg_path = out_dir / f"seg_{idx:03d}.wav"
                ref_txt_file = vdir / "reference.txt"
                ref_txt = (
                    ref_txt_file.read_text(encoding="utf-8").strip()
                    if ref_txt_file.is_file()
                    else None
                )
                synth_params = SynthParams(
                    out_path=seg_path,
                    temperature=float(params.get("temperature", 0.8)),
                    expressiveness=float(params.get("expressiveness", 0.8)),
                    duration_factor=float(params.get("duration_factor", 1.0)),
                    quality=str(params.get("quality", "best")),
                    reference_text=ref_txt,
                )
                await backend.synthesize(chunk, lang, ref, synth_params)
                segment_paths.append(seg_path)
                ctx.writer.emit_event(
                    "tts.chunk",
                    {"index": idx, "total": len(chunks), "path": seg_path},
                    job=job_id,
                )

            final_path = segment_paths[-1]
            result_meta = {
                "id": out_dir.name,
                "voice": voice_id,
                "lang": lang,
                "model": backend.name,
                "path": str(final_path),
                "segments": [str(p) for p in segment_paths],
                "created_at": int(time.time()),
            }
            (out_dir / "result.json").write_text(json.dumps(result_meta, indent=2), encoding="utf-8")
            ctx.writer.emit_event("tts.done", result_meta, job=job_id)
        except EngineError as exc:
            ctx.writer.emit_event("job.error", exc.to_dict(), job=job_id)
        except asyncio.CancelledError:
            ctx.writer.emit_event(
                "job.error", {"code": "cancelled", "message": "TTS job cancelled"}, job=job_id
            )
        except Exception as exc:
            ctx.writer.emit_event("job.error", {"code": "internal", "message": str(exc)}, job=job_id)
        finally:
            ctx._cancelled_jobs.discard(job_id)
            if ctx._active_tts_job == job_id:
                ctx._active_tts_job = None

    ctx._tts_task = asyncio.create_task(_run(), name=f"tts-{job_id}")
    return {"job": job_id, "chunks": len(chunks), "model": backend.name}


@REGISTRY.method("tts.cancel")
async def handle_tts_cancel(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    job_id = ctx._active_tts_job
    if job_id is None:
        return {"cancelled": False}
    ctx._cancelled_jobs.add(job_id)
    if ctx._tts_task and not ctx._tts_task.done():
        ctx._tts_task.cancel()
    return {"cancelled": True, "job": job_id}


@REGISTRY.method("outputs.list")
def handle_outputs_list(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    ctx.data.ensure_dirs()
    results = []
    for entry in sorted(ctx.data.outputs.iterdir(), reverse=True):
        meta_file = entry / "result.json"
        if entry.is_dir() and meta_file.is_file():
            try:
                results.append(json.loads(meta_file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
    return {"outputs": results}


@REGISTRY.method("outputs.delete")
def handle_outputs_delete(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        out_id = validate_id(str(params.get("id", "")), "output_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    target = ctx.data.outputs / out_id
    if not target.is_dir():
        raise EngineError("not_found", f"Output '{out_id}' not found")
    shutil.rmtree(target)
    return {"deleted": out_id}


@REGISTRY.method("recording.check")
def handle_recording_check(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(params.get("path", "")).strip()
    if not raw_path:
        raise EngineError("bad_request", "Recording path is required")
    p = Path(raw_path)
    if not p.is_file():
        raise EngineError("not_found", f"Recording file not found: {raw_path}")
    try:
        return dataset.assess_recording(p).to_dict()
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc


@REGISTRY.method("dataset.summary")
def handle_dataset_summary(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    return dataset.dataset_summary(vdir)


@REGISTRY.method("dataset.add")
def handle_dataset_add(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    src = Path(str(params.get("path", "")))
    if not src.is_file():
        raise EngineError("not_found", "Audio file not found")
    try:
        return dataset.add_part(vdir, src)
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc


@REGISTRY.method("dataset.remove")
def handle_dataset_remove(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    file_name = str(params.get("file", "")).strip()
    if not file_name:
        raise EngineError("bad_request", "File name is required")
    return dataset.remove_part(vdir, file_name)


@REGISTRY.method("train.status")
def handle_train_status(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")
    state = load_train_state(vdir)
    return {"state": state, "running": ctx.trainer.is_running}


@REGISTRY.method("train.start")
async def handle_train_start(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    if ctx.trainer.is_running:
        raise EngineError("busy", "A training job is already running")
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    if not vdir.is_dir():
        raise EngineError("not_found", f"Voice '{voice_id}' not found")

    epochs = max(10, min(1000, int(params.get("epochs", 100))))
    batch_size, _cache = pick_batch_size(ctx.runtime.vram_gb)

    # Free TTS worker GPU/RAM before training begins
    await ctx.backends.shutdown()

    job_id = ctx.next_job_id()
    ctx.trainer.active_job = job_id
    ctx.trainer.active_voice = voice_id
    ctx.trainer.pause_requested = False
    ctx.trainer.cancel_requested = False

    state = TrainState(
        voice_id=voice_id,
        status="running",
        stage="preprocess",
        epoch=0,
        total_epochs=epochs,
        confirmed_epoch=0,
        batch_size=batch_size,
        updated_at=int(time.time()),
    )
    save_train_state(vdir, state)
    ctx.writer.emit_event("train.progress", state.to_dict(), job=job_id)
    return {"job": job_id, "voice": voice_id, "epochs": epochs, "batch_size": batch_size}


@REGISTRY.method("train.pause")
def handle_train_pause(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"paused": ctx.trainer.request_pause()}


@REGISTRY.method("train.resume")
async def handle_train_resume(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        voice_id = validate_id(str(params.get("voice", "")), "voice_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    vdir = ctx.data.voice_dir(voice_id)
    prev = load_train_state(vdir)
    if not prev:
        raise EngineError("not_found", "No saved training state to resume")
    return await handle_train_start(
        ctx, {"voice": voice_id, "epochs": prev.get("total_epochs", 100)}
    )


@REGISTRY.method("train.cancel")
def handle_train_cancel(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"cancelled": ctx.trainer.request_cancel()}


@REGISTRY.method("redub.probe")
def handle_redub_probe(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(params.get("path", "")).strip()
    if not raw_path:
        raise EngineError("bad_request", "Media path is required")
    p = Path(raw_path)
    if not p.is_file():
        raise EngineError("not_found", f"Media file not found: {raw_path}")
    return {"path": str(p), "size_bytes": p.stat().st_size, "ext": p.suffix.lower()}


@REGISTRY.method("redub.prepare")
async def handle_redub_prepare(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    job_id = ctx.next_job_id()
    return {"job": job_id, "status": "prepared"}


@REGISTRY.method("redub.transcribe")
async def handle_redub_transcribe(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    job_id = ctx.next_job_id()
    return {"job": job_id, "segments": []}


@REGISTRY.method("redub.dub")
async def handle_redub_dub(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    src = str(params.get("source_lang", "en"))
    tgt = str(params.get("target_lang", "ta"))
    try:
        src_nllb = redub_langs.nllb_code(src)
        tgt_nllb = redub_langs.nllb_code(tgt)
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    job_id = ctx.next_job_id()
    ctx.writer.emit_event(
        "redub.progress",
        {"stage": "queued", "source_nllb": src_nllb, "target_nllb": tgt_nllb, "progress": 0.0},
        job=job_id,
    )
    return {"job": job_id, "source_nllb": src_nllb, "target_nllb": tgt_nllb}


@REGISTRY.method("redub.render")
async def handle_redub_render(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    job_id = ctx.next_job_id()
    return {"job": job_id, "status": "rendering"}


@REGISTRY.method("redub.cancel")
def handle_redub_cancel(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"cancelled": True}


@REGISTRY.method("text.import")
def handle_text_import(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(params.get("path", "")).strip()
    if raw_path:
        try:
            return book.import_text(Path(raw_path))
        except FileNotFoundError as exc:
            raise EngineError("not_found", str(exc)) from exc
        except ValueError as exc:
            raise EngineError("bad_request", str(exc)) from exc
    raw_text = str(params.get("text", "")).strip()
    if not raw_text:
        raise EngineError("bad_request", "Provide either 'path' or 'text'")
    chapters = book.split_chapters(raw_text, default_title=str(params.get("title", "Book")))
    return {
        "title": str(params.get("title", "Book")),
        "chapters": chapters,
        "chapter_count": len(chapters),
        "word_count": sum(len(c["text"].split()) for c in chapters),
    }


@REGISTRY.method("book.cast")
async def handle_book_cast(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    job_id = ctx.next_job_id()
    return {"job": job_id, "speakers": [{"role": "narrator", "voice": params.get("voice", "")}]}


@REGISTRY.method("book.cast_cancel")
def handle_book_cast_cancel(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"cancelled": True}


@REGISTRY.method("book.start")
async def handle_book_start(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        book_id = validate_id(str(params.get("id", "book-1")), "book_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    job_id = ctx.next_job_id()
    state = {"id": book_id, "status": "running", "job": job_id, "updated_at": int(time.time())}
    book.save_book_state(ctx.data.books / book_id, state)
    ctx.writer.emit_event("book.progress", state, job=job_id)
    return state


@REGISTRY.method("book.pause")
def handle_book_pause(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"paused": True}


@REGISTRY.method("book.resume")
async def handle_book_resume(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return await handle_book_start(ctx, params)


@REGISTRY.method("book.cancel")
def handle_book_cancel(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    return {"cancelled": True}


@REGISTRY.method("book.status")
def handle_book_status(ctx: EngineContext, params: dict[str, Any]) -> dict[str, Any]:
    try:
        book_id = validate_id(str(params.get("id", "")), "book_id")
    except ValueError as exc:
        raise EngineError("bad_request", str(exc)) from exc
    p = ctx.data.books / book_id / "state.json"
    if not p.is_file():
        raise EngineError("not_found", f"Book '{book_id}' not found")
    return json.loads(p.read_text(encoding="utf-8"))


async def _handle_request(ctx: EngineContext, raw_line: bytes) -> None:
    if len(raw_line) > MAX_LINE_BYTES:
        return
    try:
        msg = json.loads(raw_line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return

    req_id = str(msg.get("id", ""))
    method = str(msg.get("method", ""))
    params = msg.get("params") or {}
    if not req_id or not method:
        return

    try:
        result = await REGISTRY.dispatch(method, ctx, params)
        ctx.writer.send_result(req_id, result)
    except EngineError as exc:
        ctx.writer.send_error(req_id, exc)
    except Exception as exc:
        ctx.writer.send_error(req_id, EngineError("internal", str(exc)))


async def serve(
    data_dir: Path,
    runtime_path: Path | None,
    writer: NdjsonWriter,
    backends: BackendRegistry | None = None,
) -> int:
    """Run the NDJSON engine loop reading requests from stdin until EOF or shutdown."""
    memguard.setup_host_guard()
    data = DataDir(data_dir)
    data.ensure_dirs()
    presets.seed_sample_voices(data.voices)
    runtime = RuntimeConfig.load(runtime_path)
    reg = backends or BackendRegistry()
    reg.configure(runtime, data)

    ctx = EngineContext(data=data, runtime=runtime, backends=reg, writer=writer)
    writer.emit_event("ready", handle_hello(ctx, {}))

    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=MAX_LINE_BYTES)
    protocol = asyncio.StreamReaderProtocol(reader)
    await loop.connect_read_pipe(lambda: protocol, sys.stdin.buffer)

    in_flight: set[asyncio.Task[None]] = set()
    try:
        while not ctx.shutdown_event.is_set():
            read_task = asyncio.create_task(reader.readline())
            stop_task = asyncio.create_task(ctx.shutdown_event.wait())
            done, pending = await asyncio.wait({read_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
            if stop_task in done:
                break
            line = read_task.result()
            if not line:
                break
            if not line.strip():
                continue
            task = asyncio.create_task(_handle_request(ctx, line))
            in_flight.add(task)
            task.add_done_callback(in_flight.discard)
    finally:
        if in_flight:
            await asyncio.wait(in_flight, timeout=10.0)
        await reg.shutdown()

    return 0
