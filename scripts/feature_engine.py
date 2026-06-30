"""
feature_engine.py
==================
Step 2 of the pipeline: turn raw historian signals into the 66 engineered
features the model was trained on (rate-of-change, rolling std, derived
process quantities).

This is the SAME logic used during training -- if you change anything
here, you must retrain the model (see train_model.py) or predictions
will be inconsistent with what the model learned.

Usage:
    from feature_engine import build_features
    feat_df = build_features(raw_df)
"""

import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Computes all engineered features from a raw historian DataFrame.

    Parameters
    ----------
    df : pd.DataFrame
        Output of data_fetcher.fetch_historian_data() -- indexed by
        timestamp, columns are friendly tag names.

    Returns
    -------
    pd.DataFrame
        Same index as input, with all engineered feature columns added.
        Raw flare outcome columns (flare_cv_op, oh_drum_pressure, etc.)
        are preserved but NOT used as model inputs -- see
        config.BASE_SIGNALS and predictor.py for the exclusion logic.
    """
    feat = pd.DataFrame(index=df.index)

    # ---- 1. Base signals + their rate-of-change and rolling std ----
    for col in config.BASE_SIGNALS:
        if col not in df.columns:
            print(f"[feature_engine] WARNING - base signal '{col}' missing, "
                  f"filling with 0 (predictions may be degraded)")
            df[col] = 0.0

        feat[col] = df[col]
        for w in config.ROC_WINDOWS:
            feat[f"{col}_r{w}"] = df[col].diff(w)
        feat[f"{col}_std{config.STD_WINDOW}"] = (
            df[col].rolling(config.STD_WINDOW, min_periods=5).std()
        )

    # ---- 2. Derived process features (domain knowledge) ----
    feat["pa_delta"]        = df["pa_inlet_temp"] - df["pa_outlet_temp"]
    feat["pa_delta_r15"]    = feat["pa_delta"].diff(15)

    feat["cond_duty"]       = df["condenser_outlet_temp"] - df["frac_inlet_temp"]
    feat["cond_duty_r30"]   = feat["cond_duty"].diff(30)

    feat["feed_total"]      = df["vgo_feed"] + df["dsl_feed"]
    feat["feed_total_r15"]  = feat["feed_total"].diff(15)

    feat["steam_abs"]       = df["lp_steam"].abs()
    feat["steam_std30"]     = feat["steam_abs"].rolling(30, min_periods=5).std()

    # ---- 3. OH pressure rate-of-change ONLY (never the absolute value) ----
    # This is intentional -- see config.py comments. Absolute OH pressure
    # is too close to the flare event and causes data leakage.
    if "oh_drum_pressure" in df.columns:
        feat["oh_press_r10"] = df["oh_drum_pressure"].diff(10)
        feat["oh_press_r30"] = df["oh_drum_pressure"].diff(30)
    else:
        feat["oh_press_r10"] = 0.0
        feat["oh_press_r30"] = 0.0

    # ---- 4. Carry through outcome / context columns (not model inputs,
    #          but needed downstream for episode detection, cost calc,
    #          and labelling) ----
    for passthrough in ["flare_flag", "flare_cv_op", "oh_drum_pressure",
                         "flare_header_press", "flare_kghr", "flare_mw",
                         "flare_nm3hr", "loss_rs_hr", "normal_pc_op"]:
        if passthrough in df.columns:
            feat[passthrough] = df[passthrough]

    return feat


def get_feature_columns() -> list:
    """
    Returns the exact ordered list of feature column names the model
    expects as input (excludes all outcome/passthrough columns).
    Reads from models/feat_cols.txt, which is written by train_model.py.
    """
    with open(config.FEAT_COLS_PATH) as f:
        return f.read().splitlines()


def latest_feature_row(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convenience wrapper: build features on a window of raw data and
    return only the most recent row, ready to feed into the model.

    Parameters
    ----------
    df : pd.DataFrame
        At least config.HISTORY_MIN minutes of raw historian data.

    Returns
    -------
    pd.DataFrame
        Single-row DataFrame with model-ready feature columns.
    """
    feat = build_features(df)
    feat_cols = get_feature_columns()
    missing = [c for c in feat_cols if c not in feat.columns]
    if missing:
        raise ValueError(f"Feature engine did not produce expected columns: {missing}")

    latest = feat[feat_cols].iloc[[-1]]
    if latest.isna().any(axis=None):
        nan_cols = latest.columns[latest.isna().iloc[0]].tolist()
        print(f"[feature_engine] WARNING - NaN in latest row for: {nan_cols} "
              f"(likely insufficient history window -- need >= "
              f"{config.HISTORY_MIN} min of data)")
    return latest


if __name__ == "__main__":
    from data_fetcher import fetch_historian_data
    df = fetch_historian_data()
    feat = build_features(df)
    print(f"\n[feature_engine] Built {feat.shape[1]} columns "
          f"(features + passthrough) from {feat.shape[0]:,} rows")
    print("\nSample of engineered features (last row):")
    print(feat.iloc[-1])
