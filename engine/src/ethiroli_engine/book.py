"""Multi-format book importer, chapter splitter, and narration pause planner."""

from __future__ import annotations

import html
import json
import re
import zipfile
from pathlib import Path
from typing import Any

MAX_BYTES = 300 * 1024 * 1024
MAX_MEMBER = 512 * 1024 * 1024

PAUSES_MS = {
    "clause": 220,
    "sentence": 440,
    "ellipsis": 620,
    "dialogue": 650,
    "paragraph": 820,
    "title": 1200,
    "voice_switch": 260,
}

_TAG_RE = re.compile(r"<[^>]+>")
_HEADING_RE = re.compile(r"^(?:#{1,3}\s+|chapter\s+\d+|அத்தியாயம்\s+\d+|अध्याय\s+\d+)", re.IGNORECASE)
_SRT_TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}[.,]\d{3}\s+-->\s+")


def _decode_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8", "cp1252", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _strip_html(raw: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)</(p|div|h[1-6]|li|br|tr)>", "\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def _extract_epub(path: Path) -> str:
    total = 0
    parts: list[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        for info in sorted(zf.infolist(), key=lambda i: i.filename):
            if info.file_size > MAX_MEMBER:
                raise ValueError(f"EPUB member {info.filename} exceeds 512 MB cap")
            total += info.file_size
            if total > MAX_BYTES:
                raise ValueError("EPUB extracted content exceeds 300 MB cap")
            if info.filename.lower().endswith((".xhtml", ".html", ".htm")):
                raw = _decode_bytes(zf.read(info.filename))
                parts.append(_strip_html(raw))
    return "\n\n".join(parts)


def split_chapters(text: str, default_title: str = "Chapter 1") -> list[dict[str, str]]:
    """Split normalized plain text into titled chapters."""
    lines = text.splitlines()
    chapters: list[dict[str, str]] = []
    cur_title = default_title
    cur_lines: list[str] = []

    for line in lines:
        stripped = line.strip()
        if _HEADING_RE.match(stripped) and cur_lines:
            body = "\n".join(cur_lines).strip()
            if body:
                chapters.append({"title": cur_title, "text": body})
            cur_title = stripped.lstrip("# ").strip() or default_title
            cur_lines = []
        elif _HEADING_RE.match(stripped) and not cur_lines:
            cur_title = stripped.lstrip("# ").strip() or default_title
        else:
            cur_lines.append(line)

    tail = "\n".join(cur_lines).strip()
    if tail:
        chapters.append({"title": cur_title, "text": tail})
    return chapters


def import_text(path: Path) -> dict[str, Any]:
    """Import TXT, MD, HTML, SRT, VTT, or EPUB into clean chapters."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Input file exceeds 300 MB limit")

    ext = path.suffix.lower()
    if ext == ".epub":
        text = _extract_epub(path)
    else:
        raw = _decode_bytes(path.read_bytes())
        if ext in (".html", ".htm", ".xhtml"):
            text = _strip_html(raw)
        elif ext in (".srt", ".vtt"):
            kept = [
                ln.strip()
                for ln in raw.splitlines()
                if ln.strip()
                and not ln.strip().isdigit()
                and not _SRT_TIME_RE.match(ln.strip())
                and not ln.strip().upper().startswith("WEBVTT")
            ]
            text = "\n".join(kept)
        else:
            text = raw

    chapters = split_chapters(text, default_title=path.stem)
    total_words = sum(len(c["text"].split()) for c in chapters)
    return {
        "title": path.stem,
        "chapters": chapters,
        "chapter_count": len(chapters),
        "word_count": total_words,
    }


def save_book_state(book_dir: Path, state: dict[str, Any]) -> None:
    book_dir.mkdir(parents=True, exist_ok=True)
    p = book_dir / "state.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(p)
