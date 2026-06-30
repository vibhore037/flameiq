"""
inspect_excel.py
=================
Diagnostic helper -- run this once when you get an error about
"expected tag(s) not found in file" or "Could not find a Timestamp column".

It prints the first few rows of your Excel file EXACTLY as Python sees
them, so you can tell which row contains the real headers and what the
exact column names are.

USAGE:
    python inspect_excel.py

(It reads the file path from config.py automatically.)
"""

import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config


def inspect():
    path = config.HISTORIAN_EXCEL_PATH
    print(f"Inspecting: {path}\n")

    # Read the first 8 rows with NO header so we see the raw layout
    print("=" * 80)
    print("RAW first 8 rows (no header assumption) — find your header row here")
    print("=" * 80)
    raw = pd.read_excel(path, header=None, nrows=8, engine="openpyxl")
    for i, row in raw.iterrows():
        print(f"\nRow {i}:")
        for j, val in enumerate(row.values):
            print(f"  Col {j:2d}: {repr(val)}")

    # Then try each candidate header row (0, 1, 2, 3) and show what columns appear
    print("\n" + "=" * 80)
    print("Trying each candidate header row — pick the one that looks right")
    print("=" * 80)
    for hdr in [0, 1, 2, 3]:
        print(f"\n--- If HEADER_ROW = {hdr}, the column names would be: ---")
        try:
            df = pd.read_excel(path, header=hdr, nrows=2, engine="openpyxl")
            for i, c in enumerate(df.columns):
                print(f"  {i:2d}  {repr(c)}")
        except Exception as e:
            print(f"  (failed: {e})")


if __name__ == "__main__":
    inspect()
