import React, { useState } from "react";

const METRICS = [
  ["multiple_r", "Group correlation (R)", "Multiple correlation of the whole group with the valve (0–1)."],
  ["gb_r2", "Standalone R²", "Variance of the valve a model explains using only this group (held-out)."],
  ["group_importance", "Unique contribution", "Drop in the full model's R² when the whole group is shuffled — value beyond the other groups."],
];

/**
 * Group influence by actionability tier. Groups are ordered most → least lead
 * time: a strong signal in an upper group means more time to act on the flare.
 */
export default function GroupInfluence({ groups }) {
  const [metric, setMetric] = useState("multiple_r");
  const desc = METRICS.find(([k]) => k === metric)[2];
  const max = Math.max(1e-9, ...groups.map((g) => g[metric] ?? 0));

  return (
    <div className="groups">
      <div className="card-head">
        <h2>Group influence — by time to act</h2>
        <div className="seg">
          {METRICS.map(([k, lab]) => (
            <button
              key={k}
              className={metric === k ? "seg-btn active" : "seg-btn"}
              onClick={() => setMetric(k)}
              title={lab}
            >
              {lab}
            </button>
          ))}
        </div>
      </div>

      <ul className="group-list">
        {groups.map((g, i) => {
          const v = g[metric] ?? 0;
          // multiple_r is already 0..1; the others scale to the strongest group.
          const frac = metric === "multiple_r" ? v : v / max;
          return (
            <li key={g.key}>
              <div className="group-head">
                <span className={`lead-badge lead-${i}`}>{g.lead}</span>
                <span className="group-name">{g.name}</span>
                <span className="group-val">{v.toFixed(3)}</span>
              </div>
              <div className="group-bar-wrap">
                <span
                  className={`group-bar lead-${i}`}
                  style={{ width: `${Math.max(2, frac * 100)}%` }}
                />
              </div>
              <div className="group-meta muted small">
                {g.n_signals} signals · top: {g.top_signal}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="muted small ranking-note">{desc}</p>
    </div>
  );
}
