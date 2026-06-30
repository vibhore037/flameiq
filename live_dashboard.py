"""
live_dashboard.py
==================
Real-time web dashboard for the DHT flare prediction system.
Reads outputs/live_log.csv (which live_monitor.py writes to every
minute) and displays a self-refreshing operator console.

USAGE
-----
1. Install Streamlit ONCE:
       pip install streamlit

2. Make sure live_monitor.py is running in another window/scheduler
   (this dashboard only reads what the monitor writes -- it does not
   call the model itself, so it's fast and safe to leave open).

3. Launch the dashboard:
       streamlit run live_dashboard.py

   This opens a browser at http://localhost:8501 with the dashboard.
   It auto-refreshes every 30 seconds.

   To share with other operators on the plant network, run instead:
       streamlit run live_dashboard.py --server.address 0.0.0.0

   Then they can access it from any browser at
   http://<your-machine-ip>:8501


WHAT IT SHOWS
-------------
  - Live risk score gauge (color-coded: green / amber / orange / red)
  - 12-hour risk trend line
  - Current alert level + recommended action
  - Top 3 signals driving the current score
  - Live flow rate and cost (Rs/hr)
  - Today's flaring summary (kg, Rs lost, minutes)
"""

import os
import sys
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

LIVE_LOG = os.path.join(config.OUTPUT_DIR, "live_log.csv")
REFRESH_SEC = 30


# ----------------------------------------------------------------------
# PAGE SETUP
# ----------------------------------------------------------------------
st.set_page_config(
    page_title="DHT Flare Intelligence",
    page_icon="🔥",
    layout="wide",
)

st.markdown("""
<style>
    .block-container { padding-top: 1rem; padding-bottom: 0rem; }
    .stMetric { background-color: #1e2535; padding: 10px; border-radius: 8px; }
    .alert-normal   { background:#052e16; border-left:4px solid #22c55e; padding:10px 14px; border-radius:6px; color:#86efac; }
    .alert-watch    { background:#1c1200; border-left:4px solid #f59e0b; padding:10px 14px; border-radius:6px; color:#fcd34d; }
    .alert-advisory { background:#431407; border-left:4px solid #f97316; padding:10px 14px; border-radius:6px; color:#fed7aa; }
    .alert-warning  { background:#450a0a; border-left:4px solid #ef4444; padding:10px 14px; border-radius:6px; color:#fca5a5; }
</style>
""", unsafe_allow_html=True)

# Auto-refresh every REFRESH_SEC seconds
st.markdown(f'<meta http-equiv="refresh" content="{REFRESH_SEC}">', unsafe_allow_html=True)


# ----------------------------------------------------------------------
# HEADER
# ----------------------------------------------------------------------
col1, col2 = st.columns([3, 1])
with col1:
    st.title("🔥 DHT Fractionator – Flare Intelligence")
    st.caption("HPCL Mumbai Refinery · Real-time risk monitoring + cost accounting")
with col2:
    st.metric("Last refresh", datetime.now().strftime("%H:%M:%S"))


# ----------------------------------------------------------------------
# LOAD LIVE LOG
# ----------------------------------------------------------------------
if not os.path.exists(LIVE_LOG):
    st.error(f"No live log found at {LIVE_LOG}. Start `live_monitor.py` first.")
    st.stop()

log = pd.read_csv(LIVE_LOG)
if len(log) == 0:
    st.warning("Live log is empty -- waiting for the first prediction cycle.")
    st.stop()

log["log_timestamp"] = pd.to_datetime(log["log_timestamp"])
latest = log.iloc[-1]


# ----------------------------------------------------------------------
# ROW 1: Risk gauge, alert level, and recommended action
# ----------------------------------------------------------------------
c1, c2 = st.columns([1, 1.4])

with c1:
    score = float(latest["risk_smoothed"])
    if   score >= config.THRESH_WARNING:  color, level = "#ef4444", "WARNING"
    elif score >= config.THRESH_ADVISORY: color, level = "#f97316", "ADVISORY"
    elif score >= config.THRESH_WATCH:    color, level = "#f59e0b", "WATCH"
    else:                                  color, level = "#22c55e", "NORMAL"

    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=score,
        number={"font": {"size": 48, "color": color}, "valueformat": ".3f"},
        gauge={
            "axis": {"range": [0, 1], "tickwidth": 1},
            "bar": {"color": color, "thickness": 0.3},
            "steps": [
                {"range": [0, 0.40],  "color": "#052e16"},
                {"range": [0.40, 0.60], "color": "#1c1200"},
                {"range": [0.60, 0.75], "color": "#431407"},
                {"range": [0.75, 1.0],  "color": "#450a0a"},
            ],
            "threshold": {"line": {"color": "white", "width": 2}, "value": score},
        },
        title={"text": "Risk Score (0 – 1)"},
    ))
    fig.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=10),
                       paper_bgcolor="rgba(0,0,0,0)", font_color="#e2e8f0")
    st.plotly_chart(fig, use_container_width=True)

