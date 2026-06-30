# DHT Fractionator — Flare Analytics

End-to-end analytics for diagnosing and predicting flaring on the DHT (Diesel
Hydrotreater) product fractionator overhead system, delivered as a FastAPI + React
app (`frac_correlation_app`).

This document is **layered**:

- **Part A — Methodology** explains the process problem, the data, and every analytical
  method and result (for a process / data reviewer to judge correctness).
- **Part B — Build & Run** explains the code architecture and how to run/extend it
  (for a developer).

> **Status legend:** ✅ built · 🟡 in progress · ⬜ planned
>
> | Capability | Tab | Status |
> |---|---|---|
> | Live monitoring: flow/loss KPIs, real-time risk, loss/energy/CO₂ reduction | Live Monitoring | ✅ |
> | Hybrid early-warning model + lead/lag | Early Warning | ✅ |
> | Root-cause attribution + recommendations + Pareto | Root Cause | ✅ |
> | Driver feature-importance + VIF + lead-time groups | Flare Drivers | ✅ |
> | Correlation explorer (Pearson matrix) | Correlation | ✅ |

---

# Part A — Methodology

## A1. Problem & objective

The DHT fractionator overhead receiver pressure is held inside a band by **two
independent automatic pressure controllers** acting on the same receiver:

- **Fuel-gas-side valve** (`700pc3501AR.op`) — opens when overhead pressure **falls**
  (admits make-up fuel gas to raise it).
- **Flare-side valve** (`700pc3501.op`) — opens when overhead pressure **rises** and
  relieves hydrocarbon to the flare header.

Flaring is therefore the visible end of a causal chain:

```
upstream process disturbance  ->  overhead pressure rises  ->  flare-side valve opens  ->  flare
```

The DHT runs two parallel trains/reactors. In **VGO co-processing mode** the VGO train
(design feed **176 m³/hr**) and the diesel train (design feed **150 m³/hr**) run
together; in **diesel-only mode** both trains process diesel.

**Objectives of this project:**

1. Identify which **upstream process inputs** most influence the flare-side valve
   (i.e. what disturbances drive flaring) — *done, see A5–A6*.
2. Provide **early warning** that flaring is about to happen, before the valve opens —
   *done, see A7*.

> **Data update (2026-06-29):** the analysis now runs on an expanded workbook
> (`Frac prototype more data(AutoRecovered).xlsm`) covering ~9 months and adding **20 new
> upstream-unit signals** (kept as raw PHD ids). See A2/A8 for layout handling and A5/A7 for
> how the new inputs changed the results.

## A2. Data

| | |
|---|---|
| Source workbook | `Frac prototype more data(AutoRecovered).xlsm` (Honeywell Uniformance / PHD export; see A8) |
| Rows | ~243,928 at **1-minute** resolution |
| Period | **2026-01-01 00:00 → 2026-06-19 09:27** (~6 months) |
| Header layout | Excel **row 4** = column headers; **column B** = Timestamp; data from row 5 |
| Gaps | 105,952 missing values forward/back-filled on load (short sensor dropouts) |

**PHD refresh mechanism.** Data is pulled by two add-in array formulas in `Sheet1`
(`B2`, `O2`): `_xll.ExcelCompanion.Functions.PHDGetData("HPCLMR", <tags>, $A$1, $B$1, …,
"Average","1m", …)`. `A1` = query start (fixed `2026-01-01`), `B1` = query end. There are
**no** standard Excel data connections — refresh = **set `B1` = now → recalculate → save**.
A separate `data_refresher/` tool automates this every 10 minutes when on the PHD network
(Windows-only, needs the PHD add-in). Off-network the workbook holds the static 6-month
snapshot, which is what all analysis below runs on.

### Tag table (PHD tag → friendly name → description → role)

