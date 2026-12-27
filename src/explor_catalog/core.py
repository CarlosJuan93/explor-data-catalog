"""Turn Open Data Contract Standard (ODCS) YAML files into catalog products.

Deliberately small and dependency-light (PyYAML only): the same file runs in the
Fabric notebook (embedded by ``scripts/sync_notebook.py``) and in the unit tests.

Design rules:
* One bad contract never breaks the whole catalog. Every file gets a report entry
  (ok / warning / skipped / error) and only unusable files are left out.
* Be liberal in what is accepted: ODCS v3.0 and v3.1 team layouts, string or object
  descriptions, nested properties, missing optional sections.
* Mapping conventions (owner role names, classification aliases) are configurable
  through ``MappingConfig``.
"""

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

import yaml

STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_SKIPPED = "skipped"
STATUS_ERROR = "error"

PRODUCT_COLUMNS = (
    "id", "name", "domain", "status", "owner", "product_json",
    "source_provider", "repository", "branch", "revision", "generated_at",
)
REPORT_COLUMNS = ("path", "status", "message", "revision", "run_at")


class CatalogRunError(RuntimeError):
    """The run cannot produce a usable catalog (nothing is published)."""


class ContractSkipped(Exception):
    """The YAML file is not a data contract and is ignored."""


class ContractError(Exception):
    """The data contract cannot be used and is left out of the catalog."""


@dataclass(frozen=True)
class MappingConfig:
    owner_roles: tuple = ("owner", "data product owner", "product owner")
    steward_roles: tuple = ("data steward", "steward")
    # Normalised classification -> classification shown in the catalog.
    classification_aliases: dict = field(
        default_factory=lambda: {
            "confidential": "restricted",
            "secret": "restricted",
            "sensitive": "restricted",
            "pii": "restricted",
        }
    )
    max_contracts: int = 500


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _text(value, default=""):
    if value is None or isinstance(value, (dict, list)):
        return default
    text = str(value).strip()
    return text or default


def _as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _dicts(value):
    return [item for item in _as_list(value) if isinstance(item, dict)]


def normalize_classification(value, config):
    text = re.sub(r"[^a-z0-9]+", "-", _text(value).lower()).strip("-")
    if not text:
        return "unclassified"
    return config.classification_aliases.get(text, text)


def _team(contract):
    """Return (team name, members) for the ODCS v3.0 object and v3.1 list layouts."""
    team = contract.get("team")
    if isinstance(team, list):
        return "", _dicts(team)
    if isinstance(team, dict):
        return _text(team.get("name")), _dicts(team.get("members"))
    return "", []


def _member_with_role(members, roles):
    wanted = {role.lower() for role in roles}
    return next((m for m in members if _text(m.get("role")).lower() in wanted), {})


def _member_name(member):
    return _text(member.get("name")) or _text(member.get("username")) or "Not specified"


def _member_email(member):
    email = _text(member.get("email"))
    if email:
        return email
    username = _text(member.get("username"))
    return username if "@" in username else ""


def _description(contract):
    description = contract.get("description")
    if isinstance(description, dict):
        return description
    if isinstance(description, str):
        return {"purpose": description}
    return {}


def _servers(contract):
    servers = contract.get("servers")
    if isinstance(servers, dict):
        servers = list(servers.values())
    return _dicts(servers)


def _map_fields(properties, config, prefix=""):
    """Map ODCS properties; nested objects/arrays are flattened as dotted names."""
    fields = []
    for prop in _dicts(properties):
        name = _text(prop.get("name"))
        full_name = f"{prefix}.{name}" if prefix and name else (name or prefix)
        values = [
            value.get("value") if isinstance(value, dict) else value
            for value in _as_list(prop.get("enum"))
        ]
        relationship = next(
            (
                rel["to"]
                for rel in _dicts(prop.get("relationships"))
                if isinstance(rel.get("to"), str)
            ),
            "",
        )
        position = prop.get("primaryKeyPosition")
        fields.append(
            {
                "name": full_name,
                "physicalName": _text(prop.get("physicalName")),
                "logicalType": _text(prop.get("logicalType"), "unknown"),
                "physicalType": _text(prop.get("physicalType"), "unknown"),
                "classification": normalize_classification(prop.get("classification"), config),
                "required": prop.get("required") is True,
                # ODCS uses primaryKeyPosition -1 for "not part of the key".
                "primaryKey": prop.get("primaryKey") is True
                or (isinstance(position, int) and position > 0),
                "description": _text(prop.get("description")),
                "relationship": relationship,
                "values": [str(value) for value in values if value is not None],
                "examples": [str(item) for item in _as_list(prop.get("examples"))],
            }
        )
        children = _dicts(prop.get("properties"))
        items = prop.get("items")
        if not children and isinstance(items, dict):
            children = _dicts(items.get("properties"))
        fields.extend(_map_fields(children, config, full_name))
    return fields


