from typing import Any, Literal, NamedTuple

from schemas.coaching import CoachingActionItem, CoachingCriterionStat, CoachingModelOutput
from services.scoring import NO, YES

NO_FINALS = "Bu temsilci için kesin değerlendirme yok."
NO_SIGNAL = "Belirgin bir gelişim konusu çıkmadı."
NO_SIGNAL_POSITIVE = (
    "Son incelediğimiz çağrılarda puanlar güçlü; şu an ek bir koçluk adımı gerekmiyor."
)


def notice_kind_for_summary(text: str) -> Literal["no_finals", "no_signal", "strong_performance"]:
    if text == NO_FINALS:
        return "no_finals"
    if text == NO_SIGNAL_POSITIVE:
        return "strong_performance"
    return "no_signal"
SOURCE_LIMIT = 10
PLAN_VERSION = 4


class CoachingPlan(NamedTuple):
    notice: str | None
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


def cached_coaching_plan(
    stored_plan: object,
    stored_ids: object,
    source_ids: list[str],
) -> dict[str, Any] | None:
    if not isinstance(stored_plan, dict):
        return None
    if stored_plan.get("planVersion") != PLAN_VERSION:
        return None
    if not isinstance(stored_ids, list) or len(stored_ids) != len(source_ids):
        return None
    normalized = [item if isinstance(item, str) else "" for item in stored_ids]
    if normalized != source_ids:
        return None
    return stored_plan


def short_criterion_label(title: str) -> str:
    text = " ".join(title.split())
    if not text:
        return "Kriter"
    if "?" in text:
        text = text.split("?")[0].strip()
    lowered = text.casefold()
    for needle, label in (
        ("kapanış", "Kapanış"),
        ("veda", "Kapanış"),
        ("selamlama", "Selamlama"),
        ("karşılama", "Selamlama"),
        ("kimlik", "Kimlik"),
        ("doğru bilgi", "Doğru bilgi"),
        ("eksiksiz bilgi", "Eksiksiz bilgi"),
        ("nazik", "Üslup"),
        ("üslup", "Üslup"),
        ("empati", "Empati"),
        ("beklet", "Bekletme"),
        ("teşekkür", "Teşekkür"),
        ("adıyla", "İsimle hitap"),
        ("müşteriyi ad", "İsimle hitap"),
        ("nezaket", "Nezaket"),
        ("sorunu net", "Sorun özeti"),
        ("işlem önces", "Bekleme öncesi"),
        ("öncesinde bilgi", "Bekleme öncesi"),
        ("profesyonel", "Profesyonellik"),
        ("veda cümle", "Kapanış"),
    ):
        if needle in lowered:
            return label
    words = text.split()
    if len(words) > 4:
        text = " ".join(words[:4])
    if len(text) > 26:
        text = text[:23].rstrip() + "…"
    return text[0].upper() + text[1:] if text else "Kriter"


def _criterion_tone(no_count: int, yes_count: int, call_count: int) -> Literal["growth", "strength", "neutral"]:
    if call_count < 1:
        return "neutral"
    no_rate = no_count / call_count
    yes_rate = yes_count / call_count
    if no_count >= 4 or no_rate >= 0.45:
        return "growth"
    if yes_rate >= 0.65 and no_count <= 3:
        return "strength"
    if no_count > yes_count and no_count >= 2:
        return "growth"
    if yes_rate >= 0.55:
        return "strength"
    if no_count >= 2:
        return "neutral"
    return "strength" if yes_count >= no_count else "neutral"


def criterion_stats(rows: list[dict], source_ids: list[str], limit: int = 8) -> list[CoachingCriterionStat]:
    allowed = set(source_ids)
    call_total = len(source_ids)
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        call_id = row.get("callId")
        if call_id not in allowed:
            continue
        title = row.get("title")
        answer = row.get("answer")
        if not isinstance(title, str):
            continue
        key = " ".join(title.split())
        bucket = grouped.setdefault(
            key,
            {"yes": 0, "no": 0, "calls": set(), "no_calls": []},
        )
        bucket["calls"].add(call_id)
        if answer == YES:
            bucket["yes"] += 1
        elif answer == NO:
            bucket["no"] += 1
            bucket["no_calls"].append(call_id)
    ranked = sorted(
        grouped.items(),
        key=lambda item: (-item[1]["no"], item[1]["yes"], item[0]),
    )
    merged: dict[str, dict[str, Any]] = {}
    for full_title, bucket in ranked[:limit]:
        label = short_criterion_label(full_title)
        entry = merged.setdefault(
            label,
            {"yes": 0, "no": 0, "no_calls": [], "full_title": full_title},
        )
        entry["yes"] += bucket["yes"]
        entry["no"] += bucket["no"]
        entry["no_calls"].extend(bucket["no_calls"])
        if len(full_title) > len(entry["full_title"]):
            entry["full_title"] = full_title
    stats: list[CoachingCriterionStat] = []
    for label, bucket in merged.items():
        no_calls = sorted(set(bucket["no_calls"]))[:4]
        yes_count = bucket["yes"]
        no_count = bucket["no"]
        stats.append(
            CoachingCriterionStat(
                shortLabel=label,
                yesCount=yes_count,
                noCount=no_count,
                callCount=call_total,
                tone=_criterion_tone(no_count, yes_count, call_total),
                sampleCallIds=no_calls,
                fullTitle=bucket["full_title"],
            )
        )
    stats.sort(key=lambda item: (-item.noCount, item.yesCount, item.shortLabel))
    growth = [item for item in stats if item.noCount > item.yesCount]
    strength = [item for item in stats if item.yesCount > item.noCount]
    neutral = [item for item in stats if item.noCount == item.yesCount and item.noCount > 0]
    ordered = growth[:4] + strength[:4] + neutral[:2]
    return ordered[:8]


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


