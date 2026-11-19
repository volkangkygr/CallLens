from typing import NamedTuple

from services.scoring import NO

NO_FINALS = "Bu temsilci için kesin değerlendirme yok."
NO_SIGNAL = "Tekrarlayan Hayır yanıtı veya müşteri yorumu yok."
SOURCE_LIMIT = 10


class CoachingPlan(NamedTuple):
    actions: tuple[str, ...]
    source_ids: tuple[str, ...]
    cached: bool
    prompt: str | None


def select_source_calls(calls: list[dict], limit: int = SOURCE_LIMIT) -> list[dict]:
    eligible: list[dict] = []
    for call in calls:
        if call.get("processingStatus") != "Completed":
            continue
        if call.get("evaluationStatus") != "Final":
            continue
        call_id = call.get("callId")
        if not isinstance(call_id, str) or not call_id:
            continue
        eligible.append(call)
    eligible.sort(
        key=lambda item: (str(item.get("callDate") or ""), str(item.get("callId") or "")),
        reverse=True,
    )
    if limit < 1:
        return []
    return eligible[:limit]


def canonical_source_ids(calls: list[dict]) -> list[str]:
    return sorted(
        call["callId"]
        for call in calls
        if isinstance(call.get("callId"), str) and call.get("callId")
    )


def cached_coaching_summary(
    stored_summary: object,
    stored_ids: object,
    source_ids: list[str],
) -> str | None:
    if not isinstance(stored_summary, str) or not stored_summary.strip():
        return None
    if not isinstance(stored_ids, list) or len(stored_ids) != len(source_ids):
        return None
    normalized = [item if isinstance(item, str) else "" for item in stored_ids]
    if normalized != source_ids:
        return None
    return stored_summary.strip()


def frequent_no_titles(rows: list[dict], limit: int = 8) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for row in rows:
        if row.get("answer") != NO:
            continue
        title = row.get("title")
        if not isinstance(title, str):
            continue
        cleaned = " ".join(title.split())
        if not cleaned:
            continue
        counts[cleaned] = counts.get(cleaned, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:limit]


def csat_comments(calls: list[dict], limit: int = 6) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for call in calls:
        comment = call.get("csatLastComment")
        if not isinstance(comment, str):
            continue
        text = " ".join(comment.split())
        if not text or text in seen:
            continue
        seen.add(text)
        found.append(text[:240])
        if len(found) >= limit:
            break
    return found


def build_coaching_prompt(titles: list[tuple[str, int]], comments: list[str]) -> str:
    lines = [
        "Bir müşteri hizmetleri temsilcisi için 3 veya 4 maddelik Türkçe koçluk özeti yaz.",
        "Her madde tek cümlelik uygulanabilir bir eylem olsun.",
        "Puan hesaplama. Transkript alıntısı yazma.",
        "Yalnızca verilen kriter başlıklarını ve müşteri yorumlarını kullan.",
        "",
        "En sık Hayır alınan kriterler:",
    ]
    if titles:
        for title, count in titles:
            lines.append(f"{count}|{title}")
    else:
        lines.append("Yok")
    lines.append("")
    lines.append("Müşteri yorumları:")
    if comments:
        lines.extend(comments)
    else:
        lines.append("Yok")
    return "\n".join(lines)


def split_actions(summary: str) -> list[str]:
    actions: list[str] = []
    for line in summary.splitlines():
        text = line.strip().lstrip("-").strip()
        if text:
            actions.append(text)
    return actions


def clean_model_actions(actions: list[str]) -> list[str]:
    cleaned: list[str] = []
    for action in actions:
        if not isinstance(action, str):
            continue
        text = " ".join(action.strip().split())
        if text:
            cleaned.append(text[:300])
    if len(cleaned) < 3:
        raise ValueError("short")
    return cleaned[:4]


def plan_coaching(
    stored_summary: object,
    stored_ids: object,
    calls: list[dict],
    rows: list[dict],
) -> CoachingPlan:
    source = select_source_calls(calls)
    source_ids = canonical_source_ids(source)
    cached = cached_coaching_summary(stored_summary, stored_ids, source_ids)
    if cached is not None:
        return CoachingPlan(tuple(split_actions(cached)), tuple(source_ids), True, None)
    if not source:
        return CoachingPlan((NO_FINALS,), tuple(source_ids), False, None)
    allowed = set(source_ids)
    scoped = [row for row in rows if row.get("callId") in allowed]
    titles = frequent_no_titles(scoped)
    comments = csat_comments(source)
    if not titles and not comments:
        return CoachingPlan((NO_SIGNAL,), tuple(source_ids), False, None)
    return CoachingPlan((), tuple(source_ids), False, build_coaching_prompt(titles, comments))
