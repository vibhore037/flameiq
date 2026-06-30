"""
anomaly_service.py
==================
Flare EARLY-WARNING model for the DHT fractionator.

One fused early-warning score (0-1) per minute that rises *before* the flare-side
valve (``flare_cv_op`` = ``700pc3501.op``) opens, driven by the variance/deviation
of the exogenous upstream variables. It is the HYBRID of:

  U  unsupervised deviation index  -- PCA-based multivariate SPC (Hotelling T^2 +
     SPE/Q) fit on NORMAL (non-flaring) operation. Catches novel upsets; decomposable
     to "which signal's variance is driving the anomaly".
  S  supervised precursor risk     -- GradientBoosting trained on the labelled 45-min
     pre-flare windows; learns exogenous patterns that preceded past flares.

  fused = max(U, S)   -> warn when either fires.

Both are expressed on a common alarm scale where WATCH = config.THRESH_WATCH (0.40)
and WARNING = config.THRESH_WARNING (0.75): S is a probability used directly; U maps
the multivariate statistic so the 95th / 99th percentile of normal operation land on
WATCH / WARNING.

The model is back-tested against the historical flare episodes on a held-out period
(>= 2026-05-01): detection rate, median lead time (minutes), false-alarm rate.

Reuses constants + helpers from ``feature_importance.py`` and ``config.py`` /
``data_fetcher.py``. Cached on the workbook (mtime,size) like the other services.
"""

from __future__ import annotations

import os
import sys
import math
import threading
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import joblib
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.ensemble import GradientBoostingClassifier