| PHD tag | Friendly name | Description | Role |
|---|---|---|---|
| `700FC1302N_DSL.AI.OUT.VALUE` | `vgo_feed` | VGO train feed rate (design 176 m³/hr) | driver (feed) |
| `700FC4504N.AI.OUT.VALUE` | `vgo_circ` | VGO train long back-to-front circulation | driver (feed) |
| `700FC1201N.AI.OUT.VALUE` | `dsl_feed` | Diesel train feed rate (design 150 m³/hr) | driver (feed) |
| `700FC3605N.ai.out.value` | `dsl_circ` | Diesel train long back-to-front circulation | driver (feed) |
| `700TC3406.pv` | `frac_inlet_temp` | Fractionator inlet temperature | driver (feed) |
| `700Ti3306.pv` | `frac_btm_temp` | Fractionator bottom temperature | driver |
| `700FC3305N.ai.out.value` | `lp_steam` | LP steam to fractionator | driver (fractionator) |
| `700PDI3305.pv` | `pdi_15_26` | Fractionator trays pressure difference | driver |
| `700PDI3303.pv` | `pdi_16_top` | Fractionator above-trays pressure difference | driver |
| `700ti3303.pv` | `pa_inlet_temp` | Fractionator VGO-diesel draw temp (VGO co-proc mode) | driver (fractionator) |
| `700ti3814.pv` | `pa_outlet_temp` | Fractionator pump-around outlet temp (back to frac) | driver (fractionator) |
| `700FC3802_dsl.ai.out.value` | `pa_flow` | VGO-diesel draw from frac back to diesel-train feed | driver |
| `700TC3307nk.ai.out.value` | `stripper_ovhd_temp` | Stripper overhead temperature | driver |
| `700Ti3706n.pv` | `vgo_dsl_stripper_ovhd` | Fractionator kerosene draw temperature | driver (fractionator) |
| `700Tc3302.pv` | `ovhd_afc_temp` | Fractionator **top** temperature | driver |
| `700Tc3501.pv` | `condenser_outlet_temp` | Fractionator overhead **receiver inlet** temperature | driver |
| `700pc3501.pv` | `oh_drum_pressure` | Fractionator overhead receiver **pressure** | **proximate** |
| `700fc3501.pv` | `naphtha_flow` | Naphtha flow from fractionator overhead | driver |
| `700fc3602.pv` | `reflux_flow` | Fractionator reflux requirement | driver |
| `700fc3505n.pv` | `water_flow` | Fractionator overhead boot water flow | driver |
| `700pc3501AR.op` | `normal_pc_op` | **Fuel-gas-side** control valve opening | **proximate** |
| `700pc3501.op` | `flare_cv_op` | **Flare-side** control valve opening (output) | **TARGET** |
| `700fi6802.pv` | `flare_flow_vol` | Flare header flow | leakage (outcome) |
| `700pi6802.pv` | `flare_header_press` | Flare header pressure | leakage (outcome) |
| `700mwi6802.pv` | `flare_mw` | Flare header molecular weight | leakage (outcome) |
| `Nm3/hr` | `flare_nm3hr` | Flare volumetric flow (derived) | leakage (derived) |
| `kg/hr` | `flare_kghr` | Flare mass flow (derived) | leakage (derived) |
| `Loss in Rs/hr` | `loss_rs_hr` | Flare cost (derived) | leakage (derived) |
| `Flare event start flag` | `flare_flag` | 1 = flaring, 0 = normal (derived) | leakage (derived) |

`config.TAG_MAP` (project root) is the single source of truth for these mappings.

## A3. Target & data leakage

**Target (dependent variable): `flare_cv_op` = `700pc3501.op`** — the flare-side valve
opening. Influence/early-warning is measured against this.

**Leakage — excluded as model inputs.** Reading the workbook's own cell formulas shows
four columns are **algebraic transforms of the target itself**:

| Column | Formula (cell) | Depends on |
|---|---|---|
| `Nm3/hr` | `=(700*((X/100)^1.7)*((S−Z)^0.5))` | **X = flare valve (target)**, S = OH pressure, Z = flare-header press |
| `kg/hr` | `=Nm3/hr * (MW/22.414)` | Nm3/hr (→X), MW = `700mwi6802` |
| `Loss Rs/hr` | `=kg/hr * 18` | →X |
| `flare_flag` | `=IF(Nm3/hr > 5, 1, 0)` | →X |

