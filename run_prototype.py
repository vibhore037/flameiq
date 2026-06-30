"""
run_prototype.py
=================
THE MAIN SCRIPT. Run this whenever you want to test the prototype
against your historian Excel export.

What it does, step by step:
  1. Fetches data from the historian Excel file (data_fetcher.py)
  2. Detects all flare episodes in the data (episode_detector.py)
  3. Classifies the root cause of each episode (episode_detector.py)
  4. Computes the live risk score for the most recent timestamp (predictor.py)
  5. Computes flare cost / accounting reports (cost_calculator.py)
  6. Prints a full summary to the console
  7. Saves all results as CSV files in outputs/

USAGE
-----
    cd dht_flare_project
    python run_prototype.py

    # Or point it at a different historian export without editing config.py:
    python run_prototype.py --file "C:\\path\\to\\new_export.xlsx"

    # Run only the live prediction step (fast, for quick checks):
    python run_prototype.py --predict-only
"""

import sys
import os
import argparse
import pandas as pd

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))
import config
from data_fetcher import fetch_historian_data, fetch_latest_window
from episode_detector import detect_episodes, classify_all_episodes, cause_pareto
from predictor import predict_risk
from cost_calculator import compute_live_cost, daily_report, monthly_report


def print_header(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def run_full_pipeline(file_path: str = None):
    """Runs the complete Layer 1 + Layer 2 + Layer 3 analysis."""

    # ---------------------------------------------------------
    # STEP 1: Fetch data
    # ---------------------------------------------------------
    print_header("STEP 1 / 5 — Fetching historian data")
    df = fetch_historian_data(file_path=file_path)

    # ---------------------------------------------------------
    # STEP 2: Detect flare episodes  (Layer 2 input)
    # ---------------------------------------------------------
    print_header("STEP 2 / 5 — Detecting flare episodes")
    episodes = detect_episodes(df)

    # ---------------------------------------------------------
    # STEP 3: Classify root cause of each episode  (Layer 2)
    # ---------------------------------------------------------
    print_header("STEP 3 / 5 — Classifying root causes")
    if len(episodes) > 0:
        episodes = classify_all_episodes(df, episodes)
        pareto = cause_pareto(episodes)
        print("\nTop causes this period (Pareto):")
        print(pareto.to_string(index=False))
    else:
        pareto = pd.DataFrame()
        print("No episodes to classify.")

    # ---------------------------------------------------------
    # STEP 4: Live prediction on most recent timestamp (Layer 3)
    # ---------------------------------------------------------
    print_header("STEP 4 / 5 — Live risk prediction (most recent timestamp)")
    try:
        latest_window = df.tail(config.HISTORY_MIN + 5)
        risk_result = predict_risk(latest_window)
        print(f"\nTimestamp:   {risk_result['timestamp']}")
        print(f"Risk score:  {risk_result['risk_score']}")
        print(f"Alert level: {risk_result['alert_level']}")
        print("\nTop contributing signals:")
        for f in risk_result["top_features"]:
            val = f["current_value"]
            val_str = f"{val:.3f}" if val is not None else "NA"
            print(f"  {f['feature']:30s}  value={val_str:>10s}  importance={f['importance']:.4f}")
    except Exception as e:
        risk_result = None
        print(f"[run_prototype] Could not compute live prediction: {e}")

    # ---------------------------------------------------------
    # STEP 5: Cost / accounting reports (Layer 1)
    # ---------------------------------------------------------
    print_header("STEP 5 / 5 — Flare accounting (cost reports)")
    daily = daily_report(df)
    monthly = monthly_report(df)
    print("\nMonthly summary:")
    print(monthly.to_string(index=False))
    print("\nDaily summary (last 10 days):")
    print(daily.tail(10).to_string(index=False))

    # ---------------------------------------------------------
    # SAVE OUTPUTS
    # ---------------------------------------------------------
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    if len(episodes) > 0:
        episodes.to_csv(os.path.join(config.OUTPUT_DIR, "episodes_classified.csv"), index=False)
        pareto.to_csv(os.path.join(config.OUTPUT_DIR, "cause_pareto.csv"), index=False)
    daily.to_csv(os.path.join(config.OUTPUT_DIR, "daily_flare_report.csv"), index=False)
    monthly.to_csv(os.path.join(config.OUTPUT_DIR, "monthly_flare_report.csv"), index=False)

    print_header("DONE")
    print(f"All outputs saved to: {config.OUTPUT_DIR}")
    print("  - episodes_classified.csv")
    print("  - cause_pareto.csv")
    print("  - daily_flare_report.csv")
    print("  - monthly_flare_report.csv")

    return {
        "raw_data": df,
        "episodes": episodes,
        "pareto": pareto,
        "risk_result": risk_result,
        "daily_report": daily,
        "monthly_report": monthly,
    }


def run_predict_only(file_path: str = None):
    """
    Fast path: only fetches the most recent window and scores it.
    Use this once the model is deployed and you just want a quick
    risk check without re-running the full episode/cost analysis.
    """
    print_header("LIVE PREDICTION ONLY")
    window = fetch_latest_window(file_path=file_path)
    result = predict_risk(window)

    print(f"\nTimestamp:   {result['timestamp']}")
    print(f"Risk score:  {result['risk_score']}")
    print(f"Alert level: {result['alert_level']}")
    print("\nTop contributing signals:")
    for f in result["top_features"]:
        val = f["current_value"]
        val_str = f"{val:.3f}" if val is not None else "NA"
        print(f"  {f['feature']:30s}  value={val_str:>10s}  importance={f['importance']:.4f}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DHT Fractionator Flare Intelligence Prototype")
    parser.add_argument("--file", type=str, default=None,
                         help="Path to historian Excel export (overrides config.py)")
    parser.add_argument("--predict-only", action="store_true",
                         help="Only run the live prediction step (fast)")
    args = parser.parse_args()

    if args.predict_only:
        run_predict_only(file_path=args.file)
    else:
        run_full_pipeline(file_path=args.file)
