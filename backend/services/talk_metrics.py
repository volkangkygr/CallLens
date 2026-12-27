REPRESENTATIVE = "Representative"
CUSTOMER = "Customer"

_ROLE_FIELDS = (
    "representativeTalkSeconds",
    "customerTalkSeconds",
    "firstResponseSeconds",
)
_MEASURED_FIELDS = (
    "recordingDurationSeconds",
    "overlapSeconds",
    "silenceSeconds",
    "longestSilenceSeconds",
    "turnCount",
    "speakerShares",
)


def cleared_talk_metrics() -> dict:
    cleared = {field: None for field in _ROLE_FIELDS}
    cleared.update({field: None for field in _MEASURED_FIELDS})
    return cleared


def recording_duration_seconds(segments: list[dict] | None) -> float | None:
    return _recording_duration(_intervals(segments))


def talk_metrics(segments: list[dict] | None, speaker_roles: dict | None) -> dict:
    intervals = _intervals(segments)
    grouped: dict[str, list[tuple[float, float]]] = {}
    for start, end, label in intervals:
        grouped.setdefault(label, []).append((start, end))
    unions = {label: _union(pieces) for label, pieces in grouped.items()}
    labels = set(unions)
    all_union = _union([(start, end) for start, end, _label in intervals])
    silence, longest = _silence(all_union)
    shares = _shares(unions)
    metrics = {
        "representativeTalkSeconds": None,
        "customerTalkSeconds": None,
        "recordingDurationSeconds": _recording_duration(intervals),
        "overlapSeconds": _overlap(unions),
        "silenceSeconds": silence,
        "longestSilenceSeconds": longest,
        "firstResponseSeconds": None,
        "turnCount": _turns(intervals),
        "speakerShares": shares,
    }
    roles = _ready_roles(speaker_roles, labels)
    if roles is None:
        return metrics
    representative, customers = roles
    representative_union = unions[representative]
    customer_pieces = [piece for label in customers for piece in unions[label]]
    metrics["representativeTalkSeconds"] = _length(representative_union)
    metrics["customerTalkSeconds"] = _length(_union(customer_pieces))
    metrics["firstResponseSeconds"] = representative_union[0][0]
    return metrics


def stored_talk_metrics(data: dict | None) -> dict:
    source = data if isinstance(data, dict) else {}
    return {
        "representativeTalkSeconds": _optional_seconds(source.get("representativeTalkSeconds")),
        "customerTalkSeconds": _optional_seconds(source.get("customerTalkSeconds")),
        "recordingDurationSeconds": _optional_seconds(source.get("recordingDurationSeconds")),
        "overlapSeconds": _optional_seconds(source.get("overlapSeconds")),
        "silenceSeconds": _optional_seconds(source.get("silenceSeconds")),
        "longestSilenceSeconds": _optional_seconds(source.get("longestSilenceSeconds")),
        "firstResponseSeconds": _optional_seconds(source.get("firstResponseSeconds")),
        "turnCount": _optional_count(source.get("turnCount")),
        "speakerShares": _stored_shares(source.get("speakerShares")),
    }


def _intervals(segments: list[dict] | None) -> list[tuple[float, float, str]]:
    if not isinstance(segments, list):
        return []
    parsed: list[tuple[float, float, str]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        label = segment.get("speakerLabel")
        start = _optional_seconds(segment.get("startTime"))
        end = _optional_seconds(segment.get("endTime"))
        if not isinstance(label, str) or not label.strip() or start is None or end is None:
            continue
        if end <= start:
            continue
        parsed.append((start, end, label.strip()))
    parsed.sort(key=lambda item: (item[0], item[1], item[2]))
    return parsed


def _union(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for start, end in ordered[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
            continue
        merged.append([start, end])
    return [(start, end) for start, end in merged]


def _length(intervals: list[tuple[float, float]]) -> float:
    return sum(end - start for start, end in intervals)


def _recording_duration(intervals: list[tuple[float, float, str]]) -> float | None:
    if not intervals:
        return None
    start = min(item[0] for item in intervals)
    end = max(item[1] for item in intervals)
    if end <= start:
        return None
    return end - start


def _silence(intervals: list[tuple[float, float]]) -> tuple[float, float]:
    if len(intervals) < 2:
        return 0.0, 0.0
    gaps = [
        intervals[index + 1][0] - intervals[index][1]
        for index in range(len(intervals) - 1)
        if intervals[index + 1][0] > intervals[index][1]
    ]
    if not gaps:
        return 0.0, 0.0
    return sum(gaps), max(gaps)


def _overlap(unions: dict[str, list[tuple[float, float]]]) -> float:
    events: list[tuple[float, int]] = []
    for intervals in unions.values():
        for start, end in intervals:
            events.append((start, 1))
            events.append((end, -1))
    events.sort(key=lambda item: (item[0], item[1]))
    active = 0
    overlap = 0.0
    previous: float | None = None
    for time, delta in events:
        if previous is not None and time > previous and active >= 2:
            overlap += time - previous
        active += delta
        previous = time
    return overlap


def _turns(intervals: list[tuple[float, float, str]]) -> int:
    if not intervals:
        return 0
    turns = 1
    label = intervals[0][2]
    end = intervals[0][1]
    for start, next_end, next_label in intervals[1:]:
        if next_label == label and start <= end:
            end = max(end, next_end)
            continue
        turns += 1
        label = next_label
        end = next_end
    return turns


def _shares(unions: dict[str, list[tuple[float, float]]]) -> list[dict]:
    seconds = {label: _length(intervals) for label, intervals in unions.items()}
    total = sum(seconds.values())
    shares: list[dict] = []
    for label in sorted(seconds):
        duration = seconds[label]
        share = 0.0 if total <= 0 else duration / total
        shares.append({"speakerLabel": label, "seconds": duration, "share": share})
    return shares


def _ready_roles(
    speaker_roles: dict | None,
    labels: set[str],
) -> tuple[str, list[str]] | None:
    if not labels or not isinstance(speaker_roles, dict) or set(speaker_roles) != labels:
        return None
    representatives = [
        label for label, role in speaker_roles.items() if role == REPRESENTATIVE
    ]
    customers = [label for label, role in speaker_roles.items() if role == CUSTOMER]
    if len(representatives) != 1 or len(customers) != len(labels) - 1:
        return None
    return representatives[0], customers


def _stored_shares(value: object) -> list[dict] | None:
    if not isinstance(value, list):
        return None
    shares: list[dict] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        label = item.get("speakerLabel")
        seconds = _optional_seconds(item.get("seconds"))
        share = item.get("share")
        if not isinstance(label, str) or not label or seconds is None:
            continue
        if isinstance(share, bool) or not isinstance(share, (int, float)):
            continue
        shares.append({"speakerLabel": label, "seconds": seconds, "share": float(share)})
    return shares


def _optional_seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0:
        return None
    return float(value)


def _optional_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value
