"""
data_fetcher.py
================
Step 1 of the pipeline: read the historian export (Excel) and turn it
into a clean, standardized pandas DataFrame.

Usage (standalone test):
    python data_fetcher.py

Usage (from other scripts):
    from data_fetcher import fetch_historian_data
    df = fetch_historian_data()
"""

import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config


def fetch_historian_data(file_path: str = None, header_row: int = None) -> pd.DataFrame:
    """
    Reads the historian Excel export and returns a clean DataFrame:
      - columns renamed to friendly names via config.TAG_MAP
      - indexed by timestamp, sorted chronologically
      - forward/backward filled for short data gaps

    Parameters
    ----------
    file_path : str, optional
        Override the file path from config.py (useful for testing with
        a different file without editing config.py).
    header_row : int, optional
        Override the header row from config.py.

    Returns
    -------
    pd.DataFrame
        Indexed by datetime ('ts'), one column per tag (friendly name).
    """
    file_path  = file_path  or config.HISTORIAN_EXCEL_PATH
    header_row = header_row if header_row is not None else config.HEADER_ROW

    print(f"[data_fetcher] Reading: {file_path}")
    df = pd.read_excel(file_path, header=header_row, engine="openpyxl")

    # Drop the leading unnamed index column if present (Excel row numbers)
    if "Unnamed: 0" in df.columns:
        df = df.drop(columns=["Unnamed: 0"])

    # Rename columns to friendly names using the central tag map.
    # Any column not in the map is left as-is (so nothing silently disappears).
    rename_map = {k: v for k, v in config.TAG_MAP.items() if k in df.columns}
    missing_tags = [k for k in config.TAG_MAP if k not in df.columns]
    if missing_tags:
        print(f"[data_fetcher] WARNING - {len(missing_tags)} expected tag(s) "
              f"not found in file and will be skipped:")
        for m in missing_tags:
            print(f"    - {m}")

    df = df.rename(columns=rename_map)

    if "ts" not in df.columns:
        raise ValueError(
            "Could not find a Timestamp column after renaming. "
            "Check config.TAG_MAP and config.HEADER_ROW."
        )

    df["ts"] = pd.to_datetime(df["ts"])
    df = df.set_index("ts").sort_index()

    # Fill short gaps (sensor dropout) -- forward fill then backward fill
    # for any remaining leading NaNs.
    n_before = df.isna().sum().sum()
    df = df.ffill().bfill()
    n_after = df.isna().sum().sum()
    print(f"[data_fetcher] Filled {n_before - n_after} missing values "
          f"({n_after} remain if any tag is entirely empty)")

    print(f"[data_fetcher] Loaded {len(df):,} rows | "
          f"{df.index.min()}  to  {df.index.max()}")

    return df


def fetch_latest_window(file_path: str = None, minutes: int = None) -> pd.DataFrame:
    """
    Returns only the most recent `minutes` of data from the historian file.
    This is what the live prediction script will call every minute --
    in a real PI/historian integration this would be a live tag query
    instead of reading the whole Excel file, but the interface (a
    DataFrame indexed by time, friendly column names) stays identical.

    Parameters
    ----------
    minutes : int, optional
        How many minutes of trailing history to return.
        Defaults to config.HISTORY_MIN (90 minutes), which is the
        minimum window the feature engine needs.
    """
    minutes = minutes or config.HISTORY_MIN
    df = fetch_historian_data(file_path)
    cutoff = df.index.max() - pd.Timedelta(minutes=minutes)
    window = df.loc[df.index >= cutoff]
    print(f"[data_fetcher] Returning last {minutes} min "
          f"({len(window)} rows) ending {df.index.max()}")
    return window


if __name__ == "__main__":
    # Standalone test -- run this file directly to sanity check your
    # historian file and tag mapping before running the full pipeline.
    df = fetch_historian_data()
    print("\nColumns found:")
    print(list(df.columns))
    print("\nFirst 3 rows:")
    print(df.head(3))
    print("\nLast 3 rows:")
    print(df.tail(3))