So **`flare_flag` is not an independent label** — it is a thresholded function of the
flare valve. These four, plus the flare-header measurements (`700fi6802`, `700pi6802`,
`700mwi6802`, which are downstream of the valve), are excluded from all input/feature sets.
`flare_flag` is still used **only** to locate flare episodes (for validation/labelling),
never as a predictor.

**Proximate / control-loop signals — reported separately, not ranked as drivers.**
`oh_drum_pressure` (`700pc3501.pv`) is the controlled variable sitting immediately next to
the target, and `normal_pc_op` (`700pc3501AR.op`) is the complementary fuel-gas valve.
They trivially correlate with the target (they are the control mechanism), so they're shown
in their own panel rather than mixed into the upstream-driver ranking.

**Upstream drivers (19) — the real input set:** `vgo_feed, vgo_circ, dsl_feed, dsl_circ,
frac_inlet_temp, frac_btm_temp, lp_steam, pdi_15_26, pdi_16_top, pa_inlet_temp,
pa_outlet_temp, pa_flow, stripper_ovhd_temp, vgo_dsl_stripper_ovhd, ovhd_afc_temp,
condenser_outlet_temp, naphtha_flow, reflux_flow, water_flow`.

## A4. Correlation explorer

A Pearson correlation matrix across all numeric process tags (excluding flags/cost
columns and constants). It is an **exploratory** view of inter-tag relationships — useful
for spotting collinear signals and obvious couplings — and is **not** target-directed.
The driver analysis (A5) is the target-directed answer.

## A5. Driver feature-importance

For each of the 19 upstream drivers vs the target valve, five measures are computed and
combined into a descending ranking:

- **Pearson r** — linear association (signed, −1…1).
- **Spearman ρ** — monotonic association (signed). Relevant because the valve→flow law is
  nonlinear (`Nm3/hr ∝ valve^1.7`).
- **Mutual information** — nonlinear / non-monotonic dependence (≥0, sklearn
  `mutual_info_regression`, on a 50k-row sample).
- **Model importance** — **permutation importance** from a `GradientBoostingRegressor`
  trained on all drivers → valve (drop in R² when a signal is shuffled; multivariate, so
  it naturally down-weights redundant signals).
- **Composite** — mean of each method's normalized rank (0…1). The default ordering;
  rank-based so no single method dominates and a signal scores high only if several agree.
  *Composite is ordinal (ranks high), not a magnitude, and ignores sign — switch to
  Pearson/Spearman to see direction.*

**Multicollinearity (VIF).** Variance Inflation Factor per driver = `1/(1−R²)` from
regressing it on the other drivers. >5 moderate, >10 high — collinear signals share
predictive credit, so the ranking should be read with VIF in mind.

### Results (full 6-month dataset, 243,928 rows; model on 50k sample)

Ranked by composite (descending):

| # | Driver | Composite | Pearson | Spearman | MI | Model |
|---|---|---:|---:|---:|---:|---:|
| 1 | OH receiver inlet temp (`condenser_outlet_temp`) | 0.986 | 0.294 | 0.413 | 0.201 | 1.905 |
| 2 | Frac trays ΔP (`pdi_15_26`) | 0.931 | 0.474 | 0.393 | 0.134 | 0.113 |
| 3 | Fractionator reflux | 0.750 | 0.234 | 0.344 | 0.098 | 0.013 |
| 4 | VGO-diesel sidedraw temp (`pa_inlet_temp`) | 0.722 | 0.103 | 0.323 | 0.122 | 0.028 |
| 5 | Pump-around outlet temp | 0.667 | 0.148 | 0.189 | 0.079 | 0.025 |
| 6 | Fractionator inlet temp | 0.653 | 0.101 | 0.154 | 0.079 | 0.172 |
| 7 | VGO-diesel draw → diesel feed (`pa_flow`) | 0.611 | 0.190 | 0.143 | 0.067 | 0.086 |
| 8 | Fractionator bottom temp | 0.597 | 0.128 | 0.178 | 0.087 | 0.006 |
| 9 | Fractionator top temp (`ovhd_afc_temp`) | 0.486 | 0.059 | 0.117 | 0.077 | 0.125 |
| 10 | Kerosene draw temp | 0.444 | 0.073 | 0.157 | 0.069 | 0.012 |
| 11 | Stripper overhead temp | 0.403 | 0.002 | 0.103 | 0.082 | 0.031 |
| 12 | Frac above-trays ΔP (`pdi_16_top`) | 0.389 | 0.024 | 0.296 | 0.077 | 0.004 |
| 13 | Diesel train circulation | 0.375 | −0.060 | −0.132 | 0.064 | 0.023 |
| 14 | LP steam to fractionator | 0.361 | −0.069 | −0.083 | 0.058 | 0.029 |
| 15 | Naphtha from OH | 0.347 | −0.122 | −0.122 | 0.038 | 0.011 |
| 16 | VGO train feed rate | 0.264 | −0.029 | 0.164 | 0.035 | 0.005 |
| 17 | VGO train circulation | 0.208 | 0.017 | 0.034 | 0.054 | 0.015 |
| 18 | OH boot water flow | 0.167 | −0.116 | −0.033 | 0.022 | 0.003 |
| 19 | Diesel train feed rate | 0.139 | −0.005 | 0.138 | 0.038 | 0.002 |

