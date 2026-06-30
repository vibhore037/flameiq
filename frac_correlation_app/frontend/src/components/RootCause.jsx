import React, { useCallback, useEffect, useState } from "react";
import { fetchOperations } from "../api.js";
import { shortTs } from "./MetaStrip.jsx";

const fmtN = (v, d = 0) =>
  v === null || v === undefined ? "—" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d });

export default function RootCause() {
  const [ops, setOps] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [openEp, setOpenEp] = useState(null);

  const load = useCallback(async (force = false) => {
    setLoading(true);
    setError(null);
    try {
      setOps(await fetchOperations({ force }));
    } catch (e) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(false);
  }, [load]);

  const maxKg = ops?.pareto?.length ? Math.max(...ops.pareto.map((p) => p.total_kg || 0)) : 1;

  return (
    <>
      <div className="view-actions">
        <span className="muted small">
          {ops ? `${ops.n_episodes_total} flare episodes attributed` : "Root-cause attribution"}
        </span>
        <button className="btn" onClick={() => load(true)} disabled={loading}>
          {loading ? "Working…" : "↻ Recompute"}
        </button>
      </div>

      {loading && !ops && (
        <div className="card placeholder"><div className="spinner" /><p>Detecting & classifying flare episodes…</p></div>
      )}
      {error && (
        <div className="card error"><h3>Could not load root-cause analysis</h3><p>{error}</p>
          <button className="btn" onClick={() => load(false)}>Retry</button></div>
      )}

      {ops && (
        <div className="grid">
          {/* Pareto */}
          <section className="card">
            <div className="card-head"><h2>Pareto — recurring flare causes</h2></div>
            <p className="muted small">Ranked by share of total flared volume (kg). Bar = total kg; %kg and episode count at right.</p>
            <ol className="pareto-list">
              {ops.pareto.map((p) => (
                <li key={p.cause}>
                  <div className="pareto-row1">
                    <span className="pareto-cause">{p.cause}</span>
                    <span className="pareto-pct">{fmtN(p.pct_kg, 1)}% kg · {p.episodes} ep</span>
                  </div>
                  <div className="pareto-bar-wrap">
                    <span className="pareto-bar" style={{ width: `${Math.max(2, (p.total_kg / maxKg) * 100)}%` }} />
                    <span className="pareto-kg">{fmtN(p.total_kg)} kg</span>
                  </div>
                </li>
              ))}
            </ol>
          </section>

          {/* Episodes + cause + recommendation */}
          <aside className="card">
            <div className="card-head"><h2>Recent episodes & actions</h2></div>
            <p className="muted small">Click an episode for its attributed cause and recommended action.</p>
            <ul className="episode-list">
              {ops.episodes.map((e, i) => (
                <li key={i} className={openEp === i ? "ep open" : "ep"}>
                  <button className="ep-head" onClick={() => setOpenEp(openEp === i ? null : i)}>
                    <span className="ep-time">{shortTs(e.onset, true)}</span>
                    <span className="ep-cause">{e.cause}</span>
                    <span className="ep-kg">{fmtN(e.total_kg)} kg</span>
                  </button>
                  {openEp === i && (
                    <div className="ep-detail">
                      <div className="ep-meta">
                        <span>Duration: {e.duration_min} min</span>
                        <span>Peak: {fmtN(e.peak_kg_hr)} kg/hr</span>
                        <span>Loss: ₹{fmtN(e.loss_rs)}</span>
                        <span>Confidence: {e.confidence}</span>
                      </div>
                      <div className="ep-rec">
                        <strong>Recommended action:</strong> {e.recommendation}
                      </div>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </aside>
        </div>
      )}
    </>
  );
}
