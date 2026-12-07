"""Safe RVC `.pth` checkpoint validator using pickletools opcode inspection."""

from __future__ import annotations

import io
import pickletools
import zipfile
from pathlib import Path

ALLOWED_GLOBAL_PREFIXES = (
    "torch.",
    "collections.",
    "builtins.",
    "numpy.",
    "codecs.",
)


def inspect_pickle_stream(data: bytes) -> str | None:
    """Return an error reason if pickle opcodes reference unsafe globals, else None."""
    try:
        for opcode, arg, _pos in pickletools.genops(io.BytesIO(data)):
            if opcode.name == "GLOBAL":
                mod_sym = str(arg).replace(" ", ".")
                if not mod_sym.startswith(ALLOWED_GLOBAL_PREFIXES):
                    return f"Disallowed pickle GLOBAL: {arg!r}"
            elif opcode.name == "REDUCE":
                # REDUCE is allowed only when paired with allowlisted GLOBALs above
                continue
    except Exception as exc:
        return f"Corrupt pickle stream: {exc}"
    return None


def validate_rvc_checkpoint(path: Path) -> str | None:
    """Validate an RVC `.pth` file safely without unpickling/executing code.

    Returns None when valid, or a human-readable problem string.
    """
    if not path.is_file():
        return "Checkpoint file does not exist"
    if path.stat().st_size < 128:
        return "Checkpoint file is too small or empty"

    if zipfile.is_zipfile(path):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                pkl_names = [n for n in zf.namelist() if n.endswith("data.pkl")]
                if not pkl_names:
                    return "Zip checkpoint missing data.pkl"
                for name in pkl_names:
                    problem = inspect_pickle_stream(zf.read(name))
                    if problem:
                        return problem
            return None
        except zipfile.BadZipFile as exc:
            return f"Corrupt zip checkpoint: {exc}"

    return inspect_pickle_stream(path.read_bytes())
