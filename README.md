# EXPLOR Data Catalog

[![CI](https://github.com/CarlosJuan93/explor-data-catalog/actions/workflows/ci.yml/badge.svg)](https://github.com/CarlosJuan93/explor-data-catalog/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A lightweight, **Git-native data catalog for Microsoft Fabric**. Domains describe their data
products as [Open Data Contract Standard](https://bitol-io.github.io/open-data-contract-standard/)
(ODCS) YAML files in a Git repository; EXPLOR publishes them as a searchable catalog with
schemas, ownership, service levels and access guidance.

![EXPLOR catalog](docs/screenshot.png)

**Good fit:** teams on Fabric that manage data contracts in Git and want a simple, read-only
catalog on top. **Not a replacement** for Microsoft Purview or OpenMetadata: there is no lineage,
data quality monitoring or access-request workflow.

## How it works

```mermaid
flowchart LR
    A[ODCS YAML files<br/>GitHub or Azure DevOps] -->|daily, notebook| B[Fabric notebook<br/>map + validate]
    B -->|Delta tables| C[(Lakehouse<br/>catalog_products<br/>catalog_import_report)]
    C -->|SQL analytics endpoint<br/>read-only connector| D[EXPLOR app<br/>Rayfin on Fabric]
```

1. Contracts are changed through pull requests in `data_products/` (or any folder you configure).
2. The notebook `nb_explor_refresh` (started by the pipeline `pl_explor_refresh`, which you can
   schedule) reads the branch, archives the raw YAML
   files under `Files/data_products/<date>/<commit>/` and writes two Delta tables.
3. The app reads the tables through the Rayfin `fabric-sqlanalytics` connector (read-only, app
   identity). It never starts the notebook and never sees a repository token.

## Quick start

**Requirements:**

- A Fabric workspace on a Fabric capacity (a trial capacity works) and the workspace role
  **Admin** or **Member** (Contributor is enough for the manual steps).
- These **tenant settings** in the Fabric admin portal (*Admin portal → Tenant settings*), enabled
  for you or a security group you belong to. If you are not a tenant admin, ask one:

  | Tenant setting | Why |
  | --- | --- |
  | **Users can create Fabric items** | Creates the Lakehouse, notebook, pipeline and the GraphQL API of the app. Can also be controlled per capacity. |
  | **Fabric Apps (preview)** | Lets `rayfin up` create the App item. Without it the app deployment fails. |

  Not needed: service principal settings (everything runs as your user) and the Functions and
  Storage services of Rayfin (switched off in this app).
- A repository with ODCS contracts (the examples in `data_products/` work out of the box).
- For a private contract repository: an Azure Key Vault with a read-only token (see below).
- For the app deployment (step 2): Git and Node.js 20, 22 or 24 (not 26) on your computer.

Tenant settings can take up to about 15 minutes to apply after a change.

**Order matters:** first create the tables (step 1), then deploy the app (step 2). The app deploy
reads the table definitions from the Lakehouse SQL analytics endpoint.

### Fastest start: setup notebook

No fork and no Git integration needed. You need to be Admin or Member of the workspace.

1. Download the setup notebook
   [`nb_setup.ipynb`](https://raw.githubusercontent.com/CarlosJuan93/explor-data-catalog/main/setup/nb_setup.ipynb)
   (right-click, *Save link as*; it is also in this repository under `setup/`).
2. In an empty Fabric workspace choose **Import → Notebook → From this computer** and select the
   file. Do not attach a Lakehouse.
3. Open the notebook and adjust the **Configuration** cell: `SOURCE_REPOSITORY_URL`, `SOURCE_BRANCH`
   and `SOURCE_PATH` point to your contracts. For a private repository also set `KEY_VAULT_URL` and
   `SOURCE_TOKEN_SECRET_NAME` (see the table below). The defaults load the example contracts.
4. Choose **Run all**. It creates the Lakehouse `lh_explor`, the notebook `nb_explor_refresh` and
   the pipeline `pl_explor_refresh`, runs the pipeline once and prints the commands for the app.
5. Run those commands on your computer (step 2 below) and add a **Schedule** to the pipeline.

The notebook downloads the EXPLOR files anonymously, so `INSTALL_REPOSITORY` must be a public
repository (this one or a public fork). It can be run again safely: existing items are updated,
not duplicated. Prefer to manage everything in Git? Follow the manual steps instead.

### 1. Notebook and pipeline (Fabric, manual)

1. Create a Lakehouse and connect the workspace to this repository with Fabric Git integration
   (branch `main`, folder `fabric/`), then **Update all**. Attach the Lakehouse as the notebook's
   default Lakehouse.
2. Open the first cell of the notebook, **Configuration**, and set `SOURCE_REPOSITORY_URL`,
   `SOURCE_BRANCH` and `SOURCE_PATH`.
3. Run the pipeline `pl_explor_refresh` once (or the notebook). It prints a line per contract that is
   not clean; afterwards the Lakehouse contains `catalog_products` and `catalog_import_report`.
   Wait a few minutes until the SQL analytics endpoint shows both tables, for example
   `SELECT TOP 1 * FROM dbo.catalog_import_report`.
4. Add a daily run under the **Schedule** of the pipeline `pl_explor_refresh` (it runs the notebook).

The notebook does not install packages: PyYAML is part of the Fabric runtime, and `%pip` is
disabled in pipeline runs.

| Repository | Configuration |
| --- | --- |
| Public | Set `KEY_VAULT_URL = ""`. No token, no Key Vault. |
| Private | Store a read-only token in Azure Key Vault and set `KEY_VAULT_URL` and `SOURCE_TOKEN_SECRET_NAME`. The identity that runs the notebook needs the role **Key Vault Secrets User** on the vault. GitHub: fine-grained token with *Contents: read*. Azure DevOps: *Code (Read)*. |

These two values are only used to read your contracts, never to install EXPLOR.

### 2. App

```bash
git clone https://github.com/CarlosJuan93/explor-data-catalog
cd explor-data-catalog/apps/explor-catalog
npm run setup            # asks for workspace ID and Lakehouse ID, registers the connector
npx rayfin up            # signs in, builds and deploys
```

On Windows PowerShell, use `npx.cmd` if script execution is disabled. The IDs are the GUIDs in the
workspace URL (`/groups/<id>`) and the Lakehouse URL (`/lakehouses/<id>`); the setup notebook
prints the complete command. Options: `--workspace-id <guid> --lakehouse-id <guid> --deploy
--dry-run --skip-install`. The setup creates `rayfin/rayfin.yml` from `rayfin/rayfin.example.yml`.
The Rayfin CLI reads that file, not a `rayfin.yml` in the project root. It is git-ignored because it
contains your IDs.

Check the output of `rayfin up`: a line like `Connector "catalog" apply failed` means the tables
were not visible yet. Wait a few minutes and run `npx rayfin up connector apply --name catalog`.
Without it the app shows *No schema document exists for this artifact*.

**Troubleshooting**

| Message | Cause and fix |
| --- | --- |
| `The API for GraphQL item "..._gql" already exists for this app` | A previous app item left a hidden GraphQL item. Delete the *App* item in the workspace, also from the workspace recycle bin, delete `rayfin/.deployments.json` and run `npx rayfin up` again. |
| `No schema document exists for this artifact` | The connector was not applied, see above. |
| `InternalError ... during function execution` | Outdated app from an old Git sync. Delete the app item and deploy again with `npx rayfin up`. |

## Data contracts and the import report

EXPLOR accepts ODCS v3 contracts liberally. A contract is shown if it is a YAML mapping that looks
like a data contract; missing optional sections only produce **warnings**:

- ODCS 3.0 (`team: {name, members}`) and 3.1 (`team: [...]`) team layouts, string or object
  `description`, nested properties, servers as list or map.
- No `id` falls back to the file path; classifications are normalised (`Confidential` → `restricted`).
- Files that are not data contracts are **skipped**; invalid YAML or duplicate ids are **errors**.
  Only the affected file is left out, the rest of the catalog is still published.

Every run writes one row per file to `catalog_import_report`. The app shows a notice with the files
that have warnings or errors. If *no* file is usable, or in `STRICT` mode on any error, the run stops
and the previously published catalog stays untouched.

Conventions can be changed in the notebook configuration through `MAPPING_OPTIONS`, for example
`{"owner_roles": ("owner", "product lead"), "classification_aliases": {"vertraulich": "restricted"}}`.
This is a structural check, not a validation against the full ODCS JSON schema.

## Development

```bash
pip install -e ".[dev]" && pytest              # core logic
python scripts/sync_notebook.py                # embed core.py into the notebook
cd apps/explor-catalog/frontend && npm install && npm run dev:mock   # UI with sample data
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Good to know

- **Access:** the connector runs as the app owner, so every signed-in user who can open the app
  sees the whole catalog. Access roles in the contracts describe intent; enforce permissions in
  your data platform.
- **The app is not part of Git sync.** `fabric/` only contains the Lakehouse, notebook and pipeline.
  The app is deployed with `npx rayfin up` from `apps/explor-catalog`; Git sync neither creates nor
  updates it. In the Fabric **Source control** panel do not commit the *App* item: it only holds
  generated build output, and syncing it back later restores an outdated app.
- **Rayfin** is a young product (CLI 2.x); this project pins version 2.1.0.
- Only GitHub and Azure DevOps are supported as contract sources.

## License

[MIT](LICENSE)
