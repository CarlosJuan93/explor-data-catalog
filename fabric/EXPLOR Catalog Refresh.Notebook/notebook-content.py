# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "487dc71b-8083-472b-8d7a-d0627102939a",
# META       "default_lakehouse_name": "lh_explor",
# META       "default_lakehouse_workspace_id": "687ad1a0-dbd2-4c9c-ba7c-875fa92b04ae",
# META       "known_lakehouses": [
# META         {
# META           "id": "487dc71b-8083-472b-8d7a-d0627102939a"
# META         }
# META       ]
# META     }
# META   }
# META }

# CELL ********************

%pip install pyyaml==6.0.2

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import base64
import json
import posixpath
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import yaml


SOURCE_PROVIDER = "github"
SOURCE_REPOSITORY_URL = "https://github.com/CarlosJuan93/fabric-demo"
SOURCE_BRANCH = "main"
SOURCE_PATH = "data_products"
SOURCE_TOKEN_SECRET_NAME = "EXPLOR_SOURCE_TOKEN"
KEY_VAULT_URL = "https://kv-explor.vault.azure.net/"
GITHUB_API_URL = "https://api.github.com"
DESTINATION_PATH = "Files/explor/catalog.json"
MAX_CONTRACTS = 500


def request_bytes(url, headers):
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Repository request failed with HTTP {error.code}.") from error


def request_json(url, headers):
    body, _ = request_bytes(url, headers)
    return json.loads(body.decode("utf-8"))


def yaml_paths(paths, configured_path):
    prefix = configured_path.strip("/")
    return sorted(
        path
        for path in paths
        if path.startswith(prefix + "/")
        and path.lower().endswith((".yml", ".yaml"))
    )


def github_contract_files(token):
    parsed = urllib.parse.urlparse(SOURCE_REPOSITORY_URL)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("SOURCE_REPOSITORY_URL must be an HTTPS Git repository URL.")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise ValueError("SOURCE_REPOSITORY_URL must identify a GitHub owner and repository.")
    owner, repository = parts[0], parts[1].removesuffix(".git")
    api = GITHUB_API_URL.rstrip("/")
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    encoded_branch = urllib.parse.quote(SOURCE_BRANCH, safe="")
    commit = request_json(
        f"{api}/repos/{owner}/{repository}/commits/{encoded_branch}",
        headers,
    )
    revision = commit["sha"]
    tree = request_json(
        f"{api}/repos/{owner}/{repository}/git/trees/{revision}?recursive=1",
        headers,
    )
    if tree.get("truncated"):
        raise RuntimeError("The GitHub repository tree was truncated; narrow SOURCE_PATH.")

    entries = {
        item["path"]: item["sha"]
        for item in tree.get("tree", [])
        if item.get("type") == "blob"
    }
    paths = yaml_paths(entries, SOURCE_PATH)
    files = []
    for path in paths:
        blob = request_json(f"{api}/repos/{owner}/{repository}/git/blobs/{entries[path]}", headers)
        if blob.get("encoding") != "base64":
            raise RuntimeError(f"GitHub returned an unsupported encoding for {path}.")
        content = base64.b64decode(blob["content"]).decode("utf-8")
        files.append({"path": path, "content": content})
    return f"{owner}/{repository}", revision, files


