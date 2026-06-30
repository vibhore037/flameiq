# Frac Prototype — Correlation Explorer

A small full-stack app that computes the **Pearson correlation** across the DHT
fractionator historian tags (from `Frac prototype.xlsm`) and shows them as a
neat interactive heatmap on `localhost`.

```
frac_correlation_app/
├── backend/        FastAPI service (reads the workbook, computes the matrix)
│   ├── main.py
│   ├── data_service.py
│   └── requirements.txt
└── frontend/       Vite + React UI (heatmap, strongest-pairs panel)
```

The backend reuses the parent project's `config.py` (tag map / file path) and
`scripts/data_fetcher.py`, so tag names and the Excel location stay defined in
one place. The correlation is cached and recomputed automatically whenever the
workbook's modified-time changes (i.e. after the 10-minute refresher re-saves
it).

## Run it

Two terminals.

**1. Backend** (port 8000):

```powershell
cd frac_correlation_app/backend
pip install -r requirements.txt        # first time only
python -m uvicorn main:app --reload --port 8000   # `python -m` avoids PATH issues
```

**2. Frontend** (port 5173):

```powershell
cd frac_correlation_app/frontend
npm install                            # first time only
npm run dev
```

Then open <http://localhost:5173>. The Vite dev server proxies `/api/*` to the
backend, so no CORS setup is needed.

## Endpoints

| Method | Path                        | Description                              |
| ------ | --------------------------- | ---------------------------------------- |
| GET    | `/api/health`               | liveness check                           |
| GET    | `/api/meta`                 | file info + cache status (fast)          |
| GET    | `/api/correlation`          | Pearson matrix (cached by file mtime)    |
| GET    | `/api/correlation?force=true` | force re-read + recompute              |

## Notes

- First `/api/correlation` call reads the full ~244k-row workbook (~40 s); later
  calls are instant until the file changes.
- Flags/outcome columns (`flare_flag`, `loss_rs_hr`) and any constant columns
  are excluded from the matrix so it shows meaningful process relationships.
