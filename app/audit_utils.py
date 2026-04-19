import json
import os
from datetime import datetime, timezone
from typing import Any


AUDIT_LOG_PATH = "audit_log.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_audit_log() -> list[dict[str, Any]]:
    if not os.path.exists(AUDIT_LOG_PATH):
        return []

    try:
        with open(AUDIT_LOG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            return []
    except Exception:
        return []


def _save_audit_log(records: list[dict[str, Any]]) -> None:
    with open(AUDIT_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)


def append_audit_record(record: dict[str, Any]) -> dict[str, Any]:
    records = _load_audit_log()
    record_with_timestamp = {
        **record,
        "audit_timestamp": _utc_now_iso(),
    }
    records.append(record_with_timestamp)
    _save_audit_log(records)
    return record_with_timestamp


def log_review_created(
    *,
    review_id: str,
    pr_url: str,
    workflow_decision: str,
    final_action: str,
    draft_review: dict[str, Any] | None,
) -> dict[str, Any]:
    return append_audit_record(
        {
            "event_type": "REVIEW_CREATED",
            "review_id": review_id,
            "pr_url": pr_url,
            "workflow_decision": workflow_decision,
            "final_action": final_action,
            "draft_review": draft_review,
        }
    )


def log_human_decision(
    *,
    review_id: str,
    pr_url: str,
    human_decision: str,
    final_action: str,
    original_draft_review: dict[str, Any] | None,
    final_review: dict[str, Any] | None,
    human_notes: str | None = None,
) -> dict[str, Any]:
    return append_audit_record(
        {
            "event_type": "HUMAN_DECISION",
            "review_id": review_id,
            "pr_url": pr_url,
            "human_decision": human_decision,
            "final_action": final_action,
            "human_notes": human_notes,
            "original_draft_review": original_draft_review,
            "final_review": final_review,
        }
    )