"""End-to-end reconciliation of the locally built Olist Intelligence application.

Values are recomputed independently from the raw CSVs and compared with the producer
files, every analytics API response, the rendered pages and the local model artifacts.
The producer code is deliberately not reused for the recomputation.

Usage, from the repository root, after the build steps in docs/app/README.md:

    .venv/bin/python scripts/verify_reconciliation.py

The script only reads files and starts no server. Exit code: 0 when every check passes,
1 on a mismatch (or a traceback), 2 when the local data or delivery model is not ready.
The four review-analyzer checks are skipped when that optional model is not installed.
"""
from __future__ import annotations

import csv
import hashlib
import html
import importlib.util
import json
import math
import re
import sys
import warnings
from pathlib import Path

sys.dont_write_bytecode = True
warnings.filterwarnings("ignore", message=".*httpx.*")

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
REVIEW_DIR = ROOT / "models" / "local" / "nlp_reviews"
SELECTION = OUT / "v3_09_model_selection.json"

RAW_FILES = (
    "olist_orders_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_customers_dataset.csv",
    "olist_products_dataset.csv",
    "product_category_name_translation.csv",
)
BUILT_FILES = (
    "sql_kpis.csv",
    "sql_category_item_value.csv",
    "eda_category_item_counts.csv",
    "eda_item_price_distribution.csv",
    "promise_calibration.csv",
    "delivery_population.csv",
    "delivery_features.csv",
    "v3_09_model_selection.json",
)
TARGETS = (("0.80", 80), ("0.90", 90), ("0.95", 95))
PRICE_EDGES = (0, 25, 50, 100, 250, 500, math.inf)
MIN_STATE_ORDERS = 200
PREDICTION_SAMPLE = 300
# Invented sentences, not dataset reviews.
REVIEW_SENTENCES = (
    "O produto chegou atrasado e a entrega demorou muito.",
    "Excelente produto, chegou antes do prazo.",
    "Até agora não recebi meu pedido.",
    "Produto razoável, nada demais.",
)


def stop(message: str) -> None:
    print(f"Cannot run the reconciliation: {message}", file=sys.stderr)
    print("See docs/app/README.md for the build steps.", file=sys.stderr)
    raise SystemExit(2)


def require_local_outputs() -> dict:
    """Stop with a readable message unless the data and delivery model are ready."""
    needed = [RAW / name for name in RAW_FILES] + [OUT / name for name in BUILT_FILES]
    missing = [str(path.relative_to(ROOT)) for path in needed if not path.is_file()]
    if missing:
        stop("missing " + ", ".join(missing))
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))
    artifact = ROOT / selection["selected_artifact_path"]
    if not artifact.is_file():
        stop(f"missing {selection['selected_artifact_path']}")
    # Never load a model file that does not match the frozen selection.
    if hashlib.sha256(artifact.read_bytes()).hexdigest() != selection["selected_artifact_sha256"]:
        stop("the delivery model does not match its selection manifest")
    return selection


class Checks:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.failures: list[tuple[str, str]] = []

    def __call__(self, group: str, ok: bool, detail: str = "") -> None:
        self.counts[group] = self.counts.get(group, 0) + 1
        if not ok:
            self.failures.append((group, detail))

    def report(self) -> None:
        for group, total in self.counts.items():
            bad = sum(1 for name, _ in self.failures if name == group)
            print(f"{group:26s} {total - bad}/{total}")


def close(left, right) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-6)


def optional_float(text: str):
    return float(text) if text else None


def optional_int(text: str):
    return int(text) if text else None


