from app.graph_state import PRReviewState
from app.utils import parse_github_pr_url
from app.github_utils import fetch_pr_files, filter_python_files
from app.file_utils import attach_full_file_contents_to_python_files
from app.analyzer_utils import analyze_python_file
from app.review_utils import build_review_summary
from app.diff_utils import extract_added_line_numbers_from_patch
from app.llm_utils import call_llm_refinement


def ingest_pr_node(state: PRReviewState) -> PRReviewState:
    try:
        pr_url = state["pr_url"]
        owner, repo, pr_number = parse_github_pr_url(pr_url)

        all_files = fetch_pr_files(owner, repo, pr_number)
        python_files = filter_python_files(all_files)

        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("ingest_pr")

        return {
            **state,
            "owner": owner,
            "repo": repo,
            "pr_number": pr_number,
            "all_files": all_files,
            "python_files": python_files,
            "workflow_path": workflow_path,
        }

    except Exception as e:
        return {
            **state,
            "error": f"ingest_pr_node failed: {str(e)}"
        }


def analyze_files_node(state: PRReviewState) -> PRReviewState:
    try:
        if state.get("error"):
            return state

        python_files = state.get("python_files", [])
        python_files_with_content = attach_full_file_contents_to_python_files(python_files)

        analysis_results = []

        for f in python_files_with_content:
            filename = f.get("filename")
            file_content = f.get("full_file_content")
            patch = f.get("patch", "")
            changed_lines = extract_added_line_numbers_from_patch(patch)

            if not file_content:
                analysis_results.append(
                    {
                        "filename": filename,
                        "changed_lines": changed_lines,
                        "error": "Full file content not available; skipping analyzers.",
                        "findings": [],
                    }
                )
                continue

            result = analyze_python_file(
                file_content=file_content,
                filename=filename,
                changed_lines=changed_lines,
            )
            analysis_results.append(result)

        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("analyze_files")

        return {
            **state,
            "python_files_with_content": python_files_with_content,
            "analysis_results": analysis_results,
            "workflow_path": workflow_path,
        }

    except Exception as e:
        return {
            **state,
            "error": f"analyze_files_node failed: {str(e)}"
        }


def summarize_review_node(state: PRReviewState) -> PRReviewState:
    try:
        if state.get("error"):
            return state

        review_summary = build_review_summary(
            analysis_results=state.get("analysis_results", []),
            pr_url=state["pr_url"],
        )

        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("summarize_review")

        return {
            **state,
            "review_summary": review_summary,
            "workflow_path": workflow_path,
        }

    except Exception as e:
        return {
            **state,
            "error": f"summarize_review_node failed: {str(e)}"
        }


def llm_refinement_node(state: PRReviewState) -> PRReviewState:
    """
    Optional provider-agnostic LLM refinement layer.
    Never changes the deterministic recommendation; only improves presentation.
    """
    try:
        if state.get("error"):
            return state

        llm_review = call_llm_refinement(state.get("review_summary", {}))

        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("llm_refinement")

        return {
            **state,
            "llm_review": llm_review,
            "workflow_path": workflow_path,
        }

    except Exception as e:
        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("llm_refinement")

        return {
            **state,
            "llm_review": {
                "enabled": True,
                "provider": None,
                "status": f"ERROR: {str(e)}",
                "model": None,
                "refined_summary": None,
                "reviewer_rationale": None,
                "markdown_review": None,
            },
            "workflow_path": workflow_path,
        }


def decision_node(state: PRReviewState) -> PRReviewState:
    try:
        if state.get("error"):
            workflow_path = list(state.get("workflow_path", []))
            workflow_path.append("decision")
            return {
                **state,
                "workflow_decision": "ERROR",
                "workflow_path": workflow_path,
            }

        review_summary = state.get("review_summary", {})
        recommendation = review_summary.get("approval_recommendation", "REVIEW")

        if recommendation == "APPROVE":
            workflow_decision = "AUTO_APPROVE"
        elif recommendation == "BLOCK":
            workflow_decision = "BLOCK"
        else:
            workflow_decision = "NEEDS_REVIEW"

        workflow_path = list(state.get("workflow_path", []))
        workflow_path.append("decision")

        return {
            **state,
            "workflow_decision": workflow_decision,
            "workflow_path": workflow_path,
        }

    except Exception as e:
        return {
            **state,
            "error": f"decision_node failed: {str(e)}",
            "workflow_decision": "ERROR",
        }


def auto_approve_node(state: PRReviewState) -> PRReviewState:
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("auto_approve")

    return {
        **state,
        "final_action": "AUTO_APPROVED",
        "queue_status": "NOT_REQUIRED",
        "human_review_required": False,
        "workflow_path": workflow_path,
    }


def human_review_queue_node(state: PRReviewState) -> PRReviewState:
    """
    Pause point: mark as waiting for human input.
    """
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("human_review_queue")

    return {
        **state,
        "final_action": "QUEUED_FOR_HUMAN_REVIEW",
        "queue_status": "PENDING_HUMAN_REVIEW",
        "human_review_required": True,
        "workflow_path": workflow_path,
    }


def block_pr_node(state: PRReviewState) -> PRReviewState:
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("block_pr")

    return {
        **state,
        "final_action": "BLOCKED_PENDING_FIXES",
        "queue_status": "BLOCKED",
        "human_review_required": False,
        "workflow_path": workflow_path,
    }


# -------------------------
# RESUME PHASE NODES
# -------------------------
def human_decision_node(state: PRReviewState) -> PRReviewState:
    """
    Consume explicit human decision from resume endpoint.
    """
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("human_decision")

    human_decision = state.get("human_decision", "").lower().strip()

    return {
        **state,
        "human_decision": human_decision,
        "workflow_path": workflow_path,
    }


def finalize_human_approved_node(state: PRReviewState) -> PRReviewState:
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("finalize_human_approved")

    draft_review = state.get("draft_review")

    return {
        **state,
        "final_action": "HUMAN_APPROVED",
        "queue_status": "COMPLETED",
        "human_review_required": False,
        "final_review": draft_review,
        "workflow_path": workflow_path,
    }


def finalize_human_edited_node(state: PRReviewState) -> PRReviewState:
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("finalize_human_edited")

    edited_review_markdown = state.get("edited_review_markdown")
    draft_review = state.get("draft_review", {})

    final_review = {
        **draft_review,
        "human_edited_markdown": edited_review_markdown,
    }

    return {
        **state,
        "final_action": "APPROVED_WITH_EDIT",
        "queue_status": "COMPLETED",
        "human_review_required": False,
        "final_review": final_review,
        "workflow_path": workflow_path,
    }


def finalize_human_rejected_node(state: PRReviewState) -> PRReviewState:
    workflow_path = list(state.get("workflow_path", []))
    workflow_path.append("finalize_human_rejected")

    return {
        **state,
        "final_action": "CHANGES_REQUESTED_BY_HUMAN",
        "queue_status": "COMPLETED",
        "human_review_required": False,
        "final_review": None,
        "workflow_path": workflow_path,
    }