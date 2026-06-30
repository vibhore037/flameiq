import React from "react";
import { correlationColor } from "../colors.js";

// Horizontal colour bar from -1 to +1.
export default function Legend() {
  const stops = [];
  for (let v = -1; v <= 1.0001; v += 0.1) {
    stops.push(Math.round(v * 10) / 10);
  }
  return (
    <div className="legend">
      <span className="legend-label">−1</span>
      <div className="legend-bar">
        {stops.map((v, i) => (
          <div
            key={i}
            className="legend-stop"
            style={{ background: correlationColor(v) }}
          />
        ))}
      </div>
      <span className="legend-label">+1</span>
      <span className="legend-caption">Pearson r</span>
    </div>
  );
}