# --- parent project (config.py + scripts/data_fetcher.py) ---
_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_BACKEND_DIR, "..", ".."))
for _p in (_PROJECT_ROOT, os.path.join(_PROJECT_ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config  # noqa: E402
from historian_loader import fetch_historian_data  # noqa: E402

# reuse the column tiers / labels / helpers already defined for the driver analysis
from feature_importance import (  # noqa: E402
    TARGET, DRIVERS, GROUPS, label, _clean,
)

# ----------------------------------------------------------------------
# Tunables (mostly from config.py so they stay in one place)
# ----------------------------------------------------------------------
WATCH = float(getattr(config, "THRESH_WATCH", 0.40))
WARNING = float(getattr(config, "THRESH_WARNING", 0.75))
ROC_WINDOWS = list(getattr(config, "ROC_WINDOWS", [15, 30]))
STD_WINDOW = int(getattr(config, "STD_WINDOW", 30))
HORIZON_MIN = int(getattr(config, "HORIZON_MIN", 45))
BASE_WINDOW = 720           # minutes, rolling "normal band" for z-score deviation
SPLIT = pd.Timestamp("2026-05-01")   # train < SPLIT, validate >= SPLIT (honest back-test)
DETECT_LOOKBACK_MIN = 180   # how far before an onset a warning still counts as detection
# Alarm debounce (reduces false positives WITHOUT touching the model or fitting the
# validation set). Chosen from process reasoning, not a validation grid search:
#   - a genuine overhead-pressure build is sustained over many minutes; sensor/process
#     spikes last 1-2 min -> require the score to HOLD above WARNING for PERSIST_MIN.
#   - one physical excursion should raise one alarm, not one per dip-and-recross ->
#     after firing, suppress re-fire for COOLDOWN_MIN (operator-experience debounce).
PERSIST_MIN = 1             # consecutive minutes >= WARNING before an alarm fires
COOLDOWN_MIN = 60           # after a fire, no new alarm for this long (one excursion = one alarm)
PROXIMATE_ROC = "oh_drum_pressure"  # rate-of-change only (leakage-safe)

# Lead/lag features. The flare median lead is ~100 min, but the base ROC windows are
# only 15-30 min, so a precursor that ramps ~1 h before onset is invisible at predict
# time. For the impactful UPSTREAM precursors (stripper section + a couple of strong
# leading temps) add long-window rate-of-change + a recent-excursion feature so a slow
# ramp 60-90 min back stays in the feature vector. Only these few signals get the extra
# features (controls dimensionality / overfitting).
LEAD_SIGNALS = [
    "700FC3104AN.pv",   # wild naphtha from diesel stripper
    "700ti3221n.pv",    # VGO stripper bottom temp
    "700TC3220n.pv",    # VGO stripper top temp
    "700fc3209N.pv",    # wild naphtha from VGO stripper
    "700tc3003.pv",     # diesel stripper top temp
    "700fi3212n.pv",    # VGO stripper OVHD off-gas
    "700tc3015n.pv",    # diesel stripper inlet temp
    "700fc3001.pv",     # HP steam to diesel stripper
    "condenser_outlet_temp",
    "pdi_15_26",
]
LEAD_WINDOWS = [60, 90]      # long ROC windows (minutes), matched to the ~100-min lead
LEAD_ZMAX_WIN = 90           # window for the "recent excursion" feature
LAG_MAX = 120                # max lag scanned for the train-period lead/lag report
MAX_TRAIN_NEG = 60_000
CHART_POINTS = 2000
_RANDOM_STATE = 42

_lock = threading.Lock()
_cache: dict | None = None


def _file_signature(path: str) -> tuple[float, int]:
    st = os.stat(path)
    return (st.st_mtime, st.st_size)


def _interval_min(idx) -> float:
    """Median sampling interval of the data in minutes (1 for 1-min data, 10 for 10-min)."""
    if len(idx) < 3:
        return 1.0
    d = pd.Series(idx).diff().dropna().dt.total_seconds().median() / 60.0
    return float(d) if d and d > 0 else 1.0


# ----------------------------------------------------------------------
# Feature engineering: per-driver variance / deviation features
# ----------------------------------------------------------------------
def _build_features(df: pd.DataFrame):
    """Returns (F, feat_to_driver). All time windows are specified in MINUTES and
    converted to row counts using the data's actual sampling interval, so the same
    feature definitions work whether the workbook is 1-min or 10-min data. Column names
    keep the minute label for readability."""
    feats: dict[str, pd.Series] = {}
    feat_to_driver: dict[str, str] = {}

    interval = _interval_min(df.index)
    w2r = lambda m: max(1, int(round(m / interval)))   # minutes -> rows
    base_r = w2r(BASE_WINDOW)
    base_mp = max(5, w2r(60))

    drivers = [c for c in DRIVERS if c in df.columns]
    for c in drivers:
        x = df[c]
        feats[f"{c}__level"] = x
        feat_to_driver[f"{c}__level"] = c
        for w in ROC_WINDOWS:
            feats[f"{c}__roc{w}"] = x.diff(w2r(w))
            feat_to_driver[f"{c}__roc{w}"] = c
        feats[f"{c}__std{STD_WINDOW}"] = x.rolling(w2r(STD_WINDOW), min_periods=max(3, w2r(5))).std()
        feat_to_driver[f"{c}__std{STD_WINDOW}"] = c
        bm = x.rolling(base_r, min_periods=base_mp).mean()
        bs = x.rolling(base_r, min_periods=base_mp).std()
        feats[f"{c}__zbase"] = (x - bm) / bs.replace(0, np.nan)
        feat_to_driver[f"{c}__zbase"] = c

    # leakage-safe near-term confirmation: OH pressure RATE-OF-CHANGE only
    if PROXIMATE_ROC in df.columns:
        for w in (10, 30):
            feats[f"{PROXIMATE_ROC}__roc{w}"] = df[PROXIMATE_ROC].diff(w2r(w))
            feat_to_driver[f"{PROXIMATE_ROC}__roc{w}"] = PROXIMATE_ROC

    # lead/lag features for the upstream precursors (long ramp + recent excursion)
    for c in LEAD_SIGNALS:
        if c not in df.columns:
            continue
        x = df[c]
        for w in LEAD_WINDOWS:
            feats[f"{c}__roc{w}"] = x.diff(w2r(w))
            feat_to_driver[f"{c}__roc{w}"] = c
        bm = x.rolling(base_r, min_periods=base_mp).mean()
        bs = x.rolling(base_r, min_periods=base_mp).std().replace(0, np.nan)
        z = ((x - bm) / bs).abs()
        feats[f"{c}__zmax{LEAD_ZMAX_WIN}"] = z.rolling(w2r(LEAD_ZMAX_WIN), min_periods=max(3, w2r(20))).max()
        feat_to_driver[f"{c}__zmax{LEAD_ZMAX_WIN}"] = c

    F = pd.DataFrame(feats, index=df.index).replace([np.inf, -np.inf], np.nan)
    return F, feat_to_driver


def _episodes(df: pd.DataFrame) -> list[dict]:
    """Group consecutive flare_flag==1 into episodes (onset/end)."""
    if "flare_flag" not in df.columns:
        return []
    flag = (df["flare_flag"] > 0).astype(int)
    grp = (flag != flag.shift()).cumsum()
    out = []
    for _, idx in flag[flag == 1].groupby(grp[flag == 1]):
        out.append({"onset": idx.index.min(), "end": idx.index.max()})
    return out


def _driver_group() -> dict[str, str]:
    """Map each driver (and the OH-pressure feature) to its lead-time group key."""
    grouped = {m: g["key"] for g in GROUPS if g["key"] != "overhead" for m in g["members"]}
    mapping = {}
    for c in DRIVERS:
        mapping[c] = grouped.get(c, "overhead")
    mapping[PROXIMATE_ROC] = "overhead"
    return mapping


def _group_name(key: str) -> str:
    for g in GROUPS:
        if g["key"] == key:
            return g["name"]
    return key


def _leadlag_report(F: pd.DataFrame, flag: pd.Series, train_mask) -> list:
    """For each lead signal, scan lags L=0..LAG_MAX (TRAIN period only) and find the lag
    whose deviation best correlates with flaring L minutes later -> its characteristic
    'lead time'. Computed on train only, so it informs but does not overfit validation."""
    tr = np.asarray(train_mask)
    fl = flag.to_numpy().astype(float)
    interval = _interval_min(F.index)
    max_lag_rows = max(1, int(round(LAG_MAX / interval)))
    min_pairs = max(200, int(0.05 * tr.sum()))   # scale the validity floor to data size
    out = []
    for c in LEAD_SIGNALS:
        col = f"{c}__zbase"
        if col not in F.columns:
            continue
        s = F[col].to_numpy()
        best_lag, best_corr = 0, 0.0
        for L in range(0, max_lag_rows + 1):
            a = s if L == 0 else s[:-L]
            b = fl if L == 0 else fl[L:]
            m = tr[: len(a)]
            aa, bb = a[m], b[m]
            ok = np.isfinite(aa)
            if ok.sum() < min_pairs:
                continue
            cc = float(np.corrcoef(aa[ok], bb[ok])[0, 1])
            if np.isfinite(cc) and abs(cc) > abs(best_corr):
                best_corr, best_lag = cc, L
        out.append({"feature": c, "label": label(c),
                    "lead_min": int(round(best_lag * interval)), "corr": _clean(best_corr)})
    out.sort(key=lambda r: -abs(r["corr"] or 0))
    return out


_MODEL_BUNDLE = os.path.join(_BACKEND_DIR, ".cache", "anomaly_model.joblib")


def _make_current(df, idx, U, S, fused, z_last, scores_last, pca, gb_imp,
                  cols, feat_to_driver) -> dict:
    """Build the live 'current' status (level, fused/U/S, top driver contributions) from
    already-scored arrays. Shared by the full compute and the fast live-scoring path so
    they can never drift."""
    dg = _driver_group()
    tailn = np.asarray(fused[-PERSIST_MIN:])
    persisted_warn = len(tailn) >= PERSIST_MIN and bool((tailn >= WARNING).all())
    last_v = float(fused[-1])
    current_level = "WARNING" if persisted_warn else ("WATCH" if last_v >= WATCH else "NORMAL")

    recon_last = pca.mean_ + scores_last @ pca.components_
    u_contrib = (z_last - recon_last) ** 2 + z_last ** 2
    s_contrib = (gb_imp if gb_imp is not None else np.zeros(len(cols))) * np.abs(z_last)
    drv_u, drv_s = {}, {}
    for j, fc in enumerate(cols):
        d = feat_to_driver[fc]
        drv_u[d] = drv_u.get(d, 0.0) + float(u_contrib[j])
        drv_s[d] = drv_s.get(d, 0.0) + float(s_contrib[j])
    last_u, last_s = float(U[-1]), float(S[-1])
    w_u = last_u / (last_u + last_s) if (last_u + last_s) > 0 else 1.0
    su = sum(drv_u.values()) or 1.0
    ss = sum(drv_s.values()) or 1.0
    drv_total = {d: w_u * (drv_u.get(d, 0) / su) + (1 - w_u) * (drv_s.get(d, 0) / ss)
                 for d in set(list(drv_u) + list(drv_s))}
    tot = sum(drv_total.values()) or 1.0
    top = sorted(drv_total.items(), key=lambda kv: -kv[1])[:6]
    top_drivers = [
        {"feature": d, "label": label(d), "contribution": _clean(v / tot),
         "group": _group_name(dg.get(d, "overhead")),
         "current_value": _clean(float(df[d].iloc[-1])) if d in df.columns else None}
        for d, v in top
    ]
    grp = {}
    for d, v in drv_total.items():
        grp[dg.get(d, "overhead")] = grp.get(dg.get(d, "overhead"), 0.0) + v
    dominant = _group_name(max(grp, key=grp.get)) if grp else None
    return {
        "timestamp": str(idx[-1]), "level": current_level,
        "fused": _clean(float(fused[-1])), "unsup": _clean(last_u), "sup": _clean(last_s),
        "dominant_group": dominant, "top_drivers": top_drivers,
    }


# ----------------------------------------------------------------------
# Core computation
# ----------------------------------------------------------------------
def _compute(path: str) -> dict:
    df = fetch_historian_data(file_path=path)
    if TARGET not in df.columns:
        raise ValueError(f"Target column '{TARGET}' not found in workbook.")

    F, feat_to_driver = _build_features(df)
    F = F.dropna()                     # drop warm-up rows
    idx = F.index
    flag = (df["flare_flag"].reindex(idx) > 0).astype(int) if "flare_flag" in df.columns \
        else pd.Series(0, index=idx)

    episodes = [e for e in _episodes(df) if e["onset"] in idx or e["onset"] >= idx.min()]

    # supervised label: 1 on each [onset-HORIZON, onset-1min] pre-flare window
    y = pd.Series(0, index=idx)
    for e in episodes:
        ws = e["onset"] - pd.Timedelta(minutes=HORIZON_MIN)
        we = e["onset"] - pd.Timedelta(minutes=1)
        y.loc[ws:we] = 1

    flaring = flag == 1
    pre = y == 1
    normal = (~flaring) & (~pre)
    # Train/validate split: use the configured SPLIT date if it falls inside the data,
    # else fall back to a 70/30 time split (robust for any data range, e.g. June-only).
    if idx.min() < SPLIT < idx.max():
        split_ts = SPLIT
    else:
        split_ts = idx[int(0.7 * len(idx))]
    train = idx < split_ts
    val = idx >= split_ts

    leadlag = _leadlag_report(F, flag, train)   # train-only characteristic lead times

    cols = list(F.columns)
    Xall = F[cols].to_numpy(np.float32)   # float32 keeps the big matrix lean
    del F
    print(f"[anomaly] features ready: {Xall.shape[0]:,} rows x {Xall.shape[1]} feats; "
          f"{int(flag.sum()):,} flaring min, {len(episodes)} episodes", flush=True)

    # ---- Unsupervised deviation index (U): PCA-MSPC on normal+train -----
    fit_mask = (normal & train).to_numpy()
    if fit_mask.sum() < 500:
        fit_mask = normal.to_numpy()
    # Fit scaler + PCA on a sample of the normal set (randomized SVD with a fixed
    # component count -- far faster than n_components=0.95 full SVD on ~250k x ~200,
    # which is what stalled the long runs). Scoring still covers all rows.
    rng_fit = np.random.default_rng(_RANDOM_STATE)
    fit_idx = np.where(fit_mask)[0]
    fit_sample = fit_idx if len(fit_idx) <= 80_000 else rng_fit.choice(fit_idx, 80_000, replace=False)
    scaler = StandardScaler().fit(Xall[fit_sample])
    Z = scaler.transform(Xall).astype(np.float32)
    ncomp = min(30, Z.shape[1])
    pca = PCA(n_components=ncomp, svd_solver="randomized",
              random_state=_RANDOM_STATE).fit(Z[fit_sample])
    print(f"[anomaly] PCA fit done ({ncomp} comps, "
          f"{pca.explained_variance_ratio_.sum():.2f} var)", flush=True)
    scores = pca.transform(Z)
    z_last = Z[-1].copy()                 # keep last row for contribution decomposition
    # SPE (reconstruction error) via the variance identity:
    #   ||Z-recon||^2 = ||Z-mean||^2 - ||scores||^2  -- avoids building the full recon matrix
    Zc = Z - pca.mean_.astype(np.float32)
    spe = np.maximum(
        np.einsum("ij,ij->i", Zc, Zc) - np.einsum("ij,ij->i", scores, scores), 0.0
    )
    del Zc, Z                             # free ~600 MB before training the GB
    lam = np.maximum(pca.explained_variance_, 1e-9)
    t2 = ((scores ** 2) / lam).sum(axis=1)
    print("[anomaly] T2/SPE scored", flush=True)

    norm_fit = fit_mask
    t2_scale = max(np.percentile(t2[norm_fit], 99), 1e-9)
    spe_scale = max(np.percentile(spe[norm_fit], 99), 1e-9)
    C = np.maximum(t2 / t2_scale, spe / spe_scale)
    c_watch = float(np.percentile(C[norm_fit], 95))
    c_warn = float(np.percentile(C[norm_fit], 99))
    c_top = max(c_warn * 2.0, float(C.max()))
    U = np.interp(C, [0.0, c_watch, c_warn, c_top], [0.0, WATCH, WARNING, 1.0])
    U = np.clip(U, 0.0, 1.0)

    # ---- Supervised precursor risk (S): GradientBoosting ----------------
    S = np.zeros(len(idx))
    sup_ok = False
    gb = None
    tr_mask = (train & (~flaring)).to_numpy()
    ytr_full = y.to_numpy()[tr_mask]
    if ytr_full.sum() >= 50 and (ytr_full == 0).sum() >= 50:
        Xtr_all = Xall[tr_mask]
        pos_i = np.where(ytr_full == 1)[0]
        neg_i = np.where(ytr_full == 0)[0]
        rng = np.random.default_rng(_RANDOM_STATE)
        if len(neg_i) > MAX_TRAIN_NEG:
            neg_i = rng.choice(neg_i, MAX_TRAIN_NEG, replace=False)
        sel = np.concatenate([pos_i, neg_i])
        gb = GradientBoostingClassifier(
            n_estimators=200, max_depth=3, learning_rate=0.05,
            subsample=0.8, min_samples_leaf=100, random_state=_RANDOM_STATE,
        ).fit(Xtr_all[sel], ytr_full[sel])
        S = gb.predict_proba(Xall)[:, 1]
        sup_ok = True
    print(f"[anomaly] supervised model {'trained' if sup_ok else 'SKIPPED (too few episodes)'}", flush=True)

    # ---- Fused score + levels ------------------------------------------
    fused = np.maximum(U, S)
    fused_s = pd.Series(fused, index=idx)

    current = _make_current(
        df, idx, U, S, fused, z_last, scores[-1], pca,
        (gb.feature_importances_ if sup_ok else None), cols, feat_to_driver,
    )

    # ---- Persist the fitted model (stable name) for fast live scoring ---
    try:
        os.makedirs(os.path.dirname(_MODEL_BUNDLE), exist_ok=True)
        joblib.dump({
            "scaler": scaler, "pca": pca, "gb": gb, "sup_ok": sup_ok,
            "cols": cols, "feat_to_driver": feat_to_driver,
            "t2_scale": t2_scale, "spe_scale": spe_scale,
            "c_watch": c_watch, "c_warn": c_warn, "c_top": c_top,
            "trained_at": str(idx[-1]),
        }, _MODEL_BUNDLE)
        print(f"[anomaly] model bundle saved -> {os.path.basename(_MODEL_BUNDLE)}", flush=True)
    except Exception as e:
        print(f"[anomaly] model bundle save skipped: {e}", flush=True)

    # ---- Back-test on the held-out validation period -------------------
    validation = _backtest(fused_s, episodes, val, train)

    # ---- Down-sampled series for the chart -----------------------------
    series = _downsample(idx, fused, U, S, CHART_POINTS)

    return {
        "target": TARGET,
        "target_label": label(TARGET),
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "source_file": os.path.basename(path),
        "source_path": path,
        "time_start": str(idx.min()),
        "time_end": str(idx.max()),
        "n_rows": int(len(idx)),
        "horizon_min": HORIZON_MIN,
        "split": str(split_ts),
        "supervised": sup_ok,
        "watch": WATCH,
        "warning": WARNING,
        "pca_components": int(pca.n_components_),
        "series": series,
        "episodes": [{"onset": str(e["onset"]), "end": str(e["end"])} for e in episodes],
        "current": current,
        "validation": validation,
        "leadlag": leadlag,
    }


def _fire_alarms(fused: pd.Series, persist_min: int, cooldown_min: int) -> list:
    """Persistence + cooldown debounce. An alarm fires at the first minute where the
    fused score has been >= WARNING for `persist_min` consecutive samples; after a fire
    no new alarm is raised until `cooldown_min` has elapsed. Returns fire timestamps.
    persist_min=1 + cooldown=0 reproduces the raw 'every crossing' behaviour."""
    vals = fused.to_numpy()
    times = fused.index
    above = vals >= WARNING
    fires = []
    run = 0
    cooldown_until = None
    for i in range(len(vals)):
        run = run + 1 if above[i] else 0
        if run >= persist_min:
            t = times[i]
            if cooldown_until is None or t >= cooldown_until:
                fires.append(t)
                cooldown_until = t + pd.Timedelta(minutes=cooldown_min)
            run = 0  # don't re-fire every minute within the same sustained excursion
    return fires


def _period_metrics(fires: list, episodes: list[dict], start, end,
                    keep_per_ep: bool = False) -> dict:
    """Detection + false-alarm metrics for one period, given debounced alarm fires."""
    eps = [e for e in episodes if start <= e["onset"] <= end]
    onsets = [e["onset"] for e in eps]
    fires = sorted(f for f in fires if start <= f <= end)
    horizon = pd.Timedelta(minutes=HORIZON_MIN)
    lookback = pd.Timedelta(minutes=DETECT_LOOKBACK_MIN)

    per_ep, leads = [], []
    for e in eps:
        cand = [f for f in fires if e["onset"] - lookback <= f < e["onset"]]
        if cand:
            lead = (e["onset"] - cand[0]).total_seconds() / 60.0
            leads.append(lead)
            per_ep.append({"onset": str(e["onset"]), "detected": True, "lead_min": round(lead, 1)})
        else:
            per_ep.append({"onset": str(e["onset"]), "detected": False, "lead_min": None})

    false_alarms = sum(
        1 for f in fires
        if not any(f < o <= f + horizon for o in onsets)
    )
    days = max((end - start).total_seconds() / 86400.0, 1e-9)
    n = len(eps)
    detected = sum(1 for p in per_ep if p["detected"])
    out = {
        "period_start": str(start),
        "period_end": str(end),
        "n_episodes": n,
        "n_detected": detected,
        "detection_rate": _clean(detected / n) if n else None,
        "median_lead_min": _clean(float(np.median(leads))) if leads else None,
        "false_alarms": int(false_alarms),
        "false_alarms_per_day": _clean(false_alarms / days),
    }
    if keep_per_ep:
        out["per_episode"] = per_ep[:50]
    return out


def _backtest(fused: pd.Series, episodes: list[dict], val_mask, train_mask) -> dict:
    idx = fused.index
    vm, tm = np.asarray(val_mask), np.asarray(train_mask)
    if vm.sum() == 0:
        return {"n_episodes": 0}
    val_start, val_end = idx[vm].min(), idx[vm].max()
    tr_start, tr_end = idx[tm].min(), idx[tm].max()

    fires = _fire_alarms(fused, PERSIST_MIN, COOLDOWN_MIN)

    val = _period_metrics(fires, episodes, val_start, val_end, keep_per_ep=True)
    train = _period_metrics(fires, episodes, tr_start, tr_end)

    # Transparency: sensitivity to the persistence window (cooldown fixed) on BOTH
    # splits. The operating point is chosen from the TRAIN curve (anti-overfitting);
    # the VAL columns just confirm the same trend holds out-of-sample.
    sensitivity = []
    for pm in (1, 2, 3, 5, 10, 15):
        f = _fire_alarms(fused, pm, COOLDOWN_MIN)
        mt = _period_metrics(f, episodes, tr_start, tr_end)
        mv = _period_metrics(f, episodes, val_start, val_end)
        sensitivity.append({
            "persist_min": pm,
            "train_detection_rate": mt["detection_rate"],
            "train_false_alarms_per_day": mt["false_alarms_per_day"],
            "val_detection_rate": mv["detection_rate"],
            "val_false_alarms_per_day": mv["false_alarms_per_day"],
        })

    # keep top-level keys the UI already reads (val); add train + settings + sensitivity
    val["train"] = train
    val["alarm"] = {"persist_min": PERSIST_MIN, "cooldown_min": COOLDOWN_MIN,
                    "warning": WARNING}
    val["sensitivity_train"] = sensitivity
    return val


def _downsample(idx, fused, U, S, n=2000) -> dict:
    L = len(idx)
    if L <= n:
        sel = range(L)
    else:
        bucket = math.ceil(L / n)
        sel = []
        for b in range(0, L, bucket):
            j = b + int(np.argmax(fused[b:b + bucket]))  # keep the alarm peak per bucket
            sel.append(j)
    return {
        "t": [str(idx[i]) for i in sel],
        "fused": [_clean(float(fused[i])) for i in sel],
        "unsup": [_clean(float(U[i])) for i in sel],
        "sup": [_clean(float(S[i])) for i in sel],
    }


_DISK_CACHE = os.path.join(_BACKEND_DIR, ".cache")


def _disk_cache_path(sig) -> str:
    return os.path.join(_DISK_CACHE, f"anomaly_{int(sig[0])}_{sig[1]}.pkl")


_compute_lock = threading.Lock()   # serialises only the heavy compute path


def _strip(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if not k.startswith("_")}


def _read_cached(sig, disk):
    """Return a cached payload from memory or disk, or None — never blocks on compute."""
    global _cache
    c = _cache
    if c is not None and c.get("_sig") == sig:
        return _strip(c)
    if os.path.exists(disk):
        try:
            payload = pd.read_pickle(disk)
            payload["_sig"] = sig
            _cache = payload
            return _strip(payload)
        except Exception:
            pass
    return None


def get_anomaly(force: bool = False, cached_only: bool = False) -> dict:
    """Return the early-warning payload. The full compute trains a model (minutes), so the
    result is persisted to disk keyed by the workbook (mtime,size): once computed it loads
    in ~1s, even after a server restart.

    cached_only=True returns the cached payload if available WITHOUT triggering the heavy
    compute (else {"status":"not_computed"} instantly). Reading the cache never blocks on a
    concurrent compute — only the heavy path itself is serialised. The dashboard uses
    cached_only so the page never hangs on model training."""
    global _cache
    path = config.HISTORIAN_EXCEL_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(f"Historian workbook not found: {path}")
    sig = _file_signature(path)
    disk = _disk_cache_path(sig)

    if not force:
        hit = _read_cached(sig, disk)
        if hit is not None:
            return hit
    if cached_only:
        return {"status": "not_computed",
                "message": "Early-warning model not computed yet for this workbook."}

    # heavy path — serialise so two requests don't train at once; re-check cache inside.
    with _compute_lock:
        if not force:
            hit = _read_cached(sig, disk)
            if hit is not None:
                return hit
        payload = _compute(path)
        payload["_sig"] = sig
        _cache = payload
        try:
            os.makedirs(_DISK_CACHE, exist_ok=True)
            pd.to_pickle({k: v for k, v in payload.items() if k != "_sig"}, disk)
        except Exception as e:
            print(f"[anomaly] disk cache write skipped: {e}", flush=True)
        return _strip(payload)


# ----------------------------------------------------------------------
# Fast LIVE scoring: score the latest data against the persisted model.
# This is what makes the dashboard live — no 15-min retrain per refresh. The
# model (scaler/PCA/GB) is trained occasionally via get_anomaly(); here we just
# push the most recent window through it (~1s) for the current risk reading.
# ----------------------------------------------------------------------
_risk_now_cache: dict | None = None
_TAIL = BASE_WINDOW + 200   # rows needed so the latest row's rolling features are valid


def score_latest(path: str) -> dict:
    if not os.path.exists(_MODEL_BUNDLE):
        return {"status": "not_trained",
                "message": "Risk model not trained yet — open Early Warning to build it once."}
    b = joblib.load(_MODEL_BUNDLE)
    df = fetch_historian_data(file_path=path)
    dft = df.tail(_TAIL)
    F, _ = _build_features(dft)
    F = F.dropna()
    if len(F) == 0:
        return {"status": "insufficient_data"}
    cols = b["cols"]
    F = F.reindex(columns=cols)
    rows = F.tail(max(PERSIST_MIN, 3))
    X = rows.to_numpy(np.float32)

    Z = b["scaler"].transform(X).astype(np.float32)
    scores = b["pca"].transform(Z)
    Zc = Z - b["pca"].mean_.astype(np.float32)
    spe = np.maximum(np.einsum("ij,ij->i", Zc, Zc) - np.einsum("ij,ij->i", scores, scores), 0.0)
    lam = np.maximum(b["pca"].explained_variance_, 1e-9)
    t2 = ((scores ** 2) / lam).sum(axis=1)
    C = np.maximum(t2 / b["t2_scale"], spe / b["spe_scale"])
    U = np.clip(np.interp(C, [0.0, b["c_watch"], b["c_warn"], b["c_top"]],
                          [0.0, WATCH, WARNING, 1.0]), 0.0, 1.0)
    S = b["gb"].predict_proba(Z)[:, 1] if b["sup_ok"] else np.zeros(len(Z))
    fused = np.maximum(U, S)

    current = _make_current(
        dft, rows.index, U, S, fused, Z[-1], scores[-1], b["pca"],
        (b["gb"].feature_importances_ if b["sup_ok"] else None), cols, b["feat_to_driver"],
    )
    return {
        "status": "ok",
        "current": current,
        "watch": WATCH, "warning": WARNING,
        "data_end": str(df.index.max()),
        "trained_at": b.get("trained_at"),
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }


def get_risk_now(force: bool = False) -> dict:
    """Fast current-risk reading for live polling. Cached on (workbook sig, model mtime)
    so repeated polls are instant until either the refresher writes new data OR the model
    is retrained. Only successful ('ok') results are cached — so a transient 'not_trained'
    is re-checked on the next poll once the model bundle appears."""
    global _risk_now_cache
    path = config.HISTORIAN_EXCEL_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(f"Historian workbook not found: {path}")
    model_mtime = os.path.getmtime(_MODEL_BUNDLE) if os.path.exists(_MODEL_BUNDLE) else 0
    key = (_file_signature(path), model_mtime)
    if not force and _risk_now_cache is not None and _risk_now_cache.get("_key") == key:
        return _strip(_risk_now_cache)
    res = score_latest(path)
    if res.get("status") == "ok":
        res["_key"] = key
        _risk_now_cache = res
    return _strip(res)


if __name__ == "__main__":
    import time
    t0 = time.time()
    out = get_anomaly()
    print(f"\ncomputed in {time.time()-t0:.1f}s  ({out['n_rows']:,} rows, "
          f"PCA comps={out['pca_components']}, supervised={out['supervised']})")
    v = out["validation"]
    a = v.get("alarm", {})
    tr = v.get("train", {})
    print(f"\nAlarm debounce: persist={a.get('persist_min')}min, "
          f"cooldown={a.get('cooldown_min')}min, WARNING={a.get('warning')}")
    print(f"\n{'':18s} {'TRAIN (Oct-Apr)':>18s} {'VALIDATION (May-Jun)':>22s}")
    print(f"  {'detection':16s} "
          f"{str(tr.get('n_detected'))+'/'+str(tr.get('n_episodes'))+' ('+str(tr.get('detection_rate'))+')':>18s} "
          f"{str(v.get('n_detected'))+'/'+str(v.get('n_episodes'))+' ('+str(v.get('detection_rate'))+')':>22s}")
    print(f"  {'median lead min':16s} {str(tr.get('median_lead_min')):>18s} {str(v.get('median_lead_min')):>22s}")
    print(f"  {'false alarms/day':16s} {str(tr.get('false_alarms_per_day')):>18s} {str(v.get('false_alarms_per_day')):>22s}")
    print("\nSensitivity to persistence window (cooldown fixed) — choose from TRAIN:")
    print(f"  {'persist':8s} {'train_det':>10s} {'train_FA/d':>11s} {'val_det':>10s} {'val_FA/d':>10s}")
    for s in v.get("sensitivity_train", []):
        print(f"  {s['persist_min']:<8d} {str(s['train_detection_rate']):>10s} "
              f"{str(s['train_false_alarms_per_day']):>11s} "
              f"{str(s.get('val_detection_rate')):>10s} "
              f"{str(s.get('val_false_alarms_per_day')):>10s}")
    ll = out.get("leadlag", [])
    if ll:
        print("\nLead/lag (train-period peak cross-correlation with flaring):")
        print(f"  {'signal':36s} {'lead_min':>9s} {'corr':>7s}")
        for r in ll:
            print(f"  {r['label'][:36]:36s} {r['lead_min']:>9d} {str(r['corr']):>7s}")
    c = out["current"]
    print(f"\nCurrent ({c['timestamp']}): {c['level']}  "
          f"fused={c['fused']} (U={c['unsup']}, S={c['sup']})  dominant={c['dominant_group']}")
    for d in c["top_drivers"]:
        print(f"    {d['label']:34s} {d['contribution']:.3f}  [{d['group']}]")
