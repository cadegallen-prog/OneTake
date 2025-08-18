import argparse, os, asyncio
from pathlib import Path
import pandas as pd
from dotenv import load_dotenv
import yaml

from fbmp_lister.util import ensure_dir, make_slug
from fbmp_lister.hd_scraper import scrape_many
from fbmp_lister.builder import save_images


def load_cfg(root: Path):
    return yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))


def pick_proxy_from_env():
    load_dotenv()
    key = os.getenv("SCRAPERAPI_KEY")
    country = os.getenv("SCRAPERAPI_COUNTRY", "us")
    if not key:
        return None
    return f"http://scraperapi:{key}@proxy.scraperapi.com:8001?country_code={country}&render=true"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True, help="Path to consolidated_skus_master.csv")
    ap.add_argument("--outdir", default="output", help="Base output directory")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--concurrency", type=int, default=None, help="Concurrent browser pages")
    render = ap.add_mutually_exclusive_group()
    render.add_argument("--headless", dest="headless", action="store_true")
    render.add_argument("--headful", dest="headless", action="store_false")
    ap.set_defaults(headless=None)
    args = ap.parse_args()

    root = Path(__file__).resolve().parent
    cfg = load_cfg(root)
    scr = cfg["scrape"]
    headless = scr.get("headless", True) if args.headless is None else args.headless
    concurrency = args.concurrency or scr.get("concurrent_pages", 3)

    df = pd.read_csv(args.master)
    if args.limit:
        df = df.head(args.limit)

    # Only scrape rows missing Title or RetailPrice
    todo_mask = (
        df["Title"].isna() | df["Title"].astype(str).str.strip().eq("") |
        df["RetailPrice"].isna() | df["RetailPrice"].astype(str).str.strip().eq("")
    )
    todos = df[todo_mask].copy()

    print(f"[step1] rows to scrape: {len(todos)}")
    if len(todos) > 0:
        print(f"[step1] first query: {todos.iloc[0]['Query']}")

    # Build scrape items
    items = []
    for idx, r in enumerate(todos.itertuples(index=False), start=1):
        q = str(r.Query or "").strip()
        print(f"[step1] Preparing {idx}/{len(todos)} | SKU={r.SKU} | Query={q}")
        items.append({
            "query": q,
            "sku": r.SKU,
            "qty": r.QuantityTotal
        })

proxy_url = pick_proxy_from_env()
if not proxy_url:
    print("❌ No SCRAPERAPI_KEY found in .env file")
    return

if use_scraperapi:  # <--- you can control which scraper to use with a flag
    # Run scrape using ScraperAPI
    results = scrape_many_scraperapi(
        items,
        api_key,
        country,
        scr.get("concurrent_pages", 5)
    )
else:
    # Run scrape using Playwright scraper
    results = asyncio.run(
        scrape_many(
            items,
            proxy_url,
            headless=headless,
            timeout_sec=scr.get("timeout_sec", 45),
            action_delay_ms=scr.get("action_delay_ms", 250),
            concurrency=concurrency,
        )
    )
 codex

    # Save images & update master
    outdir = Path(args.outdir)
    images_base = outdir / "images"
    ensure_dir(images_base)

    # Map SKU → row index
    idx_map = {str(r["SKU"]): i for i, r in df.iterrows()}

    for n, (it, pdata) in enumerate(results, start=1):
        print(f"[step1] Processing {n}/{len(results)} | SKU={it.get('sku')} | Query={it.get('query')}")

        sku = it.get("sku")
        i = idx_map.get(str(sku))
        if i is None:
            continue
        # Use the index label returned from iterrows() directly with .at for scalar access.
        # If you intended to use positional indexing, use:
        #     i = df.index.get_loc(i)
        # instead of converting with int(), which can cause type-checker errors.

        if pdata is None:
            df.at[i, "ScrapeStatus"] = "blocked_or_not_found"
            continue

        # Update metadata
        df.at[i, "Title"] = pdata.title or df.at[i, "Name"]
        df.at[i, "Description"] = pdata.description or df.at[i, "Description"]
        df.at[i, "Category"] = pdata.category or df.at[i, "Category"] or "Other"
        if pdata.retail_price is not None:
            df.at[i, "RetailPrice"] = pdata.retail_price
        df.at[i, "HD_URL"] = pdata.url or df.at[i, "HD_URL"]

        # Save images
        slug = str(sku) if pd.notna(sku) and str(sku).strip() else make_slug(df.at[i, "Name"] or "item")
        image_folder = save_images(
            pdata.image_urls,
            images_base,
            slug,
            None,  # No proxy needed for image downloads
            scr["min_image_px"],
            scr["normalize_to_600"],
        )

        if not image_folder:
            df.at[i, "ScrapeStatus"] = "images_failed"
        else:
            df.at[i, "ScrapeStatus"] = "ok"
            df.at[i, "ImagesFolder"] = image_folder
            df.at[i, "ImageCount"] = len(pdata.image_urls)

    df.to_csv(args.master, index=False)
    print(f"[step1] Updated master: {args.master}")


if __name__ == "__main__":
    main()