def azure_devops_contract_files(token):
    parsed = urllib.parse.urlparse(SOURCE_REPOSITORY_URL)
    parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    if parsed.hostname != "dev.azure.com" or "_git" not in parts:
        raise ValueError("SOURCE_REPOSITORY_URL must use https://dev.azure.com/{org}/{project}/_git/{repo}.")

    git_index = parts.index("_git")
    if git_index < 2 or len(parts) <= git_index + 1:
        raise ValueError("SOURCE_REPOSITORY_URL must identify an Azure DevOps organization, project, and repository.")
    organization, project, repository = parts[0], parts[1], parts[git_index + 1]
    repo_api = (
        "https://dev.azure.com/"
        f"{urllib.parse.quote(organization, safe='')}/"
        f"{urllib.parse.quote(project, safe='')}/_apis/git/repositories/"
        f"{urllib.parse.quote(repository, safe='')}"
    )
    headers = {
        "Authorization": "Basic " + base64.b64encode(f":{token}".encode("utf-8")).decode("ascii"),
        "Accept": "application/json",
    }
    refs_query = urllib.parse.urlencode(
        {"filter": f"heads/{SOURCE_BRANCH}", "api-version": "7.1"}
    )
    refs = request_json(f"{repo_api}/refs?{refs_query}", headers).get("value", [])
    target_ref = f"refs/heads/{SOURCE_BRANCH}"
    matching_refs = [ref for ref in refs if ref.get("name") == target_ref]
    if len(matching_refs) != 1:
        raise RuntimeError(f"Azure DevOps branch {SOURCE_BRANCH!r} was not found uniquely.")
    revision = matching_refs[0]["objectId"]

    items_query = urllib.parse.urlencode(
        {
            "scopePath": "/" + SOURCE_PATH.strip("/"),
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
        SOURCE_PATH,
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
            item = json.loads(body.decode("utf-8"))
            content = item.get("content")
            if not isinstance(content, str):
                raise RuntimeError(f"Azure DevOps returned no file content for {path}.")
        else:
            content = body.decode("utf-8")
        files.append({"path": path, "content": content})
    return f"{organization}/{project}/{repository}", revision, files


def mapped_product(contract, source_path):
    if not isinstance(contract, dict) or contract.get("kind") != "DataContract":
        raise ValueError(f"{source_path}: expected an ODCS DataContract document.")
    if not isinstance(contract.get("id"), str) or not contract["id"].strip():
        raise ValueError(f"{source_path}: contract id is required.")
    schema = contract.get("schema")
    if not isinstance(schema, list) or not schema:
        raise ValueError(f"{source_path}: schema must contain at least one table.")

    servers = contract.get("servers") or []
    server = servers[0] if servers else {}
    members = (contract.get("team") or {}).get("members") or []
    owner = next((member for member in members if member.get("role", "").lower() == "owner"), {})
    steward = next(
        (member for member in members if member.get("role", "").lower() == "data steward"),
        {},
    )
    description = contract.get("description") or {}
    tables = []
    for table in schema:
        properties = table.get("properties") or []
        fields = []
        for field in properties:
            values = [
                value.get("value") if isinstance(value, dict) else value
                for value in (field.get("enum") or [])
            ]
            relationships = field.get("relationships") or []
            fields.append(
                {
                    "name": field.get("name", ""),
                    "physicalName": field.get("physicalName", ""),
                    "logicalType": field.get("logicalType", "unknown"),
                    "physicalType": field.get("physicalType", "unknown"),
                    "classification": (field.get("classification") or "unclassified").lower(),
                    "required": field.get("required") is True,
                    "primaryKey": field.get("primaryKey") is True
                    or field.get("primaryKeyPosition") is not None,
                    "description": field.get("description", ""),
                    "relationship": next(
                        (
                            relationship["to"]
                            for relationship in relationships
                            if isinstance(relationship.get("to"), str)
                        ),
                        "",
                    ),
                    "values": values,
                    "examples": field.get("examples") or [],
                }
            )
        tables.append(
            {
                "name": table.get("name") or table.get("physicalName", ""),
                "description": table.get("description", ""),
                "granularity": table.get("dataGranularityDescription", ""),
                "fields": fields,
            }
        )

    slas = [
        {
            "label": sla.get("property", "Service level"),
            "value": " ".join(
                str(part) for part in (sla.get("value"), sla.get("unit")) if part is not None
            ),
            "field": sla.get("element", ""),
        }
        for sla in (contract.get("slaProperties") or [])
    ]
    roles = [
        {
            "name": role.get("role", "Unspecified role"),
            "access": (role.get("access") or "read").lower(),
            "description": role.get("description", ""),
            "approvers": " → ".join(
                str(approver)
                for approver in (
                    role.get("firstLevelApprovers"),
                    role.get("secondLevelApprovers"),
                )
                if approver
            ),
        }
        for role in (contract.get("roles") or [])
    ]
    api_version = str(contract.get("apiVersion", ""))
    return {
        "id": contract["id"],
        "contractId": contract["id"],
        "odcsVersion": api_version.removeprefix("v"),
        "name": contract.get("dataProduct") or contract.get("name") or contract["id"],
        "tableName": tables[0]["name"],
        "domain": contract.get("domain") or "Other",
        "category": contract.get("domain") or "Other",
        "version": contract.get("version") or "Unversioned",
        "status": contract.get("status") or "active",
        "purpose": description.get("purpose") or tables[0]["description"],
        "usage": description.get("usage", ""),
        "limitations": description.get("limitations", ""),
        "ownerTeam": (contract.get("team") or {}).get("name") or "Unspecified team",
        "owner": owner.get("name") or owner.get("username") or "Not specified",
        "ownerEmail": owner.get("username", ""),
        "steward": steward.get("name") or steward.get("username") or "Not specified",
        "platform": server.get("type") or server.get("server") or "Not specified",
        "location": ".".join(
            value for value in (server.get("database"), server.get("schema")) if value
        )
        or server.get("host", "Not specified"),
        "server": server.get("server", ""),
        "tables": tables,
        "slas": slas,
        "roles": roles,
    }


def build_snapshot(provider, repository, revision, files):
    if not files:
        raise RuntimeError(f"No YAML contracts were found under {SOURCE_PATH!r}.")
    if len(files) > MAX_CONTRACTS:
        raise RuntimeError(f"Found more than {MAX_CONTRACTS} contracts; narrow SOURCE_PATH.")

    products = []
    contract_ids = set()
    for item in files:
        contract = yaml.safe_load(item["content"])
        product = mapped_product(contract, item["path"])
        if product["contractId"] in contract_ids:
            raise ValueError(f"{item['path']}: duplicate contract id {product['contractId']!r}.")
        contract_ids.add(product["contractId"])
        products.append(product)

    products.sort(key=lambda product: product["name"].casefold())
    return {
        "source": {
            "provider": provider,
            "repository": repository,
            "branch": SOURCE_BRANCH,
            "revision": revision,
        },
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "products": products,
    }


def publish_contract_files(files, revision):
    archive_date = datetime.now(timezone.utc).strftime("%Y%m%d")
    destination_root = posixpath.join("Files/data_products", archive_date, revision)
    if notebookutils.fs.exists(destination_root):
        notebookutils.fs.rm(destination_root, True)

    source_prefix = SOURCE_PATH.strip("/") + "/"
    for item in files:
        source_path = item["path"]
        if not source_path.startswith(source_prefix):
            raise ValueError(f"Unexpected contract path {source_path!r}.")
        relative_path = source_path[len(source_prefix):]
        path_parts = relative_path.split("/")
        if not relative_path or any(part in ("", ".", "..") for part in path_parts):
            raise ValueError(f"Unsupported contract path {source_path!r}.")

        destination_path = posixpath.join(destination_root, *path_parts)
        notebookutils.fs.mkdirs(posixpath.dirname(destination_path))
        notebookutils.fs.put(destination_path, item["content"], True)


if SOURCE_PROVIDER not in ("github", "azure-devops"):
    raise ValueError("SOURCE_PROVIDER must be 'github' or 'azure-devops'.")
if not KEY_VAULT_URL:
    raise ValueError("Set KEY_VAULT_URL to the Key Vault holding the repository read token.")
path_parts = SOURCE_PATH.strip("/").split("/")
if not path_parts or any(part in ("", ".", "..") for part in path_parts):
    raise ValueError("SOURCE_PATH contains unsupported characters.")

repository_token = notebookutils.credentials.getSecret(KEY_VAULT_URL, SOURCE_TOKEN_SECRET_NAME)
if not repository_token:
    raise ValueError(f"Key Vault secret {SOURCE_TOKEN_SECRET_NAME!r} is empty.")

if SOURCE_PROVIDER == "github":
    repository_name, commit_sha, contract_files = github_contract_files(repository_token)
else:
    repository_name, commit_sha, contract_files = azure_devops_contract_files(repository_token)

publish_contract_files(contract_files, commit_sha)
snapshot = build_snapshot(SOURCE_PROVIDER, repository_name, commit_sha, contract_files)

# Publish the snapshot as a Delta table in the default Lakehouse. The Lakehouse
# SQL analytics endpoint exposes it read-only as dbo.catalog_products, which is
# what the Rayfin fabric-sqlanalytics connector queries.
from pyspark.sql.types import StringType, StructField, StructType

CATALOG_TABLE = "catalog_products"
catalog_schema = StructType([
    StructField(name, StringType(), True)
    for name in (
        "id", "name", "domain", "status", "owner", "product_json",
        "source_provider", "repository", "branch", "revision", "generated_at",
    )
])
generated_at = datetime.now(timezone.utc).isoformat()
catalog_rows = [
    (
        str(product["id"]),
        str(product.get("name") or ""),
        str(product.get("domain") or ""),
        str(product.get("status") or ""),
        str(product.get("owner") or ""),
        json.dumps(product, ensure_ascii=False),
        snapshot["source"]["provider"],
        snapshot["source"]["repository"],
        snapshot["source"]["branch"],
        snapshot["source"]["revision"],
        generated_at,
    )
    for product in snapshot["products"]
]
(
    spark.createDataFrame(catalog_rows, catalog_schema)
    .write.mode("overwrite")
    .option("overwriteSchema", "true")
    .format("delta")
    .saveAsTable(CATALOG_TABLE)
)

print(
    f"Stored {len(contract_files)} contract files and published "
    f"{len(snapshot['products'])} data products from {SOURCE_PROVIDER} "
    f"{SOURCE_BRANCH} at {commit_sha[:12]} to table {CATALOG_TABLE}."
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
