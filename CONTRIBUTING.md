# Contributing

Thanks for helping to improve EXPLOR! Issues and pull requests are welcome.

## Project layout

| Path | Purpose |
| --- | --- |
| `src/explor_catalog/core.py` | Contract mapping, import report, GitHub/Azure DevOps access (tested, pure Python) |
| `tests/` | Unit tests for the core |
| | `fabric/nb_explor_refresh.Notebook/` | Fabric notebook. The core is embedded between two marker comments |
| `fabric/pl_explor_refresh.DataPipeline/` | Fabric pipeline that runs the notebook (scheduling) |
| `setup/nb_setup.ipynb` | Setup notebook: creates Lakehouse, notebook and pipeline in a workspace through the Fabric REST API |
| `apps/explor-catalog/` | Rayfin app (Vite frontend and Lakehouse SQL connector) |
| `data_products/` | Example ODCS data contracts |

## Core and notebook

The notebook cannot import from this repository, so it carries a generated copy of `core.py`.
Edit `core.py`, never the generated block in the notebook, then run:

```bash
pip install -e ".[dev]"
python scripts/sync_notebook.py   # embed the core into the notebook
pytest
```

CI fails if the notebook is out of date (`python scripts/sync_notebook.py --check`).

## UI without Fabric

```bash
cd apps/explor-catalog/frontend
npm install
npm run dev:mock
```

The mock data comes from `data_products/` through the real mapping code
(`python scripts/generate_sample_rows.py` regenerates it).

## Pull requests

- Keep changes focused; add or update tests for behaviour changes in `core.py`.
- Contracts that fail to map should degrade to a warning in the import report where reasonable,
  not stop the whole run.
