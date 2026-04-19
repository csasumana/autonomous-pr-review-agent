from pydantic import BaseModel, HttpUrl


class PRRequest(BaseModel):
    pr_url: HttpUrl


class ResumeReviewRequest(BaseModel):
    review_id: str
    human_decision: str  # expected: "approve" or "request_changes"