\
import argparse
import os
import re
import sys
import math
from pathlib import Path
from typing import Dict, Any, List, Optional

import pandas as pd
import yaml
from dotenv import load_dotenv
from tqdm import tqdm

from fbmp_lister.util import detect_header, ensure_dir, make_slug, build_description, pick_category
from fbmp_lister.hd_scraper import scrape_many, ProductData
from fbmp_lister.builder import compute_price, compute_lot_price, save_images, write_unmatched

def pick_proxy_from_env():
    load_dotenv()
    key = os.getenv("SCRAPERAPI_KEY")
    country = os.getenv("SCRAPERAPI_COUNTRY", "us")
    if not key:
        return None
    return f"http://scraperapi:{key}@proxy-server.scraperapi.com:8001?country_code={country}"

def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Path to Home Depot CSV")
    ap.add_argument("--outdir", default="output", help="Output directory")
    ap.add_argument("--limit", type=int, default=None, help="Process only N items")
    ap.add_argument("--headful", action="store_true", help="Run browser in non-headless mode")
    return ap.parse_args()

def load_config(p: Path) -> Dict[str, Any]:
    with p.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def df_filter_pennies(df: pd.DataFrame, cfg: Dict[str, Any]) -> pd.DataFrame:
    mapcfg = cfg["csv_mapping"]
    price_col = detect_header(df.columns, mapcfg["price_paid"]) or "Price"
    qty_col = detect_header(df.columns, mapcfg["qty"]) or "Quantity"
    def to_float(x):
        try:
            return float(re.sub(r"[^0-9.]+", "", str(x)))
        except Exception:
            return None
    df["_paid"] = df[price_col].apply(to_float)
    df["_qty"] = pd.to_numeric(df[qty_col], errors="coerce").fillna(1).astype(int)
    pennies = df[df["_paid"] == 0.01].copy()
    return pennies

