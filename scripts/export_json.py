import sys
import json
import math
import pandas as pd
import pandas.api.types as ptypes


def main():

    in_path = "files/test.xlsx"
    out_path = sys.argv[2] if len(sys.argv) >= 3 else in_path.rsplit('.', 1)[0] + '.json'

    # Read first sheet as-is; columns in the Excel become keys
    df = pd.read_excel(in_path, engine="openpyxl")

    # If a 'Date' column exists, coerce it to ISO yyyy-mm-dd strings for the web filters
    if "Date" in df.columns:
        col = df["Date"]
        try:
            if ptypes.is_datetime64_any_dtype(col):
                df["Date"] = col.dt.strftime("%Y-%m-%d")
            elif ptypes.is_numeric_dtype(col):
                # Likely Excel serial dates (days from 1899-12-30) or epoch days
                # Prefer Excel origin; non-sensical values will become NaT
                dt_series = pd.to_datetime(col, origin="1899-12-30", unit="D", errors="coerce")
                # Fallback: if still NaT, try epoch milliseconds/seconds
                mask_nat = dt_series.isna()
                if mask_nat.any():
                    # Heuristic: large numbers -> ms, smaller -> s
                    fallback = col.copy()
                    # Convert to numeric safely
                    fallback = pd.to_numeric(fallback, errors="coerce")
                    # Split ms vs s
                    ms_mask = fallback >= 10_000_000_000  # >= ~2001 in seconds -> assume ms
                    s_mask = (~ms_mask) & (~fallback.isna())
                    dt_series.loc[ms_mask] = pd.to_datetime(fallback.loc[ms_mask], unit="ms", errors="coerce")
                    dt_series.loc[s_mask] = pd.to_datetime(fallback.loc[s_mask], unit="s", errors="coerce")
                df["Date"] = dt_series.dt.strftime("%Y-%m-%d")
            else:
                # Try best-effort string parsing
                dt_series = pd.to_datetime(col.astype(str), errors="coerce")
                df["Date"] = dt_series.dt.strftime("%Y-%m-%d")
        except Exception:
            # Leave as-is on failure
            pass

    # Normalize column names to strings
    df.columns = [str(c) for c in df.columns]

    # Convert NaNs to None for JSON compatibility
    records = json.loads(df.to_json(orient="records"))

    with open(out_path, "w") as f:
        json.dump({"rows": records}, f)

    print(f"Wrote JSON: {out_path} ({len(records)} rows)")


if __name__ == "__main__":
    main()
