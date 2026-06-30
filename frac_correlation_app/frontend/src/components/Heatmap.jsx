import React, { useMemo, useState } from "react";
import { correlationColor, textColor } from "../colors.js";

/**
 * SVG correlation heatmap.
 *
 * props:
 *   labels  : string[]            variable names (axis order)
 *   matrix  : (number|null)[][]   square matrix, matrix[i][j] = corr(i, j)
 *   showValues : boolean          render numeric r inside each cell
 */
export default function Heatmap({ labels, matrix, showValues }) {
  const [hover, setHover] = useState(null); // {i, j, x, y}

  const n = labels.length;
  // Cell size shrinks as the matrix grows so it stays on screen.
  const cell = n > 24 ? 26 : n > 16 ? 32 : 40;
  const margin = { top: 150, left: 170, right: 20, bottom: 20 };
  const width = margin.left + n * cell + margin.right;
  const height = margin.top + n * cell + margin.bottom;

  const fontSize = cell > 30 ? 11 : 9;

  const tooltip = useMemo(() => {
    if (!hover) return null;
    const r = matrix[hover.i][hover.j];
    return {
      a: labels[hover.i],
      b: labels[hover.j],
      r,
    };
  }, [hover, labels, matrix]);

  return (
    <div className="heatmap-wrap">
      <svg
        width={width}
        height={height}
        role="img"
        aria-label="Pearson correlation heatmap"
      >
        {/* Column labels (rotated) */}
        {labels.map((lab, j) => (
          <text
            key={`col-${j}`}
            x={margin.left + j * cell + cell / 2}
            y={margin.top - 8}
            transform={`rotate(-45, ${margin.left + j * cell + cell / 2}, ${
              margin.top - 8
            })`}
            className={`axis-label ${hover && hover.j === j ? "axis-active" : ""}`}
            textAnchor="start"
          >
            {lab}
          </text>
        ))}

        {/* Row labels */}
        {labels.map((lab, i) => (
          <text
            key={`row-${i}`}
            x={margin.left - 8}
            y={margin.top + i * cell + cell / 2}
            className={`axis-label ${hover && hover.i === i ? "axis-active" : ""}`}
            textAnchor="end"
            dominantBaseline="middle"
          >
            {lab}
          </text>
        ))}

        {/* Cells */}
        {matrix.map((row, i) =>
          row.map((r, j) => {
            const x = margin.left + j * cell;
            const y = margin.top + i * cell;
            const active =
              hover && (hover.i === i || hover.j === j) ? true : false;
            return (
              <g key={`${i}-${j}`}>
                <rect
                  x={x}
                  y={y}
                  width={cell - 1}
                  height={cell - 1}
                  fill={correlationColor(r)}
                  stroke={active ? "#0f172a" : "transparent"}
                  strokeWidth={active ? 1.5 : 0}
                  onMouseEnter={() => setHover({ i, j })}
                  onMouseLeave={() => setHover(null)}
                  style={{ cursor: "crosshair" }}
                />
                {showValues && r !== null && (
                  <text
                    x={x + (cell - 1) / 2}
                    y={y + (cell - 1) / 2}
                    fontSize={fontSize}
                    fill={textColor(r)}
                    textAnchor="middle"
                    dominantBaseline="middle"
                    pointerEvents="none"
                  >
                    {r.toFixed(2)}
                  </text>
                )}
              </g>
            );
          })
        )}
      </svg>

      {tooltip && (
        <div className="heatmap-tooltip">
          <div className="tt-pair">
            <span>{tooltip.a}</span>
            <span className="tt-x">×</span>
            <span>{tooltip.b}</span>
          </div>
          <div className="tt-r">
            r ={" "}
            <strong>
              {tooltip.r === null ? "n/a" : tooltip.r.toFixed(3)}
            </strong>
          </div>
        </div>
      )}
    </div>
  );
}