# ---------------------------------------------------------------------------
# Contract mapping
# ---------------------------------------------------------------------------

def map_contract(contract, source_path, config=None):
    """Map one parsed YAML document. Returns (product, warnings)."""
    config = config or MappingConfig()
    warnings = []

    if not isinstance(contract, dict):
        raise ContractSkipped("not a YAML mapping")
    kind = contract.get("kind")
    if kind is None:
        if not (contract.get("apiVersion") or contract.get("schema")):
            raise ContractSkipped("not a data contract (no kind, apiVersion or schema)")
        warnings.append("missing 'kind: DataContract'")
    elif kind != "DataContract":
        raise ContractSkipped(f"kind is {kind!r}, not 'DataContract'")

    contract_id = _text(contract.get("id"))
    if not contract_id:
        contract_id = f"file:{source_path}"
        warnings.append(f"missing 'id', using {contract_id!r}")

    tables = []
    schema = _dicts(contract.get("schema"))
    if not schema:
        warnings.append("no schema (tables) defined")
    for table in schema:
        tables.append(
            {
                "name": _text(table.get("name")) or _text(table.get("physicalName"), "unnamed"),
                "description": _text(table.get("description")),
                "granularity": _text(table.get("dataGranularityDescription")),
                "fields": _map_fields(table.get("properties"), config),
            }
        )

    team_name, members = _team(contract)
    owner = _member_with_role(members, config.owner_roles)
    steward = _member_with_role(members, config.steward_roles)
    if not owner:
        warnings.append("no team member with an owner role")

    server = next(iter(_servers(contract)), {})
    description = _description(contract)
    first_table = tables[0] if tables else {"name": "", "description": ""}

    slas = [
        {
            "label": _text(sla.get("property"), "Service level"),
            "value": " ".join(
                str(part) for part in (sla.get("value"), sla.get("unit")) if part is not None
            ),
            "field": _text(sla.get("element")),
        }
        for sla in _dicts(contract.get("slaProperties"))
    ]
    roles = [
        {
            "name": _text(role.get("role"), "Unspecified role"),
            "access": _text(role.get("access"), "read").lower(),
            "description": _text(role.get("description")),
            "approvers": " → ".join(
                _text(approver)
                for approver in (role.get("firstLevelApprovers"), role.get("secondLevelApprovers"))
                if _text(approver)
            ),
        }
        for role in _dicts(contract.get("roles"))
    ]

    domain = _text(contract.get("domain"), "Other")
    product = {
        "id": contract_id,
        "contractId": contract_id,
        "odcsVersion": _text(contract.get("apiVersion")).removeprefix("v"),
        "name": _text(contract.get("dataProduct")) or _text(contract.get("name")) or contract_id,
        "tableName": first_table["name"],
        "domain": domain,
        "category": domain,
        "version": _text(contract.get("version"), "Unversioned"),
        "status": _text(contract.get("status"), "active"),
        "purpose": _text(description.get("purpose")) or first_table["description"],
        "usage": _text(description.get("usage")),
        "limitations": _text(description.get("limitations")),
        "ownerTeam": team_name or "Unspecified team",
        "owner": _member_name(owner),
        "ownerEmail": _member_email(owner),
        "steward": _member_name(steward),
        "platform": _text(server.get("type")) or _text(server.get("server"), "Not specified"),
        "location": ".".join(
            value for value in (_text(server.get("database")), _text(server.get("schema"))) if value
        )
        or _text(server.get("host"), "Not specified"),
        "server": _text(server.get("server")),
        "tables": tables,
        "slas": slas,
        "roles": roles,
    }
    return product, warnings


def _report_entry(path, status, messages):
    return {"path": path, "status": status, "messages": list(messages)}


