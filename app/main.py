from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.audit_utils import log_human_decision, log_review_created
from app.langgraph_flow import pr_review_graph, resume_review_graph

app = FastAPI(title="Autonomous PR Review Agent", version="1.0.0")


# In-memory store for pending reviews (fine for demo / portfolio)
PENDING_REVIEWS: dict[str, dict[str, Any]] = {}


class PRReviewRequest(BaseModel):
    pr_url: str = Field(..., description="GitHub pull request URL")


class ResumeReviewRequest(BaseModel):
    review_id: str = Field(..., description="Pending review ID returned by /review-pr")
    human_decision: str = Field(..., description="APPROVE | EDIT | REJECT")
    edited_review_markdown: str | None = Field(
        default=None,
        description="Required when human_decision=EDIT",
    )
    human_notes: str | None = Field(
        default=None,
        description="Optional notes for audit trail / rejection reason",
    )


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Autonomous PR Review Agent API is running."}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/review-pr")
def review_pr(request: PRReviewRequest) -> dict[str, Any]:
    try:
        result = pr_review_graph.invoke({"pr_url": request.pr_url})

        review_id = str(uuid4())

        workflow_decision = result.get("workflow_decision", "UNKNOWN")
        final_action = result.get("final_action", "UNKNOWN")
        review_draft = result.get("review_draft")

        if workflow_decision == "NEEDS_REVIEW":
            PENDING_REVIEWS[review_id] = {
                "review_id": review_id,
                "pr_url": request.pr_url,
                "draft_review": review_draft,
                "graph_result": result,
                "status": "pending_human_review",
            }

        log_review_created(
            review_id=review_id,
            pr_url=request.pr_url,
            workflow_decision=workflow_decision,
            final_action=final_action,
            draft_review=review_draft,
        )

        return {
            "status": "success",
            "review_id": review_id,
            "pr_url": request.pr_url,
            "workflow_decision": workflow_decision,
            "final_action": final_action,
            "review_draft": review_draft,
            "result": result,
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/resume-review")
def resume_review(request: ResumeReviewRequest) -> dict[str, Any]:
    try:
        review_id = request.review_id
        human_decision = request.human_decision.strip().upper()

        if review_id not in PENDING_REVIEWS:
            raise HTTPException(status_code=404, detail="Pending review_id not found.")

        if human_decision not in {"APPROVE", "EDIT", "REJECT"}:
            raise HTTPException(
                status_code=400,
                detail="human_decision must be one of: APPROVE, EDIT, REJECT",
            )

        pending = PENDING_REVIEWS[review_id]
        pr_url = pending["pr_url"]
        original_draft_review = pending["draft_review"]

        if human_decision == "EDIT" and not request.edited_review_markdown:
            raise HTTPException(
                status_code=400,
                detail="edited_review_markdown is required when human_decision=EDIT",
            )

        resume_payload = {
            "review_id": review_id,
            "pr_url": pr_url,
            "human_decision": human_decision,
            "edited_review_markdown": request.edited_review_markdown,
            "human_notes": request.human_notes,
            "draft_review": original_draft_review,
        }

        result = resume_review_graph.invoke(resume_payload)

        final_action = result.get("final_action", "UNKNOWN")

        # Stabilize final_review at API layer for demo reliability.
        # LangGraph routing is correct; this guarantees consistent output shape.
        if human_decision == "APPROVE":
            final_review = original_draft_review
        elif human_decision == "EDIT":
            final_review = {
                **(original_draft_review or {}),
                "human_edited_markdown": request.edited_review_markdown,
            }
        else:
            final_review = None

        log_human_decision(
            review_id=review_id,
            pr_url=pr_url,
            human_decision=human_decision,
            final_action=final_action,
            original_draft_review=original_draft_review,
            final_review=final_review,
            human_notes=request.human_notes,
        )

        # remove from pending after resolution
        PENDING_REVIEWS.pop(review_id, None)

        return {
            "status": "success",
            "review_id": review_id,
            "pr_url": pr_url,
            "human_decision": human_decision,
            "final_action": final_action,
            "final_review": final_review,
            "result": result,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/pending-reviews")
def list_pending_reviews() -> dict[str, Any]:
    return {
        "status": "success",
        "count": len(PENDING_REVIEWS),
        "pending_reviews": list(PENDING_REVIEWS.values()),
    }