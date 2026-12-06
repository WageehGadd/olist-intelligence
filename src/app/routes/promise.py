from fastapi import APIRouter, Depends, Query

from src.app.dependencies import get_analytics_service
from src.app.schemas import PromiseCalibrationResponse
from src.app.services.analytics import AnalyticsService, validate_target

router = APIRouter(prefix="/api/v1", tags=["retrospective planning analytics"])


@router.get(
    "/analytics/promise-calibration",
    response_model=PromiseCalibrationResponse,
    summary="Retrospective promise days per state for a target on-time share",
    description=(
        "Retrospective planning aid from historical delivered orders. Not a model input and not a prediction. "
        "target must be exactly 0.80, 0.90, or 0.95."
    ),
)
def promise_calibration(
    target: str = Query("0.90"),
    service: AnalyticsService = Depends(get_analytics_service),
):
    return service.promise_calibration(validate_target(target))
