"""
live_monitor.py
================
Continuous monitoring loop for the DHT flare prediction system.
Runs every N seconds, fetches the latest historian window, predicts
risk, and appends to a rolling log file that the dashboard reads from.

USAGE
-----
Manual run (Ctrl+C to stop):
    python live_monitor.py

Run in background continuously (Windows):
    # In an Anaconda / cmd prompt that stays open:
    python live_monitor.py

Or use Windows Task Scheduler to run a single prediction every minute
(see SCHEDULER setup below in section 7 of README).


HOW THE LIVE PART WORKS
-----------------------
For a prototype, "live" means: every CYCLE_SECONDS (default 60), we
re-read the historian Excel file (which gets refreshed by your historian
export process), pull the most recent 90 minutes, compute features,
score risk, and append one row to outputs/live_log.csv.

For real deployment, the only thing you'd change is data_fetcher.py --
replace the Excel read with a live PI OLEDB or PI Web API query. The
rest of this pipeline doesn't need to change.
"""

import os
import sys
import time
import datetime
import traceback
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
import config
from data_fetcher import fetch_latest_window
from predictor import predict_risk
from cost_calculator import get_flow_kghr


# ----------------------------------------------------------------------
# CONFIG (also editable in config.py if you prefer)
# ----------------------------------------------------------------------
CYCLE_SECONDS = 60                                          # how often to score (sec)
LIVE_LOG = os.path.join(config.OUTPUT_DIR, "live_log.csv")  # rolling history file
MAX_LOG_ROWS = 10080                                         # keep last 7 days @ 1/min
SMOOTH_WINDOW = 3                                            # rolling avg over N cycles


def _append_log(row: dict):
    """Append a new prediction row to the live log CSV (creates if missing)."""
    os.makedirs(os.path.dirname(LIVE_LOG), exist_ok=True)
    df_new = pd.DataFrame([row])

    if os.path.exists(LIVE_LOG):
        df_old = pd.read_csv(LIVE_LOG)
        df_all = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df_all = df_new

    # Cap the log at MAX_LOG_ROWS to keep file size bounded
    if len(df_all) > MAX_LOG_ROWS:
        df_all = df_all.tail(MAX_LOG_ROWS)

    df_all.to_csv(LIVE_LOG, index=False)


def _smoothed_score(current: float, n: int = SMOOTH_WINDOW) -> float:
    """Returns the rolling average of the last n risk scores from the log."""
    if not os.path.exists(LIVE_LOG):
        return current
    try:
        history = pd.read_csv(LIVE_LOG).tail(n - 1)["risk_score"].tolist()
        history.append(current)
        return sum(history) / len(history)
    except Exception:
        return current


def run_one_cycle():
    """Runs a single prediction cycle and logs the result."""
    now = datetime.datetime.now()
    print(f"\n[{now:%Y-%m-%d %H:%M:%S}] -- cycle start")

    try:
        # 1. Fetch the latest 90-min window
        window = fetch_latest_window()

        # 2. Score risk
        result = predict_risk(window)

        # 3. Smooth (rolling avg over last N cycles to avoid jitter)
        smoothed = _smoothed_score(result["risk_score"])

        # 4. Compute current live flow + cost
        flow = get_flow_kghr(window).iloc[-1]
        cost_rs_hr = flow * config.FLARE_GAS_PRICE_RS_PER_KG

        # 5. Build log row
        row = {
            "log_timestamp":       now.isoformat(),
            "data_timestamp":      result["timestamp"].isoformat(),
            "risk_score":          result["risk_score"],
            "risk_smoothed":       round(smoothed, 4),
            "alert_level":         result["alert_level"],
            "current_flow_kghr":   round(float(flow), 2),
            "current_cost_rs_hr":  round(float(cost_rs_hr), 2),
            "top_feature_1":       result["top_features"][0]["feature"],
            "top_feature_1_val":   round(result["top_features"][0]["current_value"], 3) if result["top_features"][0]["current_value"] is not None else None,
            "top_feature_2":       result["top_features"][1]["feature"],
            "top_feature_2_val":   round(result["top_features"][1]["current_value"], 3) if result["top_features"][1]["current_value"] is not None else None,
            "top_feature_3":       result["top_features"][2]["feature"],
            "top_feature_3_val":   round(result["top_features"][2]["current_value"], 3) if result["top_features"][2]["current_value"] is not None else None,
        }
        _append_log(row)

        print(f"   risk = {result['risk_score']:.3f}  "
              f"(smoothed = {smoothed:.3f})  --  {result['alert_level']}")
        print(f"   flow = {flow:.1f} kg/hr,  cost = Rs {cost_rs_hr:,.0f}/hr")

    except Exception as e:
        print(f"[!] Cycle failed: {e}")
        traceback.print_exc()


def main_loop():
    """Runs continuously: score every CYCLE_SECONDS until Ctrl+C."""
    print("=" * 70)
    print(f"  DHT FLARE LIVE MONITOR  --  cycling every {CYCLE_SECONDS}s")
    print(f"  Log file:   {LIVE_LOG}")
    print(f"  Stop with:  Ctrl+C")
    print("=" * 70)

    try:
        while True:
            run_one_cycle()
            time.sleep(CYCLE_SECONDS)
    except KeyboardInterrupt:
        print("\n\nStopped by user. Live log preserved at:")
        print(f"  {LIVE_LOG}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true",
                         help="Run a single cycle and exit (for scheduler use)")
    args = parser.parse_args()

    if args.once:
        run_one_cycle()
    else:
        main_loop()
