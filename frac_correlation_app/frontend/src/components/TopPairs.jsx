import React, { useMemo, useState } from "react";
import { correlationColor } from "../colors.js";

/**
 * Ranks the strongest variable pairs by |r| (upper triangle only, so each
 * pair appears once and self-correlations are skipped).
 */
export default function TopPairs({ labels, matrix, limit = 15 }) {
  const [mode, setMode] = useState("abs"); // abs | pos | neg

  const pairs = useMemo(() => {
    const out = [];
    for (let i = 0; i < labels.length; i++) {
      for (let j = i + 1; j < labels.length; j++) {
        const r = matrix[i][j];
        if (r === null || Number.isNaN(r)) continue;
        out.push({ a: labels[i], b: labels[j], r });
      }
    }
    const sorted = [...out];
    if (mode === "abs") sorted.sort((x, y) => Math.abs(y.r) - Math.abs(x.r));
    else if (mode === "pos") sorted.sort((x, y) => y.r - x.r);
    else sorted.sort((x, y) => x.r - y.r);
    return sorted.slice(0, limit);
  }, [labels, matrix, mode, limit]);

  return (
    <div className="toppairs">
      <div className="toppairs-head">
        <h2>Strongest relationships</h2>
        <div className="seg">
          {[
            ["abs", "|r|"],
            ["pos", "+"],
            ["neg", "−"],
          ].map(([k, lab]) => (
            <button
              key={k}
              className={mode === k ? "seg-btn active" : "seg-btn"}
              onClick={() => setMode(k)}
            >
              {lab}
            </button>
          ))}
        </div>
      </div>

      <ol className="pair-list">
        {pairs.map((p, idx) => (
          <li key={idx}>
            <span className="pair-names">
              {p.a} <span className="muted">×</span> {p.b}
            </span>
            <span className="pair-bar-wrap">
              <span
                className="pair-bar"
                style={{
                  width: `${Math.abs(p.r) * 100}%`,
                  background: correlationColor(p.r),
                }}
              />
              <span className="pair-val">{p.r.toFixed(3)}</span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
