import React from "react";

/**
 * Semicircular risk gauge (0–1). Green (normal) → amber (watch) → red (warning),
 * split at the model thresholds. Big value in the centre, a marker at the reading.
 */
const CX = 170, CY = 160, R = 132, SW = 26;

function polar(v) {
  const ang = (180 - 180 * Math.max(0, Math.min(1, v))) * (Math.PI / 180);
  return { x: CX + R * Math.cos(ang), y: CY - R * Math.sin(ang) };
}
function arc(v0, v1) {
  const a = polar(v0), b = polar(v1);
  return `M ${a.x.toFixed(1)} ${a.y.toFixed(1)} A ${R} ${R} 0 0 1 ${b.x.toFixed(1)} ${b.y.toFixed(1)}`;
}

export default function RiskGauge({ value, watch = 0.4, warning = 0.75, level }) {
  const v = value == null ? null : Math.max(0, Math.min(1, value));
  const zoneColor =
    v == null ? "var(--muted)" : v >= warning ? "var(--bad)" : v >= watch ? "var(--watch)" : "var(--ok)";
  const marker = v == null ? null : polar(v);

  return (
    <div className="gauge">
      <div className="gauge-label">Risk Score (0 – 1)</div>
      <svg viewBox="0 0 340 188" className="gauge-svg">
        {/* track */}
        <path d={arc(0, 1)} stroke="rgba(255,255,255,0.08)" strokeWidth={SW} fill="none" strokeLinecap="round" />
        {/* zones */}
        <path d={arc(0.001, watch)} stroke="var(--ok)" strokeWidth={SW} fill="none" />
        <path d={arc(watch, warning)} stroke="var(--watch)" strokeWidth={SW} fill="none" />
        <path d={arc(warning, 0.999)} stroke="var(--bad)" strokeWidth={SW} fill="none" strokeLinecap="round" />
        {/* tick labels */}
        {[0, 0.2, 0.4, 0.6, 0.8, 1].map((t) => {
          const p = polar(t);
          const lp = { x: CX + (R + 22) * Math.cos((180 - 180 * t) * Math.PI / 180),
                       y: CY - (R + 22) * Math.sin((180 - 180 * t) * Math.PI / 180) };
          return <text key={t} x={lp.x} y={lp.y + 4} className="gauge-tick" textAnchor="middle">{t}</text>;
        })}
        {/* marker */}
        {marker && (
          <>
            <line x1={CX} y1={CY} x2={marker.x} y2={marker.y} stroke={zoneColor} strokeWidth="3" />
            <circle cx={marker.x} cy={marker.y} r="9" fill={zoneColor} stroke="var(--card)" strokeWidth="3" />
            <circle cx={CX} cy={CY} r="7" fill="var(--ink)" />
          </>
        )}
        {/* value */}
        <text x={CX} y={CY - 22} textAnchor="middle" className="gauge-value" fill={zoneColor}>
          {v == null ? "—" : v.toFixed(3)}
        </text>
        {level && (
          <text x={CX} y={CY + 2} textAnchor="middle" className="gauge-level" fill={zoneColor}>
            {level}
          </text>
        )}
      </svg>
    </div>
  );
}
