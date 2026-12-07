"""Install OmniVoice (Tamil/Hindi/Telugu/60+ langs) + CUDA PyTorch via uv and write runtime.toml."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = ROOT / "runtime"
VENV_DIR = RUNTIME_DIR / "omnivoice" / ".venv"
MODEL_DIR = RUNTIME_DIR / "models" / "omnivoice"
RUNTIME_TOML = ROOT / "runtime.toml"


def _run(cmd: list[str], env: dict[str, str] | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, env=env)


def _detect_gpu() -> tuple[str, float]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            text=True,
        ).strip()
        vram_mb = float(out.splitlines()[0])
        return "cuda", round(vram_mb / 1024.0, 2)
    except Exception:
        return "cpu", 0.0


def main() -> int:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    backend, vram_gb = _detect_gpu()
    print(f"Detected device: backend={backend}, vram_gb={vram_gb}")

    if not (VENV_DIR / "bin" / "python").is_file():
        _run(["uv", "venv", str(VENV_DIR), "--python", "3.14"])

    py = str(VENV_DIR / "bin" / "python")
    torch_index = (
        "https://download.pytorch.org/whl/cu128"
        if backend == "cuda"
        else "https://download.pytorch.org/whl/cpu"
    )
    uv_env = os.environ.copy()
    uv_env["UV_HTTP_TIMEOUT"] = "300"
    _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            py,
            "--index-url",
            torch_index,
            "torch",
            "torchaudio",
        ],
        env=uv_env,
    )
    _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            py,
            "omnivoice==0.2.1",
            "soundfile",
            "huggingface_hub",
        ],
        env=uv_env,
    )

    if not (MODEL_DIR / ".ethiroli-setup-ok").is_file():
        dl_env = os.environ.copy()
        dl_env["HF_HUB_DISABLE_XET"] = "1"
        _run(
            [
                py,
                "-c",
                (
                    "from huggingface_hub import snapshot_download; "
                    f"snapshot_download('k2-fsa/OmniVoice', local_dir={str(MODEL_DIR)!r})"
                ),
            ],
            env=dl_env,
        )
        (MODEL_DIR / ".ethiroli-setup-ok").write_text("ok\n", encoding="utf-8")

    toml_text = (
        f"[device]\n"
        f'backend = "{backend}"\n'
        f"vram_gb = {vram_gb}\n\n"
        f"[paths]\n"
        f'runtime_root = "{RUNTIME_DIR}"\n'
        f'omnivoice_model = "{MODEL_DIR}"\n\n'
        f"[python]\n"
        f'omnivoice = "{py}"\n'
    )
    RUNTIME_TOML.write_text(toml_text, encoding="utf-8")
    print(f"Wrote {RUNTIME_TOML}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
