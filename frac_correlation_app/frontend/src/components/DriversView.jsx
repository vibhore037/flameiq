import React, { useCallback, useEffect, useState } from "react";
import { fetchDrivers } from "../api.js";
import { MetaStrip, shortTs } from "./MetaStrip.jsx";
import DriverRanking from "./DriverRanking.jsx";
import GroupInfluence from "./GroupInfluence.jsx";
import ProximatePanel from "./ProximatePanel.jsx";
import VifTable from "./VifTable.jsx";

export default function DriversView() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async (force = false) => {
    setLoading(true);
    setError(null);
    try {
      setData(await fetchDrivers({ force }));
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
        <span className="muted small">
          Target: <strong>{data ? data.target_label : "flare-side valve"}</strong>
        </span>
        <button className="btn" onClick={() => load(true)} disabled={loading}>
          {loading ? "Working…" : "↻ Recompute"}
        </button>
      </div>

      {data && (
        <MetaStrip
          items={[
            ["Drivers", data.drivers.length],
            ["Rows", Number(data.n_rows_full).toLocaleString()],
            ["Model rows", Number(data.n_rows_model).toLocaleString()],
            ["From", shortTs(data.time_start)],
            ["To", shortTs(data.time_end)],
            ["Computed", shortTs(data.computed_at, true)],
          ]}
        />
      )}

      {loading && !data && (
        <div className="card placeholder">
          <div className="spinner" />
          <p>Reading the workbook and ranking flare drivers…</p>
          <p className="muted small">
            Trains a model on the historian — the first run can take a minute.
          </p>
        </div>
      )}

      {error && (
        <div className="card error">
          <h3>Could not load driver analysis</h3>
          <p>{error}</p>
          <button className="btn" onClick={() => load(false)}>
            Retry
          </button>
        </div>
      )}

      {data && data.groups && data.groups.length > 0 && (
        <section className="card group-card">
          <GroupInfluence groups={data.groups} />
        </section>
      )}

      {data && (
        <div className="grid">
          <section className="card">
            <DriverRanking drivers={data.drivers} />
          </section>

          <aside className="side-stack">
            <div className="card">
              <ProximatePanel proximate={data.proximate} />
            </div>
            <div className="card">
              <VifTable vif={data.vif} />
            </div>
            <div className="card">
              <ExcludedList excluded={data.excluded} />
            </div>
          </aside>
        </div>
      )}
    </>
  );
}

function ExcludedList({ excluded }) {
  return (
    <div className="excluded">
      <h2>Excluded (leakage)</h2>
      <p className="muted small">
        Derived from the target or downstream of the valve — never used as inputs.
      </p>
      <ul className="excluded-list">
        {excluded.map((e) => (
          <li key={e.column}>
            <span className="excluded-name">{e.label}</span>
            <span className="excluded-reason muted">{e.reason}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
