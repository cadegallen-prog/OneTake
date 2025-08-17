import argparse, pandas as pd
from pathlib import Path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drafts", default="output/listings_draft.csv")
    ap.add_argument("--outxlsx", default="output/fbmp_listings.xlsx")
    args = ap.parse_args()

    df = pd.read_csv(args.drafts)
    if df.empty:
        print("No drafts to export.")
        return
    df.to_excel(Path(args.outxlsx), index=False)
    print(f"Wrote: {args.outxlsx}")

if __name__ == "__main__":
    main()