with c2:
    actions = {
        "NORMAL":   "✅ NORMAL — No action required.",
        "WATCH":    "⚠️ WATCH — possible flare in 45–90 min. Monitor inlet temp, PA delta, steam flow.",
        "ADVISORY": "🟠 ADVISORY — possible flare in 20–45 min. Adjust PA flow, check condenser duty, review steam header.",
        "WARNING":  "🚨 WARNING — possible flare in 5–20 min. Immediate intervention. Notify shift engineer.",
    }
    css = {"NORMAL": "alert-normal", "WATCH": "alert-watch",
            "ADVISORY": "alert-advisory", "WARNING": "alert-warning"}[level]
    st.markdown(f"<div class='{css}'><h3 style='margin:0'>{level}</h3>"
                 f"<p style='margin:6px 0 0 0'>{actions[level]}</p></div>",
                 unsafe_allow_html=True)

    st.write("")
    st.markdown("**Top signals driving the score right now:**")
    for i in [1, 2, 3]:
        feat = latest.get(f"top_feature_{i}", "")
        val = latest.get(f"top_feature_{i}_val", "")
        st.markdown(f"&nbsp;&nbsp;**{i}.** `{feat}` &nbsp;=&nbsp; **{val}**")


# ----------------------------------------------------------------------
# ROW 2: Live cost metrics
# ----------------------------------------------------------------------
st.divider()
c3, c4, c5, c6 = st.columns(4)

flow_kg = float(latest["current_flow_kghr"])
cost_hr = float(latest["current_cost_rs_hr"])

c3.metric("Current flare flow", f"{flow_kg:,.0f} kg/hr")
c4.metric("Current cost", f"₹ {cost_hr:,.0f} /hr")

# Today's cumulative (if log has today's data)
today = pd.Timestamp(datetime.now().date())
today_log = log[log["log_timestamp"] >= today]
if len(today_log) > 1:
    today_kg   = today_log["current_flow_kghr"].sum() / 60     # kg/hr × 1 min / 60 = kg per minute
    today_cost = today_log["current_cost_rs_hr"].sum() / 60
    c5.metric("Today flared", f"{today_kg:,.0f} kg")
    c6.metric("Today cost", f"₹ {today_cost:,.0f}")
else:
    c5.metric("Today flared", "—")
    c6.metric("Today cost", "—")


# ----------------------------------------------------------------------
# ROW 3: Risk trend (last 12 hours)
# ----------------------------------------------------------------------
st.divider()
st.subheader("Risk trend — last 12 hours")
cutoff = log["log_timestamp"].max() - timedelta(hours=12)
trend = log[log["log_timestamp"] >= cutoff].copy()

if len(trend) > 1:
    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(
        x=trend["log_timestamp"], y=trend["risk_score"],
        mode="lines", line=dict(color="#94a3b8", width=1),
        name="raw risk", opacity=0.45
    ))
    fig2.add_trace(go.Scatter(
        x=trend["log_timestamp"], y=trend["risk_smoothed"],
        mode="lines", line=dict(color="#3b82f6", width=2.5),
        name="smoothed (3-min avg)"
    ))
    # Threshold lines
    for thresh, label, col in [(config.THRESH_WATCH,    "WATCH",    "#f59e0b"),
                                 (config.THRESH_ADVISORY, "ADVISORY", "#f97316"),
                                 (config.THRESH_WARNING,  "WARNING",  "#ef4444")]:
        fig2.add_hline(y=thresh, line_dash="dot", line_color=col, opacity=0.6,
                        annotation_text=label, annotation_position="right")
    fig2.update_layout(
        height=320, margin=dict(l=20, r=20, t=20, b=20),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font_color="#e2e8f0",
        yaxis=dict(range=[0, 1], title="Risk score"),
        xaxis=dict(title="Time"),
        legend=dict(orientation="h", y=-0.15),
    )
    st.plotly_chart(fig2, use_container_width=True)
else:
    st.info("Not enough data for trend chart yet — need at least 2 cycles.")


# ----------------------------------------------------------------------
# ROW 4: Recent alerts log
# ----------------------------------------------------------------------
st.divider()
st.subheader("Recent alerts (last 50 entries above WATCH threshold)")
alerts = log[log["alert_level"] != "NORMAL"].tail(50).iloc[::-1]
if len(alerts) > 0:
    show_cols = ["log_timestamp", "alert_level", "risk_smoothed",
                  "current_flow_kghr", "top_feature_1", "top_feature_1_val"]
    st.dataframe(alerts[show_cols], use_container_width=True, hide_index=True)
else:
    st.success("No alerts in the recent log -- system has been in NORMAL state.")


# ----------------------------------------------------------------------
# FOOTER
# ----------------------------------------------------------------------
st.divider()
st.caption(f"Reading from: `{LIVE_LOG}`  ·  Total log entries: {len(log):,}  "
            f"·  Page auto-refreshes every {REFRESH_SEC}s")