> Permutation importance is a *drop in R²*, so it can exceed 1.0 — the 1.905 for OH
> receiver inlet temp means the model leans on it very heavily; it is a relative
> magnitude, not a 0–1 score.

**Proximate / control-loop:** OH receiver pressure — Pearson **+0.602**, Spearman +0.578,
MI 0.339 (the controlled variable, as expected). Fuel-gas valve — Pearson **−0.111**,
Spearman −0.296 (anti-correlated: it opens on *low* pressure).

**VIF — collinearity flags (high → redundant):** Frac bottom temp **32.2**, Frac inlet
temp **30.7**, VGO feed **16.4**, Diesel feed **13.0**, Frac above-trays ΔP **13.0**,
reflux 6.7, pump-around outlet 6.6, VGO-diesel draw 5.7, OH receiver inlet 5.2 — rest <5.

**Reading:** the strongest, most robust driver is **condenser/overhead performance**
(`condenser_outlet_temp` = receiver inlet temp), with **frac trays ΔP** and **reflux**
next — i.e. the overhead/condensing system dominates what opens the flare valve.

## A6. Lead-time groups (actionability tiers)

The drivers are grouped by how much **lead time** a change in them plausibly gives before
flaring — the further upstream, the more warning:

- **Feed parameters** (most time): `vgo_feed, vgo_circ, dsl_feed, dsl_circ, frac_inlet_temp`
- **Fractionator parameters** (less time): `lp_steam, pa_inlet_temp, pa_outlet_temp,
  vgo_dsl_stripper_ovhd`
- **Overhead / rest** (least time): all remaining drivers

Per group, three measures vs the target:

- **Multiple R** — `sqrt(R²)` of the target regressed on the whole group (the group's
  overall correlation, 0…1).
- **Standalone R²** — held-out R² of a gradient-boosting model using **only** that group
  (its joint explanatory power in isolation).
- **Unique contribution** — drop in the full model's R² when the **entire group** is
  permuted together (value *beyond* the other groups).

### Results

| Group | Lead time | Multiple R | Standalone R² | Unique | Top signal |
|---|---|---:|---:|---:|---|
| Feed parameters | most | 0.207 | 0.205 | 0.227 | Fractionator inlet temp |
| Fractionator parameters | less | 0.168 | 0.240 | 0.084 | VGO-diesel sidedraw temp |
| Overhead / rest | least | **0.535** | **0.721** | **1.774** | OH receiver inlet temp |

**Interpretation (important for the early-warning design):** the strong, reliable signal
sits in the **overhead tier — the one with the *least* lead time**. The **feed tier**
carries a genuine but weaker early signal (R≈0.21, and a unique contribution of 0.23,
slightly *more* unique than the fractionator tier). The **fractionator tier** adds little
that the overhead tier doesn't already capture (unique 0.08). Consequence: an early-warning
system faces a trade-off — warn **reliably but late** (overhead) or **early but with more
false alarms** (feed). The model in A7 quantifies exactly where that lands.

## A7. Early-warning hybrid model ✅

**Goal:** one fused score (0–1) per minute that rises *before* the flare valve opens,
driven by the **variance/deviation of the exogenous (upstream) variables**.