def process_files(files, config=None):
    """Map every file independently. Returns (products, report)."""
    config = config or MappingConfig()
    if len(files) > config.max_contracts:
        raise CatalogRunError(
            f"Found {len(files)} YAML files, more than the limit of {config.max_contracts}; "
            "narrow SOURCE_PATH."
        )

    products, report, seen_ids = [], [], {}
    for item in files:
        path = item["path"]
        try:
            product, warnings = map_contract(yaml.safe_load(item["content"]), path, config)
            if product["id"] in seen_ids:
                raise ContractError(
                    f"duplicate contract id {product['id']!r} (already used by {seen_ids[product['id']]})"
                )
            seen_ids[product["id"]] = path
            products.append(product)
            report.append(_report_entry(path, STATUS_WARNING if warnings else STATUS_OK, warnings))
        except ContractSkipped as skipped:
            report.append(_report_entry(path, STATUS_SKIPPED, [str(skipped)]))
        except yaml.YAMLError as error:
            first_lines = " ".join(str(error).splitlines()[:2])
            report.append(_report_entry(path, STATUS_ERROR, [f"invalid YAML: {first_lines}"]))
        except ContractError as error:
            report.append(_report_entry(path, STATUS_ERROR, [str(error)]))
        except Exception as error:  # noqa: BLE001 - isolate any unexpected mapping failure per file
            report.append(
                _report_entry(path, STATUS_ERROR, [f"unexpected {type(error).__name__}: {error}"])
            )

    products.sort(key=lambda product: product["name"].casefold())
    return products, report


def report_counts(report):
    counts = {STATUS_OK: 0, STATUS_WARNING: 0, STATUS_SKIPPED: 0, STATUS_ERROR: 0}
    for entry in report:
        counts[entry["status"]] += 1
    return counts


def format_report(report):
    """Human-readable lines for the notebook output (everything except clean files)."""
    return [
        f"[{entry['status']}] {entry['path']}: {'; '.join(entry['messages'])}"
        for entry in report
        if entry["status"] != STATUS_OK
    ]


def ensure_publishable(products, report, strict=False):
    """Raise CatalogRunError when the run must not overwrite the published catalog."""
    counts = report_counts(report)
    if not report:
        raise CatalogRunError("No YAML files were found; the published catalog was left unchanged.")
    if not products:
        details = "; ".join(format_report(report)[:5])
        raise CatalogRunError(
            f"None of the {len(report)} YAML files is a usable data contract; "
            f"the published catalog was left unchanged. {details}"
        )
    if strict and counts[STATUS_ERROR]:
        raise CatalogRunError(
            f"STRICT mode: {counts[STATUS_ERROR]} contract(s) have errors; "
            "the published catalog was left unchanged."
        )


def product_rows(products, source, generated_at):
    """Rows for the catalog_products table, ordered like PRODUCT_COLUMNS."""
    return [
        (
            product["id"],
            product["name"],
            product["domain"],
            product["status"],
            product["owner"],
            json.dumps(product, ensure_ascii=False),
            source["provider"],
            source["repository"],
            source["branch"],
            source["revision"],
            generated_at,
        )
        for product in products
    ]


def report_rows(report, revision, run_at):
    """Rows for the catalog_import_report table, ordered like REPORT_COLUMNS."""
    return [
        (entry["path"], entry["status"], "; ".join(entry["messages"]), revision, run_at)
        for entry in report
    ]


# ---------------------------------------------------------------------------
# Repository access (GitHub and Azure DevOps)
# ---------------------------------------------------------------------------

def request_bytes(url, headers, timeout=30):
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        hint = ""
        if error.code in (401, 403, 404):
            hint = " For a private repository configure KEY_VAULT_URL so a read token is used."
        raise CatalogRunError(f"Repository request failed with HTTP {error.code}.{hint}") from error


def request_json(url, headers):
    body, _ = request_bytes(url, headers)
    return json.loads(body.decode("utf-8"))


def yaml_paths(paths, configured_path):
    prefix = configured_path.strip("/")
    return sorted(
        path
        for path in paths
        if path.startswith(prefix + "/") and path.lower().endswith((".yml", ".yaml"))
    )


