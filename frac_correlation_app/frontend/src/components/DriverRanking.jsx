import React, { useMemo, useState } from "react";
import { correlationColor } from "../colors.js";

const METHODS = [
  ["composite", "Composite"],
  ["pearson", "Pearson"],
  ["spearman", "Spearman"],
  ["mutual_info", "Mutual info"],
  ["model_importance", "Model"],
];

// Signed methods get the diverging blue↔red scale; unsigned use a flat accent.
const SIGNED = new Set(["pearson", "spearman"]);

export default function DriverRanking({ drivers }) {
  const [method, setMethod] = useState("composite");

  const { rows, maxAbs } = useMemo(() => {
    const valid = drivers.filter((d) => d[method] !== null && d[method] !== undefined);
    const signed = SIGNED.has(method);
    const sorted = [...valid].sort((a, b) =>
      signed ? Math.abs(b[method]) - Math.abs(a[method]) : b[method] - a[method]
    );
    const maxAbs = Math.max(1e-9, ...sorted.map((d) => Math.abs(d[method])));
    return { rows: sorted, maxAbs };
  }, [drivers, method]);

  const signed = SIGNED.has(method);

  return (
    <div className="ranking">
      <div className="card-head">
        <h2>Upstream drivers — influence on flare valve</h2>
        <div className="seg">
          {METHODS.map(([k, lab]) => (
            <button
              key={k}
              className={method === k ? "seg-btn active" : "seg-btn"}
              onClick={() => setMethod(k)}
              title={`Sort by ${lab}`}
            >
              {lab}
            </button>
          ))}
        </div>
      </div>

      <ol className="rank-list">
        {rows.map((d, i) => {
          const v = d[method];
          const frac = signed ? Math.abs(v) : v / maxAbs; // 0..1 bar width
          const bg = signed ? correlationColor(v) : "var(--accent)";
          return (
            <li key={d.feature} title={tooltip(d)}>
              <span className="rank-no">{i + 1}</span>
              <span className="rank-name">{d.label}</span>
              <span className="rank-bar-wrap">
                <span
                  className="rank-bar"
                  style={{ width: `${Math.max(2, frac * 100)}%`, background: bg }}
                />
                <span className="rank-val">{fmt(v)}</span>
              </span>
            </li>
          );
        })}
      </ol>
      <p className="muted small ranking-note">
        {signed
          ? "Bar = |value|; colour shows sign (blue −, red +)."
          : "Bar scaled to the strongest signal in this view."}{" "}
        Composite = mean of each method's normalized rank.
      </p>
    </div>
  );
}

function fmt(v) {
  if (v === null || v === undefined) return "—";
  return v.toFixed(3);
}

function tooltip(d) {
  return (
    `${d.label} (${d.feature})\n` +
    `composite ${fmt(d.composite)} · pearson ${fmt(d.pearson)} · ` +
    `spearman ${fmt(d.spearman)} · MI ${fmt(d.mutual_info)} · ` +
    `model ${fmt(d.model_importance)}`
  );
}