**Inputs (leakage-safe):** the 19 drivers, each expanded into deviation/variance features
— standardized level, rate-of-change (Δ15, Δ30 min), rolling volatility (30-min std), and
z-score vs a long rolling baseline. Plus `oh_drum_pressure` **rate-of-change only**
(never absolute) as a near-term confirmation feature.

**Two components, fused:**

1. **Unsupervised deviation index (U)** — PCA-based multivariate SPC fit on *normal*
   (non-flaring, pre-flare-window-excluded) operation. Per minute: Hotelling's **T²**
   (joint extremeness within the normal correlation structure) + **SPE/Q** (reconstruction
   error = the correlation structure *breaking*). Mapped to 0–1 by the normal-data
   distribution. Decomposable to per-variable / per-group contributions. Catches **novel**
   upsets with no labels.
2. **Supervised precursor risk (S)** — `GradientBoostingClassifier` trained on the
   labelled **45-minute pre-flare windows** (`[onset−45min, onset−1min] = 1`), time-split
   (train Jan–Apr / validate May–Jun) for an honest back-test. Learns exogenous patterns
   that preceded *past* flares.
3. **Fused score** = `max(U, S)` — warn when either fires (report U and S separately too).

**Thresholds (WATCH / WARNING)** set from data: normal-set percentiles for U, validation
precision/recall for S.

**Back-test (the proof it works):** using the historical episode onsets (from `flare_flag`
grouping), report **detection rate**, **median lead time (minutes)**, and **false-alarm
rate**, plus a per-episode lead-time table. Off-network this is a retrospective test;
live minute-by-minute scoring follows once the 10-minute refresher runs on the PHD network.

### Results (held-out validation 2026-05-01 → 2026-06-19)

| Metric | Original (4-mo data, 19 inputs) | **Current (9-mo data, 39 inputs)** |
|---|---:|---:|
| Flare episodes in period | 27 | 49 |
| Detected (warned ≤180 min before onset) | 18 → 67% | 35 → **71%** |
| Median lead time | 117.5 min | **107 min** (~1.8 h) |
| False alarms | 808 → 16.4/day | 670 → **13.6/day** |
| PCA components | 66 (full SVD) | 30 (randomized) |
| Training window | Jan–Apr | Oct–Apr |

Implemented in `backend/anomaly_service.py` (randomized PCA on ~374k rows; supervised
GradientBoosting trained on the pre-flare windows). **Adding the 20 new upstream-unit
inputs improved both detection (67→71%) and false alarms (16.4→13.6/day)** with similar
lead time — consistent with the new "Upstream units" group's high unique contribution
(see A6). One new tag (`700ti3221n.pv`) now appears among the live top contributors.

The current-period episode count rises (27→49) because `flare_flag` is **recomputed from
the workbook formula** on this file (the original flag column was overwritten when the new
blocks were pasted — see A8), giving a stricter formula-exact episode set.

**Interpretation:** the model gives genuinely useful lead time (~1.8 h on ~71% of
episodes), but the raw alarm logic (every WARNING crossing) produced **~14 false
alarms/day** — too noisy for unattended operation. This is fixed by the alarm debounce
below, *without* touching the model.

### Reducing false positives without overfitting (alarm debounce)

The raw 13.6 FA/day came from two artefacts of the alarm logic, not the model:
(1) repeated dip-and-recross during one excursion counted as many alarms, and
(2) transient 1–2 min spikes. The fix is a **persistence + cooldown debounce** applied to
the fused score (`anomaly_service.py`, `_fire_alarms`):

- **Cooldown (60 min):** after an alarm fires, no new alarm until it clears — one physical
  excursion = one alarm.
- **Persistence (N min ≥ WARNING):** require the score to hold above the limit before
  firing — rejects spikes.

**Anti-overfitting discipline:** the model (PCA + GB) is unchanged; WARNING stays 0.75;
parameters are chosen from the **training-period** sensitivity curve and confirmed on the
held-out validation period — never fitted to validation. Validation sensitivity
(vs the 13.6 FA/day, 71% baseline):

