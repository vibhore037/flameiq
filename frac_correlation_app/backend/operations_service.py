"""
operations_service.py
=====================
Assembles the live-monitoring / operations dashboard data for the DHT fractionator
flare system, from the (reconstructed) flare flow + the episode/root-cause analytics:

  * current flare flow (kg/hr, Nm3/hr) and loss (Rs/hr)
  * last-week and last-month flare flow, loss, flaring minutes
  * flare episodes with ROOT-CAUSE attribution (reuses scripts/episode_detector's
    7-hypothesis classifier) + an operational RECOMMENDATION per cause
  * cause PARETO (recurring causes by volume & frequency)
  * hydrocarbon-loss / energy / CO2 impact, and a labelled REDUCTION scenario
    (what acting on early-warning alerts could avoid)

All flow/loss is on the workbook's own basis (loss Rs = kg * config.FLARE_LOSS_RS_PER_KG).
Emission/energy/mitigation factors come from config.py (clearly-labelled, editable).
Periods are relative to the data's last timestamp (the workbook is an offline snapshot).
Cached on the workbook (mtime,size) like the other services.
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timezone

import numpy as np
import pandas as pd

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_BACKEND_DIR, "..", ".."))
for _p in (_PROJECT_ROOT, os.path.join(_PROJECT_ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import config  # noqa: E402
from historian_loader import fetch_historian_data  # noqa: E402
from feature_importance import _clean  # noqa: E402
import episode_detector  # noqa: E402

# Factors (editable in config.py)
LOSS_RS_PER_KG = float(getattr(config, "FLARE_LOSS_RS_PER_KG", 18.0))
CO2_KG_PER_KG = float(getattr(config, "FLARE_CO2_KG_PER_KG", 3.1))
NHV_MJ_PER_KG = float(getattr(config, "FLARE_NHV_MJ_PER_KG", 46.0))
MITIGATION = float(getattr(config, "MITIGATION_FRACTION", 0.5))
DETECTION_RATE = float(getattr(config, "EARLYWARN_DETECTION_RATE", 0.71))

# Operational recommendation per root-cause hypothesis (episode_detector's 7 causes).
RECOMMENDATIONS = {
    "Upstream thermal (inlet temp)":
        "Stabilise fractionator inlet temperature — trim feed preheat / furnace duty; "
        "check upstream heat-exchanger train.",
    "LP steam surge":
        "Stabilise LP steam flow to the fractionator; check steam-header pressure control "
        "and the stripping-steam valve.",
    "Condenser / cooler degradation":
        "Inspect overhead condenser / air-cooler performance; check cooling-water flow and "
        "fan operation; clean if fouled to restore condensing duty.",
    "Stripper / lighter fraction slip":
        "Reduce light-ends slip — verify stripper stripping steam / reboiler duty and "
        "side-draw temperatures to keep lighter fractions out of the overhead.",
    "Feed reduction / upstream change":
        "Investigate the upstream feed-rate change or trip; coordinate with the reactor "
        "section and ramp the fractionator smoothly.",
    "Pump-around imbalance":
        "Rebalance pump-around flow and return temperature; verify PA pump and exchanger "
        "to restore overhead heat removal.",
    "Control / CV malfunction":
        "Check OH pressure controller and the flare control valve — verify the auto "
        "pressure band, split-range setup and instrument/valve health.",
    "Insufficient baseline history":
        "Not enough pre-event history to attribute a cause for this episode.",
}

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


def _period_stats(df: pd.DataFrame, start, end, interval_min: float) -> dict:
    """Flare flow + loss + impact for the time window (start, end]."""
    seg = df.loc[(df.index > start) & (df.index <= end)]
    # flare_kghr / flare_nm3hr are rates (per hour); mass per sample = rate * (interval/60).
    hr = interval_min / 60.0
    kg = float(seg.get("flare_kghr", pd.Series(dtype=float)).clip(lower=0).sum() * hr)
    nm3 = float(seg.get("flare_nm3hr", pd.Series(dtype=float)).clip(lower=0).sum() * hr)
    flaring_min = int((seg.get("flare_flag", pd.Series(dtype=float)) > 0).sum() * interval_min)
    loss_rs = kg * LOSS_RS_PER_KG
    co2_t = kg * CO2_KG_PER_KG / 1000.0
    energy_mwh = kg * NHV_MJ_PER_KG / 3600.0
    return {
        "start": str(start), "end": str(end),
        "flare_kg": _clean(kg),
        "flare_nm3": _clean(nm3),
        "flaring_minutes": flaring_min,
        "loss_rs": _clean(loss_rs),
        "co2_tonnes": _clean(co2_t),
        "energy_mwh": _clean(energy_mwh),
        # labelled reduction scenario: avoidable share of flaring if alerts are acted on
        "avoidable_kg": _clean(kg * DETECTION_RATE * MITIGATION),
        "avoidable_loss_rs": _clean(kg * DETECTION_RATE * MITIGATION * LOSS_RS_PER_KG),
        "avoidable_co2_tonnes": _clean(kg * DETECTION_RATE * MITIGATION * CO2_KG_PER_KG / 1000.0),
        "avoidable_energy_mwh": _clean(kg * DETECTION_RATE * MITIGATION * NHV_MJ_PER_KG / 3600.0),
    }


def _compute(path: str) -> dict:
    df = fetch_historian_data(file_path=path)
    now = df.index.max()

    # ---- current snapshot (last sample) -------------------------------
    last = df.iloc[-1]
    cur_kghr = float(last.get("flare_kghr", 0) or 0)
    cur_nm3hr = float(last.get("flare_nm3hr", 0) or 0)
    current = {
        "timestamp": str(now),
        "flaring": bool((last.get("flare_flag", 0) or 0) > 0),
        "flare_kghr": _clean(max(cur_kghr, 0)),
        "flare_nm3hr": _clean(max(cur_nm3hr, 0)),
        "loss_rs_per_hr": _clean(max(cur_kghr, 0) * LOSS_RS_PER_KG),
    }

    interval_min = _interval_min(df.index)
    today = _period_stats(df, now.normalize() - pd.Timedelta(seconds=1), now, interval_min)  # since midnight
    week = _period_stats(df, now - pd.Timedelta(days=7), now, interval_min)
    month = _period_stats(df, now - pd.Timedelta(days=30), now, interval_min)

    # ---- episodes + root cause + recommendations ----------------------
    eps = episode_detector.detect_episodes(df)
    episodes_out, pareto_out = [], []
    if len(eps) > 0:
        eps = episode_detector.classify_all_episodes(df, eps)
        pareto = episode_detector.cause_pareto(eps)
        for _, r in pareto.iterrows():
            pareto_out.append({
                "cause": r["cause"],
                "episodes": int(r["episodes"]),
                "total_kg": _clean(float(r.get("total_kg", 0))),
                "avg_duration_min": _clean(float(r.get("avg_duration_min", 0))),
                "pct_episodes": _clean(float(r.get("pct_episodes", 0))),
                "pct_kg": _clean(float(r.get("pct_kg", 0))),
            })
        recent = eps.sort_values("onset").tail(40).iloc[::-1]
        for _, e in recent.iterrows():
            cause = e.get("cause", "—")
            episodes_out.append({
                "onset": str(e["onset"]),
                "end": str(e["end"]),
                "duration_min": int(e.get("duration_min", 0)),
                "total_kg": _clean(float(e.get("total_kg", 0))),
                "peak_kg_hr": _clean(float(e.get("peak_kg_hr", 0))),
                "loss_rs": _clean(float(e.get("total_kg", 0)) * LOSS_RS_PER_KG),
                "cause": cause,
                "confidence": _clean(float(e.get("confidence", 0))),
                "recommendation": RECOMMENDATIONS.get(cause, "Review process conditions around the event."),
            })

    return {
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "source_file": os.path.basename(path),
        "data_end": str(now),
        "n_episodes_total": int(len(eps)) if isinstance(eps, pd.DataFrame) else 0,
        "current": current,
        "today": today,
        "week": week,
        "month": month,
        "episodes": episodes_out,
        "pareto": pareto_out,
        "factors": {
            "loss_rs_per_kg": LOSS_RS_PER_KG,
            "co2_kg_per_kg": CO2_KG_PER_KG,
            "nhv_mj_per_kg": NHV_MJ_PER_KG,
            "mitigation_fraction": MITIGATION,
            "detection_rate": DETECTION_RATE,
        },
    }


def get_operations(force: bool = False) -> dict:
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
    out = get_operations()
    print(f"computed in {time.time()-t0:.1f}s")
    c = out["current"]
    print(f"\nCURRENT ({c['timestamp']}): flaring={c['flaring']} "
          f"flow={c['flare_kghr']} kg/hr  loss={c['loss_rs_per_hr']} Rs/hr")
    for name in ("week", "month"):
        p = out[name]
        print(f"\n{name.upper()} ({p['start'][:10]} -> {p['end'][:10]}): "
              f"{p['flare_kg']:.0f} kg flared, {p['flaring_minutes']} min, "
              f"loss Rs {p['loss_rs']:.0f}, CO2 {p['co2_tonnes']:.1f} t, "
              f"energy {p['energy_mwh']:.1f} MWh | avoidable: Rs {p['avoidable_loss_rs']:.0f}, "
              f"CO2 {p['avoidable_co2_tonnes']:.1f} t")
    print(f"\nCAUSE PARETO ({out['n_episodes_total']} episodes):")
    for r in out["pareto"]:
        print(f"  {r['cause'][:34]:34s} {r['episodes']:3d} eps  "
              f"{r['pct_kg']:5.1f}% kg  {r['total_kg']:.0f} kg")
    print(f"\nRECENT EPISODES (top 5):")
    for e in out["episodes"][:5]:
        print(f"  {e['onset']}  {e['duration_min']:4d} min  {e['total_kg']:.0f} kg  "
              f"Rs {e['loss_rs']:.0f}  [{e['cause']}]")