def read_output(name: str) -> list[dict[str, str]]:
    with (OUT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_raw(pd):
    """Raw tables with independently derived month, eligibility, lateness and category."""
    def read(name):
        return pd.read_csv(RAW / name, dtype=str, keep_default_na=False, encoding="utf-8-sig")

    orders = read("olist_orders_dataset.csv")
    items = read("olist_order_items_dataset.csv")
    customers = read("olist_customers_dataset.csv")
    products = read("olist_products_dataset.csv")
    translation = read("product_category_name_translation.csv")

    items["price"] = items.price.astype(float)
    items["freight_value"] = items.freight_value.astype(float)
    orders["month"] = orders.order_purchase_timestamp.str[:7]

    def day(column):
        return pd.to_datetime(orders[column], errors="coerce").dt.normalize()

    purchase = day("order_purchase_timestamp")
    estimate = day("order_estimated_delivery_date")
    delivered = day("order_delivered_customer_date")
    orders["eligible"] = (
        (orders.order_status == "delivered")
        & purchase.notna() & estimate.notna() & delivered.notna()
        & (estimate >= purchase) & (delivered >= purchase)
    )
    orders["late"] = orders.eligible & (delivered > estimate)
    orders["actual_days"] = (delivered - purchase).dt.days
    orders["promised_days"] = (estimate - purchase).dt.days
    orders = orders.merge(
        customers[["customer_id", "customer_unique_id", "customer_state"]],
        on="customer_id", how="left", validate="one_to_one",
    )

    joined = items.merge(orders[["order_id", "order_status", "month"]], on="order_id", validate="many_to_one")
    joined = joined.merge(products[["product_id", "product_category_name"]], on="product_id", how="left", validate="many_to_one")
    joined = joined.merge(translation, on="product_category_name", how="left", validate="many_to_one")
    joined["category"] = joined.product_category_name_english.fillna("unknown").replace("", "unknown")
    return orders, items, joined[joined.order_status == "delivered"]


def check_kpi_files(check, pd, orders, delivered_items, kpis, periods) -> None:
    check("kpi_csv", len(kpis) == 8 * len(periods), f"{len(kpis)} rows")
    for period in periods:
        selected = orders if period == "all" else orders[orders.month == period]
        items = delivered_items if period == "all" else delivered_items[delivered_items.month == period]
        late, eligible = int(selected.late.sum()), int(selected.eligible.sum())
        expected = {
            "orders_total": selected.order_id.nunique(),
            "customers_unique": selected.customer_unique_id.nunique(),
            "delivered_orders": int((selected.order_status == "delivered").sum()),
            "item_value_delivered": items.price.sum(),
            "freight_charged_delivered": items.freight_value.sum(),
            "delivered_item_value_plus_freight": items.price.sum() + items.freight_value.sum(),
            "eligible_late_orders": late,
            "delay_rate_calendar": late / eligible if eligible else None,
        }
        for name, value in expected.items():
            published = kpis[(name, period)]["value"]
            check("kpi_csv", close(value, optional_float(published)), f"{name} {period} raw={value} csv={published}")
        rate = kpis[("delay_rate_calendar", period)]
        check("kpi_csv", (int(rate["numerator_count"]), int(rate["denominator_count"])) == (late, eligible), f"counts {period}")

    # The delivery-model labels must agree with the published delay KPI.
    population = pd.read_csv(OUT / "delivery_population.csv", dtype=str)
    population["month"] = population.purchase_ts.str[:7]
    for period in periods:
        selected = population if period == "all" else population[population.month == period]
        rate = kpis[("delay_rate_calendar", period)]
        labels = (int(selected.late.astype(int).sum()), len(selected))
        check("labels_vs_kpi", labels == (int(rate["numerator_count"]), int(rate["denominator_count"])), period)


def check_category_file(check, delivered_items, kpis, periods) -> dict:
    published = {
        (row["period"], row["category_name"]): float(row["item_value_brl"])
        for row in read_output("sql_category_item_value.csv")
    }
    expected = {("all", name): value for name, value in delivered_items.groupby("category").price.sum().items()}
    expected.update(delivered_items.groupby(["month", "category"]).price.sum().to_dict())
    check("category_value_csv", set(published) == set(expected), "key set")
    for key, value in expected.items():
        check("category_value_csv", key in published and close(published[key], value), str(key))
    for period in periods:
        total = sum(value for (name, _), value in published.items() if name == period)
        kpi = float(kpis[("item_value_delivered", period)]["value"])
        check("category_sum_equals_kpi", close(round(total, 2), round(kpi, 2)), period)
    return published


def check_eda_files(check, items, delivered_items):
    counts = [(row["category_name"], int(row["item_count"])) for row in read_output("eda_category_item_counts.csv")]
    expected = sorted(delivered_items.groupby("category").size().items(), key=lambda pair: (-pair[1], pair[0]))
    check("eda_counts_csv", counts == [(name, int(count)) for name, count in expected], "counts")

    bins = read_output("eda_item_price_distribution.csv")
    valid = items.price[(items.price >= 0) & (items.price < math.inf)]
    for row, low, high in zip(bins, PRICE_EDGES[:-1], PRICE_EDGES[1:]):
        count = int(((valid >= low) & (valid < high)).sum())
        check("eda_price_csv", len(bins) == len(PRICE_EDGES) - 1 and int(row["item_count"]) == count, row["bin_label"])
    return counts, bins


def check_promise_file(check, orders, kpis) -> dict:
    eligible = orders[orders.eligible]
    published = {(row["customer_state"], row["target_on_time"]): row for row in read_output("promise_calibration.csv")}
    check("promise_csv", len(published) == 3 * eligible.customer_state.nunique(), f"{len(published)} rows")
    for state, group in eligible.groupby("customer_state"):
        days_taken = sorted(group.actual_days.astype(int))
        total = len(days_taken)
        mean_promise = f"{group.promised_days.mean():.2f}"
        for target, percent in TARGETS:
            row = published[(state, target)]
            check("promise_csv", int(row["eligible_orders"]) == total and row["current_mean_promise_days"] == mean_promise, f"{state} {target}")
            if total < MIN_STATE_ORDERS:
                check("promise_csv", row["status"] == "insufficient_sample" and row["recommended_promise_days"] == "", f"{state} {target}")
                continue
            # Nearest rank: smallest day count covering at least percent% of orders.
            days = days_taken[(percent * total + 99) // 100 - 1]
            share = sum(value <= days for value in days_taken) / total
            check(
                "promise_csv",
                row["status"] == "ok" and int(row["recommended_promise_days"]) == days
                and row["achieved_on_time_share"] == f"{share:.6f}",
                f"{state} {target} expected {days} days",
            )
    covered = sum(int(published[(state, "0.90")]["eligible_orders"]) for state in eligible.customer_state.unique())
    check("promise_csv", covered == int(kpis[("delay_rate_calendar", "all")]["denominator_count"]), "total")
    return published


def check_api(check, get, kpis, categories, counts, bins, promise, months, periods):
    summaries = {}
    for period in periods:
        body = get(f"/api/v1/analytics/summary?period={period}")
        summaries[period] = body["kpis"]
        check("api_summary", len(body["kpis"]) == 8 and body["period"] == period, period)
        for name, served in body["kpis"].items():
            row = kpis[(name, period)]
            check(
                "api_summary",
                close(served["value"], optional_float(row["value"]))
                and served["unit"] == row["unit"] and served["population"] == row["population"]
                and served["numerator_count"] == optional_int(row["numerator_count"])
                and served["denominator_count"] == optional_int(row["denominator_count"]),
                f"{name} {period}",
            )

    for period in periods:
        series = get(f"/api/v1/analytics/delivery-monthly?period={period}")["series"]
        wanted_months = months if period == "all" else [period]
        check("api_delivery_monthly", [point["period"] for point in series] == wanted_months, period)
        for point in series:
            row = kpis[("delay_rate_calendar", point["period"])]
            check(
                "api_delivery_monthly",
                close(point["value"], optional_float(row["value"]))
                and (point["numerator_count"], point["denominator_count"])
                == (int(row["numerator_count"]), int(row["denominator_count"])),
                point["period"],
            )
        series = get(f"/api/v1/analytics/category-item-value?period={period}")["series"]
        wanted = set(categories) if period == "all" else {key for key in categories if key[0] == period}
        check("api_category_value", {(row["period"], row["category_name"]) for row in series} == wanted, period)
        check("api_category_value", all(close(row["item_value_brl"], categories[(row["period"], row["category_name"])]) for row in series), period)

    api_counts = get("/api/v1/charts/category-item-counts")["series"]
    check("api_eda", [(row["category_name"], row["item_count"]) for row in api_counts] == counts, "counts")
    api_bins = get("/api/v1/charts/item-price-distribution")["series"]
    check("api_eda", [(row["bin_label"], row["item_count"]) for row in api_bins] == [(row["bin_label"], int(row["item_count"])) for row in bins], "prices")

    for target, _ in TARGETS:
        series = get(f"/api/v1/analytics/promise-calibration?target={target}")["series"]
        check("api_promise", len(series) == len(promise) // 3, target)
        for served in series:
            row = promise[(served["customer_state"], target)]
            check(
                "api_promise",
                served["status"] == row["status"]
                and served["eligible_orders"] == int(row["eligible_orders"])
                and close(served["current_mean_promise_days"], row["current_mean_promise_days"])
                and served["recommended_promise_days"] == optional_int(row["recommended_promise_days"])
                and close(served["achieved_on_time_share"], optional_float(row["achieved_on_time_share"])),
                f"{served['customer_state']} {target}",
            )
    return summaries, api_counts, api_bins


def kpi_cards(text: str) -> dict:
    cards = {}
    for block in text.split('class="card kpi-card')[1:]:
        def field(name):
            match = re.search(rf'class="{name}">(.*?)</p>', block, re.S)
            return " ".join(html.unescape(match.group(1)).split())

        cards[field("kpi-label")] = (field("kpi-value"), field("kpi-caption"))
    return cards


def chart_payload(text: str, chart: str):
    match = re.search(rf'data-chart="{chart}"[^>]*?data-payload=\'(.*?)\'', text, re.S)
    return json.loads(html.unescape(match.group(1)))


def select_options(text: str, element_id: str) -> list[str]:
    block = re.search(rf'<select id="{element_id}".*?</select>', text, re.S).group(0)
    return re.findall(r'<option value="([^"]+)"', block)


def check_pages(check, get, page, kpis, categories, promise, summaries, api_counts, api_bins, periods) -> None:
    def value(name):
        return kpis[(name, "all")]["value"]

    def money(name):
        return (f"{float(value(name)):,.2f}", "BRL")

    def count(name, unit="orders"):
        return (f"{int(value(name)):,}", unit)

    rate = kpis[("delay_rate_calendar", "all")]
    cards = {
        "Total Orders": count("orders_total"),
        "Unique Customers": count("customers_unique", "customers"),
        "Delivered Orders": count("delivered_orders"),
        "Delivered Item Value": money("item_value_delivered"),
        "Delivered Freight Charged": money("freight_charged_delivered"),
        "Delivered Item Value + Freight": money("delivered_item_value_plus_freight"),
        "Late Orders (Eligible)": count("eligible_late_orders"),
        "Delay Rate (Calendar)": (
            f"{float(rate['value']) * 100:.1f}%",
            f"{int(rate['numerator_count']):,} of {int(rate['denominator_count']):,} eligible delivered orders",
        ),
    }

    overview = page("/")
    shown = kpi_cards(overview)
    check("page_overview", shown == cards, json.dumps(shown))
    for chart in ("overview-sales", "overview-delivery"):
        check("page_overview", chart_payload(overview, chart) == summaries["all"], chart)

    delivery = page("/delivery")
    shown = kpi_cards(delivery)
    wanted = {name: cards[name] for name in ("Delivered Orders", "Delay Rate (Calendar)", "Late Orders (Eligible)")}
    check("page_delivery", shown == wanted, json.dumps(shown))
    check("page_delivery", chart_payload(delivery, "delivery-monthly") == get("/api/v1/analytics/delivery-monthly")["series"], "series")
    check("page_delivery", select_options(delivery, "delivery-period") == periods, "options")
    table = re.search(r"<tbody>(.*?)</tbody>", delivery, re.S).group(1)
    states = 0
    for table_row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
        cells = [" ".join(html.unescape(cell).split()) for cell in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", table_row, re.S)]
        state = cells[0]
        states += 1
        first = promise[(state, "0.80")]
        check("page_delivery", cells[1] == str(int(first["eligible_orders"])) and close(cells[2], first["current_mean_promise_days"]), f"{state} {cells[:3]}")
        for cell, (target, _) in zip(cells[3:], TARGETS):
            row = promise[(state, target)]
            text = f"{row['recommended_promise_days']} days" if row["status"] == "ok" else "Insufficient sample"
            check("page_delivery", cell == text, f"{state} {target} {cell}")
    check("page_delivery", states == len(promise) // 3, f"{states} states")

    sales = page("/sales")
    all_values = [row for row in get("/api/v1/analytics/category-item-value")["series"] if row["period"] == "all"]
    check("page_sales", chart_payload(sales, "category-value") == all_values, "value")
    check("page_sales", chart_payload(sales, "category-count") == api_counts, "counts")
    check("page_sales", chart_payload(sales, "price-distribution") == api_bins, "prices")
    check("page_sales", select_options(sales, "sales-period") == ["all"] + sorted({key[0] for key in categories} - {"all"}), "options")


def check_prediction(check, client, pd, joblib, selection, orders, items) -> None:
    """The API must give the fitted pipeline's output on the training feature rows."""
    model = joblib.load(ROOT / selection["selected_artifact_path"])
    sample = pd.read_csv(OUT / "delivery_features.csv").sample(PREDICTION_SAMPLE, random_state=14)
    positive = list(model.classes_).index(1)
    direct = model.predict_proba(sample[selection["feature_names_in_order"]])[:, positive]
    rows = items[items.order_id.isin(sample.order_id)].assign(sequence=lambda frame: frame.order_item_id.astype(int))
    by_order = rows.sort_values(["order_id", "sequence"]).groupby("order_id")
    order_rows = orders.set_index("order_id")
    for order_id, expected in zip(sample.order_id, direct):
        order = order_rows.loc[order_id]
        request = {
            "purchase_timestamp": order.order_purchase_timestamp.replace(" ", "T"),
            "estimated_delivery_date": order.order_estimated_delivery_date[:10],
            "customer_state": order.customer_state,
            "items": [
                {"price": float(price), "freight_value": float(freight)}
                for price, freight in by_order.get_group(order_id)[["price", "freight_value"]].values
            ],
        }
        response = client.post("/api/v1/predict", json=request)
        body = response.json()
        check(
            "api_predict_vs_artifact",
            response.status_code == 200
            and math.isclose(body["probability_late"], expected, abs_tol=1e-12)
            and body["prediction"] == ("late" if expected >= selection["selected_threshold"] else "on_time")
            and body["model_version"] == selection["selected_artifact_sha256"],
            f"status {response.status_code}",
        )


def check_review_analyzer(check, client) -> str:
    """Compare the API with direct inference; skip when the optional model is absent."""
    files = [REVIEW_DIR / name for name in ("model.pt", "vocab.json", "metadata.json")]
    if importlib.util.find_spec("torch") is None or not all(path.is_file() for path in files):
        return "SKIPPED (optional review model or PyTorch not installed)"
    from src.ml.predict_nlp_reviews import analyze_review

    version = json.loads((REVIEW_DIR / "metadata.json").read_text(encoding="utf-8"))["model_version"]
    for sentence in REVIEW_SENTENCES:
        response = client.post("/api/v1/analyze-review", json={"review_text": sentence})
        check(
            "api_review_vs_artifact",
            response.status_code == 200
            and response.json()["model_version"] == version
            and response.json() == dict(analyze_review(sentence)),
            f"status {response.status_code}",
        )
    return version


def main() -> int:
    selection = require_local_outputs()
    sys.path.insert(0, str(ROOT))
    import joblib
    import pandas as pd
    from fastapi.testclient import TestClient

    from src.app.main import app

    client = TestClient(app)

    def fetch(url):
        response = client.get(url)
        if response.status_code != 200:
            raise RuntimeError(f"GET {url} returned {response.status_code}")
        return response

    def get(url):
        return fetch(url).json()

    def page(url):
        return fetch(url).text

    check = Checks()
    orders, items, delivered_items = load_raw(pd)
    months = sorted(orders.month.unique())
    periods = ["all", *months]
    kpis = {(row["kpi_name"], row["period"]): row for row in read_output("sql_kpis.csv")}

    check_kpi_files(check, pd, orders, delivered_items, kpis, periods)
    categories = check_category_file(check, delivered_items, kpis, periods)
    counts, bins = check_eda_files(check, items, delivered_items)
    promise = check_promise_file(check, orders, kpis)
    summaries, api_counts, api_bins = check_api(check, get, kpis, categories, counts, bins, promise, months, periods)
    check_pages(check, get, page, kpis, categories, promise, summaries, api_counts, api_bins, periods)
    check_prediction(check, client, pd, joblib, selection, orders, items)
    review_model = check_review_analyzer(check, client)

    check.report()
    print(f"delivery model: {selection['selected_candidate']} {selection['selected_artifact_sha256'][:12]}")
    print(f"review model:   {review_model}")
    print(f"TOTAL {sum(check.counts.values())} FAILURES {len(check.failures)}")
    for group, detail in check.failures[:15]:
        print(f"  {group}: {detail}")
    return 1 if check.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