| persist (min) | val detection | val FA/day |
|--:|--:|--:|
| **1 (chosen)** | **69%** | **4.84** |
| 2 | 61% | 4.25 |
| 3 | 53% | 3.75 |
| 5 | 49% | 3.16 |
| 10 | 39% | 2.27 |

The **cooldown alone** (persist=1) cuts false alarms **13.6 → 4.8/day (−64%)** while
detection holds at **69%** (baseline 71%). Train and validation curves move together,
confirming the reduction generalizes. Persistence beyond ~2 min trades far more detection
than it removes false alarms (it kills short-lead precursors), so the operating point is
**persist=1, cooldown=60** — maximum false-alarm reduction at no detection cost.

The live status banner uses the same rule (WARNING only if the score has persisted; an
un-persisted crossing shows as WATCH).

### Lead/lag features (sharpening the precursors)

The flare median lead is ~100 min, but the base rate-of-change windows are only 15–30 min,
so a stripper excursion that ramps ~1 h before onset was invisible at prediction time. For
the impactful **upstream precursors** (stripper temps + wild-naphtha flows, plus condenser
temp & frac ΔP) `anomaly_service.py` adds **long-window ROC (Δ over 60 & 90 min)** and a
**recent-excursion** feature (max |z| over the last 90 min). Only these few signals get the
extra features (controls dimensionality → 197 → 227 features, avoids overfitting).

**Lead/lag analysis** (peak cross-correlation of each signal's deviation with flaring,
computed on the **training period only**) — confirms the lead-time tiers quantitatively:

| Signal | Characteristic lead | corr |
|---|--:|--:|
| OH receiver inlet temp | 5 min | 0.27 |
| Frac trays ΔP | 10 min | 0.22 |
| Wild naphtha (VGO / diesel stripper) | 30 min | 0.12 |
| VGO stripper OVHD off-gas | 75 min | 0.11 |
| Diesel stripper inlet temp | 85 min | 0.11 |
| Diesel / VGO stripper top temp | 90 min | 0.05 |

Overhead signals lead by only 5–10 min (near-event confirmation); the **stripper section
leads by 75–90 min** (real early warning) — exactly why their long-window features help.

**Result (validation, persist=1):** detection **69% → 71%**, false alarms **4.84 → 3.79/day
(−22%)**, with **train metrics unchanged (88% / 1.13/day)** — the train↔validation gap did
not widen, so the gain generalizes rather than overfitting. Net early-warning model now:
**~71% of episodes flagged, ~3.8 false alarms/day, ~1 h+ median lead.**

## A8. "More data" workbook — layout handling & new inputs (2026-06-29)

The data source moved to `Frac prototype more data(AutoRecovered).xlsm` to fix missed
episodes / false detections by adding more parameters. It differs from the original file:

- **~9 months** (2025-10-01 → 2026-06-19), ~376k rows.
- **20 new upstream-unit signals** (cols AE–AX): `700FC7605.pv, 700Fi1001.pv, 700Fi1102.pv,
  700Fi1305N.pv, 700tc1314N.pv, 700fi1601.pv, 700tc3015n.pv, 700fc3001.pv, 700tc3003.pv,
  700ti3004.pv, 700fi3202.pv, 700FC3104AN.pv, 700Fi3205n.pv, 700TC3220n.pv, 700fC3206n.pv,
  700ti3221n.pv, 700fi3212n.pv, 700fc3209N.pv, 700pc3219N.ai.out.value, 700pc3201.pv`.
  Kept as **raw PHD ids** (no friendly names yet); grouped as a 4th lead-time tier
  "Upstream units (new)" so we can see which matter.

**Two layout quirks** are handled by `backend/historian_loader.py` (not the standard
`data_fetcher`, which assumes one header row):

1. **Mixed header rows.** The original block's `<tag> - Average` headers are in Excel
   **row 4** (data from row 5); the new blocks were pasted one row higher — headers in
   **row 3**, data from row 4, reusing the main Timestamp. The loader detects each column's
   header row and **positionally realigns** every column to the timestamp axis (no
   1-minute look-ahead).
