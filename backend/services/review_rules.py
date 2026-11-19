CUSTOMER = "Customer"
REPRESENTATIVE = "Representative"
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


def normalize_role_assignments(
    labels: set[str],
    assignments: dict[str, str],
) -> dict[str, str] | None:
    if len(labels) != 2 or set(assignments) != labels:
        return None
    values = [assignments[label] for label in labels]
    if values.count(CUSTOMER) != 1 or values.count(REPRESENTATIVE) != 1:
        return None
    return {label: assignments[label] for label in sorted(labels)}


def role_change_allowed(
    processing_status: str,
    processing_stage: str | None,
    labels: set[str],
) -> bool:
    if processing_status not in ROLE_STATUSES or len(labels) != 2:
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
        "errorCategory": None,
        "errorMessage": None,
        "isManuallyOverridden": False,
        "lastOverriddenBy": None,
        "lastOverriddenAt": None,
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
        "isManuallyOverridden": False,
        "lastOverriddenBy": None,
        "lastOverriddenAt": None,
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
