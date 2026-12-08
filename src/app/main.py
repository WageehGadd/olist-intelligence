"""V3-12 FastAPI app: authoritative read-only analytics and SSR page seams."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import ChoiceLoader, FileSystemLoader

from src.app.dependencies import analyze_with_local_model, get_analytics_service, get_template_engine, predict_with_selected_model
from src.app.errors import InvalidPredictionInput
from src.app.routes.prediction import router as prediction_router
from src.ml.inference import InferenceArtifactError
from src.ml.predict_nlp_reviews import EmptyReviewError, ModelUnavailableError

from src.app.routes.analytics import router as analytics_router
from src.app.routes.pages import router as pages_router
from src.app.routes.promise import router as promise_router
from src.app.routes.review import router as review_router
from src.app.services.analytics import AnalyticsService, DataInvalid, DataUnavailable, InvalidPeriod, InvalidTarget

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = ROOT / "data" / "processed"
FALLBACK_DIR = Path(__file__).resolve().parent / "templates" / "backend_fallback"


def create_app(*, data_directory: Path | None = None, template_directory: Path | None = None, static_directory: Path | None = None, prediction_callable=None, review_analyzer=None) -> FastAPI:
    data_dir = Path(data_directory) if data_directory is not None else DEFAULT_DATA_DIR
    template_dir = Path(template_directory) if template_directory is not None else ROOT / "templates"
    static_dir = Path(static_directory) if static_directory is not None else ROOT / "static"
    app = FastAPI(title="Olist Intelligence API", version="1.0.0", description="V3-12 read-only analytics routes and V3-13 delivery prediction endpoint.")
    app.state.analytics_service = AnalyticsService(data_dir)
    app.state.prediction_callable = prediction_callable if prediction_callable is not None else predict_with_selected_model
    app.state.review_analyzer = review_analyzer if review_analyzer is not None else analyze_with_local_model
    template_paths = [str(template_dir), str(FALLBACK_DIR)]
    app.state.templates = Jinja2Templates(directory=str(template_dir))
    app.state.templates.env.loader = ChoiceLoader([FileSystemLoader(template_paths)])
    resolved_template_root = template_dir.resolve()
    app.state.page_template_names = {}
    for name in ("overview", "sales", "delivery", "predict"):
        candidate = template_dir / "pages" / f"{name}.html"
        if candidate.is_file() and candidate.resolve().is_relative_to(resolved_template_root):
            app.state.page_template_names[name] = f"pages/{name}.html"
        else:
            app.state.page_template_names[name] = f"{name}.html"

    @app.exception_handler(DataUnavailable)
    async def unavailable_handler(request: Request, exc: DataUnavailable):
        return JSONResponse(status_code=503, content={"detail": "Authoritative analytics source is unavailable", "code": "DATA_UNAVAILABLE"})

    @app.exception_handler(DataInvalid)
    async def invalid_handler(request: Request, exc: DataInvalid):
        return JSONResponse(status_code=500, content={"detail": "Authoritative analytics source is invalid", "code": "DATA_INVALID"})

    @app.exception_handler(InvalidPeriod)
    async def invalid_period_handler(request: Request, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": "period must be all or a valid YYYY-MM calendar month", "code": "INVALID_PERIOD"})

    @app.exception_handler(InvalidTarget)
    async def invalid_target_handler(request: Request, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": "target must be one of 0.80, 0.90, 0.95", "code": "INVALID_INPUT"})

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(request: Request, exc: RequestValidationError):
        if request.url.path == "/api/v1/predict":
            return JSONResponse(status_code=422, content={"detail": "Invalid prediction request", "code": "INVALID_INPUT"})
        if request.url.path == "/api/v1/analyze-review":
            # The default handler echoes the input; review text must not be repeated.
            return JSONResponse(status_code=422, content={"detail": "Invalid review request", "code": "INVALID_INPUT"})
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(InvalidPredictionInput)
    async def invalid_prediction_handler(request: Request, exc: InvalidPredictionInput):
        return JSONResponse(status_code=422, content={"detail": "Invalid prediction request", "code": "INVALID_INPUT"})

    @app.exception_handler(InferenceArtifactError)
    async def model_unavailable_handler(request: Request, exc: InferenceArtifactError):
        return JSONResponse(status_code=503, content={"detail": "Model artifact is unavailable", "code": "MODEL_UNAVAILABLE"})

    @app.exception_handler(EmptyReviewError)
    async def empty_review_handler(request: Request, exc: EmptyReviewError):
        return JSONResponse(status_code=422, content={"detail": "Invalid review request", "code": "INVALID_INPUT"})

    @app.exception_handler(ModelUnavailableError)
    async def review_model_unavailable_handler(request: Request, exc: ModelUnavailableError):
        return JSONResponse(status_code=503, content={"detail": "Model artifact is unavailable", "code": "MODEL_UNAVAILABLE"})

    @app.get("/health", tags=["health"], summary="Application health; does not indicate model readiness")
    def health():
        return {"status": "ok"}

    app.include_router(pages_router)
    app.include_router(analytics_router)
    app.include_router(promise_router)
    app.include_router(prediction_router)
    app.include_router(review_router)
    if static_dir.is_dir() and not static_dir.is_symlink():
        app.mount("/static", StaticFiles(directory=str(static_dir), follow_symlink=False), name="static")
    return app


app = create_app()
