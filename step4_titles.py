import argparse
import re
import pandas as pd

from pathlib import Path

POLICY = "Cash only. Pickup only – Cartersville, GA 30120. No shipping. No meetups."

def short(s, limit=95):
    s = s.strip()
    return s if len(s)<=limit else s[:limit-1] + "…"

def clean_desc(desc: str):
    if not isinstance(desc, str) or not desc.strip():
        return ""
    # Soft clean: collapse spaces, remove superfluous HTML-ish bits
    t = re.sub(r"\s+", " ", desc).strip()
    return t

def extract_brand(title: str):
    if not isinstance(title, str):
        return ""
    # crude brand heuristic = first token before a known delimiter
    m = re.match(r"([A-Za-z0-9\-\'\&]+)", title.strip())
    return m.group(1) if m else ""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ranked", default="output/ranked_sell_list.csv")
    ap.add_argument("--out", default="output/listings_draft.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.ranked)
    cols = [
        "Title",
        "Price",
        "Quantity",
        "Condition (New)",
        "Category",
        "Location (30120)",
        "Description",
        "SKU",
        "ImageFolder",
        "URL",
        "RetailPrice",
    ]
    if df.empty:
        print("No ranked items.")
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns=cols).to_csv(out, index=False)
        return

    rows = []
    for _, r in df.iterrows():
        title = str(r.get("Title") or r.get("Name") or "").strip()
        desc = str(r.get("Description") or "").strip()
        lotqty = str(r.get("LotQty") or "").strip()
        images = str(r.get("ImagesFolder") or "").strip()
        price = r.get("PriceSuggested")
        sku = r.get("SKU")
        url = r.get("HD_URL")
        category = r.get("Category") or "Other"
        qty = int(r.get("QuantityTotal") or 1)

        brand = extract_brand(title)
        core = title
        if lotqty:
            fb_title = short(f"{brand} {core} — Lot of {lotqty}")
            out_qty = int(lotqty)
        else:
            fb_title = short(f"{brand} {core}")
            out_qty = qty

        fb_desc = "\n\n".join([clean_desc(desc), POLICY]).strip()
        rows.append({
            "Title": fb_title,
            "Price": price,
            "Quantity": out_qty,
            "Condition (New)": "New",
            "Category": category,
            "Location (30120)": "30120",
            "Description": fb_desc,
            "SKU": sku,
            "ImageFolder": images,
            "URL": url,
            "RetailPrice": r.get("RetailPrice"),
        })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=cols).to_csv(out, index=False)
    print(f"Wrote drafts: {args.out}")

if __name__ == "__main__":
    main()
