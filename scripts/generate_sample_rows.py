"""Regenerate frontend/dev/sample-rows.json from data_products/ with the real mapping code.

The file feeds `npm run dev:mock` so the UI can be developed without a Fabric tenant.

    python scripts/generate_sample_rows.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from explor_catalog import core  # noqa: E402

OUTPUT = ROOT / "apps" / "explor-catalog" / "frontend" / "dev" / "sample-rows.json"


def main():
    files = [
        {"path": f"data_products/{path.name}", "content": path.read_text(encoding="utf-8")}
        for path in sorted((ROOT / "data_products").glob("*.y*ml"))
    ]
    products, report = core.process_files(files)
    run_at = "2026-01-01T08:00:00+00:00"
    source = {"provider": "github", "repository": "example/data-contracts", "branch": "main", "revision": "0123456789abcdef"}

    rows = [
        dict(zip(("id", "name", "domain", "status", "owner", "productJson", "sourceProvider", "repository", "branch", "revision", "generatedAt"), row))
        for row in core.product_rows(products, source, run_at)
    ]
    # Demonstrates the import notice in the UI.
    report += [
        {"path": "data_products/legacy_orders.yml", "status": "error", "messages": ["invalid YAML: mapping values are not allowed here"]},
        {"path": "data_products/draft_inventory.yml", "status": "warning", "messages": ["no team member with an owner role"]},
    ]
    issues = [
        dict(zip(("path", "status", "message", "revision", "runAt"), row))
        for row in core.report_rows(report, source["revision"], run_at)
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({"products": rows, "issues": issues}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} products and {len(issues)} report rows to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
