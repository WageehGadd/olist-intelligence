"""Render the four Olist Intelligence pages from the synthetic fixture (static preview).

No FastAPI app, database, or CSV file is used. Output goes to an ignored folder
that a plain static server can serve:

    .venv/bin/python scripts/ui/render_mock_preview.py
    .venv/bin/python -m http.server 8000 --directory data/processed/ui_preview

Every page is marked with the synthetic-data banner (preview_mode=True).
"""

import argparse
import json
import shutil
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_STATUS = "SYNTHETIC ONLY — not a verified dataset result"

# Output file for each page. The overview page is the index of the static preview.
PAGE_FILES = {
    "overview": "index.html",
    "sales": "sales.html",
    "delivery": "delivery.html",
    "predict": "predict.html",
}

# The frozen page-specific context keys from Shared Contracts v1 (no extra keys).
PAGE_KEYS = {
    "overview": ["period", "kpis"],
    "sales": ["period", "category_item_value", "category_item_counts", "item_price_distribution"],
    "delivery": ["period", "kpis", "delivery_monthly"],
    "predict": ["request_schema", "notice", "result", "error"],
}


def load_fixture(path):
    """Read the synthetic fixture and refuse it if the synthetic marker is missing."""
    fixture = json.loads(Path(path).read_text(encoding="utf-8"))
    if fixture.get("fixture_status") != EXPECTED_STATUS:
        raise ValueError("fixture is missing the required synthetic marker")
    return fixture


def page_context(fixture, page):
    """Build the context for one page: frozen keys only, relative links, preview banner on."""
    common = fixture["common"]
    values = fixture["pages"][page]
    context = {key: values.get(key) for key in PAGE_KEYS[page]}
    context.update({
        "asset_prefix": "static",
        "page_urls": dict(PAGE_FILES),
        "data_state": common["data_state"],
        "message": common["message"],
        "preview_mode": True,
    })
    return context


def render_preview(out_dir, fixture_path=None, templates_dir=None, static_dir=None):
    """Render all four pages and copy the static assets. Returns the list of written HTML files."""
    fixture_path = Path(fixture_path or REPO_ROOT / "tests" / "ui" / "fixtures" / "synthetic_dashboard.json")
    templates_dir = Path(templates_dir or REPO_ROOT / "templates")
    static_dir = Path(static_dir or REPO_ROOT / "static")
    out_dir = Path(out_dir)

    fixture = load_fixture(fixture_path)
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
        undefined=StrictUndefined,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(static_dir, out_dir / "static", dirs_exist_ok=True)

    written = []
    for page, filename in PAGE_FILES.items():
        html = env.get_template(f"pages/{page}.html").render(**page_context(fixture, page))
        target = out_dir / filename
        target.write_text(html, encoding="utf-8")
        written.append(target)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render the synthetic static preview")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "processed" / "ui_preview",
                        help="folder for the generated preview (ignored by git)")
    parser.add_argument("--fixture", type=Path, default=None, help="synthetic fixture JSON")
    args = parser.parse_args(argv)

    written = render_preview(args.out_dir, fixture_path=args.fixture)
    for path in written:
        print("wrote", path.resolve())
    print("static assets:", (args.out_dir / "static").resolve())


if __name__ == "__main__":
    main()
