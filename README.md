# EXPLOR Data Catalog

EXPLOR displays one catalog entry for each Open Data Contract Standard YAML file in
`data_products/`. The app does not embed product metadata; it reads the latest published
snapshot from a Lakehouse table that the Fabric notebook refreshes.

## Refresh flow

1. Domains add or update contracts in `data_products/` through a pull request to `main`.
2. The Fabric notebook item under `fabric/EXPLOR Catalog Refresh.Notebook/` reads the
   configured GitHub or Azure DevOps branch, archives that run's raw YAMLs under
   `Files/data_products/YYYYMMDD/<commit-sha>/`, validates them, and overwrites the Delta
   table `catalog_products` in its default Lakehouse.
3. Run the notebook once to seed the Lakehouse, then configure its daily schedule in Fabric.
   EXPLOR reads the table when opened and checks for updates every five minutes.
4. The Lakehouse SQL analytics endpoint exposes the table read-only as `dbo.catalog_products`.
   The Rayfin app reads it through the `catalog` connector (`fabric-sqlanalytics`, app
   identity); it does not start or need permission to run the notebook.

The notebook configuration at the top of `notebook-content.py` is per deployment. Store the
repository read token in the configured Azure Key Vault under the secret named by
`SOURCE_TOKEN_SECRET_NAME`. The notebook installs pinned PyYAML at the start of each Spark
session. For GitHub, use a fine-grained token with repository contents read access; for Azure
DevOps, use a token with Code Read access. No repository credential belongs in this repository
or the browser.

Connect Fabric Git integration to the repository's `main` branch and the `fabric/` folder,
then sync. Fabric creates the notebook from the checked-in item definition. Create or select
a Lakehouse and attach it as the notebook's default Lakehouse. Enable the workspace identity
and grant it **Key Vault Secrets User** on the vault (plus the repository read token's required
permissions). Configure a daily run in the notebook's Fabric **Schedule** settings; schedules
and Key Vault permissions are workspace settings and aren't stored in Git.

The notebook uses `%pip` for the pinned PyYAML dependency at session startup. Fabric disables
inline package installation in pipeline runs by default; if the notebook is later run from a
pipeline, enable `_inlineInstallationEnabled` for that notebook activity.

## App

The Rayfin app lives in `apps/explor-catalog/`, deliberately outside `fabric/` so that Fabric
Git sync does not manage or delete its source. The Rayfin CLI reads `rayfin/rayfin.yml`
(not a `rayfin.yml` in the project root).

```powershell
cd apps/explor-catalog
npm install
npm --prefix frontend install
npx rayfin up
```

The app uses the existing Fabric sign-in and never receives the repository token. A merged
contract appears after the next scheduled notebook run.

To point the app at another Lakehouse, re-run `npx rayfin connector add --type
fabric-sqlanalytics --workspace-id <id> --item-id <lakehouse-id> --name catalog --operations
read`, then `npx rayfin up`.