"""ASR isim çakışması — transkripti değiştirmeden soru bazında işaret."""

from __future__ import annotations

import re

from core.config import address_question_ids
from schemas.evaluation import PreparedItem

MIN_NAME_LEN = 3
MIN_REP_HITS = 2
CUSTOMER_CLAIM = re.compile(
    r"(?:ismim|adım|benim\s+adı[mn])\s+([A-Za-zÇĞİÖŞÜçğıöşü]{3,})",
    re.IGNORECASE,
)
REP_HONORIFIC = re.compile(
    r"\b([A-Za-zÇĞİÖŞÜçğıöşü]{3,})\s+"
    r"(?:Bey|Hanım|Beyefendi|Hanımefendi)(?:['’](?:a|e|ı|i|in|ın|ya|ye))?\b",
    re.IGNORECASE,
)
_SUFFIXES = ("'a", "'e", "'ı", "'i", "'in", "'ın", "'ya", "'ye")
_CONFLICT_REASON = (
    "ASR isim çakışması: müşteri beyanı ile temsilci hitabı uyuşmuyor."
)


def apply_address_conflicts(
    items: tuple[PreparedItem, ...],
    segments: list[dict],
    roles: dict[str, str],
    question_ids: frozenset[str] | None = None,
) -> tuple[PreparedItem, ...]:
    targets = question_ids if question_ids is not None else address_question_ids()
    if not targets or not has_asr_name_conflict(segments, roles):
        return items
    updated: list[PreparedItem] = []
    for item in items:
        if item.question_id not in targets:
            updated.append(item)
            continue
        updated.append(
            item._replace(
                ai_answer="Unresolved",
                explanation=item.explanation,
                evidence=(),
                uncertainty_flag=True,
                review_reason=_CONFLICT_REASON,
                uncertainty_code="asr_name_conflict",
            )
        )
    return tuple(updated)


def has_asr_name_conflict(segments: list[dict], roles: dict[str, str]) -> bool:
    if _rep_honorific_spelling_conflict(segments, roles):
        return True
    customer_name = _customer_declared_name(segments, roles)
    if customer_name is None:
        return False
    hits = _representative_honorific_counts(segments, roles)
    mismatched = 0
    for name, count in hits.items():
        if _normalize_name(name) == customer_name:
            continue
        mismatched += count
    return mismatched >= MIN_REP_HITS


def _customer_declared_name(segments: list[dict], roles: dict[str, str]) -> str | None:
    names: set[str] = set()
    for segment in segments:
        label = segment.get("speakerLabel")
        text = segment.get("text")
        if not isinstance(label, str) or not isinstance(text, str):
            continue
        if roles.get(label) != "Customer":
            continue
        for match in CUSTOMER_CLAIM.finditer(text):
            cleaned = _normalize_name(match.group(1))
            if len(cleaned) >= MIN_NAME_LEN:
                names.add(cleaned)
    if len(names) != 1:
        return None
    return next(iter(names))


def _rep_honorific_spelling_conflict(segments: list[dict], roles: dict[str, str]) -> bool:
    """Temsilci hitaplarında aynı kişi için birden fazla yazım (ör. Akif / Açık)."""
    counts = _representative_honorific_counts(segments, roles)
    if len(counts) < 2:
        return False
    return sum(counts.values()) >= MIN_REP_HITS


def _representative_honorific_counts(
    segments: list[dict],
    roles: dict[str, str],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for segment in segments:
        label = segment.get("speakerLabel")
        text = segment.get("text")
        if not isinstance(label, str) or not isinstance(text, str):
            continue
        if roles.get(label) != "Representative":
            continue
        for match in REP_HONORIFIC.finditer(text):
            name = match.group(1)
            key = _normalize_name(name)
            if len(key) < MIN_NAME_LEN:
                continue
            counts[key] = counts.get(key, 0) + 1
    return counts


def _normalize_name(value: str) -> str:
    text = value.strip()
    for suffix in _SUFFIXES:
        if text.casefold().endswith(suffix):
            text = text[: -len(suffix)].strip()
            break
    folded = " ".join(text.casefold().split())
    return folded.replace("i̇", "i")