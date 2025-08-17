import argparse, yaml, math, re
import pandas as pd
from pathlib import Path

def load_cfg(root: Path):
    return yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sell", default="output/sell_candidates.csv")
    ap.add_argument("--out", default="output/ranked_sell_list.csv")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = load_cfg(root)
    demand = cfg["decisions"]["demand_scores"]

    df = pd.read_csv(args.sell)
    if df.empty:
        print("No sell candidates.")
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(args.out, index=False)
        return

    # Heuristic time-to-sell proxy: higher demand + mid-range price
    def score_row(r):
        cat = str(r.get("Category") or "Default")
        d = demand.get(cat, demand.get("Default", 0.65))
        price = float(r.get("PriceSuggested") or 0)
        # target sweet spot 20-120; penalize extremes
        if price <= 0:
            return 0.0
        sweet = 80.0
        price_penalty = max(0.0, abs(price - sweet) / sweet)  # 0 at 80, grows outwards
        base = d * 1.0
        s = max(0.0, base * (1.0 - 0.5*price_penalty))
        return round(s, 4)

    df["GTO_Score"] = df.apply(score_row, axis=1)
    df = df.sort_values(["GTO_Score","PriceSuggested"], ascending=[False, True])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"Wrote ranked list: {args.out}")

if __name__ == "__main__":
    main()