def github_contract_files(repository_url, branch, source_path, token="", api_url="https://api.github.com"):
    """Return (repository name, commit sha, files). The token is optional for public repositories."""
    parsed = urllib.parse.urlparse(repository_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("SOURCE_REPOSITORY_URL must be an HTTPS Git repository URL.")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise ValueError("SOURCE_REPOSITORY_URL must identify a GitHub owner and repository.")
    owner, repository = parts[0], parts[1].removesuffix(".git")
    api = api_url.rstrip("/")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    commit = request_json(
        f"{api}/repos/{owner}/{repository}/commits/{urllib.parse.quote(branch, safe='')}", headers
    )
    revision = commit["sha"]
    tree = request_json(f"{api}/repos/{owner}/{repository}/git/trees/{revision}?recursive=1", headers)
    if tree.get("truncated"):
        raise CatalogRunError("The GitHub repository tree was truncated; narrow SOURCE_PATH.")

    entries = {
        item["path"]: item["sha"] for item in tree.get("tree", []) if item.get("type") == "blob"
    }
    files = []
    for path in yaml_paths(entries, source_path):
        blob = request_json(f"{api}/repos/{owner}/{repository}/git/blobs/{entries[path]}", headers)
        if blob.get("encoding") != "base64":
            raise CatalogRunError(f"GitHub returned an unsupported encoding for {path}.")
        files.append({"path": path, "content": base64.b64decode(blob["content"]).decode("utf-8")})
    return f"{owner}/{repository}", revision, files


def azure_devops_contract_files(repository_url, branch, source_path, token=""):
    """Return (repository name, commit id, files). The token is optional for public projects."""
    parsed = urllib.parse.urlparse(repository_url)
    parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    if parsed.hostname != "dev.azure.com" or "_git" not in parts:
        raise ValueError("SOURCE_REPOSITORY_URL must use https://dev.azure.com/{org}/{project}/_git/{repo}.")
    git_index = parts.index("_git")
    if git_index < 2 or len(parts) <= git_index + 1:
        raise ValueError(
            "SOURCE_REPOSITORY_URL must identify an Azure DevOps organization, project, and repository."
        )
    organization, project, repository = parts[0], parts[1], parts[git_index + 1]
    repo_api = (
        "https://dev.azure.com/"
        f"{urllib.parse.quote(organization, safe='')}/"
        f"{urllib.parse.quote(project, safe='')}/_apis/git/repositories/"
        f"{urllib.parse.quote(repository, safe='')}"
    )
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Basic " + base64.b64encode(f":{token}".encode("utf-8")).decode("ascii")

    refs_query = urllib.parse.urlencode({"filter": f"heads/{branch}", "api-version": "7.1"})
    refs = request_json(f"{repo_api}/refs?{refs_query}", headers).get("value", [])
    matching = [ref for ref in refs if ref.get("name") == f"refs/heads/{branch}"]
    if len(matching) != 1:
        raise CatalogRunError(f"Azure DevOps branch {branch!r} was not found uniquely.")
    revision = matching[0]["objectId"]

    items_query = urllib.parse.urlencode(
        {
            "scopePath": "/" + source_path.strip("/"),
            "recursionLevel": "Full",
            "versionDescriptor.version": revision,
            "versionDescriptor.versionType": "commit",
            "includeContentMetadata": "true",
            "api-version": "7.1",
        }
    )
    result = request_json(f"{repo_api}/items?{items_query}", headers)
    items = result if isinstance(result, list) else result.get("value", [])
    paths = yaml_paths(
        [item.get("path", "").lstrip("/") for item in items if not item.get("isFolder")],
        source_path,
    )
    files = []
    for path in paths:
        item_query = urllib.parse.urlencode(
            {
                "path": "/" + path,
                "versionDescriptor.version": revision,
                "versionDescriptor.versionType": "commit",
                "includeContent": "true",
                "api-version": "7.1",
            }
        )
        body, content_type = request_bytes(f"{repo_api}/items?{item_query}", headers)
        if "json" in content_type.lower():
            content = json.loads(body.decode("utf-8")).get("content")
            if not isinstance(content, str):
                raise CatalogRunError(f"Azure DevOps returned no file content for {path}.")
        else:
            content = body.decode("utf-8")
        files.append({"path": path, "content": content})
    return f"{organization}/{project}/{repository}", revision, files
