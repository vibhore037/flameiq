"""
predictor.py
============
Step 3 of the pipeline: load the trained model and score a window of
historian data, producing a risk score (0-1) and an alert level.

Usage:
    from predictor import predict_risk
    result = predict_risk(raw_df)
    print(result)   # {'risk_score': 0.42, 'alert_level': 'WATCH', ...}
"""

import os
import sys
import joblib
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from feature_engine import latest_feature_row, get_feature_columns


_model_cache = None


def load_model():
    """Loads the trained model from disk (cached after first call)."""
    global _model_cache
    if _model_cache is None:
        print(f"[predictor] Loading model from {config.MODEL_PATH}")
        _model_cache = joblib.load(config.MODEL_PATH)
    return _model_cache


def alert_level(risk_score: float) -> str:
    """Maps a risk score to an alert level using config.py thresholds."""
    if risk_score >= config.THRESH_WARNING:
        return "WARNING"
    elif risk_score >= config.THRESH_ADVISORY:
        return "ADVISORY"
    elif risk_score >= config.THRESH_WATCH:
        return "WATCH"
    else:
        return "NORMAL"


def top_contributing_features(model, X_row: pd.DataFrame, n: int = 5) -> list:
    """
    Returns the top-n features by (feature_importance x deviation from
    the row's own value scaled) -- a lightweight proxy for "what's driving
    this specific prediction" without needing the shap library.

    For a more rigorous explanation (recommended for the operator-facing
    alert message), install shap and use shap.TreeExplainer instead --
    see the comment at the bottom of this function.
    """
    importances = model.feature_importances_
    feat_cols = X_row.columns.tolist()
    values = X_row.iloc[0].values

    # Simple heuristic: importance-weighted absolute value, normalized.
    # This highlights features that are BOTH influential AND currently
    # showing a large magnitude (likely the ones moving the needle).
    scored = sorted(
        zip(feat_cols, importances, values),
        key=lambda t: -(t[1] * abs(t[2]) if pd.notna(t[2]) else 0)
    )
    return [{"feature": f, "importance": float(imp), "current_value": float(v) if pd.notna(v) else None}
             for f, imp, v in scored[:n]]

    # ---- For production: replace this function body with -------------
    # import shap
    # explainer = shap.TreeExplainer(model)
    # shap_values = explainer.shap_values(X_row)
    # This gives a mathematically rigorous per-prediction explanation,
    # which should be used to drive the natural-language alert message
    # (Priority 2 gap discussed previously).
    # ---------------------------------------------------------------


def predict_risk(df: pd.DataFrame) -> dict:
    """
    Scores the most recent timestamp in `df` and returns the risk score,
    alert level, and the top contributing features.

    Parameters
    ----------
    df : pd.DataFrame
        At least config.HISTORY_MIN minutes of raw historian data,
        as returned by data_fetcher.fetch_historian_data() or
        data_fetcher.fetch_latest_window().

    Returns
    -------
    dict
        {
          'timestamp': <pd.Timestamp>,
          'risk_score': <float, 0-1>,
          'alert_level': <'NORMAL'|'WATCH'|'ADVISORY'|'WARNING'>,
          'top_features': [ {feature, importance, current_value}, ... ]
        }
    """
    model = load_model()
    X_row = latest_feature_row(df)

    risk_score = float(model.predict_proba(X_row.values)[0, 1])
    level = alert_level(risk_score)
    top_feats = top_contributing_features(model, X_row, n=5)

    result = {
        "timestamp": df.index.max(),
        "risk_score": round(risk_score, 4),
        "alert_level": level,
        "top_features": top_feats,
    }
    return result


def predict_risk_series(df: pd.DataFrame) -> pd.Series:
    """
    Scores EVERY timestamp in `df` (not just the latest) -- useful for
    backtesting or plotting a risk score trend over a historical period.
    Requires config.HISTORY_MIN minutes of warm-up data at the start,
    so the first ~90 rows of the returned series will be NaN.
    """
    from feature_engine import build_features

    model = load_model()
    feat = build_features(df)
    feat_cols = get_feature_columns()
    X = feat[feat_cols]

    valid = X.dropna()
    proba = model.predict_proba(valid.values)[:, 1]
    return pd.Series(proba, index=valid.index, name="risk_score")


if __name__ == "__main__":
    from data_fetcher import fetch_latest_window
    df = fetch_latest_window()
    result = predict_risk(df)

    print(f"\n=== Risk Assessment @ {result['timestamp']} ===")
    print(f"Risk score:  {result['risk_score']}")
    print(f"Alert level: {result['alert_level']}")
    print(f"\nTop contributing signals:")
    for f in result["top_features"]:
        print(f"  {f['feature']:30s}  value={f['current_value']:.3f}  importance={f['importance']:.4f}")
