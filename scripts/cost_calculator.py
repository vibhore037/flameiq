"""
cost_calculator.py
===================
Layer 1 — real-time flare accounting.

NOTE on flow estimation: your historian file already contains a metered
flare flow (flare_kghr, flare_nm3hr from tags 700fi6802 / kg/hr column).
This module uses that meter reading directly for the cost calculation.

If your actual flare meter is unreliable or absent at your site, the
first-principles flow estimation (from header pressure + gas MW +
header geometry) still needs to be built separately -- this was flagged
as the Priority 1 gap. This module is written so that swapping in an
estimated flow instead of the metered flow only requires changing the
`get_flow_kghr()` function below; nothing else changes.
"""

import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def get_flow_kghr(df: pd.DataFrame) -> pd.Series:
    """
    Returns the flare mass flow rate (kg/hr) to use for cost calculation.

    Currently: returns the metered value (flare_kghr) directly from the
    historian. Replace this function's body with a physics-based
    estimate if/when the flow-estimation model is built -- e.g.:

        Q = Cv * sqrt(delta_P / rho)   # orifice / control valve equation

    using flare_header_press and flare_mw as inputs, calibrated against
    this same metered column.
    """
    if "flare_kghr" in df.columns:
        return df["flare_kghr"]
    else:
        print("[cost_calculator] WARNING - no flare_kghr column found; "
              "returning zeros. Flow estimation model not yet built.")
        return pd.Series(0.0, index=df.index)


def compute_live_cost(df: pd.DataFrame, price_rs_per_kg: float = None) -> pd.DataFrame:
    """
    Computes Rs/hour being burned at every timestamp.

    Returns
    -------
    pd.DataFrame with columns: flow_kghr, cost_rs_per_hr
    """
    price = price_rs_per_kg or config.FLARE_GAS_PRICE_RS_PER_KG
    flow = get_flow_kghr(df)
    cost = flow * price   # kg/hr * Rs/kg = Rs/hr

    return pd.DataFrame({
        "flow_kghr": flow,
        "cost_rs_per_hr": cost,
    }, index=df.index)


def daily_report(df: pd.DataFrame, price_rs_per_kg: float = None) -> pd.DataFrame:
    """
    Aggregates flare volume and cost by calendar day.
    This is the auto-generated "daily flare report" for Layer 1.
    """
    live = compute_live_cost(df, price_rs_per_kg)
    live["flaring"] = df["flare_flag"] if "flare_flag" in df.columns else (live["flow_kghr"] > 0).astype(int)

    daily = live.groupby(live.index.date).agg(
        total_kg=("flow_kghr", "sum"),
        flare_minutes=("flaring", "sum"),
        total_cost_rs=("cost_rs_per_hr", lambda x: (x / 60).sum()),  # Rs/hr -> Rs/min -> sum
    )
    daily.index.name = "date"
    return daily.reset_index()


def monthly_report(df: pd.DataFrame, price_rs_per_kg: float = None) -> pd.DataFrame:
    """
    Aggregates flare volume and cost by calendar month.
    This is the auto-generated "monthly flare report" for Layer 1.
    """
    live = compute_live_cost(df, price_rs_per_kg)
    live["flaring"] = df["flare_flag"] if "flare_flag" in df.columns else (live["flow_kghr"] > 0).astype(int)

    monthly = live.groupby(live.index.to_period("M")).agg(
        total_kg=("flow_kghr", "sum"),
        flare_hours=("flaring", lambda x: x.sum() / 60),
        total_cost_rs=("cost_rs_per_hr", lambda x: (x / 60).sum()),
    )
    monthly.index.name = "month"
    monthly = monthly.reset_index()
    monthly["month"] = monthly["month"].astype(str)
    return monthly


if __name__ == "__main__":
    from data_fetcher import fetch_historian_data
    df = fetch_historian_data()

    print("\n=== Daily Flare Report (last 10 days) ===")
    print(daily_report(df).tail(10).to_string(index=False))

    print("\n=== Monthly Flare Report ===")
    print(monthly_report(df).to_string(index=False))
