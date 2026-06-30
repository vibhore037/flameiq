# DHT Fractionator Flare Intelligence — Prototype

This is a runnable Python prototype that reads your historian Excel export
and produces:
  - Layer 1: flare cost accounting (daily / monthly Rs reports)
  - Layer 2: root cause classification + Pareto analysis
  - Layer 3: live risk score with 30-90 minute advance warning

It is built so you can re-run it any time you export a fresh Excel file
from your historian, with **zero code changes** required for normal use.


## 1. FOLDER STRUCTURE

```
dht_flare_project/
├── config.py                  <- EDIT THIS for file paths / tag names / thresholds
├── run_prototype.py            <- RUN THIS to execute the whole pipeline
├── models/
│   ├── model_a.pkl              (the trained model - do not edit)
│   └── feat_cols.txt            (list of features the model expects - do not edit)
├── scripts/
│   ├── data_fetcher.py          Step 1: reads the Excel file
│   ├── feature_engine.py        Step 2: computes the 66 engineered features
│   ├── episode_detector.py      Step 3: finds flare episodes + classifies cause
│   ├── predictor.py             Step 4: loads model, scores live risk
│   └── cost_calculator.py       Step 5: Rs/hr cost + daily/monthly reports
├── outputs/                     <- results get saved here after each run
└── README.md                    <- this file
```


## 2. ONE-TIME SETUP

### 2.1 Install Python packages

```bash
pip install pandas numpy scikit-learn joblib openpyxl
```

(If you get a permission error on Linux/Mac, add `--user` to the command.)

### 2.2 Point the script at your Excel file

Open `config.py` and edit this line near the top:

```python
HISTORIAN_EXCEL_PATH = os.environ.get(
    "DHT_HISTORIAN_FILE",
    "/mnt/user-data/uploads/frac_prototype_values_files.xlsx"   # <-- CHANGE THIS
)
```

Replace the path with wherever your historian export lives, e.g.:

```python
    "C:/Users/Neeraj/Documents/DHT_Flare/frac_prototype_values_files.xlsx"
```

You can also set it without editing the file, using an environment variable:

```bash
# Windows (Command Prompt)
set DHT_HISTORIAN_FILE=C:\path\to\your_export.xlsx
python run_prototype.py

# Windows (PowerShell)
$env:DHT_HISTORIAN_FILE="C:\path\to\your_export.xlsx"
python run_prototype.py

# Linux / Mac
export DHT_HISTORIAN_FILE=/path/to/your_export.xlsx
python run_prototype.py
```

### 2.3 Check the tag mapping matches your file

`config.py` has a `TAG_MAP` dictionary that maps your historian's exact
column names (e.g. `"700TC3406.pv - Average"`) to short internal names
(e.g. `"frac_inlet_temp"`).

If your new export ever has different column names (e.g. historian
software upgrade, different tag naming convention), this is the ONLY
place you need to update. Nothing else in the project hardcodes a tag
name.

To check what columns your file actually has, run:

```bash
cd dht_flare_project
python scripts/data_fetcher.py
```

This prints every column found and warns you if any tag from `TAG_MAP`
is missing.


## 3. RUNNING THE PROTOTYPE

### Full analysis (recommended first run)

```bash
cd dht_flare_project
python run_prototype.py
```

This runs all 5 steps and prints a full summary to the screen:
1. Loads the Excel file
2. Finds every flare episode in the data
3. Classifies the root cause of each episode + prints the Pareto table
4. Computes the live risk score for the most recent timestamp in the file
5. Computes daily and monthly Rs/hr cost reports

It also saves 4 CSV files to `outputs/`:
- `episodes_classified.csv` — every flare episode with its cause
- `cause_pareto.csv` — top causes ranked by volume
- `daily_flare_report.csv` — day-by-day kg and Rs lost
- `monthly_flare_report.csv` — month-by-month kg and Rs lost

### Quick risk check only (fast)

If you just want today's risk score without re-running the full
episode/cost analysis:

```bash
python run_prototype.py --predict-only
```

### Point at a different file without editing config.py

```bash
python run_prototype.py --file "C:\path\to\another_export.xlsx"
```


## 4. WHAT TO DO EACH TIME YOU GET A NEW HISTORIAN EXPORT

