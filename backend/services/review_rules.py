from services.call_signals import cleared_signal_update
from services.processing_time import cleared_duration_update
from services.scoring import cleared_calibration
from services.talk_metrics import cleared_talk_metrics

CUSTOMER = "Customer"
REPRESENTATIVE = "Representative"
MIN_SPEAKERS = 2
MAX_SPEAKERS = 4
ANSWERED = { "Yes", "No" }
AI_FIELDS = (
    "aiAnswer",
    "explanation",
    "evidence",
    "uncertaintyFlag",
    "reviewReason",
)
OPEN_TASK_STATES = {"Pending", "Active"}
ROLE_STATUSES = {"Role Review", "Completed", "Failed"}


def speaker_count_allowed(count: int) -> bool:
    return MIN_SPEAKERS <= count <= MAX_SPEAKERS


def valid_role_map(assignments: dict[str, str]) -> bool:
    if not speaker_count_allowed(len(assignments)):
        return False
    values = list(assignments.values())
    return values.count(REPRESENTATIVE) == 1 and values.count(CUSTOMER) == len(values) - 1


def normalize_role_assignments(
    labels: set[str],
    assignments: dict[str, str],
) -> dict[str, str] | None:
    if not speaker_count_allowed(len(labels)) or set(assignments) != labels:
        return None
    chosen = {label: assignments[label] for label in labels}
    if not valid_role_map(chosen):
        return None
    return {label: chosen[label] for label in sorted(labels)}


def role_change_allowed(
    processing_status: str,
    processing_stage: str | None,
    labels: set[str],
) -> bool:
    if processing_status not in ROLE_STATUSES or not speaker_count_allowed(len(labels)):
        return False
    if processing_status == "Failed" and processing_stage != "evaluation":
        return False
    return True


def advance_role_revision(current: object) -> int | None:
    if isinstance(current, bool) or not isinstance(current, int) or current < 1:
        return None
    return current + 1


def item_decision_update(decision: str, uid: str) -> dict[str, str]:
    if decision not in ANSWERED or not uid.strip():
        raise ValueError("decision")
    return {"reviewerDecision": decision, "decidedBy": uid}


def apply_item_decision(item: dict, decision: str, uid: str, decided_at: object) -> dict:
    updated = dict(item)
    updated.update(item_decision_update(decision, uid))
    updated["decidedAt"] = decided_at
    return updated


def role_call_update(revision: int, roles: dict[str, str]) -> dict:
    return {
        "roleRevision": revision,
        "speakerRoles": roles,
        "confirmedRoleMap": roles,
        "processingStatus": "Pending",
        "processingStage": "evaluation",
        "currentScore": None,
        "originalScore": None,
        "evaluationStatus": None,
        "csatMismatchFlag": False,
        **cleared_signal_update(),
        "errorCategory": None,
        "errorMessage": None,
        "isManuallyOverridden": False,
        "lastOverriddenBy": None,
        "lastOverriddenAt": None,
        **cleared_talk_metrics(),
        **cleared_calibration(),
        **cleared_duration_update(),
    }


def evaluation_task_body(
    company_id: str,
    call_id: str,
    task_id: str,
    revision: int,
) -> dict:
    return {
        "taskId": task_id,
        "companyId": company_id,
        "callId": call_id,
        "stage": "evaluation",
        "state": "Pending",
        "roleRevision": revision,
        "ownerId": None,
        "errorCategory": None,
    }


def deletion_call_update() -> dict:
    return {
        "processingStatus": "Deleting",
        "currentScore": None,
        "evaluationStatus": None,
        **cleared_signal_update(),
        "isManuallyOverridden": False,
        "lastOverriddenBy": None,
        "lastOverriddenAt": None,
        **cleared_talk_metrics(),
        **cleared_calibration(),
        **cleared_duration_update(),
    }


def open_task_ids(tasks: list[dict]) -> list[str]:
    ids: list[str] = []
    for task in tasks:
        task_id = task.get("taskId")
        if task.get("state") in OPEN_TASK_STATES and isinstance(task_id, str) and task_id:
            ids.append(task_id)
    return ids


class OverrideReasonTooLong(Exception):
    pass


def clean_override_reason(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise OverrideReasonTooLong
    text = value.strip()
    if not text:
        return None
    if len(text) > 300:
        raise OverrideReasonTooLong
    return text


def clear_item_decision(item: dict) -> dict:
    updated = dict(item)
    updated["reviewerDecision"] = None
    updated["decidedBy"] = None
    updated["decidedAt"] = None
    updated["overrideReason"] = None
    return updated


def revert_item_decisions(items: list[dict], question_id: str | None) -> list[dict]:
    if question_id is None:
        return [clear_item_decision(item) for item in items]
    return [
        clear_item_decision(item) if item.get("questionId") == question_id else dict(item)
        for item in items
    ]


def manually_overridden(items: list[dict]) -> bool:
    return any(item.get("reviewerDecision") in ANSWERED for item in items)


def override_flag_update(overridden: bool, uid: str | None, decided_at: object) -> dict:
    if not overridden:
        return {
            "isManuallyOverridden": False,
            "lastOverriddenBy": None,
            "lastOverriddenAt": None,
        }
    return {
        "isManuallyOverridden": True,
        "lastOverriddenBy": uid,
        "lastOverriddenAt": decided_at,
    }
