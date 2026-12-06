from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.app.dependencies import get_analytics_service, get_template_engine
from src.app.services.analytics import AnalyticsService, DataInvalid, DataUnavailable, PROMISE_CAVEAT
from src.app.schemas import PREDICTION_NOTICE, PredictionRequest

router = APIRouter(tags=["server-rendered pages"])
PAGE_URLS = {"overview": "/", "sales": "/sales", "delivery": "/delivery", "predict": "/predict"}
PROMISE_COLUMNS = (0.8, 0.9, 0.95)


def _promise_table(service: AnalyticsService) -> tuple[list[dict], str]:
    # Promise calibration never changes the page-level state: a failure only hides this card.
    try:
        rows = service.promise_calibration(None)["series"]
    except DataUnavailable:
        return [], "unavailable"
    except DataInvalid:
        return [], "invalid"
    by_state: dict[str, dict] = {}
    for row in rows:
        entry = by_state.setdefault(row["customer_state"], {
            "customer_state": row["customer_state"],
            "eligible_orders": row["eligible_orders"],
            "current_mean_promise_days": row["current_mean_promise_days"],
            "cells": [None, None, None],
        })
        entry["cells"][PROMISE_COLUMNS.index(row["target_on_time"])] = row
    return [by_state[state] for state in sorted(by_state)], "ok"


def _chart_empty():
    return {"definition_version": "v1", "series": []}


def _available_periods(chart: dict) -> list[str]:
    # Distinct YYYY-MM months present in a loaded series, sorted. "all" is added by the template.
    return sorted({row["period"] for row in chart.get("series", []) if row["period"] != "all"})


def _page_data(name: str, service: AnalyticsService) -> dict:
    # A page remains useful when only some producer outputs have arrived.
    state = {"data_state": "ready", "message": None}
    def load(call, fallback):
        try:
            return call()
        except DataUnavailable:
            state["data_state"] = "unavailable"
            state["message"] = "Authoritative analytics data is not available yet."
            return fallback
    if name == "overview":
        result = {"period": "all", "kpis": load(lambda: service.summary("all")["kpis"], {})}
    elif name == "sales":
        value_chart = load(lambda: service.category_item_value("all"), _chart_empty())
        result = {"period": "all",
                "category_item_value": value_chart,
                "category_item_counts": load(service.category_item_counts, _chart_empty()),
                "item_price_distribution": load(service.item_price_distribution, _chart_empty()),
                "available_periods": _available_periods(value_chart)}
    elif name == "delivery":
        monthly = load(lambda: service.delivery_monthly("all"), _chart_empty())
        promise_table, promise_status = _promise_table(service)
        result = {"period": "all", "kpis": load(lambda: service.summary("all")["kpis"], {}),
                "delivery_monthly": monthly,
                "available_periods": _available_periods(monthly),
                "promise_table": promise_table,
                "promise_status": promise_status,
                "promise_caveat": PROMISE_CAVEAT}
    else:
        result = {"request_schema": PredictionRequest.model_json_schema(),
        "notice": PREDICTION_NOTICE + " The endpoint may return MODEL_UNAVAILABLE when verified local artifacts are absent.",
        "result": None, "error": None}
    return {**result, **state}


def _render(request: Request, name: str, service: AnalyticsService, templates: Jinja2Templates):
    payload = _page_data(name, service)
    context = {"request": request, **payload, "page_urls": PAGE_URLS,
               "asset_prefix": "/static", "data_state": payload["data_state"], "message": payload["message"]}
    if name == "sales":
        context["category_item_value"] = payload["category_item_value"]
        context["category_item_counts"] = payload["category_item_counts"]
        context["item_price_distribution"] = payload["item_price_distribution"]
        context["available_periods"] = payload["available_periods"]
    if name == "delivery":
        context["delivery_monthly"] = payload["delivery_monthly"]
        context["available_periods"] = payload["available_periods"]
        context["promise_table"] = payload["promise_table"]
        context["promise_status"] = payload["promise_status"]
        context["promise_caveat"] = payload["promise_caveat"]
    template_name = request.app.state.page_template_names[name]
    return templates.TemplateResponse(request=request, name=template_name, context=context)


@router.get("/", response_class=HTMLResponse, include_in_schema=True)
def overview(request: Request, service: AnalyticsService = Depends(get_analytics_service), templates: Jinja2Templates = Depends(get_template_engine)):
    return _render(request, "overview", service, templates)


@router.get("/sales", response_class=HTMLResponse)
def sales(request: Request, service: AnalyticsService = Depends(get_analytics_service), templates: Jinja2Templates = Depends(get_template_engine)):
    return _render(request, "sales", service, templates)


@router.get("/delivery", response_class=HTMLResponse)
def delivery(request: Request, service: AnalyticsService = Depends(get_analytics_service), templates: Jinja2Templates = Depends(get_template_engine)):
    return _render(request, "delivery", service, templates)


@router.get("/predict", response_class=HTMLResponse)
def predict(request: Request, service: AnalyticsService = Depends(get_analytics_service), templates: Jinja2Templates = Depends(get_template_engine)):
    return _render(request, "predict", service, templates)
