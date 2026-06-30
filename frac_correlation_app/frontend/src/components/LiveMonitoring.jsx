import React, { useCallback, useEffect, useRef, useState } from "react";
import { fetchOperations, fetchAnomaly, fetchRiskNow } from "../api.js";
import { shortTs } from "./MetaStrip.jsx";
import RiskGauge from "./RiskGauge.jsx";

const fmtN = (v, d = 0) =>
  v === null || v === undefined ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
const fmtRs = (v) => (v === null || v === undefined ? "—" : "₹" + fmtN(v));
const fmtVal = (v) => (v === null || v === undefined ? "" : Number(v).toLocaleString(undefined, { maximumFractionDigits: 3 }));

const POLL_MS = 60_000; // re-fetch every 60s; backend recomputes only when the workbook changes

export default function LiveMonitoring() {
  const [ops, setOps] = useState(null);
  const [risk, setRisk] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [riskLoading, setRiskLoading] = useState(true);
  const [auto, setAuto] = useState(true);
  const [lastSync, setLastSync] = useState(null);
  const timer = useRef(null);

  // background refresh: cheap when the workbook hasn't changed (backend serves cache),
  // picks up new data when the 10-min refresher has re-saved the Excel.
  const refresh = useCallback(async (force = false) => {
    try {
      setOps(await fetchOperations({ force }));
      setError(null);
    } catch (e) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
    try {
      setRisk(await fetchRiskNow({ force }));   // fast live scoring against the trained model
    } catch {
      /* keep previous risk */
    } finally {
      setRiskLoading(false);
      setLastSync(new Date());
    }
  }, []);

  // train the model once (heavy) when it isn't built yet
  const computeRisk = useCallback(async () => {
    setRiskLoading(true);
    try {
      await fetchAnomaly({ force: false });   // trains + persists the model bundle
      setRisk(await fetchRiskNow({ force: true }));
    } catch { /* ignore */ } finally { setRiskLoading(false); }
  }, []);

  useEffect(() => {
    refresh(false);
  }, [refresh]);

  // polling loop (paused when the tab is hidden or auto-refresh is off)
  useEffect(() => {
    if (!auto) return;
    const tick = () => { if (!document.hidden) refresh(false); };
    timer.current = setInterval(tick, POLL_MS);
    const onVis = () => { if (!document.hidden) refresh(false); };
    document.addEventListener("visibilitychange", onVis);
    return () => { clearInterval(timer.current); document.removeEventListener("visibilitychange", onVis); };
  }, [auto, refresh]);

  const load = refresh; // alias for retry button

  if (loading && !ops) {
    return <div className="card placeholder"><div className="spinner" /><p className="muted small">Loading flare accounting…</p></div>;
  }
  if (error) {
    return <div className="card error"><h3>Could not load live monitoring</h3><p>{error}</p>
      <button className="btn" onClick={() => load(false)}>Retry</button></div>;
  }
  if (!ops) return null;

  const notReady = !risk || risk.status === "not_trained" || risk.status === "insufficient_data";
  const c = notReady ? null : risk.current;

  return (
    <>
      <div className="view-actions live-bar">
        <span className={`live-pill${auto ? " on" : ""}`} title="Auto-refresh every 60s; recomputes when the workbook updates">
          <span className="live-dot" /> {auto ? "LIVE" : "PAUSED"}
        </span>
        <span className="muted small">
          Data through {shortTs(ops.data_end, true)}
          {lastSync && ` · synced ${lastSync.toLocaleTimeString()}`}
        </span>
        <label className="toggle">
          <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
          Auto-refresh
        </label>
        <button className="btn" onClick={() => refresh(true)} disabled={loading}>{loading ? "Working…" : "↻ Refresh now"}</button>
      </div>

      {/* HERO: gauge + status + top signals */}
      <div className="hero">
        <div className="card hero-gauge">
          <RiskGauge value={c?.fused} watch={risk?.watch ?? 0.4} warning={risk?.warning ?? 0.75} level={c?.level} />
        </div>

        <div className="hero-right">
          <StatusBanner risk={risk} loading={riskLoading} notComputed={notReady} onCompute={computeRisk} />
          {c && (
            <div className="card signals-card">
              <h3 className="signals-title">Top signals driving the score right now</h3>
              <ol className="signals-list">
                {c.top_drivers.slice(0, 4).map((d, i) => (
                  <li key={d.feature}>
                    <span className="sig-no">{i + 1}.</span>
                    <code className="sig-name">{d.feature}</code>
                    {d.current_value != null && <span className="sig-eq">= {fmtVal(d.current_value)}</span>}
                    <span className="sig-tag">{d.group}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      </div>

      {/* KPI strip */}
      <div className="kpi-strip">
        <KpiTile label="Current flare flow" value={`${fmtN(ops.current.flare_kghr)}`} unit="kg/hr" tone={ops.current.flaring ? "bad" : "ok"} />
        <KpiTile label="Current cost" value={fmtRs(ops.current.loss_rs_per_hr)} unit="/hr" tone={ops.current.flaring ? "bad" : "ok"} />
        <KpiTile label="Today flared" value={`${fmtN(ops.today?.flare_kg)}`} unit="kg" />
        <KpiTile label="Today cost" value={fmtRs(ops.today?.loss_rs)} unit="" />
      </div>

      {/* Week / Month + reduction */}
      <div className="kpi-grid">
        <PeriodCard title="Last 7 days" p={ops.week} />
        <PeriodCard title="Last 30 days" p={ops.month} />
        <ReductionCard title="Avoidable (30-day scenario)" p={ops.month} factors={ops.factors} />
      </div>
    </>
  );
}

function StatusBanner({ risk, loading, notComputed, onCompute }) {
  if (loading) {
    return <div className="card status-banner">
      <span className="muted small">{notComputed ? "Training flare-risk model (one-time)…" : "Loading risk…"}</span></div>;
  }
  if (notComputed) {
    return <div className="card status-banner">
      <div className="risk-head"><span className="status-level">RISK MODEL</span>
        <button className="btn" onClick={onCompute}>Compute real-time risk</button></div>
      <span className="muted small">Not built for this workbook yet — KPIs below are live now.</span></div>;
  }
  const c = risk.current;
  const lead = risk.validation?.median_lead_min;
  const msg = c.level === "WARNING" ? "⚠ Predictive alert — flaring likely. Act now."
    : c.level === "WATCH" ? "Elevated — monitor closely." : "NORMAL — No action required.";
  return (
    <div className={`card status-banner big status-${c.level}`}>
      <span className="status-level">{c.level}</span>
      <span className="status-msg">{msg}</span>
      {lead != null && <span className="muted small">Model warns ~{Math.round(lead)} min ahead (≥10 min target) · {shortTs(c.timestamp, true)}</span>}
    </div>
  );
}

function KpiTile({ label, value, unit, tone }) {
  return (
    <div className={`card kpi-tile${tone ? " kpi-" + tone : ""}`}>
      <span className="kpi-tile-label">{label}</span>
      <span className="kpi-tile-value">{value}<span className="kpi-tile-unit">{unit}</span></span>
    </div>
  );
}

function PeriodCard({ title, p }) {
  return (
    <div className="card kpi-card">
      <h3 className="kpi-title">{title}</h3>
      <div className="kpi-rows">
        <Row k="Flared" v={`${fmtN(p.flare_kg)} kg`} />
        <Row k="Loss" v={fmtRs(p.loss_rs)} />
        <Row k="Flaring time" v={`${fmtN(p.flaring_minutes)} min`} />
        <Row k="CO₂" v={`${fmtN(p.co2_tonnes, 1)} t`} />
      </div>
    </div>
  );
}

function ReductionCard({ title, p, factors }) {
  return (
    <div className="card kpi-card kpi-ok">
      <h3 className="kpi-title">{title}</h3>
      <div className="kpi-rows">
        <Row k="Loss avoidable" v={<span className="kpi-accent">{fmtRs(p.avoidable_loss_rs)}</span>} />
        <Row k="Energy saved" v={<span className="kpi-accent">{fmtN(p.avoidable_energy_mwh, 1)} MWh</span>} />
        <Row k="CO₂ avoided" v={<span className="kpi-accent">{fmtN(p.avoidable_co2_tonnes, 1)} t</span>} />
      </div>
      <p className="muted small" style={{ marginTop: 8 }}>
        Scenario: {Math.round((factors.detection_rate ?? 0) * 100)}% detected × {Math.round((factors.mitigation_fraction ?? 0) * 100)}% acted on.
      </p>
    </div>
  );
}

function Row({ k, v }) {
  return <div className="kpi-row"><span className="kpi-k">{k}</span><span className="kpi-v">{v}</span></div>;
}
