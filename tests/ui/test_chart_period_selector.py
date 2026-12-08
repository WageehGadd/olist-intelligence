"""Run the real static/js/charts.js period selector under Node with a stubbed DOM (synthetic rows only)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

CHARTS_JS = Path(__file__).resolve().parents[2] / "static" / "js" / "charts.js"
NODE = shutil.which("node")

# category-item-value?period=all returns the "all" rows together with every month.
ALL_RESPONSE = [
    {"period": "all", "category_name": "synthetic_a", "item_value_brl": 30},
    {"period": "2099-01", "category_name": "synthetic_a", "item_value_brl": 10},
    {"period": "2099-02", "category_name": "synthetic_a", "item_value_brl": 20},
]

HARNESS = """
const fs = require("fs");
const [script, chartKind, selected, series] = process.argv.slice(1);
const drawn = [];
let message = null;
let onChange;
const element = () => ({ textContent: "", dataset: {} });
const chart = {
    dataset: { chart: chartKind, payload: "[]" },
    getAttribute: () => null,
    setAttribute: () => {},
    removeAttribute: () => {},
    replaceChildren: (child) => { message = child ? child.textContent : null; },
};
const select = {
    value: selected,
    dataset: { periodEndpoint: "/synthetic", periodTarget: "chart" },
    addEventListener: (_, handler) => { onChange = handler; },
};
globalThis.document = {
    querySelectorAll: (query) => (query === "[data-chart]" ? [chart] : [select]),
    getElementById: () => chart,
    createElement: element,
};
globalThis.window = { Plotly: { newPlot: async (_, data) => drawn.push(data[0]) } };
globalThis.fetch = async () => ({ ok: true, json: async () => ({ series: JSON.parse(series) }) });
eval(fs.readFileSync(script, "utf8"));
setImmediate(async () => {
    await onChange();
    console.log(JSON.stringify({ x: drawn.length ? drawn[0].x : null, message }));
});
"""


def select_period(chart_kind: str, selected: str, series: list[dict]) -> dict:
    result = subprocess.run(
        [NODE, "-e", HARNESS, str(CHARTS_JS), chart_kind, selected, json.dumps(series)],
        capture_output=True, text=True, check=True, timeout=30,
    )
    return json.loads(result.stdout)


pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def test_returning_to_all_periods_draws_only_the_all_rows():
    assert select_period("category-value", "all", ALL_RESPONSE) == {"x": [30], "message": None}


def test_selecting_a_month_draws_that_month():
    month = [row for row in ALL_RESPONSE if row["period"] == "2099-02"]
    assert select_period("category-value", "2099-02", month) == {"x": [20], "message": None}


def test_delivery_all_periods_keeps_every_month():
    months = [
        {"period": "2099-01", "value": 0.1, "numerator_count": 1, "denominator_count": 10},
        {"period": "2099-02", "value": 0.2, "numerator_count": 2, "denominator_count": 10},
    ]
    assert select_period("delivery-monthly", "all", months) == {"x": ["2099-01", "2099-02"], "message": None}