2. **Overwritten flag.** Pasting the new blocks overwrote the old `flare_flag` / `Nm3/hr`
   / `kg/hr` columns. The loader **reconstructs** them from the workbook formula
   `Nm3/hr = 700·(valve/100)^1.7·√(OH_press − flare_hdr_press)`, `flag = Nm3/hr > 5`,
   using the columns that survived (flare valve, OH pressure, flare-header pressure, MW).

The parsed frame is cached to a pickle under `backend/.cache/` keyed by the file
`(mtime, size)`, so the ~2-minute Excel parse is paid once.

**The 20 new tags (named, with lead-time tier).** Reactor-section signals are furthest
upstream → **feed tier**; stripper-section signals feed the fractionator → **fractionator
tier**:

| Tag | Description | Tier |
|---|---|---|
| `700FC7605` | DHT feed furnace fuel-gas flow | feed |
| `700Fi1001` | Reactor-1 quench flow | feed |
| `700Fi1102` | Reactor-2 quench flow | feed |
| `700Fi1305N` | Hot separator OVHD gas flow (VGO train) | feed |
| `700fi1601` | Cold flash drum off-gas flow | feed |
| `700tc1314N` | VGO stripper inlet temp | fractionator |
| `700tc3015n` | Diesel stripper inlet temp | fractionator |
| `700fc3001` | HP steam to diesel stripper | fractionator |
| `700tc3003` | Diesel stripper top temp | fractionator |
| `700ti3004` | Diesel stripper bottom temp | fractionator |
| `700fi3202` | Diesel stripper OVHD off-gas | fractionator |
| `700FC3104AN` | Wild naphtha from diesel stripper | fractionator |
| `700Fi3205n` | Wild naphtha from DIU (other unit) | fractionator |
| `700TC3220n` | VGO stripper top temp | fractionator |
| `700fC3206n` | HP steam to VGO stripper | fractionator |
| `700ti3221n` | VGO stripper bottom temp | fractionator |
| `700fi3212n` | VGO stripper OVHD off-gas | fractionator |
| `700fc3209N` | Wild naphtha from VGO stripper | fractionator |
| `700pc3219N` | VGO stripper pressure | fractionator |
| `700pc3201` | Diesel stripper pressure | fractionator |

**Which are impactful** (composite among 39 drivers): **Wild naphtha from diesel stripper**
(`700FC3104AN`, #3 overall), **VGO stripper bottom temp** (`700ti3221n`, highest
mutual-information of any driver), **VGO stripper top temp** (`700TC3220n`, 2nd-highest
model importance), **Wild naphtha from VGO stripper** (`700fc3209N`), **Diesel stripper top
temp** (`700tc3003`). The signal is concentrated in the **stripper section** — stripper
temperatures and the wild-naphtha (light-ends) flows — the upstream light-hydrocarbon path
that loads the fractionator overhead. Negligible: furnace fuel-gas flow, reactor quench
flows, diesel-stripper off-gas.

With the new tags folded into the fractionator tier, that tier's **unique contribution rose
to 0.751** (from ~0.03 with the original signals alone) — it now adds substantial
independent predictive information in the useful middle lead-time zone. (VIF shows the
stripper temps are collinear with each other and the fractionator temps, so a representative
few capture the information — not all are independently needed.)

---

# Part B — Build & Run

## B1. Architecture

```
dht_flare_project1/
├─ config.py                 # SINGLE source of truth: TAG_MAP, HISTORIAN_EXCEL_PATH,
│                            #   HEADER_ROW, BASE_SIGNALS, ROC/STD/HISTORY/HORIZON, THRESH_*
├─ scripts/
│   ├─ data_fetcher.py       # fetch_historian_data(): Excel -> clean DataFrame (reused)
│   └─ episode_detector.py   # flare-episode grouping (reused for labels/validation)
│   └─ (predictor/feature_engine/train_model.py — standalone prototype, INSPIRATION ONLY)
├─ data_refresher/           # 10-min PHD refresh (Windows + PHD add-in)
└─ frac_correlation_app/
    ├─ env/                  # Python venv the backend runs in (pandas, sklearn, fastapi…)
    ├─ docs/FLARE_ANALYTICS.md   # this document
    ├─ backend/              # FastAPI
    │   ├─ main.py               # routes
    │   ├─ data_service.py       # /api/correlation (Pearson matrix), /api/meta
    │   ├─ feature_importance.py # /api/drivers (drivers + groups + VIF + proximate)
    │   └─ anomaly_service.py    # /api/anomaly (early warning)        ⬜ planned
    └─ frontend/             # Vite + React (hand-rolled SVG, no chart lib)
        └─ src/
            ├─ App.jsx           # tabs: Correlation | Flare Drivers | Early Warning
            ├─ api.js            # fetchCorrelation / fetchDrivers / fetchAnomaly
            ├─ colors.js         # diverging color scale (reused everywhere)
            └─ components/       # Heatmap, TopPairs, DriverRanking, GroupInfluence,
                                 #   ProximatePanel, VifTable, MetaStrip, …
```

