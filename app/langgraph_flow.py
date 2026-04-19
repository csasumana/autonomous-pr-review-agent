from langgraph.graph import StateGraph, END
from app.graph_state import PRReviewState
from app.graph_nodes import (
    ingest_pr_node,
    analyze_files_node,
    summarize_review_node,
    llm_refinement_node,
    decision_node,
    auto_approve_node,
    human_review_queue_node,
    block_pr_node,
    human_decision_node,
    finalize_human_approved_node,
    finalize_human_edited_node,
    finalize_human_rejected_node,
)


# -------------------------
# INITIAL REVIEW GRAPH
# -------------------------
def route_after_decision(state: PRReviewState) -> str:
    decision = state.get("workflow_decision", "ERROR")

    if decision == "AUTO_APPROVE":
        return "auto_approve"
    elif decision == "BLOCK":
        return "block_pr"
    elif decision == "NEEDS_REVIEW":
        return "human_review_queue"
    else:
        return "block_pr"


def build_pr_review_graph():
    workflow = StateGraph(PRReviewState)

    workflow.add_node("ingest_pr", ingest_pr_node)
    workflow.add_node("analyze_files", analyze_files_node)
    workflow.add_node("summarize_review", summarize_review_node)
    workflow.add_node("llm_refinement", llm_refinement_node)
    workflow.add_node("decision", decision_node)

    workflow.add_node("auto_approve", auto_approve_node)
    workflow.add_node("human_review_queue", human_review_queue_node)
    workflow.add_node("block_pr", block_pr_node)

    workflow.set_entry_point("ingest_pr")

    workflow.add_edge("ingest_pr", "analyze_files")
    workflow.add_edge("analyze_files", "summarize_review")
    workflow.add_edge("summarize_review", "llm_refinement")
    workflow.add_edge("llm_refinement", "decision")

    workflow.add_conditional_edges(
        "decision",
        route_after_decision,
        {
            "auto_approve": "auto_approve",
            "human_review_queue": "human_review_queue",
            "block_pr": "block_pr",
        },
    )

    workflow.add_edge("auto_approve", END)
    workflow.add_edge("human_review_queue", END)
    workflow.add_edge("block_pr", END)

    return workflow.compile()


# -------------------------
# RESUME REVIEW GRAPH
# -------------------------
def route_after_human_decision(state: PRReviewState) -> str:
    human_decision = state.get("human_decision", "").lower().strip()

    if human_decision == "approve":
        return "finalize_human_approved"
    elif human_decision == "edit":
        return "finalize_human_edited"
    elif human_decision == "reject":
        return "finalize_human_rejected"
    else:
        return "finalize_human_rejected"


def build_resume_review_graph():
    workflow = StateGraph(PRReviewState)

    workflow.add_node("human_decision", human_decision_node)
    workflow.add_node("finalize_human_approved", finalize_human_approved_node)
    workflow.add_node("finalize_human_edited", finalize_human_edited_node)
    workflow.add_node("finalize_human_rejected", finalize_human_rejected_node)

    workflow.set_entry_point("human_decision")

    workflow.add_conditional_edges(
        "human_decision",
        route_after_human_decision,
        {
            "finalize_human_approved": "finalize_human_approved",
            "finalize_human_edited": "finalize_human_edited",
            "finalize_human_rejected": "finalize_human_rejected",
        },
    )

    workflow.add_edge("finalize_human_approved", END)
    workflow.add_edge("finalize_human_edited", END)
    workflow.add_edge("finalize_human_rejected", END)

    return workflow.compile()


pr_review_graph = build_pr_review_graph()
resume_review_graph = build_resume_review_graph()