"""
historian_loader.py
===================
Loader for the "more data" Frac prototype workbook, which has a mixed layout
the standard single-header read (scripts/data_fetcher.py) cannot handle:

  * The original PHD block (cols B..AD) has its "<tag> - Average" header in
    Excel row 4, with data from row 5. Column B is the Timestamp axis.
  * The newer PHD blocks (cols AE..) were pasted one row higher: their header
    is in Excel row 3, data from row 4, and they reuse the main Timestamp.
  * Pasting the new blocks overwrote the old derived columns, so the
    "Flare event start flag" (flare_flag) and Nm3/hr / kg/hr columns are gone.

This loader:
  1. reads the sheet raw (no header) and detects each data column's header by
     looking for the "<tag> - Average" string in Excel row 4 OR row 3,
  2. positionally aligns every column to the Timestamp axis (so the new blocks'
     one-row offset is corrected — no look-ahead),
  3. renames known tags via config.TAG_MAP and keeps unknown (new) tags as
     their raw PHD id (e.g. "700FC7605.pv"),
  4. reconstructs flare_nm3hr / flare_kghr / flare_flag from the workbook
     formula using the columns that are present (flare valve, OH pressure,
     flare-header pressure, flare MW),
  5. caches the parsed frame to a pickle keyed by the file (mtime,size) so the
     slow ~minutes Excel parse is paid once.

Drop-in replacement for data_fetcher.fetch_historian_data(file_path, header_row).
"""

from __future__ import annotations

import os
import sys
import pickle

import re

