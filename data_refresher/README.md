# Data Refresher (Python / Excel COM)

Keeps the PHD-linked **`Frac prototype.xlsm`** workbook up to date by driving
Microsoft Excel + the Honeywell **Uniformance (PHD)** Excel add-in on a
schedule. Python equivalent of the workbook's VBA `StartRefresh` macro and the
sibling Rust tool.

## How it works

`Sheet1` pulls historian data via two add-in array formulas:

```
_xll.ExcelCompanion.Functions.PHDGetData("HPCLMR", <tags>,
    Sheet1!$A$1,   <- START time
    Sheet1!$B$1,   <- END time
    "", "Average", "1m", ...)
```

A refresh is therefore just: **set `B1` = now → recalculate → save.** Each cycle
this script:

1. opens a **private hidden** Excel instance (won't disturb a workbook you have open),
2. sets `Sheet1!B1 = now` (optionally `A1 = now − N days` for a rolling window),
3. `RefreshAll` → `CalculateUntilAsyncQueriesDone` → `CalculateFull` (the add-in re-queries PHD),
4. saves the `.xlsm` in place,
5. prints a report: add-in present?, `B1`/`A1` before→after, last data timestamp, rows added.

The correlation backend auto-recomputes when the file's mtime changes, so fresh
data flows straight through to the dashboard.

## ⚠️ Windows + PHD network only

The data fetch can **only** happen on a Windows PC where the Uniformance/PHD
add-in is installed **and** the machine can reach the PHD server (`HPCLMR`).
Off-network, `B1` still advances and the file still saves, but no new rows
arrive — the script reports `data advanced: False` rather than faking success.

## Usage

```powershell
pip install -r requirements.txt          # pywin32 (first time)

python refresh.py --once                  # single refresh (for cron / Task Scheduler)
python refresh.py --loop --interval 10    # built-in 10-min loop
python refresh.py --once --visible        # show Excel (debug)
python refresh.py --once --no-save        # dry run, don't save
python refresh.py --once --start-days 7   # rolling window: A1 = now - 7 days
```

By default `A1` (start) is **left unchanged** — the window grows from Jan 1, the
same behaviour as the workbook's macro. Use `--start-days N` if you'd rather pull
only a rolling N-day window (much faster per cycle, but the file then holds less
history).

## Scheduling (every 10 minutes)

**Windows Task Scheduler** (recommended for unattended running):

```powershell
schtasks /Create /SC MINUTE /MO 10 /TN FracRefresh ^
  /TR "python C:\Users\31980250\Desktop\dht_flare_project1\data_refresher\refresh.py --once"
```

**Linux/macOS cron** can call it on a schedule too, but the PHD add-in only runs
on Windows, so on those platforms `refresh.py` can't fetch — it would only be
useful for the read/processing side.

> Tip: make sure the workbook is **not open in Excel** when the scheduled task
> runs, or it opens read-only and can't be saved (the report will say so).
