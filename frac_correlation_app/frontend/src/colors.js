// Diverging colour scale for Pearson r in [-1, 1].
//   r = -1  -> strong blue   (#2166ac)
//   r =  0  -> near white    (#f7f7f7)
//   r = +1  -> strong red    (#b2182b)
// Linear interpolation through a light-grey midpoint.

const NEG = [33, 102, 172]; // blue
const MID = [247, 247, 247]; // off-white
const POS = [178, 24, 43]; // red

function lerp(a, b, t) {
  return a.map((c, i) => Math.round(c + (b[i] - c) * t));
}

export function correlationColor(r) {
  if (r === null || r === undefined || Number.isNaN(r)) return "#e9edf2";
  const v = Math.max(-1, Math.min(1, r));
  const [c0, c1, t] = v < 0 ? [MID, NEG, -v] : [MID, POS, v];
  const [rr, gg, bb] = lerp(c0, c1, t);
  return `rgb(${rr}, ${gg}, ${bb})`;
}

// Pick black/white text for legibility against a given cell colour.
export function textColor(r) {
  if (r === null || r === undefined || Number.isNaN(r)) return "#94a3b8";
  return Math.abs(r) > 0.55 ? "#ffffff" : "#1f2933";
}
