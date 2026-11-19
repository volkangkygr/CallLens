MAX_VOTES = 30
MAX_COMMENT = 200
RATE_LIMIT = 5
RATE_WINDOW_SECONDS = 10
_CSAT_KEEP = (
    "csatToken",
    "csatScore",
    "csatCount",
    "csatSum",
    "csatLastScore",
    "csatLastComment",
    "csatUpdatedAt",
)


class CsatRuleError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def clean_stars(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 5:
        raise CsatRuleError("score")
    return value


def clean_comment(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise CsatRuleError("comment")
    text = value.strip()
    if not text:
        return None
    if len(text) > MAX_COMMENT:
        raise CsatRuleError("comment")
    return text


def csat_mismatch(
    current_score: object,
    csat_score: object,
    csat_count: object,
) -> bool:
    if isinstance(csat_count, bool) or not isinstance(csat_count, int) or csat_count <= 0:
        return False
    if isinstance(current_score, bool) or not isinstance(current_score, (int, float)):
        return False
    if isinstance(csat_score, bool) or not isinstance(csat_score, (int, float)):
        return False
    if current_score >= 80 and csat_score <= 2:
        return True
    if current_score <= 50 and csat_score >= 4:
        return True
    return False


def mismatch_update(call: dict | None, current_score: object) -> dict[str, bool]:
    if not isinstance(call, dict):
        return {"csatMismatchFlag": False}
    return {
        "csatMismatchFlag": csat_mismatch(
            current_score,
            _number(call.get("csatScore")),
            call.get("csatCount"),
        )
    }


def vote_state(call: dict) -> dict:
    count = call.get("csatCount")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        count = 0
    total = call.get("csatSum")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        score = _number(call.get("csatScore"))
        if score is None or count == 0:
            total = 0
            if score is None:
                count = 0
        else:
            total = int(round(score * count))
    return {
        "csatCount": count,
        "csatSum": total,
        "currentScore": _number(call.get("currentScore")),
    }


def apply_vote(state: dict, stars: int, comment: str | None) -> dict:
    count = state["csatCount"]
    if not isinstance(count, int) or count >= MAX_VOTES:
        raise CsatRuleError("cap")
    total = state["csatSum"] + stars
    new_count = count + 1
    average = total / new_count
    return {
        "csatSum": total,
        "csatCount": new_count,
        "csatScore": average,
        "csatLastScore": stars,
        "csatLastComment": comment,
        "csatMismatchFlag": csat_mismatch(state["currentScore"], average, new_count),
    }


def csat_view(data: dict, *, include_token: bool = False, updated_at: str | None = None) -> dict:
    count = data.get("csatCount")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        count = 0
    last = data.get("csatLastScore")
    if isinstance(last, bool) or not isinstance(last, int) or last < 1 or last > 5:
        last = None
    comment = data.get("csatLastComment")
    if not isinstance(comment, str) or not comment.strip():
        comment = None
    else:
        comment = comment.strip()
    view = {
        "csatScore": _number(data.get("csatScore")),
        "csatCount": count,
        "csatLastScore": last,
        "csatLastComment": comment,
        "csatUpdatedAt": updated_at,
        "csatMismatchFlag": data.get("csatMismatchFlag") is True,
    }
    if include_token:
        token = data.get("csatToken")
        view["csatToken"] = token if isinstance(token, str) and token else None
    return view


def csat_reset_patch() -> dict:
    return {
        "csatScore": None,
        "csatSum": None,
        "csatCount": 0,
        "csatLastScore": None,
        "csatLastComment": None,
        "csatUpdatedAt": None,
        "csatMismatchFlag": False,
    }


def role_update_preserves_csat(patch: dict) -> bool:
    if patch.get("csatMismatchFlag") is not False:
        return False
    return all(key not in patch for key in _CSAT_KEEP)


def csat_log_fields(call_id: str | None, event: str, error_category: str | None = None) -> dict:
    fields = {"stage": "csat", "event": event}
    if isinstance(call_id, str) and call_id:
        fields["callId"] = call_id
    if error_category:
        fields["errorCategory"] = error_category
    return fields


def allow_vote_attempt(
    token: str,
    now: float,
    store: dict[str, list[float]],
    *,
    limit: int = RATE_LIMIT,
    window: float = RATE_WINDOW_SECONDS,
) -> bool:
    hits = [stamp for stamp in store.get(token, []) if now - stamp < window]
    if len(hits) >= limit:
        store[token] = hits
        return False
    hits.append(now)
    store[token] = hits
    return True


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)
