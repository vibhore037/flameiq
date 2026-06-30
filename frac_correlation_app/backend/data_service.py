"""
data_service.py
===============
Loads the Honeywell/PHD historian workbook and computes the Pearson
correlation matrix across all numeric process tags.

It reuses the parent project's `config.py` (tag map / file path) and
`data_fetcher.py` (Excel read + tag renaming) so there is a single source
of truth for tag names and file location.

Results are cached and only recomputed when the underlying Excel file
changes (mtime or size) -- so once the 10-minute refresher re-saves the
workbook, the next API call transparently recomputes the correlation.
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# --- make the parent project importable (config.py + scripts/data_fetcher.py) ---
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_BACKEND_DIR, "..", ".."))
for p in (_PROJECT_ROOT, os.path.join(_PROJECT_ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import config  # noqa: E402
from historian_loader import fetch_historian_data  # noqa: E402

# Columns that are outcomes / flags, not process signals -- excluded from the
# correlation view by default so the matrix shows meaningful process relationships.
_EXCLUDE_FROM_CORR = {"flare_flag", "loss_rs_hr"}

# In-memory cache. Keyed by a (mtime, size) signature of the Excel file.
_lock = threading.Lock()
_cache: dict | None = None


def _file_signature(path: str) -> tuple[float, int]:
    st = os.stat(path)
    return (st.st_mtime, st.st_size)


def _compute(path: str) -> dict:
    """Read the workbook and build the Pearson correlation payload."""
    df = fetch_historian_data(file_path=path)

    # Keep only numeric process signals.
    num = df.select_dtypes("number").copy()
    drop = [c for c in num.columns if c in _EXCLUDE_FROM_CORR]
    num = num.drop(columns=drop, errors="ignore")

    # Drop columns that are entirely empty or constant (correlation undefined).
    constant = [c for c in num.columns if num[c].nunique(dropna=True) <= 1]
    num = num.drop(columns=constant, errors="ignore")

    corr = num.corr(method="pearson")
    labels = list(corr.columns)

    # JSON-safe matrix: NaN -> None
    matrix = [
        [None if pd.isna(v) else round(float(v), 4) for v in row]
        for row in corr.to_numpy()
    ]

    return {
        "method": "pearson",
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "source_file": os.path.basename(path),
        "source_path": path,
        "n_rows": int(len(df)),
        "n_variables": len(labels),
        "time_start": str(df.index.min()),
        "time_end": str(df.index.max()),
        "excluded": sorted(drop + constant),
        "labels": labels,
        "matrix": matrix,
    }


def get_correlation(force: bool = False) -> dict:
    """
    Return the cached correlation payload, recomputing if the Excel file
    changed since last computation (or if `force=True`).
    """
    global _cache
    path = config.HISTORIAN_EXCEL_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(f"Historian workbook not found: {path}")

    sig = _file_signature(path)
    with _lock:
        if force or _cache is None or _cache.get("_sig") != sig:
            payload = _compute(path)
            payload["_sig"] = sig
            _cache = payload
        return {k: v for k, v in _cache.items() if not k.startswith("_")}


def get_meta() -> dict:
    """Lightweight metadata without forcing a (slow) correlation compute."""
    path = config.HISTORIAN_EXCEL_PATH
    exists = os.path.exists(path)
    info = {
        "source_file": os.path.basename(path),
        "source_path": path,
        "exists": exists,
        "cached": _cache is not None,
    }
    if exists:
        st = os.stat(path)
        info["file_size_mb"] = round(st.st_size / 1e6, 2)
        info["file_modified"] = datetime.fromtimestamp(
            st.st_mtime, timezone.utc
        ).isoformat()
    if _cache is not None:
        info["computed_at"] = _cache.get("computed_at")
        info["n_rows"] = _cache.get("n_rows")
        info["n_variables"] = _cache.get("n_variables")
    return info


if __name__ == "__main__":
    # Standalone sanity check: compute once and print a short summary.
    import time

    t0 = time.time()
    out = get_correlation()
    print(f"computed in {time.time() - t0:.1f}s")
    print(f"variables ({out['n_variables']}): {out['labels']}")
    print(f"rows: {out['n_rows']}  range: {out['time_start']} -> {out['time_end']}")
    print(f"excluded: {out['excluded']}")
