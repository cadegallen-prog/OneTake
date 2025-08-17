import pandas as pd
import re
from pathlib import Path


def to_float(x):
    """Convert messy price strings to float."""
    try:
        return float(re.sub(r"[^0-9.\-]+", "", str(x)))
    except Exception:
        return None


def clean_str(x):
    if pd.isna(x):
        return None
    s = str(x).strip()
    return s if s else None


def nonzero_internet(x):
    """Drop empty or all-zero Internet IDs."""
    s = clean_str(x)
    if not s:
        return None
    if re.fullmatch(r"0+", s):
        return None
    return s


def main():
    # Adjust if your purchase history CSV filename changes
    src = Path("Purchase_History_August-16-2025_2-59-AM.csv")
    out = Path("consolidated_skus_master.csv")

    # --- Load purchase export ---
    text = src.read_text(errors="ignore")
    lines = text.splitlines()
    header_idx = None
    for i, line in enumerate(lines[:200]):
        if line.count(",") >= 5 and ("SKU" in line or "Product" in line or "Date" in line):
            header_idx = i
            break

    if header_idx is None:
        raise SystemExit("❌ Could not detect header row in purchase export.")

    df = pd.read_csv(src, skiprows=header_idx, header=0)

    # --- Normalize & filter to $0.01 items ---
    if "Net Unit Price" not in df.columns:
        raise SystemExit("❌ Expected 'Net Unit Price' column in purchase export.")

    df["_netunit"] = df["Net Unit Price"].apply(to_float)
    df["_qty"] = pd.to_numeric(df.get("Quantity", pd.Series([1] * len(df), index=df.index)), errors="coerce").fillna(1).astype(int)

    pennies = df[df["_netunit"] == 0.01].copy()
    if pennies.empty:
        raise SystemExit("❌ No $0.01 rows found in purchase export.")

    # --- Group by SKU ---
    if "SKU Number" not in pennies.columns:
        raise SystemExit("❌ Expected 'SKU Number' column in purchase export.")
    grp = pennies.groupby("SKU Number", dropna=False)

    def pick_name(series: pd.Series):
        s = series.dropna().astype(str)
        if s.empty:
            return ""
        return s.value_counts().index[0]

    def pick_internet(series: pd.Series):
        nonzero = [nz for nz in (nonzero_internet(x) for x in series) if nz]
        if nonzero:
            return pd.Series(nonzero).value_counts().index[0]
        zeros = [x for x in series if str(x).strip() == "0"]
        return "0" if zeros else ""

    def pick_recent_date(series: pd.Series):
        dt = pd.to_datetime(series, errors="coerce")
        if dt.notna().any():
            return dt.max()
        return ""

    # Check for required columns before accessing them
    required_cols = ["SKU Description", "Internet SKU", "_qty"]
    for col in required_cols:
        if col not in pennies.columns:
            raise SystemExit(f"❌ Expected '{col}' column in purchase export.")
    has_date = "Date" in pennies.columns

    consol_dict = {
        "SKU": [g for g in grp.groups.keys()],
        "Name": grp["SKU Description"].apply(pick_name).values,
        "Internet": grp["Internet SKU"].apply(pick_internet).values,
        "QuantityTotal": grp["_qty"].sum().values,
    }
    if has_date:
        consol_dict["MostRecentDate"] = grp["Date"].apply(pick_recent_date).values
    else:
        consol_dict["MostRecentDate"] = [""] * len(grp)

    consol = pd.DataFrame(consol_dict)

    # --- Build Query ---
    queries = []
    for _, row in consol.iterrows():
        internet = nonzero_internet(row["Internet"])
        sku = clean_str(row["SKU"])
        name = clean_str(row["Name"])
        q = internet or (sku if sku and len(sku) >= 3 else None) or (name if name and len(name) >= 3 else None)
        queries.append(q)

    consol["Query"] = queries

    # --- Add scrape pipeline columns ---
    for col in [
        "Title", "Description", "Category", "RetailPrice", "HD_URL", "ImagesFolder", "ImageCount",
        "Brand", "PriceSuggested", "LotQty", "Decision", "DecisionReason", "Notes", "ScrapeStatus", "Status",
    ]:
        consol[col] = ""

    # --- Save ---
    consol.to_csv(out, index=False)
    print(f"[OK] Wrote {out} with {len(consol)} rows (penny-only, scrape-ready)")


if __name__ == "__main__":
    main()