def build_search_items(df: pd.DataFrame, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    mapcfg = cfg["csv_mapping"]
    name_col = detect_header(df.columns, mapcfg["name"])
    sku_col = detect_header(df.columns, mapcfg["sku"])
    model_col = detect_header(df.columns, mapcfg["model"])
    internet_col = detect_header(df.columns, mapcfg["internet"])
    url_col = detect_header(df.columns, mapcfg["url"])

    items = []
    for _, row in df.iterrows():
        name = row.get(name_col) if name_col else None
        sku = str(row.get(sku_col)).strip() if sku_col and pd.notna(row.get(sku_col)) else None
        model = str(row.get(model_col)).strip() if model_col and pd.notna(row.get(model_col)) else None
        internet = str(row.get(internet_col)).strip() if internet_col and pd.notna(row.get(internet_col)) else None
        url = str(row.get(url_col)).strip() if url_col and pd.notna(row.get(url_col)) else None
        qty = int(row.get("_qty", 1))

        query = None
        if url and url.startswith("http"):
            query = url
        elif internet and internet.isdigit():
            query = internet
        elif model and len(model) >= 3:
            query = model
        elif name and len(str(name)) >= 3:
            query = str(name)

        items.append({
            "name": name,
            "sku": sku,
            "model": model,
            "internet": internet,
            "url": url,
            "qty": qty,
            "query": query,
        })
    return items

def lotting_plan(qty: int, unit_price: float, floor: float) -> Optional[int]:
    # Return lot quantity (<= qty) to reach floor or None if not possible.
    for q in range(qty, 0, -1):
        if unit_price * q >= floor:
            return q
    return None

def main():
    args = parse_args()
    outdir = Path(args.outdir)
    ensure_dir(outdir)
    cfg = load_config(Path("config.yaml"))

    df = pd.read_csv(args.input, encoding="utf-8", low_memory=False)
    pennies = df_filter_pennies(df, cfg)

    if args.limit:
        pennies = pennies.head(args.limit)

    items = build_search_items(pennies, cfg)

    proxy = pick_proxy_from_env()
    headless = not args.headful
    scr_cfg = cfg["scrape"]
    results = asyncio_run_scrape(items, proxy, headless, scr_cfg)

    xlsx_rows = []
    unmatched = []

    base_mult = cfg["pricing"]["base_multiplier"]
    floor_price = cfg["pricing"]["floor_price"]
    lot_disc = cfg["pricing"]["lot_discount"]
    lot_round_to = cfg["pricing"]["lot_round_to"]
    nudges = cfg["category_nudges"]

    images_base = outdir / "images"
    ensure_dir(images_base)

    for item, pdata in results:
        qty = int(item.get("qty", 1))
        sku = item.get("sku") or item.get("internet") or item.get("model") or make_slug(item.get("name") or "item")

        if pdata is None:
            item["reason"] = "captcha_or_blocked_or_not_found"
            unmatched.append(item)
            continue

        title = pdata.title or (item.get("name") or "").strip()
        description = pdata.description or ""
        category = pick_category(pdata.category or "Other")

        retail = pdata.retail_price
        if retail is None or retail <= 0:
            item["reason"] = "missing_retail_price"
            unmatched.append(item)
            continue

        unit_price = compute_price(retail, category, base_mult, floor_price, nudges)

        if unit_price < floor_price:
            if qty > 1:
                lot_qty = lotting_plan(qty, unit_price, floor_price)
                if lot_qty is None:
                    item["reason"] = "below_floor_even_as_lot"
                    unmatched.append(item)
                    continue
                lot_price = compute_lot_price(unit_price, lot_qty, lot_disc, lot_round_to)
                lot_title = f"{title} — Lot of {lot_qty}"
                image_folder = save_images(pdata.image_urls, images_base, sku, proxy, scr_cfg["min_image_px"], scr_cfg["normalize_to_600"])
                if not image_folder:
                    item["reason"] = "images_failed"
                    unmatched.append(item)
                    continue
                desc = build_description(title, description)
                xlsx_rows.append({
                    "Title": lot_title,
                    "Price": lot_price,
                    "Quantity": lot_qty,
                    "Condition (New)": "New",
                    "Category": category,
                    "Location (30120)": "30120",
                    "Description": desc,
                    "SKU": sku,
                    "ImageFolder": image_folder,
                    "URL": pdata.url,
                    "RetailPrice": retail,
                })
            else:
                item["reason"] = "below_floor_single_unit"
                unmatched.append(item)
                continue
        else:
            image_folder = save_images(pdata.image_urls, images_base, sku, proxy, scr_cfg["min_image_px"], scr_cfg["normalize_to_600"])
            if not image_folder:
                item["reason"] = "images_failed"
                unmatched.append(item)
                continue
            desc = build_description(title, description)
            xlsx_rows.append({
                "Title": title,
                "Price": unit_price,
                "Quantity": qty,
                "Condition (New)": "New",
                "Category": category,
                "Location (30120)": "30120",
                "Description": desc,
                "SKU": sku,
                "ImageFolder": image_folder,
                "URL": pdata.url,
                "RetailPrice": retail,
            })

    out_xlsx = outdir / "fbmp_listings.xlsx"
    out_df = pd.DataFrame(xlsx_rows, columns=["Title","Price","Quantity","Condition (New)","Category","Location (30120)","Description","SKU","ImageFolder","URL","RetailPrice"])
    out_df.to_excel(out_xlsx, index=False)

    write_unmatched(unmatched, outdir / "unmatched.csv")

    print(f"Done. Wrote {len(xlsx_rows)} listings to {out_xlsx}")
    print(f"Unmatched: {len(unmatched)} → {outdir/'unmatched.csv'}")

def asyncio_run_scrape(items, proxy, headless, scr_cfg):
    import asyncio
    return asyncio.run(
        scrape_many(
            items,
            proxy_url=proxy,
            headless=headless,
            timeout_sec=scr_cfg["timeout_sec"],
            action_delay_ms=scr_cfg["action_delay_ms"],
        )
    )

if __name__ == "__main__":
    main()
