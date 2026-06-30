import React, { useCallback, useEffect, useState } from "react";
import { fetchAnomaly } from "../api.js";
import { MetaStrip, shortTs } from "./MetaStrip.jsx";
import TimeSeriesChart from "./TimeSeriesChart.jsx";

export default function EarlyWarningView() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // on mount: cached-only so the page never blocks on the multi-minute training.
  // Recompute / "Compute" buttons trigger the full compute on demand.
  const load = useCallback(async ({ force = false, cachedOnly = false } = {}) => {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchAnomaly({ force, cachedOnly }));
    } catch (e) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load({ cachedOnly: true });
  }, [load]);

  const notComputed = data && data.status === "not_computed";
  const c = notComputed ? null : data?.current;
  const v = notComputed ? null : data?.validation;

  return (
    <>
      <div className="view-actions">
        <span className="muted small">
          Predicting: <strong>{data ? data.target_label : "flare-side valve"}</strong>
          {data && !data.supervised && " · supervised model unavailable (too few episodes)"}
        </span>
        <button className="btn" onClick={() => load({ force: true })} disabled={loading}>
          {loading ? "Working…" : "↻ Recompute"}
        </button>
      </div>

      {notComputed && !loading && (
        <div className="card placeholder">
          <p>The early-warning model hasn't been built for this workbook yet.</p>
          <p className="muted small">
            Computing trains the model once (several minutes) and caches it to disk so it
            loads instantly afterwards.
          </p>
          <button className="btn" onClick={() => load({ force: false })}>Compute early-warning model</button>
        </div>
      )}

      {data && !notComputed && (
        <MetaStrip
          items={[
            ["Rows", Number(data.n_rows).toLocaleString()],
            ["From", shortTs(data.time_start)],
            ["To", shortTs(data.time_end)],
            ["Horizon", `${data.horizon_min} min`],
            ["Split", shortTs(data.split)],
            ["Computed", shortTs(data.computed_at, true)],
          ]}
        />
      )}

      {loading && !data && (
        <div className="card placeholder">
          <div className="spinner" />
          <p>Building features, fitting the model and back-testing…</p>
          <p className="muted small">First run trains on the historian — can take a few minutes.</p>
        </div>
      )}

      {error && (
        <div className="card error">
          <h3>Could not load early-warning model</h3>
          <p>{error}</p>
          <button className="btn" onClick={() => load({ cachedOnly: true })}>
            Retry
          </button>
        </div>
      )}

      {data && !notComputed && (
        <div className="grid">
          <section className="card">
            <h2>Early-warning score over time</h2>
            <TimeSeriesChart
              series={data.series}
              episodes={data.episodes}
              watch={data.watch}
              warning={data.warning}
              split={data.split}
            />
          </section>

          <aside className="side-stack">
            {c && (
              <div className={`card status-banner status-${c.level}`}>
                <span className="status-level">{c.level}</span>
                <span className="status-score">{fmt(c.fused)}</span>
                <span className="status-sub muted small">
                  fused at {shortTs(c.timestamp, true)} · U {fmt(c.unsup)} · S {fmt(c.sup)}
                </span>
                {c.dominant_group && (
                  <span className="status-sub small">
                    Dominant tier: <strong>{c.dominant_group}</strong>
                  </span>
                )}
                <ul className="contrib-list">
                  {c.top_drivers.map((d) => (
                    <li key={d.feature}>
                      <span className="contrib-name">{d.label}</span>
                      <span className="contrib-bar-wrap">
                        <span
                          className="contrib-bar"
                          style={{ width: `${(d.contribution ?? 0) * 100}%` }}
                        />
                        <span className="contrib-val">
                          {Math.round((d.contribution ?? 0) * 100)}%
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="card">
              <h2>Back-test (held-out)</h2>
              {v && v.n_episodes > 0 ? (
                <>
                  <div className="bt-stats">
                    <Stat k="Detection" val={pct(v.detection_rate)} sub={`${v.n_detected}/${v.n_episodes} episodes`} />
                    <Stat k="Median lead" val={v.median_lead_min != null ? `${v.median_lead_min} min` : "—"} />
                    <Stat k="False alarms" val={v.false_alarms_per_day != null ? `${v.false_alarms_per_day}/day` : "—"} sub={`${v.false_alarms} total`} />
                  </div>
                  <p className="muted small">
                    Validation {shortTs(v.period_start)} → {shortTs(v.period_end)}. A warning
                    counts if an alarm fires within 180 min before onset.
                    {v.alarm && (
                      <>
                        {" "}Alarm debounce: persist {v.alarm.persist_min} min, cooldown{" "}
                        {v.alarm.cooldown_min} min, WARNING {v.alarm.warning}.
                      </>
                    )}
                  </p>
                  {v.train && (
                    <p className="muted small">
                      Generalization (not overfit): train {pct(v.train.detection_rate)} detect ·{" "}
                      {v.train.false_alarms_per_day}/day FA vs val {pct(v.detection_rate)} detect ·{" "}
                      {v.false_alarms_per_day}/day FA.
                    </p>
                  )}
                  <table className="bt-table">
                    <thead>
                      <tr><th>Episode onset</th><th className="num">Lead (min)</th></tr>
                    </thead>
                    <tbody>
                      {v.per_episode.map((p, i) => (
                        <tr key={i} className={p.detected ? "" : "bt-miss"}>
                          <td>{shortTs(p.onset, true)}</td>
                          <td className="num">{p.detected ? p.lead_min : "missed"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              ) : (
                <p className="muted small">No flare episodes in the held-out period to validate against.</p>
              )}
            </div>

            {data.leadlag && data.leadlag.length > 0 && (
              <div className="card">
                <h2>Lead/lag — minutes ahead</h2>
                <p className="muted small">
                  When each signal's deviation peaks relative to flaring (train period).
                  Bigger lead = more warning time.
                </p>
                <table className="bt-table">
                  <thead>
                    <tr><th>Signal</th><th className="num">Lead (min)</th><th className="num">corr</th></tr>
                  </thead>
                  <tbody>
                    {data.leadlag.map((r) => (
                      <tr key={r.feature}>
                        <td>{r.label}</td>
                        <td className="num">{r.lead_min}</td>
                        <td className="num">{r.corr != null ? r.corr.toFixed(2) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </aside>
        </div>
      )}
    </>
  );
}

function Stat({ k, val, sub }) {
  return (
    <div className="bt-stat">
      <span className="bt-k">{k}</span>
      <span className="bt-v">{val}</span>
      {sub && <span className="bt-sub muted small">{sub}</span>}
    </div>
  );
}

function fmt(v) {
  return v === null || v === undefined ? "—" : v.toFixed(2);
}
function pct(v) {
  return v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
}
