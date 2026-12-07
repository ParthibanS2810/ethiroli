"""SRT and ASS rolling subtitle formatting for Ethiroli Redub."""

from __future__ import annotations

from typing import Any

LINE_UNITS = 42


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6_000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def wrap_two_lines(text: str, max_units: int = LINE_UNITS) -> str:
    words = text.strip().split()
    if not words:
        return ""
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        cand = " ".join([*cur, w])
        if cur and len(cand) > max_units and len(lines) == 0:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines[:2])


def format_srt(segments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        start = _fmt_srt_time(float(seg.get("start", 0.0)))
        end = _fmt_srt_time(float(seg.get("end", 0.0)))
        text = wrap_two_lines(str(seg.get("text", "")))
        if not text:
            continue
        blocks.append(f"{idx}\n{start} --> {end}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_ass(segments: list[dict[str, Any]], title: str = "Ethiroli Redub") -> str:
    header = (
        "[Script Info]\n"
        f"Title: {title}\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1920\n"
        "PlayResY: 1080\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Noto Sans,52,&H00FFFFFF,&H000088EF,&H000F172A,&H80000000,-1,0,0,0,100,100,0,0,3,3,0,2,80,80,54,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = []
    for seg in segments:
        start = _fmt_ass_time(float(seg.get("start", 0.0)))
        end = _fmt_ass_time(float(seg.get("end", 0.0)))
        text = wrap_two_lines(str(seg.get("text", ""))).replace("\n", r"\N")
        if text:
            events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")
    return header + "\n".join(events) + "\n"
