"""ISO 639-1 to NLLB-200 Flores-200 language mapping and script detection."""

from __future__ import annotations

NLLB_CODES: dict[str, str] = {
    "en": "eng_Latn",
    "ta": "tam_Taml",
    "hi": "hin_Deva",
    "te": "tel_Telu",
    "ml": "mal_Mlym",
    "kn": "kan_Knda",
    "mr": "mar_Deva",
    "bn": "ben_Beng",
    "pa": "pan_Guru",
    "gu": "guj_Gujr",
    "ur": "urd_Arab",
    "ne": "npi_Deva",
    "si": "sin_Sinh",
    "as": "asm_Beng",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
    "zh": "zho_Hans",
    "es": "spa_Latn",
    "fr": "fra_Latn",
    "de": "deu_Latn",
    "it": "ita_Latn",
    "pt": "por_Latn",
    "ru": "rus_Cyrl",
    "uk": "ukr_Cyrl",
    "ar": "arb_Arab",
    "tr": "tur_Latn",
    "vi": "vie_Latn",
    "th": "tha_Thai",
    "id": "ind_Latn",
    "pl": "pol_Latn",
    "nl": "nld_Latn",
    "sv": "swe_Latn",
}


def nllb_code(iso_lang: str) -> str:
    """Resolve ISO 639-1 code to Flores-200 code (raises ValueError if unsupported)."""
    code = NLLB_CODES.get(iso_lang.lower().strip())
    if code is None:
        raise ValueError(f"Unsupported translation language: {iso_lang!r}")
    return code


def detect_script_lang(text: str) -> str | None:
    """Fast Unicode block heuristic for Indic, CJK, and Cyrillic scripts."""
    if not text:
        return None
    counts = {
        "ta": sum(1 for c in text if "\u0b80" <= c <= "\u0bff"),
        "hi": sum(1 for c in text if "\u0900" <= c <= "\u097f"),
        "te": sum(1 for c in text if "\u0c00" <= c <= "\u0c7f"),
        "ml": sum(1 for c in text if "\u0d00" <= c <= "\u0d7f"),
        "kn": sum(1 for c in text if "\u0c80" <= c <= "\u0cff"),
        "bn": sum(1 for c in text if "\u0980" <= c <= "\u09ff"),
        "pa": sum(1 for c in text if "\u0a00" <= c <= "\u0a7f"),
        "gu": sum(1 for c in text if "\u0a80" <= c <= "\u0aff"),
        "ja": sum(1 for c in text if "\u3040" <= c <= "\u30ff"),
        "ko": sum(1 for c in text if "\uac00" <= c <= "\ud7af"),
        "ar": sum(1 for c in text if "\u0600" <= c <= "\u06ff"),
    }
    best_lang, best_count = max(counts.items(), key=lambda kv: kv[1])
    if best_count >= 2:
        return best_lang
    cyr = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
    if cyr >= 2:
        return "uk" if any(c in "іїєґІЇЄҐ" for c in text) else "ru"
    return None
