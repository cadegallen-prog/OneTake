import argparse, yaml, math, re
import pandas as pd
from pathlib import Path

def load_cfg(root: Path):
    return yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))

def to_float(x):
    try:
        return float(re.sub(r"[^0-9.]+","", str(x)))
    except Exception:
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True)
    ap.add_argument("--outdir", default="output")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = load_cfg(root)
    pricing = cfg["pricing"]
    nudges = cfg["category_nudges"]
    decisions = cfg["decisions"]
    demand = decisions["demand_scores"]

    df = pd.read_csv(args.master)
    df["RetailPrice"] = df["RetailPrice"].apply(to_float)
    df["QuantityTotal"] = pd.to_numeric(df["QuantityTotal"], errors="coerce").fillna(1).astype(int)

    base_mult = pricing["base_multiplier"]
    floor = pricing["floor_price"]
    lot_disc = pricing["lot_discount"]
    lot_round_to = pricing["lot_round_to"]

    def round_to(n, base):
        return int(base * round(float(n)/base))

    donate_rows = []
    sell_rows = []

    df = df.reset_index(drop=True)
    for i, r in df.iterrows():
        title = str(r.get("Title") or "").strip()
        cat = (r.get("Category") or "Default")
        rp = r.get("RetailPrice")
        qty = int(r.get("QuantityTotal") or 1)

        # skip if missing core scrape
        if title=="" or rp is None or pd.isna(rp) or rp<=0:
            df.at[i,"Decision"] = "Donate/Trash"
            df.at[i,"DecisionReason"] = "unknown_missing_data"
            df.at[i,"Notes"] = "Missing title and/or retail price"
            donate_rows.append(df.loc[[i]])
            continue

        nudge = nudges.get(cat, nudges.get("Default", 0.0))
        unit = math.ceil(rp * (base_mult + nudge))

        if unit < floor:
            if qty > 1:
                # find smallest lot qty to meet floor
                lot_qty = None
                for q in range(qty, 0, -1):
                    if unit * q >= floor:
                        lot_qty = q
                        break
                if lot_qty is None:
                    df.at[i,"Decision"] = "Donate/Trash"
                    df.at[i,"DecisionReason"] = "below_floor_single"
                    df.at[i,"Notes"] = "Single-qty cannot meet $20 floor"
                    donate_rows.append(df.loc[[i]])
                    continue
                lot_val = unit * lot_qty * lot_disc
                price_suggested = max(round_to(lot_val, lot_round_to), lot_round_to)
                df.at[i,"Decision"] = "Bulk Lot"
                df.at[i,"LotQty"] = lot_qty
                df.at[i,"PriceSuggested"] = price_suggested
                sell_rows.append(df.loc[[i]])
            else:
                df.at[i,"Decision"] = "Donate/Trash"
                df.at[i,"DecisionReason"] = "below_floor_single"
                df.at[i,"Notes"] = "Single unit below $20 floor"
                donate_rows.append(df.loc[[i]])
        else:
            df.at[i,"Decision"] = "List"
            df.at[i,"PriceSuggested"] = unit
            sell_rows.append(df.loc[[i]])

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    donate = pd.DataFrame(donate_rows) if donate_rows else pd.DataFrame(columns=df.columns)
    sell = pd.DataFrame(sell_rows) if sell_rows else pd.DataFrame(columns=df.columns)

    donate.to_csv(outdir / "donate_trash.csv", index=False)
    sell.to_csv(outdir / "sell_candidates.csv", index=False)
    df.to_csv(args.master, index=False)
    print(f"Wrote {outdir/'donate_trash.csv'} ({len(donate_rows)}) and {outdir/'sell_candidates.csv'} ({len(sell_rows)})")

if __name__ == "__main__":
    main()
