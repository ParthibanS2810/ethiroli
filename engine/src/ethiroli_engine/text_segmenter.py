"""Multilingual text segmentation for low-latency streaming TTS."""

from __future__ import annotations

import re

# Matches sentence-ending punctuation across Latin, Indic (danda), and CJK scripts.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।॥。！？])\s+")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[,;:\u0964\u0965—–-])\s+")
_WS_RE = re.compile(r"\s+")


def estimate_tokens(text: str) -> int:
    """Rough token count that works across Latin and Indic/CJK UTF-8 scripts."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, len(stripped) // 3)


def segment_text(
    text: str,
    *,
    first_tokens: int = 40,
    later_tokens: int = 70,
    growth: float = 2.5,
) -> list[str]:
    """Split text into progressive chunks for fast time-to-first-audio streaming.

    The first chunk stays small (`first_tokens`) so playback begins quickly,
    then subsequent chunks grow smoothly up to `later_tokens`.
    """
    cleaned = _WS_RE.sub(" ", text).strip()
    if not cleaned:
        return []

    raw_sentences = _SENTENCE_SPLIT_RE.split(cleaned)
    units: list[str] = []
    for sent in raw_sentences:
        sent = sent.strip()
        if not sent:
            continue
        if estimate_tokens(sent) <= later_tokens:
            units.append(sent)
            continue
        # Long sentence: split on clauses first, then hard-split by words
        for clause in _CLAUSE_SPLIT_RE.split(sent):
            clause = clause.strip()
            if not clause:
                continue
            if estimate_tokens(clause) <= later_tokens:
                units.append(clause)
            else:
                words = clause.split(" ")
                cur: list[str] = []
                for w in words:
                    cand = " ".join([*cur, w])
                    if cur and estimate_tokens(cand) > later_tokens:
                        units.append(" ".join(cur))
                        cur = [w]
                    else:
                        cur.append(w)
                if cur:
                    units.append(" ".join(cur))

    chunks: list[str] = []
    budget = float(first_tokens)
    buf: list[str] = []
    for unit in units:
        cand = " ".join([*buf, unit]) if buf else unit
        if buf and estimate_tokens(cand) > int(budget):
            chunks.append(" ".join(buf))
            buf = [unit]
            budget = min(float(later_tokens), budget * growth)
        else:
            buf.append(unit)
    if buf:
        chunks.append(" ".join(buf))
    return chunks
