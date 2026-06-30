import React, { useMemo, useRef, useState } from "react";

/**
 * Hand-rolled SVG time-series chart for the early-warning score.
 * X = time, Y = 0..1. Draws the fused score, optional U/S overlays,
 * WATCH/WARNING limit lines, shaded flare-episode bands, and the train/validate split.
 */
const W = 1000;
const H = 340;
const M = { top: 16, right: 16, bottom: 28, left: 36 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;

export default function TimeSeriesChart({ series, episodes, watch, warning, split }) {
  const [showComponents, setShowComponents] = useState(false);
  const [hover, setHover] = useState(null);
  const svgRef = useRef(null);

  const model = useMemo(() => {
    const ts = series.t.map((s) => new Date(s.replace(" ", "T")).getTime());
    const t0 = ts[0];
    const t1 = ts[ts.length - 1];
    const span = Math.max(1, t1 - t0);
    const x = (t) => M.left + ((t - t0) / span) * PW;
    const y = (v) => M.top + (1 - Math.max(0, Math.min(1, v))) * PH;
    const line = (arr) =>
      arr
        .map((v, i) => (v === null ? null : `${x(ts[i]).toFixed(1)},${y(v).toFixed(1)}`))
        .filter(Boolean)
        .join(" ");
    const splitMs = split ? new Date(split.replace(" ", "T")).getTime() : null;
    return { ts, t0, t1, span, x, y, line, splitMs };
  }, [series, split]);

  const { ts, x, y } = model;

  const onMove = (e) => {
    const rect = svgRef.current.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    if (px < M.left || px > M.left + PW) return setHover(null);
    const frac = (px - M.left) / PW;
    const target = model.t0 + frac * model.span;
    let lo = 0,
      hi = ts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (ts[mid] < target) lo = mid + 1;
      else hi = mid;
    }
    setHover(lo);
  };

  const yTicks = [0, 0.25, 0.5, 0.75, 1.0];

  return (
    <div className="ts-chart">
      <div className="ts-head">
        <div className="legend-inline">
          <span className="lg lg-fused">Fused score</span>
          {showComponents && <span className="lg lg-u">Unsupervised</span>}
          {showComponents && <span className="lg lg-s">Supervised</span>}
          <span className="lg lg-ep">Flare episode</span>
        </div>
        <label className="toggle">
          <input
            type="checkbox"
            checked={showComponents}
            onChange={(e) => setShowComponents(e.target.checked)}
          />
          Show U / S components
        </label>
      </div>

      <svg
        ref={svgRef}
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        className="ts-svg"
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        {/* y grid + labels */}
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={M.left} x2={M.left + PW} y1={y(v)} y2={y(v)} className="ts-grid" />
            <text x={M.left - 6} y={y(v) + 3} className="ts-axis" textAnchor="end">
              {v.toFixed(2)}
            </text>
          </g>
        ))}

        {/* flare episode bands */}
        {episodes.map((e, i) => {
          const xs = x(new Date(e.onset.replace(" ", "T")).getTime());
          const xe = x(new Date(e.end.replace(" ", "T")).getTime());
          return (
            <rect
              key={i}
              x={xs}
              y={M.top}
              width={Math.max(1, xe - xs)}
              height={PH}
              className="ts-episode"
            />
          );
        })}

        {/* split line */}
        {model.splitMs && model.splitMs >= model.t0 && model.splitMs <= model.t1 && (
          <line
            x1={x(model.splitMs)}
            x2={x(model.splitMs)}
            y1={M.top}
            y2={M.top + PH}
            className="ts-split"
          />
        )}

        {/* limit lines */}
        <line x1={M.left} x2={M.left + PW} y1={y(warning)} y2={y(warning)} className="ts-warn" />
        <line x1={M.left} x2={M.left + PW} y1={y(watch)} y2={y(watch)} className="ts-watch" />

        {/* component overlays */}
        {showComponents && (
          <polyline points={model.line(series.unsup)} className="ts-line-u" fill="none" />
        )}
        {showComponents && (
          <polyline points={model.line(series.sup)} className="ts-line-s" fill="none" />
        )}

        {/* fused line */}
        <polyline points={model.line(series.fused)} className="ts-line-fused" fill="none" />

        {/* hover marker */}
        {hover !== null && (
          <line
            x1={x(ts[hover])}
            x2={x(ts[hover])}
            y1={M.top}
            y2={M.top + PH}
            className="ts-cursor"
          />
        )}
      </svg>

      <div className="ts-foot">
        <span className="muted small">{series.t[0]?.slice(0, 16)}</span>
        <span className="muted small">
          WATCH {watch} · WARNING {warning} · dashed = train/validate split
        </span>
        <span className="muted small">{series.t[series.t.length - 1]?.slice(0, 16)}</span>
      </div>

      {hover !== null && (
        <div className="ts-tooltip">
          <div className="tt-time">{series.t[hover]?.slice(0, 16)}</div>
          <div>
            fused <strong>{fmt(series.fused[hover])}</strong>
          </div>
          <div className="muted small">
            U {fmt(series.unsup[hover])} · S {fmt(series.sup[hover])}
          </div>
        </div>
      )}
    </div>
  );
}

function fmt(v) {
  return v === null || v === undefined ? "—" : v.toFixed(2);
}
