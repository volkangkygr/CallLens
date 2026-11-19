SENTIMENTS = {"positive", "neutral", "negative", "angry"}


def call_signal_view(data: dict | None) -> dict:
    source = data if isinstance(data, dict) else {}
    sentiment = source.get("sentiment")
    if sentiment not in SENTIMENTS:
        sentiment = None
    return {
        "knockoutFailed": source.get("knockoutFailed") is True,
        "sentiment": sentiment,
        "escalationRisk": source.get("escalationRisk") is True,
    }


def evaluation_signal_update(
    sentiment: str | None,
    escalation_risk: bool,
    knockout_failed: bool,
) -> dict:
    return {
        "sentiment": sentiment if sentiment in SENTIMENTS else None,
        "escalationRisk": escalation_risk is True,
        "knockoutFailed": knockout_failed is True,
    }


def cleared_signal_update() -> dict:
    return {"sentiment": None, "escalationRisk": False, "knockoutFailed": False}
