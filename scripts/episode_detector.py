"""
episode_detector.py
====================
Identifies discrete flare episodes from the flare_flag column, and
classifies the likely root cause of each episode by comparing
pre-flare signal behaviour against a 24-hour baseline.

This is the Layer 2 (root cause attribution) logic.

Usage:
    from episode_detector import detect_episodes, classify_episode
    episodes = detect_episodes(raw_df)
"""

import os
import sys
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def detect_episodes(df: pd.DataFrame) -> pd.DataFrame:
    """
    Scans the flare_flag column and groups consecutive 1s into discrete
    episodes.

    Returns
    -------
    pd.DataFrame
        One row per episode: onset, end, duration_min, peak_cv,
        total_kg, peak_kg_hr.
    """
    d = df.copy()
    d["ep_grp"] = (d["flare_flag"] != d["flare_flag"].shift()).cumsum()

    flaring = d[d["flare_flag"] == 1]
    if len(flaring) == 0:
        print("[episode_detector] No flaring periods found in this data window.")
        return pd.DataFrame(columns=[
            "onset", "end", "duration_min", "peak_cv", "total_kg", "peak_kg_hr"
        ])

    agg_dict = {"flare_flag": "count"}
    eps = flaring.groupby("ep_grp").agg(
        onset=("flare_flag", lambda x: x.index.min()),
        end=("flare_flag", lambda x: x.index.max()),
        duration_min=("flare_flag", "count"),
    )

    if "flare_cv_op" in flaring.columns:
        eps["peak_cv"] = flaring.groupby("ep_grp")["flare_cv_op"].max()
    if "flare_kghr" in flaring.columns:
        eps["total_kg"]  = flaring.groupby("ep_grp")["flare_kghr"].sum()
        eps["peak_kg_hr"]= flaring.groupby("ep_grp")["flare_kghr"].max()

    eps = eps.reset_index(drop=True)
    print(f"[episode_detector] Found {len(eps)} flare episode(s)")
    return eps


