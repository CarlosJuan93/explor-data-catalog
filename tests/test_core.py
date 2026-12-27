import base64
import json
import urllib.error
from pathlib import Path

import pytest

from explor_catalog import core
from explor_catalog.core import (
    CatalogRunError,
    MappingConfig,
    ensure_publishable,
    format_report,
    map_contract,
    process_files,
    product_rows,
    report_counts,
    report_rows,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
MINIMAL = """
kind: DataContract
apiVersion: v3.0.2
id: urn:test:orders
domain: sales
schema:
  - name: orders
    properties:
      - name: order_id
        logicalType: string
"""


def file_entry(path, content):
    return {"path": path, "content": content}


def mapped(content, config=None):
    import yaml

    return map_contract(yaml.safe_load(content), "data_products/test.yml", config)


# --- demo contracts shipped with the repository ------------------------------

def test_demo_contracts_map_without_errors():
    files = [
        file_entry(f"data_products/{path.name}", path.read_text(encoding="utf-8"))
        for path in sorted((REPO_ROOT / "data_products").glob("*.y*ml"))
    ]
    products, report = process_files(files)
    assert len(products) == len(files) >= 3
    assert report_counts(report)["error"] == 0
    assert all(product["owner"] != "Not specified" for product in products)


# --- tolerant mapping --------------------------------------------------------

def test_minimal_contract_is_published_with_defaults():
    product, warnings = mapped(MINIMAL)
    assert product["id"] == "urn:test:orders"
    assert product["name"] == "urn:test:orders"
    assert product["tableName"] == "orders"
    assert product["ownerTeam"] == "Unspecified team"
    assert product["tables"][0]["fields"][0]["physicalType"] == "unknown"
    assert warnings == ["no team member with an owner role"]


def test_missing_id_falls_back_to_file_path():
    product, warnings = mapped("kind: DataContract\nschema:\n  - name: t\n")
    assert product["id"] == "file:data_products/test.yml"
    assert any("missing 'id'" in warning for warning in warnings)


def test_missing_kind_is_accepted_when_it_looks_like_a_contract():
    product, warnings = mapped("id: x\napiVersion: v3.0.0\nschema:\n  - name: t\n")
    assert product["id"] == "x"
    assert any("kind" in warning for warning in warnings)


def test_team_layouts_v30_object_and_v31_list():
    v30 = mapped(MINIMAL + "team:\n  name: Sales\n  members:\n    - role: owner\n      name: Ann\n      username: ann@x.io\n")[0]
    v31 = mapped(MINIMAL + "team:\n  - role: Owner\n    name: Ann\n    email: ann@x.io\n")[0]
    assert (v30["owner"], v30["ownerTeam"], v30["ownerEmail"]) == ("Ann", "Sales", "ann@x.io")
    assert (v31["owner"], v31["ownerEmail"]) == ("Ann", "ann@x.io")


def test_owner_roles_are_configurable():
    content = MINIMAL + "team:\n  members:\n    - role: Product Lead\n      name: Lea\n"
    assert mapped(content)[0]["owner"] == "Not specified"
    config = MappingConfig(owner_roles=("product lead",))
    assert mapped(content, config)[0]["owner"] == "Lea"


def test_description_can_be_a_plain_string():
    assert mapped(MINIMAL + "description: Plain text\n")[0]["purpose"] == "Plain text"


def test_primary_key_position_minus_one_is_not_a_key():
    content = MINIMAL.replace(
        "logicalType: string", "logicalType: string\n        primaryKeyPosition: -1\n      - name: k\n        primaryKeyPosition: 1"
    )
    fields = {f["name"]: f for f in mapped(content)[0]["tables"][0]["fields"]}
    assert fields["order_id"]["primaryKey"] is False
    assert fields["k"]["primaryKey"] is True


def test_classification_is_normalised_and_aliased():
    content = MINIMAL.replace(
        "logicalType: string",
        "logicalType: string\n        classification: Top Secret\n      - name: b\n        classification: Confidential\n      - name: c",
    )
    classes = {f["name"]: f["classification"] for f in mapped(content)[0]["tables"][0]["fields"]}
    assert classes == {"order_id": "top-secret", "b": "restricted", "c": "unclassified"}


def test_nested_properties_are_flattened():
    content = MINIMAL.replace(
        "logicalType: string",
        "logicalType: object\n        properties:\n          - name: street\n          - name: geo\n            properties:\n              - name: lat",
    )
    names = [f["name"] for f in mapped(content)[0]["tables"][0]["fields"]]
    assert names == ["order_id", "order_id.street", "order_id.geo", "order_id.geo.lat"]


def test_servers_can_be_a_mapping():
    content = MINIMAL + "servers:\n  prod:\n    type: fabric\n    database: db\n    schema: dbo\n"
    product = mapped(content)[0]
    assert (product["platform"], product["location"]) == ("fabric", "db.dbo")


def test_list_values_are_always_strings():
    content = MINIMAL.replace("logicalType: string", "logicalType: string\n        examples: [1, 2]\n        enum: [a, {value: 3}]")
    field = mapped(content)[0]["tables"][0]["fields"][0]
    assert field["examples"] == ["1", "2"]
    assert field["values"] == ["a", "3"]


# --- per-file isolation and report -------------------------------------------

def test_bad_files_do_not_break_the_run():
    files = [
        file_entry("p/good.yml", MINIMAL),
        file_entry("p/broken.yml", "kind: [unclosed"),
        file_entry("p/other.yml", "foo: bar\n"),
        file_entry("p/list.yml", "- a\n- b\n"),
        file_entry("p/empty.yml", ""),
        file_entry("p/wrong-kind.yml", "kind: DataProduct\nid: x\n"),
        file_entry("p/duplicate.yml", MINIMAL),
    ]
    products, report = process_files(files)
    by_path = {entry["path"]: entry for entry in report}
    assert [p["id"] for p in products] == ["urn:test:orders"]
    assert by_path["p/broken.yml"]["status"] == "error"
    assert by_path["p/broken.yml"]["messages"][0].startswith("invalid YAML")
    assert by_path["p/duplicate.yml"]["status"] == "error"
    for name in ("other", "list", "empty", "wrong-kind"):
        assert by_path[f"p/{name}.yml"]["status"] == "skipped"
    assert by_path["p/good.yml"]["status"] == "warning"
    assert report_counts(report) == {"ok": 0, "warning": 1, "skipped": 4, "error": 2}


def test_unexpected_errors_are_isolated(monkeypatch):
    def boom(*args, **kwargs):
        raise KeyError("x")

    monkeypatch.setattr(core, "map_contract", boom)
    products, report = process_files([file_entry("p/a.yml", MINIMAL)])
    assert products == []
    assert report[0]["messages"] == ["unexpected KeyError: 'x'"]


def test_too_many_files_is_a_run_error():
    with pytest.raises(CatalogRunError, match="limit of 1"):
        process_files([file_entry("a.yml", MINIMAL)] * 2, MappingConfig(max_contracts=1))


def test_ensure_publishable_rules():
    products, report = process_files([file_entry("a.yml", MINIMAL), file_entry("b.yml", "kind: [")])
    ensure_publishable(products, report)  # errors are tolerated by default
    with pytest.raises(CatalogRunError, match="STRICT"):
        ensure_publishable(products, report, strict=True)
    with pytest.raises(CatalogRunError, match="No YAML files"):
        ensure_publishable([], [])
    with pytest.raises(CatalogRunError, match="left unchanged"):
        ensure_publishable(*process_files([file_entry("b.yml", "foo: 1")]))


def test_report_formatting_hides_clean_files():
    report = [
        {"path": "a", "status": "ok", "messages": []},
        {"path": "b", "status": "error", "messages": ["bad", "worse"]},
    ]
    assert format_report(report) == ["[error] b: bad; worse"]


def test_rows_match_column_definitions():
    products, report = process_files([file_entry("a.yml", MINIMAL)])
    source = {"provider": "github", "repository": "o/r", "branch": "main", "revision": "abc"}
    rows = product_rows(products, source, "2026-01-01T00:00:00+00:00")
    assert len(rows[0]) == len(core.PRODUCT_COLUMNS)
    assert json.loads(rows[0][core.PRODUCT_COLUMNS.index("product_json")])["id"] == "urn:test:orders"
    assert len(report_rows(report, "abc", "now")[0]) == len(core.REPORT_COLUMNS)


# --- repository access -------------------------------------------------------

def test_yaml_paths_filters_and_sorts():
    paths = ["data/b.yaml", "data/a.yml", "data/readme.md", "other/c.yml", "data/sub/d.YML"]
    assert core.yaml_paths(paths, "/data/") == ["data/a.yml", "data/b.yaml", "data/sub/d.YML"]


def fake_github(monkeypatch, seen_headers):
    blob = {"encoding": "base64", "content": base64.b64encode(MINIMAL.encode()).decode()}

    def request_json(url, headers):
        seen_headers.append(headers)
        if "/commits/" in url:
            return {"sha": "abc123"}
        if "/git/trees/" in url:
            return {"tree": [{"type": "blob", "path": "data_products/a.yml", "sha": "s1"},
                             {"type": "blob", "path": "README.md", "sha": "s2"}]}
        if "/git/blobs/s1" in url:
            return blob
        raise AssertionError(url)

    monkeypatch.setattr(core, "request_json", request_json)


def test_github_without_token_is_anonymous(monkeypatch):
    seen = []
    fake_github(monkeypatch, seen)
    name, revision, files = core.github_contract_files("https://github.com/o/r.git", "main", "data_products")
    assert (name, revision, [f["path"] for f in files]) == ("o/r", "abc123", ["data_products/a.yml"])
    assert all("Authorization" not in headers for headers in seen)


def test_github_with_token_sends_bearer(monkeypatch):
    seen = []
    fake_github(monkeypatch, seen)
    core.github_contract_files("https://github.com/o/r", "main", "data_products", token="t0k")
    assert all(headers["Authorization"] == "Bearer t0k" for headers in seen)


@pytest.mark.parametrize("url", ["http://github.com/o/r", "https://github.com/only-owner"])
def test_github_rejects_bad_urls(url):
    with pytest.raises(ValueError):
        core.github_contract_files(url, "main", "data_products")


def test_azure_devops_url_validation_and_optional_token():
    with pytest.raises(ValueError):
        core.azure_devops_contract_files("https://github.com/o/r", "main", "data_products")


def test_http_errors_hint_at_private_repositories(monkeypatch):
    def deny(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(core.urllib.request, "urlopen", deny)
    with pytest.raises(CatalogRunError, match="HTTP 404.*KEY_VAULT_URL"):
        core.request_bytes("https://api.github.com/x", {})


# --- generated notebook ------------------------------------------------------

def test_notebook_embeds_current_core():
    import importlib.util

    spec = importlib.util.spec_from_file_location("sync_notebook", REPO_ROOT / "scripts" / "sync_notebook.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.sync(check=True) == 0
