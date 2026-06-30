import React from "react";

/** VIF table for the driver set. >5 moderate, >10 high collinearity. */
export default function VifTable({ vif }) {
  return (
    <div className="vif">
      <h2>Multicollinearity (VIF)</h2>
      <p className="muted small">
        Higher = more redundant with other inputs. &gt;5 moderate, &gt;10 high.
      </p>
      <table className="vif-table">
        <thead>
          <tr>
            <th>Signal</th>
            <th className="num">VIF</th>
          </tr>
        </thead>
        <tbody>
          {vif.map((r) => (
            <tr key={r.feature} className={vifClass(r.vif)}>
              <td>{r.label}</td>
              <td className="num">{r.vif === null ? "∞" : r.vif.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function vifClass(v) {
  if (v === null || v > 10) return "vif-high";
  if (v > 5) return "vif-mod";
  return "";
}
