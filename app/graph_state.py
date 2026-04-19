from typing import Any, TypedDict


class PRReviewState(TypedDict, total=False):
    # Input
    pr_url: str

    # PR metadata
    owner: str
    repo: str
    pr_number: int

    # File-level data
    all_files: list[dict]
    python_files: list[dict]
    python_files_with_content: list[dict]

    # Analysis outputs
    analysis_results: list[dict]
    review_summary: dict[str, Any]
    llm_review: dict[str, Any]

    # Workflow routing
    workflow_decision: str
    workflow_path: list[str]
    final_action: str
    queue_status: str
    human_review_required: bool

    # HITL state
    pending_review_id: str
    human_decision: str

    # Error handling
    error: str