"""
feature_importance.py
======================
Ranks which UPSTREAM process inputs most influence the flare-side control
valve opening (``flare_cv_op`` = ``700pc3501.op``) -- i.e. what disturbances
force the fractionator overhead pressure up and drive flaring.

For each upstream driver vs the target it computes:
  - Pearson r          (linear association)
  - Spearman rho       (monotonic association; the valve->flow law is nonlinear)
  - Mutual information  (nonlinear / non-monotonic dependence)
  - Permutation importance from a gradient-boosted-tree model predicting the valve
  - A composite score (mean of each metric's normalized rank) used as the
    default "most influential first" ordering.

It also reports VIF (variance inflation factor) across the drivers to flag
multicollinearity, and a separate "proximate / control-loop" panel for the
overhead pressure and fuel-gas valve (which sit next to the target and are
not upstream disturbances).

Reuses the parent project's ``config.py`` (tag map / file path) and
``data_fetcher.py`` (Excel read + renaming) -- single source of truth.
Results are cached and only recomputed when the workbook changes (mtime/size)
or when ``force=True``, mirroring ``data_service.py``.
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from sklearn.ensemble import GradientBoostingRegressor
from sklearn.feature_selection import mutual_info_regression
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression

# --- make the parent project importable (config.py + scripts/data_fetcher.py) ---
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_BACKEND_DIR, "..", ".."))
for _p in (_PROJECT_ROOT, os.path.join(_PROJECT_ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config  # noqa: E402
from historian_loader import fetch_historian_data  # noqa: E402

# ----------------------------------------------------------------------
# Column tiers (friendly names from config.TAG_MAP)
# ----------------------------------------------------------------------
TARGET = "flare_cv_op"  # 700pc3501.op -- flare-side valve opening (dependent variable)

# Derived from the target via workbook formulas -> circular leakage, never inputs.
LEAKAGE = {
    "flare_nm3hr":       "derived from target: =(700*((valve/100)^1.7)*((oh_press-flare_hdr_press)^0.5))",
    "flare_kghr":        "derived from Nm3/hr (= f(target))",
    "loss_rs_hr":        "derived from kg/hr (= f(target))",
    "flare_flag":        "derived from Nm3/hr: IF(Nm3/hr>5, 1, 0)",
    "flare_flow_vol":    "flare-header measurement (downstream outcome of the valve)",
    "flare_header_press":"flare-header measurement (downstream outcome of the valve)",
    "flare_mw":          "flare-header measurement (downstream outcome of the valve)",
}

# Control-loop signals sitting next to the target -- shown separately, not ranked as drivers.
PROXIMATE = ["oh_drum_pressure", "normal_pc_op"]

# Original upstream process inputs.
DRIVERS_ORIGINAL = [
    "vgo_feed", "vgo_circ", "dsl_feed", "dsl_circ",
    "frac_inlet_temp", "frac_btm_temp", "lp_steam",
    "pdi_15_26", "pdi_16_top",
    "pa_inlet_temp", "pa_outlet_temp", "pa_flow",
    "stripper_ovhd_temp", "vgo_dsl_stripper_ovhd",
    "ovhd_afc_temp", "condenser_outlet_temp",
    "naphtha_flow", "reflux_flow", "water_flow",
]

# New upstream-unit signals added in the "more data" workbook (reactor + stripper
# section). Now named and tiered by lead time -- see NEW_LABELS / NEW_GROUP below.
DRIVERS_NEW = [
    "700FC7605.pv", "700Fi1001.pv", "700Fi1102.pv", "700Fi1305N.pv",
    "700tc1314N.pv", "700fi1601.pv", "700tc3015n.pv", "700fc3001.pv",
    "700tc3003.pv", "700ti3004.pv", "700fi3202.pv", "700FC3104AN.pv",
    "700Fi3205n.pv", "700TC3220n.pv", "700fC3206n.pv", "700ti3221n.pv",
    "700fi3212n.pv", "700fc3209N.pv", "700pc3219N.ai.out.value", "700pc3201.pv",
]

# Friendly names for the new tags (from the user's authoritative descriptions).
NEW_LABELS = {
    "700FC7605.pv":            "DHT feed furnace fuel-gas flow",
    "700Fi1001.pv":            "Reactor-1 quench flow",
    "700Fi1102.pv":            "Reactor-2 quench flow",
    "700Fi1305N.pv":           "Hot separator OVHD gas flow (VGO)",
    "700tc1314N.pv":           "VGO stripper inlet temp",
    "700fi1601.pv":            "Cold flash drum off-gas flow",
    "700tc3015n.pv":           "Diesel stripper inlet temp",
    "700fc3001.pv":            "HP steam to diesel stripper",
    "700tc3003.pv":            "Diesel stripper top temp",
    "700ti3004.pv":            "Diesel stripper bottom temp",
    "700fi3202.pv":            "Diesel stripper OVHD off-gas",
    "700FC3104AN.pv":          "Wild naphtha from diesel stripper",
    "700Fi3205n.pv":           "Wild naphtha from DIU (other unit)",
    "700TC3220n.pv":           "VGO stripper top temp",
    "700fC3206n.pv":           "HP steam to VGO stripper",
    "700ti3221n.pv":           "VGO stripper bottom temp",
    "700fi3212n.pv":           "VGO stripper OVHD off-gas",
    "700fc3209N.pv":           "Wild naphtha from VGO stripper",
    "700pc3219N.ai.out.value": "VGO stripper pressure",
    "700pc3201.pv":            "Diesel stripper pressure",
}

# Lead-time tier for each new tag. Reactor section (furnace/quench/hot-sep) is
# furthest upstream of the fractionator -> "feed" (most time). The stripper section
# feeds the fractionator -> "fractionator" (less time).
NEW_GROUP = {
    "700FC7605.pv": "feed", "700Fi1001.pv": "feed", "700Fi1102.pv": "feed",
    "700Fi1305N.pv": "feed", "700fi1601.pv": "feed",
    "700tc1314N.pv": "fractionator", "700tc3015n.pv": "fractionator",
    "700fc3001.pv": "fractionator", "700tc3003.pv": "fractionator",
    "700ti3004.pv": "fractionator", "700fi3202.pv": "fractionator",
    "700FC3104AN.pv": "fractionator", "700Fi3205n.pv": "fractionator",
    "700TC3220n.pv": "fractionator", "700fC3206n.pv": "fractionator",
    "700ti3221n.pv": "fractionator", "700fi3212n.pv": "fractionator",
    "700fc3209N.pv": "fractionator", "700pc3219N.ai.out.value": "fractionator",
    "700pc3201.pv": "fractionator",
}

# Full ranked list = original + new (only those present in the workbook are used).
DRIVERS = DRIVERS_ORIGINAL + DRIVERS_NEW

# Human-readable labels (from the user's authoritative tag descriptions).
LABELS = {
    "flare_cv_op":          "Flare-side valve opening (target)",
    "oh_drum_pressure":     "OH receiver pressure (controlled var)",
    "normal_pc_op":         "Fuel-gas valve opening",
    "vgo_feed":             "VGO train feed rate",
    "vgo_circ":             "VGO train back-to-front circulation",
    "dsl_feed":             "Diesel train feed rate",
    "dsl_circ":             "Diesel train back-to-front circulation",
    "frac_inlet_temp":      "Fractionator inlet temp",
    "frac_btm_temp":        "Fractionator bottom temp",
    "lp_steam":             "LP steam to fractionator",
    "pdi_15_26":            "Frac trays pressure difference",
    "pdi_16_top":           "Frac above-trays pressure difference",
    "pa_inlet_temp":        "VGO-diesel sidedraw temp",
    "pa_outlet_temp":       "Pump-around outlet temp",
    "pa_flow":              "VGO-diesel draw to diesel-train feed",
    "stripper_ovhd_temp":   "Stripper overhead temp",
    "vgo_dsl_stripper_ovhd":"Kerosene draw temp",
    "ovhd_afc_temp":        "Fractionator top temp",
    "condenser_outlet_temp":"OH receiver inlet temp",
    "naphtha_flow":         "Naphtha from OH",
    "reflux_flow":          "Fractionator reflux",
    "water_flow":           "OH boot water flow",
}
# Named labels for the new tags (fall back to raw id if any is missing).
for _t in DRIVERS_NEW:
    LABELS.setdefault(_t, NEW_LABELS.get(_t, _t))

METHODS = ["pearson", "spearman", "mutual_info", "model_importance"]

# Actionability tiers: how much lead time a change in the group gives before
# flaring. Feed signals are furthest upstream (most time to act); the overhead
# "rest" group sits closest to the event (least time). Members are friendly names;
# the "overhead" group is computed as every driver not in the first two.
GROUPS = [
    {
        "key": "feed",
        "name": "Feed & reactor section",
        "lead": "most time to act",
        "members": (["vgo_feed", "vgo_circ", "dsl_feed", "dsl_circ", "frac_inlet_temp"]
                    + [t for t in DRIVERS_NEW if NEW_GROUP.get(t) == "feed"]),
    },
    {
        "key": "fractionator",
        "name": "Fractionator & stripper section",
        "lead": "less time to act",
        "members": (["lp_steam", "pa_inlet_temp", "pa_outlet_temp", "vgo_dsl_stripper_ovhd"]
                    + [t for t in DRIVERS_NEW if NEW_GROUP.get(t) == "fractionator"]),
    },
    {
        "key": "overhead",
        "name": "Overhead / rest",
        "lead": "least time to act",
        "members": [],  # filled with all remaining drivers at compute time
    },
]

# Rows used for the (slower) MI + RandomForest steps; correlations + VIF use full data.
_SAMPLE_N = 50_000
_RANDOM_STATE = 42

# In-memory cache, keyed by a (mtime, size) signature of the Excel file.
_lock = threading.Lock()
_cache: dict | None = None


def _file_signature(path: str) -> tuple[float, int]:
    st = os.stat(path)
    return (st.st_mtime, st.st_size)


def label(name: str) -> str:
    return LABELS.get(name, name)


def _clean(v):
    """JSON-safe float: NaN/inf -> None, else rounded."""
    if v is None:
        return None
    f = float(v)
    if not np.isfinite(f):
        return None
    return round(f, 4)


def _normalized_rank(values: np.ndarray) -> np.ndarray:
    """Rank ascending and scale to [0, 1] (highest value -> 1.0). NaN -> 0."""
    v = np.asarray(values, dtype=float)
    v = np.where(np.isfinite(v), v, np.nan)
    order = pd.Series(v).rank(method="average")  # NaN stays NaN
    n = order.notna().sum()
    if n <= 1:
        return np.nan_to_num(np.where(order.notna(), 1.0, 0.0))
    scaled = (order - 1) / (n - 1)
    return np.nan_to_num(scaled.to_numpy(), nan=0.0)


def _multiple_r(frame: pd.DataFrame, y: pd.Series) -> float:
    """Multiple correlation coefficient R = sqrt(R^2) of y regressed on the
    group of columns (in-sample OLS). Bounded 0..1; the group's overall
    linear 'correlation' with the target."""
    if frame.shape[1] == 0:
        return 0.0
    r2 = LinearRegression().fit(frame.to_numpy(float), y.to_numpy(float)).score(
        frame.to_numpy(float), y.to_numpy(float)
    )
    return float(np.sqrt(max(0.0, r2)))


def _group_analysis(
    groups: list[dict],
    drivers: list[str],
    sub: pd.DataFrame,
    sample: pd.DataFrame,
    full_model,
    Xs: np.ndarray,
    ys: np.ndarray,
    composite_map: dict,
) -> list[dict]:
    """Per-group influence on the target: multiple-R (whole-group correlation),
    standalone gradient-boosting R^2 on a held-out split, and the unique
    contribution of the group (drop in the full model's R^2 when the entire
    group's columns are permuted together)."""
    from sklearn.model_selection import train_test_split

    y_full = sub[TARGET]
    col_idx = {c: i for i, c in enumerate(drivers)}
    base_score = float(full_model.score(Xs, ys))
    rng = np.random.default_rng(_RANDOM_STATE)

    out = []
    for g in groups:
        members = [m for m in g["members"] if m in drivers]
        if not members:
            continue

        # whole-group linear correlation with the target (full series)
        mult_r = _multiple_r(sub[members], y_full)

        # standalone nonlinear explanatory power (held-out R^2)
        Xg = sample[members].to_numpy(float)
        Xtr, Xte, ytr, yte = train_test_split(
            Xg, ys, test_size=0.2, random_state=_RANDOM_STATE
        )
        gb = GradientBoostingRegressor(
            n_estimators=150, max_depth=3, learning_rate=0.05,
            subsample=0.8, min_samples_leaf=100, random_state=_RANDOM_STATE,
        ).fit(Xtr, ytr)
        gb_r2 = float(gb.score(Xte, yte))

        # unique contribution: permute the whole group together in the full model
        idxs = [col_idx[m] for m in members]
        drops = []
        for _ in range(3):
            Xp = Xs.copy()
            perm = rng.permutation(len(Xs))
            Xp[:, idxs] = Xs[perm][:, idxs]
            drops.append(base_score - float(full_model.score(Xp, ys)))
        group_imp = float(np.mean(drops))

        top = max(members, key=lambda m: composite_map.get(m, 0))
        out.append({
            "key": g["key"],
            "name": g["name"],
            "lead": g["lead"],
            "n_signals": len(members),
            "members": [label(m) for m in members],
            "multiple_r": _clean(mult_r),
            "gb_r2": _clean(max(0.0, gb_r2)),
            "group_importance": _clean(max(0.0, group_imp)),
            "top_signal": label(top),
        })
    return out


def _vif(frame: pd.DataFrame) -> dict[str, float]:
    """VIF per column = 1 / (1 - R^2) from regressing it on all the others."""
    cols = list(frame.columns)
    out: dict[str, float] = {}
    arr = frame.to_numpy(dtype=float)
    for i, col in enumerate(cols):
        if len(cols) < 2:
            out[col] = 1.0
            continue
        y = arr[:, i]
        X = np.delete(arr, i, axis=1)
        r2 = LinearRegression().fit(X, y).score(X, y)
        out[col] = float("inf") if r2 >= 1.0 - 1e-12 else 1.0 / (1.0 - r2)
    return out


def _compute(path: str) -> dict:
    df = fetch_historian_data(file_path=path)

    if TARGET not in df.columns:
        raise ValueError(f"Target column '{TARGET}' not found in workbook.")

    drivers = [c for c in DRIVERS if c in df.columns]
    proximate = [c for c in PROXIMATE if c in df.columns]

    # Numeric, finite, target present. Drop driver columns that are constant.
    sub = df[[TARGET] + drivers + proximate].apply(pd.to_numeric, errors="coerce")
    sub = sub.replace([np.inf, -np.inf], np.nan).dropna(subset=[TARGET])
    sub = sub.ffill().bfill()
    drivers = [c for c in drivers if sub[c].nunique(dropna=True) > 1]
    proximate = [c for c in proximate if sub[c].nunique(dropna=True) > 1]

    y_full = sub[TARGET]

    # ---- Full-series correlations -------------------------------------
    pearson = {c: sub[c].corr(y_full, method="pearson") for c in drivers}
    spearman = {c: sub[c].corr(y_full, method="spearman") for c in drivers}

    # ---- Subsample for MI + gradient-boosting model -------------------
    n_full = len(sub)
    sample = sub if n_full <= _SAMPLE_N else sub.sample(_SAMPLE_N, random_state=_RANDOM_STATE)
    Xs = sample[drivers].to_numpy(dtype=float)
    ys = sample[TARGET].to_numpy(dtype=float)

    mi_vals = mutual_info_regression(Xs, ys, random_state=_RANDOM_STATE)
    mi = dict(zip(drivers, mi_vals))

    gbr = GradientBoostingRegressor(
        n_estimators=300, max_depth=3, learning_rate=0.05,
        subsample=0.8, min_samples_leaf=100, random_state=_RANDOM_STATE,
    ).fit(Xs, ys)
    perm = permutation_importance(
        gbr, Xs, ys, n_repeats=5, random_state=_RANDOM_STATE, n_jobs=-1
    )
    model_imp = dict(zip(drivers, perm.importances_mean))

    # ---- Composite (mean of normalized ranks across the four methods) --
    pearson_abs = np.array([abs(pearson[c]) for c in drivers])
    spearman_abs = np.array([abs(spearman[c]) for c in drivers])
    mi_arr = np.array([mi[c] for c in drivers])
    model_arr = np.clip(np.array([model_imp[c] for c in drivers]), 0, None)

    composite = (
        _normalized_rank(pearson_abs)
        + _normalized_rank(spearman_abs)
        + _normalized_rank(mi_arr)
        + _normalized_rank(model_arr)
    ) / 4.0
    composite_map = dict(zip(drivers, composite))

    driver_rows = [
        {
            "feature": c,
            "label": label(c),
            "pearson": _clean(pearson[c]),
            "spearman": _clean(spearman[c]),
            "mutual_info": _clean(mi[c]),
            "model_importance": _clean(model_imp[c]),
            "composite": _clean(composite_map[c]),
        }
        for c in drivers
    ]
    driver_rows.sort(key=lambda r: (r["composite"] is None, -(r["composite"] or 0)))

    # ---- Group (actionability tier) analysis --------------------------
    grouped = [m for g in GROUPS if g["key"] != "overhead" for m in g["members"]]
    groups = [dict(g) for g in GROUPS]
    for g in groups:
        if g["key"] == "overhead":
            g["members"] = [c for c in drivers if c not in grouped]
    group_rows = _group_analysis(
        groups, drivers, sub, sample, gbr, Xs, ys, composite_map
    )

    # ---- VIF across drivers (full series) -----------------------------
    vif_raw = _vif(sub[drivers])
    vif_rows = [
        {"feature": c, "label": label(c), "vif": (None if not np.isfinite(vif_raw[c]) else round(vif_raw[c], 2))}
        for c in drivers
    ]
    vif_rows.sort(key=lambda r: (r["vif"] is None, -(r["vif"] or 0)))

    # ---- Proximate / control-loop panel -------------------------------
    prox_mi = (
        dict(zip(proximate, mutual_info_regression(
            sample[proximate].to_numpy(dtype=float), ys, random_state=_RANDOM_STATE)))
        if proximate else {}
    )
    proximate_rows = [
        {
            "feature": c,
            "label": label(c),
            "pearson": _clean(sub[c].corr(y_full, method="pearson")),
            "spearman": _clean(sub[c].corr(y_full, method="spearman")),
            "mutual_info": _clean(prox_mi.get(c)),
        }
        for c in proximate
    ]

    excluded = [
        {"column": col, "label": label(col), "reason": reason}
        for col, reason in LEAKAGE.items()
        if col in df.columns
    ]

    return {
        "target": TARGET,
        "target_label": label(TARGET),
        "methods": METHODS,
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "source_file": os.path.basename(path),
        "source_path": path,
        "time_start": str(df.index.min()),
        "time_end": str(df.index.max()),
        "n_rows_full": int(n_full),
        "n_rows_model": int(len(sample)),
        "drivers": driver_rows,
        "groups": group_rows,
        "proximate": proximate_rows,
        "vif": vif_rows,
        "excluded": excluded,
    }


def get_drivers(force: bool = False) -> dict:
    """Return the cached driver-importance payload, recomputing if the
    workbook changed since last computation (or if ``force=True``)."""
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


if __name__ == "__main__":
    import time

    t0 = time.time()
    out = get_drivers()
    print(f"\ncomputed in {time.time() - t0:.1f}s "
          f"({out['n_rows_full']:,} rows, {out['n_rows_model']:,} used for model)")
    print(f"target: {out['target']} ({out['target_label']})\n")

    print(f"{'DRIVER (upstream disturbance)':38s} {'compos':>7s} {'pears':>7s} "
          f"{'spear':>7s} {'MI':>7s} {'model':>7s}")
    print("-" * 80)
    for r in out["drivers"]:
        print(f"{r['label'][:38]:38s} "
              f"{r['composite'] if r['composite'] is not None else 0:7.3f} "
              f"{r['pearson'] if r['pearson'] is not None else 0:7.3f} "
              f"{r['spearman'] if r['spearman'] is not None else 0:7.3f} "
              f"{r['mutual_info'] if r['mutual_info'] is not None else 0:7.3f} "
              f"{r['model_importance'] if r['model_importance'] is not None else 0:7.3f}")

    print("\nGROUP influence (by lead time to act):")
    print(f"  {'group':24s} {'lead':18s} {'mult_R':>7s} {'gb_R2':>7s} {'unique':>7s}  top signal")
    for g in out["groups"]:
        print(f"  {g['name']:24s} {g['lead']:18s} "
              f"{g['multiple_r'] if g['multiple_r'] is not None else 0:7.3f} "
              f"{g['gb_r2'] if g['gb_r2'] is not None else 0:7.3f} "
              f"{g['group_importance'] if g['group_importance'] is not None else 0:7.3f}  "
              f"{g['top_signal']}")

    print("\nPROXIMATE / control-loop (not upstream disturbances):")
    for r in out["proximate"]:
        print(f"  {r['label'][:38]:38s} pearson={r['pearson']}  spearman={r['spearman']}  MI={r['mutual_info']}")

    print("\nVIF (multicollinearity, high = redundant):")
    for r in out["vif"]:
        print(f"  {r['label'][:38]:38s} {r['vif']}")

    print("\nExcluded (derived from target / downstream outcomes):")
    for e in out["excluded"]:
        print(f"  {e['column']:18s} - {e['reason']}")
