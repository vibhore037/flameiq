import React, { useCallback, useEffect, useState } from "react";
import { fetchCorrelation } from "../api.js";
import Heatmap from "./Heatmap.jsx";
import TopPairs from "./TopPairs.jsx";
import Legend from "./Legend.jsx";
import { MetaStrip, shortTs } from "./MetaStrip.jsx";

export default function CorrelationView() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showValues, setShowValues] = useState(false);

  const load = useCallback(async (force = false) => {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchCorrelation({ force }));
    } catch (e) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(false);
  }, [load]);

  return (
    <>
      <div className="view-actions">
        <label className="toggle">
          <input
            type="checkbox"
            checked={showValues}
            onChange={(e) => setShowValues(e.target.checked)}
          />
          Show values
        </label>
        <button className="btn" onClick={() => load(true)} disabled={loading}>
          {loading ? "Working…" : "↻ Recompute"}
        </button>
      </div>

      {data && (
        <MetaStrip
          items={[
            ["Variables", data.n_variables],
            ["Rows", Number(data.n_rows).toLocaleString()],
            ["From", shortTs(data.time_start)],
            ["To", shortTs(data.time_end)],
            ["Source", data.source_file],
            ["Computed", shortTs(data.computed_at, true)],
          ]}
        />
      )}

      {loading && !data && (
        <div className="card placeholder">
          <div className="spinner" />
          <p>Reading the workbook and computing correlations…</p>
          <p className="muted small">
            The historian file is large — the first read can take a minute.
          </p>
        </div>
      )}

      {error && (
        <div className="card error">
          <h3>Could not load correlations</h3>
          <p>{error}</p>
          <button className="btn" onClick={() => load(false)}>
            Retry
          </button>
        </div>
      )}

      {data && (
        <div className="grid">
          <section className="card heatmap-card">
            <div className="card-head">
              <h2>Correlation matrix</h2>
              <Legend />
            </div>
            <div className="heatmap-scroll">
              <Heatmap
                labels={data.labels}
                matrix={data.matrix}
                showValues={showValues}
              />
            </div>
          </section>

          <aside className="card">
            <TopPairs labels={data.labels} matrix={data.matrix} />
          </aside>
        </div>
      )}
    </>
  );
}
