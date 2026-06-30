import React from "react";
import { correlationColor } from "../colors.js";

/**
 * Control-loop signals that sit right next to the target (overhead pressure +
 * fuel-gas valve). They dominate any ranking but are NOT upstream disturbances,
 * so they're shown apart from the driver list.
 */
export default function ProximatePanel({ proximate }) {
  return (
    <div className="prox-panel">
      <h2>Control-loop (proximate)</h2>
      <p className="muted small">
        Sits next to the target — not an upstream disturbance.
      </p>
      <ul className="prox-list">
        {proximate.map((p) => (
          <li key={p.feature}>
            <span className="prox-name">{p.label}</span>
            <div className="prox-metrics">
              {[
                ["Pearson", p.pearson],
                ["Spearman", p.spearman],
                ["MI", p.mutual_info],
              ].map(([k, v]) => (
                <span className="prox-metric" key={k}>
                  <span className="prox-k">{k}</span>
                  <span
                    className="prox-v"
                    style={{
                      color:
                        k === "MI"
                          ? "var(--ink)"
                          : correlationColor(v ?? 0),
                    }}
                  >
                    {v === null || v === undefined ? "—" : v.toFixed(3)}
                  </span>
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
