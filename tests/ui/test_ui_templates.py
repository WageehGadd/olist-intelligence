"""UI checks for the Jinja2 templates, static JS, synthetic fixture, and static preview helper.

All data is invented. No FastAPI app, database, or CSV file is used.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = REPO_ROOT / "templates"
STATIC = REPO_ROOT / "static"
FIXTURE_PATH = REPO_ROOT / "tests" / "ui" / "fixtures" / "synthetic_dashboard.json"
HELPER_PATH = REPO_ROOT / "scripts" / "ui" / "render_mock_preview.py"

FIXTURE_STATUS = "SYNTHETIC ONLY — not a verified dataset result"
BANNER = "Synthetic example data — not verified Olist results."
PAGES = ["overview", "sales", "delivery", "predict"]

ALL_UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB",
    "PE", "PI", "PR", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}
FORBIDDEN_FORM_FIELDS = ["quantity", "product_id", "seller_id", "order_id", "customer_id"]
ALLOWED_ENDPOINTS = {
    "/api/v1/analytics/category-item-value",
    "/api/v1/analytics/delivery-monthly",
    "/api/v1/predict",
    "/api/v1/analyze-review",  # optional V3-16 review analyzer
}


def load_helper():
    """Import scripts/ui/render_mock_preview.py by path (scripts/ui is not a package)."""
    spec = importlib.util.spec_from_file_location("render_mock_preview", HELPER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_env():
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "xml"]),
        undefined=StrictUndefined,
    )


def live_style_context(page_values, **common):
    """A context shaped like the frozen FastAPI context (no request object, no preview flag)."""
    context = {
        "asset_prefix": "/static",
        "page_urls": {"overview": "/", "sales": "/sales", "delivery": "/delivery", "predict": "/predict"},
        "data_state": "ready",
        "message": None,
    }
    context.update(page_values)
    context.update(common)
    return context


@pytest.fixture(scope="module")
def fixture():
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_fixture_has_marker_and_all_27_ufs(fixture):
    assert fixture["fixture_status"] == FIXTURE_STATUS
    enum = fixture["pages"]["predict"]["request_schema"]["properties"]["customer_state"]["enum"]
    assert set(enum) == ALL_UFS
    assert "PR" in enum
    assert len(enum) == 27


def test_fixture_items_have_only_price_and_freight(fixture):
    item_props = (
        fixture["pages"]["predict"]["request_schema"]["properties"]["items"]["items"]["properties"]
    )
    assert set(item_props) == {"price", "freight_value"}


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_without_request_with_synthetic_banner(fixture, page):
    helper = load_helper()
    context = helper.page_context(fixture, page)

    html = make_env().get_template(f"pages/{page}.html").render(**context)

    assert BANNER in html
    assert "Traceback" not in html


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_live_style_context_without_banner(fixture, page):
    """Live FastAPI-style context: absolute routes, asset prefix /static, no preview flag."""
    helper = load_helper()
    values = helper.page_context(fixture, page)
    values.pop("preview_mode")
    values["asset_prefix"] = "/static"
    values["page_urls"] = {"overview": "/", "sales": "/sales", "delivery": "/delivery", "predict": "/predict"}

    html = make_env().get_template(f"pages/{page}.html").render(**values)

    assert BANNER not in html
    assert 'href="/sales"' in html
    assert 'src="/static/js/charts.js"' in html


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_unavailable_state_without_fixture_values(page):
    """data_state=unavailable with no data: the alert shows and no fixture value leaks into the page."""
    context = {
        "overview": {"period": "all", "kpis": None},
        "sales": {"period": "all", "category_item_value": None,
                  "category_item_counts": None, "item_price_distribution": None},
        "delivery": {"period": "all", "kpis": None, "delivery_monthly": None},
        "predict": {"request_schema": None, "notice": "Unavailable example.", "result": None, "error": None},
    }[page]
    values = live_style_context(
        context,
        data_state="unavailable",
        message="Analytics data is currently unavailable.",
    )

    html = make_env().get_template(f"pages/{page}.html").render(**values)

    assert "Analytics data is currently unavailable." in html
    assert "synthetic category a" not in html
    assert "synthetic-model-v0" not in html
    assert BANNER not in html


def test_predict_form_sends_only_contract_fields():
    html = (TEMPLATES / "pages" / "predict.html").read_text(encoding="utf-8")
    js = (STATIC / "js" / "predict.js").read_text(encoding="utf-8")

    # form controls: the four contract inputs
    for element_id in ["purchase-timestamp", "estimated-delivery-date", "customer-state"]:
        assert f'id="{element_id}"' in html

    # item fields: only price and freight_value
    names = set(re.findall(r'name="([a-z_]+)"', html))
    assert names == {"price", "freight_value"}

    # payload keys sent by predict.js
    for key in ["purchase_timestamp", "estimated_delivery_date", "customer_state", "items"]:
        assert re.search(rf"\b{key}\b", js), key
    assert set(re.findall(r"\b(price|freight_value):", js)) == {"price", "freight_value"}

    for forbidden in FORBIDDEN_FORM_FIELDS:
        assert forbidden not in html, forbidden
        assert forbidden not in js, forbidden


def test_browser_fetches_only_contract_endpoints():
    charts = (STATIC / "js" / "charts.js").read_text(encoding="utf-8")
    predict = (STATIC / "js" / "predict.js").read_text(encoding="utf-8")
    templates = "\n".join(p.read_text(encoding="utf-8") for p in (TEMPLATES / "pages").glob("*.html"))

    urls = set(re.findall(r'data-period-endpoint="([^"]+)"', templates))
    urls.update(re.findall(r'[A-Z_]+_URL = "([^"]+)"', predict))

    assert urls == {"/api/v1/analytics/category-item-value", "/api/v1/analytics/delivery-monthly", "/api/v1/predict",
                    "/api/v1/analyze-review"}
    assert urls <= ALLOWED_ENDPOINTS
    assert "fetch(" in charts and "fetch(" in predict
    # no local file reads from the browser
    assert ".csv" not in charts and ".csv" not in predict


def test_no_request_object_or_url_for_in_templates():
    for path in TEMPLATES.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert "request." not in text, path
        assert "url_for(" not in text, path


def test_preview_helper_writes_pages_and_relative_links(tmp_path):
    helper = load_helper()

    written = helper.render_preview(tmp_path / "preview", fixture_path=FIXTURE_PATH)

    assert sorted(p.name for p in written) == ["delivery.html", "index.html", "predict.html", "sales.html"]
    assert (tmp_path / "preview" / "static" / "js" / "charts.js").exists()
    assert (tmp_path / "preview" / "static" / "js" / "predict.js").exists()
    for path in written:
        html = path.read_text(encoding="utf-8")
        assert BANNER in html
        local_links = re.findall(r'href="([^"]+)"', html)
        # navigation links are relative file names (no leading slash)
        nav = [link for link in local_links if link.endswith(".html")]
        assert nav and all(not link.startswith("/") for link in nav)
        assert 'src="static/js/charts.js"' in html


def test_preview_helper_rejects_fixture_without_marker(tmp_path):
    helper = load_helper()
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"fixture_status": "verified results"}), encoding="utf-8")

    with pytest.raises(ValueError, match="synthetic marker"):
        helper.render_preview(tmp_path / "out", fixture_path=bad)
