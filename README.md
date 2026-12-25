# EXPLOR Data Catalog

EXPLOR displays one catalog entry for each Open Data Contract Standard YAML file in
`data_products/`. The Fabric app does not embed product metadata; it reads the latest
published snapshot produced by the Fabric notebook.

## Refresh flow

1. Domains add or update contracts in `data_products/` through a pull request to `main`.
2. The Fabric notebook in `fabric/data_catalog.AppBackend/notebooks/catalog_refresh.py`
   reads the configured GitHub or Azure DevOps branch, validates the contracts, and writes
   `Files/explor/catalog.json` to its attached Lakehouse.
3. Configure the notebook's native Fabric schedule for one daily run. The app's **Refresh
   now** button starts an on-demand notebook run and shows its status.
4. EXPLOR reads the latest snapshot through a Rayfin Function and the Fabric app identity.

The notebook configuration at the top of the source file is per deployment. Store the
repository read token in Azure Key Vault as `EXPLOR_SOURCE_TOKEN`, set `KEY_VAULT_URL`, and
attach an environment containing the packages in `notebooks/requirements.txt`. For GitHub,
use a fine-grained token with repository contents read access; for Azure DevOps, use a token
with Code Read access. No repository credential belongs in this repository or the browser.

Create a Fabric notebook from `notebooks/catalog_refresh.py` (use its contents as the
notebook's Python cell), attach the target Lakehouse as its default Lakehouse, configure
its Key Vault access, and create a daily schedule in the notebook's Fabric **Schedule**
settings. The scheduled-run identity must be able to read the Key Vault secret and
repository. The Fabric app identity must be able to execute the notebook and read the
Lakehouse file.

After deploying the Rayfin Functions, set these app secrets with `npx rayfin secret set`:

- `CATALOG_WORKSPACE_ID`
- `CATALOG_NOTEBOOK_ID`
- `CATALOG_FILE_URL` — the OneLake URL of `Files/explor/catalog.json`

The app uses the existing Fabric sign-in and never receives the repository token. A merged
contract appears after the next scheduled or manual notebook run; already-open pages check
for a newer snapshot every five minutes.

From `fabric/data_catalog.AppBackend`, install the project dependencies and run
`npx rayfin up` to build and deploy the app. The Fabric notebook, its schedule, the Key Vault
secret, and the three app secrets above must be configured in the target workspace before
refresh can succeed.