import numpy as np
import pandas as pd

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.abspath(os.path.join(_THIS_DIR, "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)
import config  # noqa: E402

_CACHE_DIR = os.path.join(_THIS_DIR, ".cache")
_LOADER_VERSION = 3   # bump to invalidate old parsed-pickle caches when the loader changes

# Header strings that mark a real data column even though they don't contain
# " - Average" (the derived/flag columns of the original layout).
_KNOWN_NONAVG_HEADERS = {
    "timestamp", "nm3/hr", "kg/hr", "loss in rs/hr", "flare event start flag",
}

# Excel rows we scan for a column header (0-indexed): row 4 then row 3.
_HEADER_ROWS = (3, 2)   # idx 3 = Excel row 4 (original), idx 2 = Excel row 3 (new blocks)


def _is_header(val) -> bool:
    if not isinstance(val, str):
        return False
    s = val.strip().lower()
    return ("average" in s) or (s in _KNOWN_NONAVG_HEADERS)


def _cache_path(file_path: str) -> str:
    st = os.stat(file_path)
    key = f"{os.path.basename(file_path)}_{int(st.st_mtime)}_{st.st_size}_v{_LOADER_VERSION}"
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in key)
    return os.path.join(_CACHE_DIR, safe + ".pkl")


def _is_temp_tag(col: str) -> bool:
    """True if the column is a temperature signal (by friendly name or raw PHD tag)."""
    c = col.lower()
    return ("temp" in c) or bool(re.search(r"t[ci]\d", c))


def _filter_bad_values(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Replace PHYSICALLY-IMPOSSIBLE sensor readings with NaN (to be forward-filled), so
    dead / off-scale instruments (e.g. a thermocouple stuck at -8753) don't trip false
    alarms. We deliberately do NOT use a statistical (MAD/z-score) outlier filter: a real
    pressure/temperature EXCURSION that precedes flaring looks like a statistical outlier,
    and removing it would erase the very signal we need to detect. Only off-scale garbage
    is removed:
      - temperature tags outside [-50, 1500] °C   -> NaN
      - any tag with |value| > 1e6 or non-finite   -> NaN
    """
    report: dict[str, int] = {}
    for col in df.columns:
        if col == "ts":
            continue
        s = pd.to_numeric(df[col], errors="coerce")
        if s.notna().sum() == 0:
            continue
        bad = ~np.isfinite(s) | (s.abs() > 1e6)
        if _is_temp_tag(col):
            bad |= (s < -50) | (s > 1500)
        # don't count NaNs that were already NaN
        bad = bad & s.notna()
        nbad = int(bad.sum())
        if nbad:
            df[col] = s.mask(bad)
            report[col] = nbad
    return df, report


def _reconstruct_flare(df: pd.DataFrame) -> pd.DataFrame:
    """Recompute Nm3/hr, kg/hr and flare_flag from the workbook formula:
        Nm3/hr = 700 * (valve/100)^1.7 * sqrt(max(oh_press - flare_hdr_press, 0))
        kg/hr  = Nm3/hr * (MW / 22.414)
        flag   = 1 if Nm3/hr > 5 else 0
    Uses flare_cv_op (valve), oh_drum_pressure, flare_header_press, flare_mw.
    """
    need = {"flare_cv_op", "oh_drum_pressure", "flare_header_press"}
    if not need.issubset(df.columns):
        return df
    x = pd.to_numeric(df["flare_cv_op"], errors="coerce")
    s = pd.to_numeric(df["oh_drum_pressure"], errors="coerce")
    z = pd.to_numeric(df["flare_header_press"], errors="coerce")
    dp = (s - z).clip(lower=0)
    nm3 = 700.0 * np.power((x / 100.0).clip(lower=0), 1.7) * np.sqrt(dp)
    df["flare_nm3hr"] = nm3
    if "flare_mw" in df.columns:
        mw = pd.to_numeric(df["flare_mw"], errors="coerce")
        df["flare_kghr"] = nm3 * (mw / 22.414)
    df["flare_flag"] = (nm3 > 5).astype(int)
    return df


def _read_workbook(file_path: str) -> pd.DataFrame:
    raw = pd.read_excel(file_path, header=None, engine="openpyxl")

    # Timestamp axis = first column whose row-4 header is "Timestamp".
    ts_col = None
    for c in range(min(8, raw.shape[1])):
        if isinstance(raw.iat[3, c], str) and raw.iat[3, c].strip().lower() == "timestamp":
            ts_col = c
            break
    if ts_col is None:
        ts_col = 1  # column B fallback
    ts = pd.to_datetime(raw.iloc[4:, ts_col].reset_index(drop=True), errors="coerce")
    n = ts.notna().sum()
    ts = ts.iloc[:n]

    data: dict[str, pd.Series] = {}
    for c in range(raw.shape[1]):
        if c == ts_col:
            continue
        header, hrow = None, None
        for hr in _HEADER_ROWS:                      # prefer Excel row 4, then row 3
            if _is_header(raw.iat[hr, c]):
                header, hrow = str(raw.iat[hr, c]).strip(), hr
                break
        if header is None:
            continue
        data_start = hrow + 1                        # data begins the row after the header
        col = pd.to_numeric(
            raw.iloc[data_start:data_start + n, c].reset_index(drop=True), errors="coerce"
        )
        if len(col) < n:                             # pad if the column ran short
            col = col.reindex(range(n))
        data[header] = col

    df = pd.DataFrame(data)
    df.index = pd.Index(ts, name="ts")
    return df


def fetch_historian_data(file_path: str | None = None, header_row=None) -> pd.DataFrame:
    """Drop-in replacement for data_fetcher.fetch_historian_data, tolerant of the
    'more data' mixed-layout workbook. `header_row` is accepted for signature
    compatibility but ignored (the layout is auto-detected)."""
    file_path = file_path or config.HISTORIAN_EXCEL_PATH
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Historian workbook not found: {file_path}")

    cache = _cache_path(file_path)
    if os.path.exists(cache):
        try:
            df = pd.read_pickle(cache)
            print(f"[historian_loader] cache hit: {os.path.basename(cache)} "
                  f"({len(df):,} rows)")
            return df
        except Exception:
            pass

    print(f"[historian_loader] Reading (no cache): {file_path}")
    df = _read_workbook(file_path)

    # rename known tags to friendly names; unknown tags -> raw PHD id (drop ' - Average')
    rename = {}
    for col in df.columns:
        if col in config.TAG_MAP:
            rename[col] = config.TAG_MAP[col]
        else:
            rename[col] = col[: -len(" - Average")].strip() if col.lower().endswith(" - average") else col
    df = df.rename(columns=rename)
    df = df.loc[:, ~df.columns.duplicated()]

    # scrub bad sensor values BEFORE reconstructing flare (which uses valve/pressure cols)
    df, bad_report = _filter_bad_values(df)
    if bad_report:
        top = sorted(bad_report.items(), key=lambda kv: -kv[1])[:6]
        print("[historian_loader] bad values -> NaN: "
              + ", ".join(f"{k}:{v}" for k, v in top)
              + (f" (+{len(bad_report)-6} more)" if len(bad_report) > 6 else ""))

    df = _reconstruct_flare(df)

    n_before = df.isna().sum().sum()
    df = df.ffill().bfill()
    n_after = df.isna().sum().sum()

    # drop dead sensors (still entirely NaN after fill) — downstream guards on column presence
    dead = [c for c in df.columns if c != "ts" and df[c].isna().all()]
    if dead:
        df = df.drop(columns=dead)
        print(f"[historian_loader] dropped {len(dead)} dead (all-NaN) tag(s): {dead}")

    print(f"[historian_loader] Loaded {len(df):,} rows | {df.index.min()} to {df.index.max()}")
    print(f"[historian_loader] columns: {len(df.columns)} | filled {n_before - n_after} NaNs "
          f"({n_after} remain)")

    os.makedirs(_CACHE_DIR, exist_ok=True)
    try:
        df.to_pickle(cache)
        print(f"[historian_loader] cached -> {os.path.basename(cache)}")
    except Exception as e:
        print(f"[historian_loader] cache write skipped: {e}")
    return df


if __name__ == "__main__":
    import time
    t0 = time.time()
    df = fetch_historian_data()
    print(f"\nloaded in {time.time()-t0:.1f}s")
    print(f"rows: {len(df):,}  range {df.index.min()} -> {df.index.max()}")
    print(f"columns ({len(df.columns)}):")
    for c in df.columns:
        print(f"   {c}")
    if "flare_flag" in df.columns:
        print(f"\nflare_flag: {int(df['flare_flag'].sum()):,} flaring minutes "
              f"({100*df['flare_flag'].mean():.2f}%)")