def classify_episode(df: pd.DataFrame, onset: pd.Timestamp) -> dict:
    """
    Determines the most likely root cause of a single flare episode by
    comparing the pre-flare window (last ~60-90 min before onset) against
    a 24-hour rolling baseline (2-24 hours before onset).

    Parameters
    ----------
    df : pd.DataFrame
        Full raw historian DataFrame (needs at least 24h of history
        before `onset` for a reliable baseline).
    onset : pd.Timestamp
        The flare episode start time.

    Returns
    -------
    dict
        {'cause': <str>, 'confidence': <float>, 'metrics': {...}}
    """
    b_start = onset - pd.Timedelta(hours=24)
    b_end   = onset - pd.Timedelta(hours=2)
    baseline = df.loc[b_start:b_end]

    if len(baseline) < 30:
        return {"cause": "Insufficient baseline history", "confidence": 0.0, "metrics": {}}

    def zsc(col, win_min=60):
        if col not in df.columns:
            return 0.0
        bm, bs = baseline[col].mean(), baseline[col].std()
        if bs < 1e-6:
            return 0.0
        pre = df.loc[onset - pd.Timedelta(minutes=win_min): onset]
        return float((pre[col].mean() - bm) / bs) if len(pre) > 0 else 0.0

    def roc(col, win_min=30):
        if col not in df.columns:
            return 0.0
        pre = df.loc[onset - pd.Timedelta(minutes=win_min): onset][col]
        return float(pre.iloc[-1] - pre.iloc[0]) if len(pre) > 1 else 0.0

    z = {
        "frac_inlet":  zsc("frac_inlet_temp", 60),
        "lp_steam":    abs(zsc("lp_steam", 30)),
        "pa_in":       zsc("pa_inlet_temp", 45),
        "pa_out":      zsc("pa_outlet_temp", 30),
        "condenser":   zsc("condenser_outlet_temp", 30),
        "stripper":    abs(zsc("stripper_ovhd_temp", 45)),
        "vgo_feed":    zsc("vgo_feed", 60),
        "dsl_feed":    zsc("dsl_feed", 60),
        "oh_press":    zsc("oh_drum_pressure", 15),
        "pdi":         zsc("pdi_15_26", 20),
    }
    r = {
        "condenser_roc": roc("condenser_outlet_temp", 30),
        "inlet_roc":     roc("frac_inlet_temp", 45),
        "steam_roc":     roc("lp_steam", 20),
    }

    peak_cv = 0.0
    if "flare_cv_op" in df.columns:
        window = df.loc[onset: onset + pd.Timedelta(minutes=90)]
        if len(window) > 0:
            peak_cv = float(window["flare_cv_op"].max())

    scores = {
        "Upstream thermal (inlet temp)":    max(0, z["frac_inlet"] * 0.6 + (r["inlet_roc"] > 0) * 0.4),
        "LP steam surge":                   max(0, z["lp_steam"] * 0.7 + (r["steam_roc"] > 0) * 0.3),
        "Condenser / cooler degradation":   max(0, z["condenser"] * 0.5 + (r["condenser_roc"] > 0) * 0.3 + z["pa_in"] * 0.2),
        "Stripper / lighter fraction slip": max(0, z["stripper"] * 0.6 + z["pa_in"] * 0.2 + (z["oh_press"] > 0) * 0.2),
        "Feed reduction / upstream change": max(0, (-z["vgo_feed"]) * 0.5 + (-z["dsl_feed"]) * 0.5),
        "Pump-around imbalance":            max(0, z["pa_in"] * 0.5 + (-z["pa_out"]) * 0.3 + z["pdi"] * 0.2),
        "Control / CV malfunction":         max(0, (peak_cv > 50 and z["oh_press"] < 1.0) * 1.5),
    }

    cause = max(scores, key=scores.get)
    confidence = scores[cause]

    return {
        "cause": cause,
        "confidence": round(confidence, 2),
        "metrics": {**z, **r, "peak_cv": peak_cv},
    }


def classify_all_episodes(df: pd.DataFrame, episodes: pd.DataFrame) -> pd.DataFrame:
    """
    Runs classify_episode() over every detected episode and returns
    the episodes DataFrame with cause + confidence columns added.
    """
    causes, confs = [], []
    for onset in episodes["onset"]:
        result = classify_episode(df, onset)
        causes.append(result["cause"])
        confs.append(result["confidence"])
    episodes = episodes.copy()
    episodes["cause"] = causes
    episodes["confidence"] = confs
    return episodes


def cause_pareto(episodes: pd.DataFrame) -> pd.DataFrame:
    """
    Builds the Pareto table: episodes and total kg lost per cause,
    sorted by volume descending. This is the Layer 2 "top 5 causes" view.
    """
    if "cause" not in episodes.columns:
        raise ValueError("Run classify_all_episodes() first.")

    agg = {"duration_min": "count"}
    if "total_kg" in episodes.columns:
        agg["total_kg"] = "sum"

    pareto = episodes.groupby("cause").agg(
        episodes=("duration_min", "count"),
        total_kg=("total_kg", "sum") if "total_kg" in episodes.columns else ("duration_min", "count"),
        avg_duration_min=("duration_min", "mean"),
    ).sort_values("total_kg", ascending=False)

    pareto["pct_episodes"] = (pareto["episodes"] / pareto["episodes"].sum() * 100).round(1)
    if "total_kg" in episodes.columns:
        pareto["pct_kg"] = (pareto["total_kg"] / pareto["total_kg"].sum() * 100).round(1)
    return pareto.reset_index()


if __name__ == "__main__":
    from data_fetcher import fetch_historian_data
    df = fetch_historian_data()
    eps = detect_episodes(df)
    eps = classify_all_episodes(df, eps)
    pareto = cause_pareto(eps)
    print("\n=== Cause Pareto ===")
    print(pareto.to_string())
