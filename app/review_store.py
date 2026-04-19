import uuid
from typing import Any


# In-memory pending review store
# NOTE: For demo purposes only. Replace with Redis/Postgres in production.
PENDING_REVIEWS: dict[str, dict[str, Any]] = {}


def create_pending_review(state: dict[str, Any]) -> str:
    review_id = str(uuid.uuid4())
    PENDING_REVIEWS[review_id] = state
    return review_id


def get_pending_review(review_id: str) -> dict[str, Any] | None:
    return PENDING_REVIEWS.get(review_id)


def delete_pending_review(review_id: str) -> None:
    PENDING_REVIEWS.pop(review_id, None)