1. Export the same set of tags from your historian into Excel, in the
   same column layout (or update `TAG_MAP` in `config.py` if the layout
   changed).
2. Save the new file (anywhere — just update `HISTORIAN_EXCEL_PATH` in
   `config.py`, or use `--file` on the command line).
3. Run: `python run_prototype.py`
4. Check `outputs/` for the updated CSVs, and read the console output
   for the live risk score and alert level.

No retraining is needed unless your process has changed significantly
(new equipment, major revamp, different feed slate) — the model was
trained on 4 months of normal operating variation and should generalize
to new data with similar dynamics.


## 5. UNDERSTANDING THE OUTPUT

### Risk score and alert level (Layer 3)

| Risk score | Alert level | Meaning                                  |
|-----------|-------------|-------------------------------------------|
| < 0.40    | NORMAL      | No flare risk indicated                   |
| 0.40-0.59 | WATCH       | Possible flare in 45-90 min, monitor      |
| 0.60-0.74 | ADVISORY    | Possible flare in 20-45 min, take action  |
| ≥ 0.75    | WARNING     | Possible flare in 5-20 min, act now       |

These thresholds are set in `config.py` (`THRESH_WATCH`, `THRESH_ADVISORY`,
`THRESH_WARNING`) and can be tuned based on your false-alarm tolerance.

### Cause categories (Layer 2)

The classifier assigns each flare episode to one of seven categories
based on which signal deviated most before the flare:
- Upstream thermal (inlet temp)
- Stripper / lighter fraction slip
- LP steam surge
- Condenser / cooler degradation
- Pump-around imbalance
- Feed reduction / upstream change
- Control / CV malfunction

This is a heuristic, signal-based classification — it identifies the
*type* of upset, not the specific equipment tag (e.g. it says "pump-around
imbalance" but not "pump P-3802 bearing failure"). Linking to specific
equipment requires cross-referencing maintenance/alarm logs, which is a
separate enhancement.

### Cost report (Layer 1)

`cost_calculator.py` currently uses your historian's metered flare flow
(`flare_kghr`) directly — it does NOT yet do first-principles flow
estimation from pressure/composition/header geometry. If your flare
meter is known to be unreliable, this is the next thing to build (see
`get_flow_kghr()` in `cost_calculator.py` — that's the only function
that needs replacing).

Edit `FLARE_GAS_PRICE_RS_PER_KG` in `config.py` to match your actual
fuel gas valuation — it is currently a placeholder value.


## 6. KNOWN LIMITATIONS (BE AWARE OF THESE)

1. **Flow estimation is not first-principles.** Uses the meter reading
   directly. See Section 5 above.
2. **Cause classification is signal-based, not equipment-specific.**
   Doesn't say which valve/pump/exchanger — only which signal category.
3. **No dynamic natural-language alert message yet.** The model gives a
   risk score and top contributing features (printed to console), but
   does not generate a full sentence like "CDU pressure building —
   anticipate flare if not corrected." This requires SHAP integration
   (see comment block in `predictor.py`, function `top_contributing_features`).
4. **No recurrence detection.** Doesn't yet flag "this cause occurred
   5 times this month, always around 1pm" — useful for engineering
   action items. Would need to be added to `episode_detector.py`.
5. **Model is trained on Jan-May 2026 data only.** If your process
   conditions drift significantly over time (catalyst aging, new feed
   sources, equipment changes), the model should be retrained
   periodically with fresh data.


## 7. NEXT STEPS / ENHANCEMENTS

If you want to extend this prototype toward a production system, the
priority order discussed was:
1. Flare flow estimation model (Layer 1) — needs header pipe diameter
   and Cv from P&ID, plus the pressure/MW tags you already have.
2. SHAP-based dynamic alert messages (Layer 3) — `pip install shap`
   and replace the heuristic in `predictor.py`.
3. Recurrence detection (Layer 2) — group episodes by cause + time-of-day
   + day-of-week, flag patterns occurring 3+ times/month.
4. Live deployment — replace `data_fetcher.py`'s Excel read with a live
   PI OLEDB / REST API call, run on a 1-minute schedule (Windows Task
   Scheduler or cron), write the risk score back as a calculated PI tag.