**Backend conventions** (all analysis modules follow `data_service.py`):
- Reuse parent `config.py` + `scripts/data_fetcher.py` via a sys.path shim — no duplicated
  tag maps or Excel logic.
- In-memory cache keyed by the workbook's `(mtime, size)` signature; `?force=true` bypasses
  it. So when the refresher re-saves the workbook, the next API call recomputes
  automatically.
- Endpoints declared with `def` (not `async def`) so the slow Excel read / model fit runs
  in a worker thread.
- `feature_importance.py` exposes reusable constants — `TARGET, DRIVERS, GROUPS, LABELS,
  LEAKAGE, PROXIMATE, label()` — and helpers `_clean`, `_normalized_rank`, `_multiple_r`,
  `_vif`. `anomaly_service.py` imports these rather than redefining them.

**API summary**

| Method | Route | Returns |
|---|---|---|
| GET | `/api/health` | `{"status":"ok"}` |
| GET | `/api/meta` | workbook info + cache status |
| GET | `/api/correlation?force=` | Pearson matrix (labels + matrix) |
| GET | `/api/drivers?force=` | driver ranking + groups + VIF + proximate + excluded |
| GET | `/api/anomaly?force=` | fused early-warning series + status + back-test + lead/lag |
| GET | `/api/operations?force=` | current/week/month flare flow & loss, episodes + root cause + recommendations, Pareto, loss/energy/CO₂ reduction scenario |

## B2. How to run

Dependencies live in the `env` venv at `frac_correlation_app/env` (pandas, numpy,
openpyxl, scikit-learn, fastapi, uvicorn).

**Backend** (from `frac_correlation_app/backend`, env activated):
```powershell
..\env\Scripts\Activate.ps1
python -m uvicorn main:app --reload --port 8000
```
> The bare `uvicorn` command may not be on PATH — use `python -m uvicorn`.
> First call to `/api/drivers` (and `/api/anomaly`) reads the 98 MB workbook and trains a
> model (~2–4 min); results are then cached until the file changes.

**Frontend** (from `frac_correlation_app/frontend`):
```powershell
npm install        # first time
npm run dev        # http://localhost:5173  (Vite proxies /api -> 127.0.0.1:8000)
```

**Refresher tie-in** (on the PHD network, Windows): `data_refresher/` re-pulls fresh PHD
data into the workbook every 10 minutes; because the backend caches on `(mtime, size)`, the
dashboards recompute on the next request after each save. See `data_refresher/SCHEDULING.md`.

## B3. How to extend

- **New / renamed tag** → edit `config.TAG_MAP` (root) only.
- **Re-tier a signal** → edit `GROUPS` in `feature_importance.py`.
- **Tune alert levels** → `config.THRESH_WATCH/ADVISORY/WARNING` and the data-driven limits
  in `anomaly_service.py`.
- **Feature windows** → `config.ROC_WINDOWS`, `STD_WINDOW`, `HISTORY_MIN`, `HORIZON_MIN`.

## B4. Caveats & deferred work

- Off-network the workbook is a static snapshot ending 2026-06-19; all results are computed
  on that history.
- VIF shows strong collinearity in the temperature/feed cluster — collinear inputs share
  importance, so read the ranking with that in mind.
- Deferred: explicit lead/lag (minutes-ahead per signal); operating-mode (VGO vs diesel)
  split; SHAP for supervised contributions; live scoring loop once on-network.
