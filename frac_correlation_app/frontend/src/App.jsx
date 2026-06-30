import React, { useEffect, useState } from "react";
import CorrelationView from "./components/CorrelationView.jsx";
import DriversView from "./components/DriversView.jsx";
import EarlyWarningView from "./components/EarlyWarningView.jsx";
import LiveMonitoring from "./components/LiveMonitoring.jsx";
import RootCause from "./components/RootCause.jsx";
import LazySection from "./components/LazySection.jsx";
import "./App.css";

const SECTIONS = [
  { id: "live", label: "Live Monitoring", icon: "📟", accent: "var(--c-live)",
    subtitle: "Current, weekly & monthly flare flow, loss and real-time risk",
    render: () => <LiveMonitoring /> },
  { id: "early_warning", label: "Early Warning", icon: "⚠️", accent: "var(--c-warn)",
    subtitle: "Predictive fused risk, back-test and lead/lag precursors",
    render: () => <EarlyWarningView /> },
  { id: "root_cause", label: "Root Cause", icon: "🔬", accent: "var(--c-root)",
    subtitle: "Episode attribution, recommended actions and cause Pareto",
    render: () => <RootCause /> },
  { id: "drivers", label: "Flare Drivers", icon: "📊", accent: "var(--c-drivers)",
    subtitle: "Which upstream signals influence the flare valve, with VIF",
    render: () => <DriversView /> },
  { id: "correlation", label: "Correlation", icon: "🧩", accent: "var(--c-corr)",
    subtitle: "Pearson correlation across all process tags",
    render: () => <CorrelationView /> },
];

export default function App() {
  const [active, setActive] = useState("live");

  // scroll-spy: highlight the nav item for the section in view
  useEffect(() => {
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) setActive(e.target.id);
        });
      },
      { rootMargin: "-45% 0px -50% 0px" }
    );
    SECTIONS.forEach((s) => {
      const el = document.getElementById(s.id);
      if (el) obs.observe(el);
    });
    return () => obs.disconnect();
  }, []);

  const go = (id) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">🔥</div>
          <div>
            <h1>DHT Fractionator — Flare Analytics</h1>
            <p className="subtitle">
              Live monitoring · predictive early warning · root-cause & loss analytics
            </p>
          </div>
        </div>
        <nav className="tabs">
          {SECTIONS.map((s) => (
            <button
              key={s.id}
              className={active === s.id ? "tab-btn active" : "tab-btn"}
              style={{ "--section-accent": s.accent }}
              onClick={() => go(s.id)}
            >
              <span aria-hidden>{s.icon}</span> {s.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="content onepage">
        {SECTIONS.map((s, i) => (
          <LazySection
            key={s.id}
            id={s.id}
            title={s.label}
            subtitle={s.subtitle}
            accent={s.accent}
            icon={s.icon}
            eager={i === 0}
          >
            {s.render()}
          </LazySection>
        ))}
      </main>

      <footer className="footer">
        <span>FastAPI + React · localhost</span>
        <span>DHT fractionator overhead flare system</span>
      </footer>
    </div>
  );
}