def build_coaching_prompt(
    *,
    representative_name: str,
    source_ids: list[str],
    stats: list[CoachingCriterionStat],
    comments: list[str],
) -> str:
    lines = [
        "Sen deneyimli bir çağrı merkezi kalite koçusun. Yalnızca JSON döndür: diagnosis, weeklyGoal, actions.",
        "diagnosis: Tek veya iki cümle. Temsilcinin adını kullan. Evet > Hayır olan kriterleri güçlü yön diye yaz; "
        "yalnızca Hayır > Evet olanları gelişim alanı say. Evet baskın bir kriteri asla acil gelişim diye gösterme.",
        "weeklyGoal: Ölçülebilir tek hedef (ör. önümüzdeki 5 çağrıda …).",
        "actions: 2 veya 3 öğe; yalnızca Hayır > Evet olan kriterler için. Her öğe: title (kısaEtiket + parantez içinde X çağrıda Hayır), "
        "detail (o kriterde neyin eksik kaldığı, 1-2 cümle; detail ile examplePhrase uyumlu olsun), "
        "examplePhrase (detaildeki davranışı somutlaştıran replik; Kapanış için mutlaka ek talep/ihtiyaç sorusu içersin; "
        "veda tek başına yetmez), "
        "relatedCallIds (yalnızca o kriter satırındaki örnekHayırÇağrıları listesinden, en fazla 3; "
        "farklı kriterlerde mümkünse farklı ID seç), "
        "failCount (o kriterdeki Hayır sayısı).",
        "Öncelik: en çok Hayır alan kriterler. Müşteri yorumu varsa aksiyonlara yansıt.",
        "Yasak: genel klişeler ('memnuniyetle yardımcı olacağım', 'endişe etmeyin', 'iyi günler dilerim' tek başına), "
        "'nazik olun', transkript alıntısı, listede olmayan kriter, puan hesabı, veri dışı çağrı ID'si, "
        "gramer hatası (cümleciği değil cümlesi).",
        "",
        f"Temsilci: {representative_name}",
        f"İncelenen çağrı sayısı: {len(source_ids)}",
        f"İzin verilen çağrı ID'leri: {', '.join(source_ids)}",
        "",
        "Kriter özeti (kısaEtiket|hayır|evet|toplamÇağrı|örnekHayırÇağrıları):",
    ]
    if stats:
        for row in stats:
            samples = ",".join(row.sampleCallIds) if row.sampleCallIds else "-"
            lines.append(f"{row.shortLabel}|{row.noCount}|{row.yesCount}|{row.callCount}|{samples}")
    else:
        lines.append("Yok")
    lines.append("")
    lines.append("Müşteri yorumları:")
    if comments:
        lines.extend(comments)
    else:
        lines.append("Yok")
    return "\n".join(lines)


def summary_text_from_plan(diagnosis: str, weekly_goal: str, actions: list[CoachingActionItem]) -> str:
    chunks = [diagnosis.strip(), "", f"Haftalık hedef: {weekly_goal.strip()}"]
    for index, action in enumerate(actions, start=1):
        chunks.append("")
        chunks.append(f"{index}. {action.title}")
        chunks.append(action.detail)
        chunks.append(f"Örnek: {action.examplePhrase}")
    return "\n".join(chunks).strip()


_GENERIC_PHRASE_MARKERS = (
    "memnuniyetle yardımcı",
    "endişe etmeyin",
    "beni aradığınız için teşekkür",
    "iyi günler dilerim",
)


def _match_stat_for_title(title: str, stats: list[CoachingCriterionStat]) -> CoachingCriterionStat | None:
    lowered = title.casefold()
    for stat in stats:
        if stat.shortLabel.casefold() in lowered:
            return stat
    return None


def _example_phrase_for_action(title: str, detail: str, phrase: str) -> str:
    low = phrase.casefold()
    if not any(marker in low for marker in _GENERIC_PHRASE_MARKERS):
        title_low = title.casefold()
        if "kapanış" in title_low or "kapanış" in detail.casefold():
            if "?" in phrase or "başka" in low or "ek " in low or "talep" in low:
                return phrase
        else:
            return phrase
    title_low = title.casefold()
    detail_low = detail.casefold()
    if "kapanış" in title_low or "kapanış" in detail_low or "veda" in detail_low:
        return (
            "Bu konuda aklınıza takılan başka bir nokta var mı? "
            "Yardımcı olabileceğim farklı bir işlem yoksa iyi günler dilerim."
        )
    if "üslup" in title_low or "nazik" in detail_low or "ton" in detail_low:
        return "Yaşadığınız gecikmenin sizi yorduğunu anlıyorum; şimdi birlikte netleştirelim."
    return phrase


