"""V3-16 optional review analyzer route (Shared Contracts §11).

Independent of delivery prediction: nothing here feeds src/ml/features.py or
POST /api/v1/predict. The review text is neither logged nor stored.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from fastapi import APIRouter, Depends

from src.app.dependencies import get_review_analyzer
from src.app.schemas import ReviewAnalysisRequest, ReviewAnalysisResponse

router = APIRouter(prefix="/api/v1", tags=["review analysis (optional extension)"])


@router.post(
    "/analyze-review",
    response_model=ReviewAnalysisResponse,
    summary="Estimate sentiment and delivery complaint from review text",
    description=(
        "Retrospective academic estimate of Portuguese review text. Not a delivery prediction. "
        "The response repeats at most ten cleaned tokens; the text is not stored."
    ),
    responses={
        422: {"description": "Invalid review request", "content": {"application/json": {"example": {"detail": "Invalid review request", "code": "INVALID_INPUT"}}}},
        503: {"description": "PyTorch or local review-model artifacts are unavailable", "content": {"application/json": {"example": {"detail": "Model artifact is unavailable", "code": "MODEL_UNAVAILABLE"}}}},
    },
)
def analyze_review(
    payload: ReviewAnalysisRequest,
    analyzer: Callable[[str], Mapping[str, Any]] = Depends(get_review_analyzer),
) -> ReviewAnalysisResponse:
    return ReviewAnalysisResponse(**analyzer(payload.review_text))
