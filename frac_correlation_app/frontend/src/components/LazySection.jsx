import React, { useEffect, useRef, useState } from "react";

/**
 * Renders a page section whose heavy child (and its data fetch) only mounts once the
 * section scrolls near the viewport. Keeps the single-page layout from firing every
 * backend compute at once. `eager` mounts immediately (used for the first section).
 */
export default function LazySection({ id, title, subtitle, accent, icon, eager = false, children }) {
  const [shown, setShown] = useState(eager);
  const ref = useRef(null);

  useEffect(() => {
    if (shown || !ref.current) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setShown(true);
          io.disconnect();
        }
      },
      { rootMargin: "300px 0px" } // start loading a bit before it's visible
    );
    io.observe(ref.current);
    return () => io.disconnect();
  }, [shown]);

  return (
    <section id={id} ref={ref} className="section" style={{ "--section-accent": accent }}>
      <div className="section-head">
        <span className="section-icon" aria-hidden>{icon}</span>
        <div>
          <h2 className="section-title">{title}</h2>
          {subtitle && <p className="section-sub">{subtitle}</p>}
        </div>
      </div>
      <div className="section-body">
        {shown ? (
          children
        ) : (
          <div className="card placeholder section-skeleton">
            <div className="spinner" />
            <p className="muted small">Scroll to load…</p>
          </div>
        )}
      </div>
    </section>
  );
}
