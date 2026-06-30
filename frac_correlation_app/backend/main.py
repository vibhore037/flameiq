"""
main.py
=======
FastAPI backend for the Frac Prototype correlation viewer.

Endpoints
---------
GET /api/health        -> {"status": "ok"}
GET /api/meta          -> file info + cache status (fast, no compute)
GET /api/correlation   -> Pearson correlation payload (labels + matrix)
                          query: ?force=true to bypass the mtime cache
GET /api/drivers       -> flare-driver feature-importance ranking + VIF
                          query: ?force=true to bypass the mtime cache
GET /api/anomaly       -> hybrid early-warning score series + status + back-test
                          query: ?force=true to bypass the mtime cache

Run (from the backend/ folder):
    uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

import data_service
import feature_importance
import anomaly_service
import operations_service

app = FastAPI(
    title="Frac Prototype Correlation API",
    description="Pearson correlation across DHT fractionator historian tags.",
    version="1.0.0",
)

# Allow the Vite dev server (and common localhost ports) to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/meta")
def meta() -> dict:
    return data_service.get_meta()


# Defined with `def` (not `async def`) so FastAPI runs the slow Excel read
# in a worker thread and never blocks the event loop.
@app.get("/api/correlation")
def correlation(force: bool = Query(False, description="Recompute, ignoring cache")) -> dict:
    try:
        return data_service.get_correlation(force=force)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:  # surface read/compute errors cleanly to the UI
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


# `def` (not `async def`) so the heavy compute (Excel read + RandomForest)
# runs in a worker thread and never blocks the event loop.
@app.get("/api/drivers")
def drivers(force: bool = Query(False, description="Recompute, ignoring cache")) -> dict:
    try:
        return feature_importance.get_drivers(force=force)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/anomaly")
def anomaly(
    force: bool = Query(False, description="Recompute, ignoring cache"),
    cached_only: bool = Query(False, description="Return cached result only; never train on this call"),
) -> dict:
    try:
        return anomaly_service.get_anomaly(force=force, cached_only=cached_only)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/risk_now")
def risk_now(force: bool = Query(False, description="Re-score latest, ignoring cache")) -> dict:
    """Fast current-risk reading (scores the latest data against the trained model)."""
    try:
        return anomaly_service.get_risk_now(force=force)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/operations")
def operations(force: bool = Query(False, description="Recompute, ignoring cache")) -> dict:
    try:
        return operations_service.get_operations(force=force)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")