def enrich_actions_from_stats(
    actions: list[CoachingActionItem],
    stats: list[CoachingCriterionStat],
    allowed_ids: set[str],
) -> list[CoachingActionItem]:
    enriched: list[CoachingActionItem] = []
    for action in actions:
        stat = _match_stat_for_title(action.title, stats)
        ids = list(action.relatedCallIds)
        fail = action.failCount
        phrase = action.examplePhrase
        if stat is not None and stat.noCount > stat.yesCount:
            sample = [item for item in stat.sampleCallIds if item in allowed_ids][:3]
            if sample:
                ids = sample
            if fail is None:
                fail = stat.noCount
            phrase = _example_phrase_for_action(action.title, action.detail, phrase)
        enriched.append(
            CoachingActionItem(
                title=action.title,
                detail=action.detail,
                examplePhrase=phrase,
                relatedCallIds=ids,
                failCount=fail,
            )
        )
    return enriched


def polish_coaching_text(text: str) -> str:
    cleaned = " ".join(text.split())
    return (
        cleaned.replace("cümleciği", "cümlesi")
        .replace("Cümleciği", "Cümlesi")
        .replace("cümlecik", "cümle")
    )


def clean_model_output(
    raw: CoachingModelOutput,
    allowed_ids: set[str],
    stats: list[CoachingCriterionStat] | None = None,
) -> CoachingModelOutput:
    diagnosis = polish_coaching_text(raw.diagnosis.strip())
    weekly = polish_coaching_text(raw.weeklyGoal.strip())
    if len(diagnosis) < 20:
        raise ValueError("short")
    if len(weekly) < 15:
        raise ValueError("short")
    cleaned_actions: list[CoachingActionItem] = []
    for action in raw.actions:
        title = polish_coaching_text(action.title.strip())[:120]
        detail = polish_coaching_text(action.detail.strip())[:400]
        phrase = polish_coaching_text(action.examplePhrase.strip())[:320]
        if len(title) < 5 or len(detail) < 20 or len(phrase) < 15:
            continue
        ids = [item for item in action.relatedCallIds if isinstance(item, str) and item in allowed_ids][:4]
        fail = action.failCount if isinstance(action.failCount, int) and action.failCount >= 0 else None
        cleaned_actions.append(
            CoachingActionItem(
                title=title,
                detail=detail,
                examplePhrase=phrase,
                relatedCallIds=ids,
                failCount=fail,
            )
        )
    if len(cleaned_actions) < 2:
        raise ValueError("short")
    if stats:
        cleaned_actions = enrich_actions_from_stats(cleaned_actions, stats, allowed_ids)
    return CoachingModelOutput(
        diagnosis=diagnosis[:420],
        weeklyGoal=weekly[:280],
        actions=cleaned_actions[:3],
    )


def plan_payload_from_storage(plan: dict[str, Any]) -> dict[str, Any] | None:
    try:
        output = CoachingModelOutput.model_validate(
            {
                "diagnosis": plan.get("diagnosis"),
                "weeklyGoal": plan.get("weeklyGoal"),
                "actions": plan.get("actions") or [],
            }
        )
    except Exception:
        return None
    return {
        "diagnosis": output.diagnosis,
        "weeklyGoal": output.weeklyGoal,
        "actions": [item.model_dump() for item in output.actions],
        "planVersion": PLAN_VERSION,
    }


def plan_coaching(
    stored_plan: object,
    stored_ids: object,
    calls: list[dict],
    rows: list[dict],
    *,
    representative_name: str,
) -> CoachingPlan:
    source = select_source_calls(calls)
    source_ids = canonical_source_ids(source)
    cached = cached_coaching_plan(stored_plan, stored_ids, source_ids)
    if cached is not None:
        return CoachingPlan(None, tuple(source_ids), True, None)
    if not source:
        return CoachingPlan(NO_FINALS, tuple(source_ids), False, None)
    allowed = set(source_ids)
    scoped = [row for row in rows if row.get("callId") in allowed]
    stats = criterion_stats(scoped, source_ids)
    comments = csat_comments(source)
    if not any(item.noCount > 0 for item in stats) and not comments:
        notice = NO_SIGNAL_POSITIVE if stats and all(item.noCount == 0 for item in stats) else NO_SIGNAL
        return CoachingPlan(notice, tuple(source_ids), False, None)
    prompt = build_coaching_prompt(
        representative_name=representative_name,
        source_ids=source_ids,
        stats=stats,
        comments=comments,
    )
    return CoachingPlan(None, tuple(source_ids), False, prompt)