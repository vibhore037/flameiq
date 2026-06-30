"""
refresh.py
==========
Drives Microsoft Excel + the Honeywell Uniformance (PHD) add-in to pull
fresh historian data into the "Frac prototype.xlsm" workbook, then saves it.

How the workbook works
----------------------
Sheet1 contains two array formulas:
    _xll.ExcelCompanion.Functions.PHDGetData("HPCLMR", <tags>,
        Sheet1!$A$1,        <- START time
        Sheet1!$B$1,        <- END time
        "", "Average", "1m", ...)
The PHD add-in re-queries the historian for the A1..B1 window every time the
workbook recalculates. So a refresh is simply:
    set B1 = now  ->  recalculate  ->  save.
(This is exactly what the workbook's tiny VBA macro does on a 1-minute timer.)

IMPORTANT
---------
The actual data fetch can ONLY happen on a Windows PC where the Uniformance /
PHD Excel add-in is installed and authenticated to the PHD server. Without it,
B1 still advances and the file still saves, but PHDGetData returns no new rows
(the formula errors or yields stale values). This script detects and reports
that situation instead of pretending it succeeded.

Usage
-----
    python refresh.py --once                 # single refresh, then exit (for cron / Task Scheduler)
    python refresh.py --loop --interval 10   # refresh every 10 minutes (built-in loop)
    python refresh.py --once --visible        # show Excel (debugging)
    python refresh.py --once --no-save         # dry run: refresh but do not save
    python refresh.py --once --start-days 7    # rolling window: also set A1 = now - 7 days
    python refresh.py --once --file "C:\\path\\to\\other.xlsm"

Scheduling (cross-platform intent, but the refresh itself is Windows-only):
    Windows : schtasks /Create /SC MINUTE /MO 10 /TN FracRefresh ^
              /TR "python C:\\...\\data_refresher\\refresh.py --once"
    Linux/macOS cron can call it too, but the PHD add-in only runs on Windows,
    so on those platforms it can only read an already-refreshed file.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta

# --- reuse the parent project's config for the workbook path (single source) ---
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_THIS_DIR, ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

try:
    import config  # noqa: E402
    _DEFAULT_PATH = config.HISTORIAN_EXCEL_PATH
except Exception:
    _DEFAULT_PATH = None

# Excel constants we need (avoids importing a type library).
XL_UP = -4162          # xlUp, for .End(xlUp)
UPDATE_LINKS_NEVER = 0  # Workbooks.Open(UpdateLinks:=0)

ADDIN_HINTS = ("uniformance", "phd", "excelcompanion", "honeywell")


def _log(msg: str) -> None:
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def _excel_serial_to_dt(value):
    """Convert whatever Excel returns for a date cell into a datetime, or None."""
    if value is None:
        return None
    # pywin32 usually returns a pywintypes.datetime (tz-aware) for date cells.
    if hasattr(value, "year"):
        try:
            return datetime(value.year, value.month, value.day,
                            value.hour, value.minute, value.second)
        except Exception:
            return None
    # Fallback: a raw Excel serial number.
    if isinstance(value, (int, float)):
        return datetime(1899, 12, 30) + timedelta(days=float(value))
    return None


def _detect_addin(app) -> dict:
    """Look for the Uniformance/PHD COM add-in so we can report connectivity."""
    found = []
    try:
        for ad in app.COMAddIns:
            try:
                desc = (ad.Description or "") + " " + (ad.progID or "")
            except Exception:
                desc = ""
            if any(h in desc.lower() for h in ADDIN_HINTS):
                connected = None
                try:
                    connected = bool(ad.Connect)
                except Exception:
                    pass
                found.append({"id": desc.strip(), "connected": connected})
    except Exception as e:
        return {"present": None, "addins": [], "note": f"could not enumerate COM add-ins: {e}"}
    return {"present": len(found) > 0, "addins": found}


def _find_timestamp_col(ws, header_row: int = 4, scan_cols: int = 20) -> int:
    """
    Locate the time-axis column by finding the 'Timestamp' header in row 4
    (the PHD add-in writes column headers there). Falls back to column B (2),
    which is where the first PHDGetData block's time axis lives.
    """
    try:
        for col in range(1, scan_cols + 1):
            val = ws.Cells(header_row, col).Value
            if isinstance(val, str) and val.strip().lower() == "timestamp":
                return col
    except Exception:
        pass
    return 2


def _last_data_timestamp(ws, ts_col: int):
    """Timestamp of the last populated row in the time-axis column."""
    try:
        last_row = ws.Cells(ws.Rows.Count, ts_col).End(XL_UP).Row
        val = ws.Cells(last_row, ts_col).Value
        return last_row, _excel_serial_to_dt(val)
    except Exception:
        return None, None


def refresh_once(path: str, *, visible: bool = False, save: bool = True,
                 start_days: int | None = None, settle_seconds: float = 0.0) -> dict:
    """
    Open the workbook in a private hidden Excel instance, advance the query
    window, recalculate (which makes the PHD add-in re-pull), and save.

    Returns a report dict describing exactly what happened.
    """
    if sys.platform != "win32":
        return {"ok": False, "error": "Refresh requires Windows + Excel + the Uniformance add-in "
                                       f"(current platform: {sys.platform})."}

    import pythoncom
    import win32com.client

    report: dict = {"ok": False, "path": path, "saved": False}
    pythoncom.CoInitialize()
    app = None
    wb = None
    try:
        # Private instance so we never disturb a workbook the user has open.
        app = win32com.client.DispatchEx("Excel.Application")
        app.Visible = visible
        app.DisplayAlerts = False
        app.ScreenUpdating = False
        try:
            app.AskToUpdateLinks = False
        except Exception:
            pass

        report["addin"] = _detect_addin(app)

        wb = app.Workbooks.Open(path, UpdateLinks=UPDATE_LINKS_NEVER)
        report["read_only"] = bool(getattr(wb, "ReadOnly", False))
        ws = wb.Worksheets("Sheet1")
        ts_col = _find_timestamp_col(ws)
        report["timestamp_col"] = ts_col

        # --- snapshot BEFORE ---
        b1_before = _excel_serial_to_dt(ws.Range("B1").Value)
        a1_before = _excel_serial_to_dt(ws.Range("A1").Value)
        row_before, ts_before = _last_data_timestamp(ws, ts_col)
        report["before"] = {
            "A1_start": str(a1_before),
            "B1_end": str(b1_before),
            "last_data_row": row_before,
            "last_data_ts": str(ts_before),
        }

        # --- advance the query window ---
        now = datetime.now()
        ws.Range("B1").Value = now           # end = now (what the VBA macro does)
        if start_days is not None:           # optional rolling window
            ws.Range("A1").Value = now - timedelta(days=start_days)

        # --- recalculate so the add-in re-queries PHD ---
        try:
            wb.RefreshAll()                  # harmless here (no data connections)
        except Exception:
            pass
        try:
            app.CalculateUntilAsyncQueriesDone()
        except Exception:
            pass
        app.CalculateFull()
        try:
            app.CalculateUntilAsyncQueriesDone()
        except Exception:
            pass
        if settle_seconds:
            time.sleep(settle_seconds)

        # --- snapshot AFTER ---
        b1_after = _excel_serial_to_dt(ws.Range("B1").Value)
        a1_after = _excel_serial_to_dt(ws.Range("A1").Value)
        row_after, ts_after = _last_data_timestamp(ws, ts_col)
        # Did the PHD function actually return values (vs an error)?
        b2_val = ws.Range("B2").Value
        formula_errored = isinstance(b2_val, str) and b2_val.startswith("#")
        report["after"] = {
            "A1_start": str(a1_after),
            "B1_end": str(b1_after),
            "last_data_row": row_after,
            "last_data_ts": str(ts_after),
            "phd_formula_value": repr(b2_val),
            "phd_formula_errored": formula_errored,
        }

        # Did new data actually arrive?
        rows_added = None
        if isinstance(row_before, int) and isinstance(row_after, int):
            rows_added = row_after - row_before
        data_advanced = bool(ts_before and ts_after and ts_after > ts_before)
        report["rows_added"] = rows_added
        report["data_advanced"] = data_advanced

        if save:
            if report["read_only"]:
                report["save_error"] = ("workbook opened READ-ONLY (it is open in another "
                                         "Excel instance / locked) — cannot save in place.")
            else:
                wb.Save()
                report["saved"] = True

        report["ok"] = True
        return report

    except Exception as e:
        report["error"] = f"{type(e).__name__}: {e}"
        return report
    finally:
        try:
            if wb is not None:
                wb.Close(SaveChanges=False)
        except Exception:
            pass
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _print_report(r: dict) -> None:
    print("-" * 64)
    if not r.get("ok"):
        _log(f"REFRESH FAILED: {r.get('error', 'unknown error')}")
        return
    addin = r.get("addin", {})
    present = addin.get("present")
    if present is True:
        _log(f"Uniformance/PHD add-in: PRESENT -> {addin.get('addins')}")
    elif present is False:
        _log("Uniformance/PHD add-in: NOT FOUND — no live PHD connection on this machine.")
    else:
        _log(f"Uniformance/PHD add-in: unknown ({addin.get('note', '')})")

    b, a = r.get("before", {}), r.get("after", {})
    _log(f"B1 end   : {b.get('B1_end')}  ->  {a.get('B1_end')}")
    _log(f"A1 start : {b.get('A1_start')}  ->  {a.get('A1_start')}")
    _log(f"last data: {b.get('last_data_ts')}  ->  {a.get('last_data_ts')}")
    _log(f"rows added: {r.get('rows_added')}   data advanced: {r.get('data_advanced')}")
    if a.get("phd_formula_errored"):
        _log(f"PHD formula returned an ERROR: {a.get('phd_formula_value')} "
             f"(add-in not registered / not connected)")
    if r.get("read_only"):
        _log("NOTE: workbook was READ-ONLY (open elsewhere) — not saved.")
    elif r.get("save_error"):
        _log(f"NOTE: {r['save_error']}")
    else:
        _log(f"saved: {r.get('saved')}")

    if r.get("data_advanced"):
        _log("RESULT: fresh PHD data was pulled. ✅")
    else:
        _log("RESULT: window advanced but NO new data arrived "
             "(expected when off the PHD network / add-in absent).")


def main() -> int:
    ap = argparse.ArgumentParser(description="Refresh the PHD-linked Frac prototype workbook.")
    ap.add_argument("--file", default=_DEFAULT_PATH, help="Path to the .xlsm (default: from config.py)")
    ap.add_argument("--once", action="store_true", help="Single refresh then exit")
    ap.add_argument("--loop", action="store_true", help="Refresh repeatedly")
    ap.add_argument("--interval", type=float, default=10.0, help="Loop interval in minutes (default 10)")
    ap.add_argument("--visible", action="store_true", help="Show the Excel window (debug)")
    ap.add_argument("--no-save", action="store_true", help="Refresh but do not save (dry run)")
    ap.add_argument("--start-days", type=int, default=None,
                    help="Rolling window: also set A1 = now - N days (default: leave A1 unchanged)")
    ap.add_argument("--settle", type=float, default=0.0,
                    help="Extra seconds to wait after recalc for slow async queries")
    args = ap.parse_args()

    if not args.file:
        _log("No workbook path. Pass --file or set HISTORIAN_EXCEL_PATH in config.py.")
        return 2
    if not os.path.exists(args.file):
        _log(f"Workbook not found: {args.file}")
        return 2
    if not (args.once or args.loop):
        args.once = True  # default to a single run

    def do_one():
        _log(f"Refreshing: {args.file}")
        r = refresh_once(args.file, visible=args.visible, save=not args.no_save,
                         start_days=args.start_days, settle_seconds=args.settle)
        _print_report(r)
        return r

    if args.loop:
        _log(f"Loop mode: every {args.interval} min. Ctrl+C to stop.")
        try:
            while True:
                do_one()
                _log(f"Sleeping {args.interval} min…")
                time.sleep(args.interval * 60)
        except KeyboardInterrupt:
            _log("Stopped.")
            return 0
    else:
        r = do_one()
        return 0 if r.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
