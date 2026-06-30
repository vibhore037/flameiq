import React from "react";

/** Generic key/value strip. `items` is an array of [label, value] pairs. */
export function MetaStrip({ items }) {
  return (
    <div className="metastrip">
      {items.map(([k, v]) => (
        <div className="meta-item" key={k}>
          <span className="meta-k">{k}</span>
          <span className="meta-v" title={String(v)}>
            {v}
          </span>
        </div>
      ))}
    </div>
  );
}

/** Format a backend timestamp ("2026-01-01 00:00:00" or ISO) as a short date. */
export function shortTs(s, withTime = false) {
  if (!s) return "—";
  const d = new Date(s.includes("T") ? s : s.replace(" ", "T"));
  if (Number.isNaN(d.getTime())) return s;
  const date = d.toISOString().slice(0, 10);
  return withTime ? `${date} ${d.toISOString().slice(11, 16)}` : date;
}
