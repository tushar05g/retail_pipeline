import json
from pathlib import Path

import pandas as pd

from . import config


def find_source_file():
    # xlsx first (the original workbook), then the Kaggle csv
    for pattern in ("*.xlsx", "*.csv"):
        files = sorted(config.SOURCE_DIR.glob(pattern))
        if files:
            return files[0]
    raise FileNotFoundError(f"no .xlsx or .csv in {config.SOURCE_DIR}")


def read_source(path=None):
    path = Path(path) if path else find_source_file()

    # everything is read as text so nothing gets changed on the way in
    if path.suffix.lower() == ".xlsx":
        sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False)
        parts = []
        for name, df in sheets.items():
            df["source_file"] = f"{path.name}::{name}"
            df["source_row"] = range(1, len(df) + 1)
            parts.append(df)
        df = pd.concat(parts, ignore_index=True)
    else:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        df["source_file"] = path.name
        df["source_row"] = range(1, len(df) + 1)

    missing = set(config.SOURCE_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    return df


def save_raw(df):
    # overwritten on every run, so a rerun can't double anything
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = config.RAW_DIR / "online_retail_raw.csv.gz"
    df.to_csv(out, index=False, compression="gzip")

    manifest = {"rows": len(df), "sources": df["source_file"].value_counts().to_dict()}
    (config.RAW_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return out
