"""
train_model.py
===============
ONE-TIME script -- run this if:
  (a) you get the "No module named '_loss'" error (sklearn version
      mismatch between training and deployment), OR
  (b) you have fresh historian data and want to retrain the model
      to reflect recent operating patterns.

This re-runs the exact same feature engineering and training logic
the original model used, but in YOUR Python environment, so the saved
.pkl file is guaranteed to load correctly on this machine.

USAGE:
    python train_model.py

It overwrites models/model_a.pkl and models/feat_cols.txt.
Backup the existing files first if you want to keep them.
"""

import os
import sys
import pandas as pd
import numpy as np
import joblib
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import roc_auc_score

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
import config
from data_fetcher import fetch_historian_data
from feature_engine import build_features


def main():
    print("=" * 70)
    print("  RETRAINING MODEL A")
    print("=" * 70)

    # 1. Load data
    df = fetch_historian_data()

    # 2. Build features
    print("\n[train_model] Building features...")
    feat = build_features(df)

    # 3. Label pre-flare windows as target=1
    df["ep_grp"] = (df["flare_flag"] != df["flare_flag"].shift()).cumsum()
    onsets = df[df["flare_flag"] == 1].groupby("ep_grp").apply(lambda x: x.index.min()).values
    feat["target"] = 0
    for onset in onsets:
        ws = onset - pd.Timedelta(minutes=config.HORIZON_MIN)
        we = onset - pd.Timedelta(minutes=1)
        feat.loc[ws:we, "target"] = 1

    # 4. Exclude outcome columns from features
    exclude = ["flare_flag", "flare_cv_op", "flare_header_press", "flare_kghr",
                "flare_nm3hr", "flare_mw", "loss_rs_hr",
                "oh_drum_pressure", "normal_pc_op", "target", "ep_grp"]
    feat_cols = [c for c in feat.columns if c not in exclude]

    # 5. Train only on non-flaring rows, time-based split (Jan-Apr train, May test)
    fm = feat[feat["flare_flag"] == 0].dropna(subset=feat_cols + ["target"])
    split = pd.Timestamp("2026-05-01")

    X_tr = fm.loc[fm.index < split, feat_cols].values
    y_tr = fm.loc[fm.index < split, "target"].values
    X_te = fm.loc[fm.index >= split, feat_cols].values
    y_te = fm.loc[fm.index >= split, "target"].values

    print(f"[train_model] Features: {len(feat_cols)}")
    print(f"[train_model] Train: {len(X_tr):,} rows ({y_tr.mean()*100:.1f}% positive)")
    print(f"[train_model] Test:  {len(X_te):,} rows ({y_te.mean()*100:.1f}% positive)")

    # 6. Train Gradient Boosting
    print("\n[train_model] Training Gradient Boosting (this takes 1-3 minutes)...")
    model = GradientBoostingClassifier(
        n_estimators=300, max_depth=4, learning_rate=0.05,
        subsample=0.8, min_samples_leaf=100,
        max_features="sqrt", random_state=42
    )
    model.fit(X_tr, y_tr)

    # 7. Evaluate
    proba = model.predict_proba(X_te)[:, 1]
    auc = roc_auc_score(y_te, proba)
    print(f"\n[train_model] AUC-ROC on May holdout: {auc:.4f}")

    for thresh in [0.40, 0.55, 0.70]:
        pred = (proba >= thresh).astype(int)
        tp = ((pred == 1) & (y_te == 1)).sum()
        fp = ((pred == 1) & (y_te == 0)).sum()
        fn = ((pred == 0) & (y_te == 1)).sum()
        prec = tp / (tp + fp + 1e-9)
        rec = tp / (tp + fn + 1e-9)
        print(f"  threshold {thresh:.2f}: precision={prec:.3f}  recall={rec:.3f}")

    # 8. Save
    os.makedirs(config.MODEL_DIR, exist_ok=True)
    joblib.dump(model, config.MODEL_PATH)
    with open(config.FEAT_COLS_PATH, "w") as f:
        f.write("\n".join(feat_cols))

    print(f"\n[train_model] Saved model to: {config.MODEL_PATH}")
    print(f"[train_model] Saved feature list to: {config.FEAT_COLS_PATH}")
    print("\nDone. You can now run 'python run_prototype.py' without errors.")


if __name__ == "__main__":
    main()
