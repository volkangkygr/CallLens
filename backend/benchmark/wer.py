"""ASR/WER için ortak metin normalizasyonu (benchmark; üretim değil)."""

from __future__ import annotations

import re

_TEXT_MARKS = re.compile(r"[^\w\s]", re.UNICODE)
_THOUSANDS = re.compile(r"\b\d{1,3}(?:\.\d{3})+\b")
_PLAIN_INT = re.compile(r"\b\d+\b")
_ABBREV = {
    "hnm": "hanım",
    "hm": "hanım",
    "hanm": "hanım",
}


def _tr_casefold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").casefold()


def _int_to_tr_word(value: int) -> str:
    if value == 1_000:
        return "bin"
    if value == 1_000_000:
        return "milyon"
    if 0 < value < 10_000:
        return str(value)
    return str(value)


def _replace_numbers(text: str) -> str:
    def repl_thousands(match: re.Match[str]) -> str:
        raw = match.group(0).replace(".", "")
        try:
            return _int_to_tr_word(int(raw))
        except ValueError:
            return match.group(0)

    text = _THOUSANDS.sub(repl_thousands, text)

    def repl_plain(match: re.Match[str]) -> str:
        try:
            return _int_to_tr_word(int(match.group(0)))
        except ValueError:
            return match.group(0)

    return _PLAIN_INT.sub(repl_plain, text)


def expand_abbreviations(text: str) -> str:
    words = text.split()
    out: list[str] = []
    for word in words:
        key = _tr_casefold(word)
        out.append(_ABBREV.get(key, word))
    return " ".join(out)


def normalize_text_for_align(text: str) -> str:
    text = _tr_casefold(text.strip())
    text = _replace_numbers(text)
    text = expand_abbreviations(text)
    text = _TEXT_MARKS.sub(" ", text)
    return " ".join(text.split())


def normalize_token(word: str) -> str:
    return normalize_text_for_align(word)


def tokenize_words(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return text.split()