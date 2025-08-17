# FBMP Lister — Segmented Workflow

**One master CSV** → enriched and reused through each phase.

## Files
- Master: `/mnt/data/consolidated_skus_master.csv`
- Output dir: `output/`
  - `images/` (downloaded 600×600 images)
  - `donate_trash.csv` (with reasons/notes)
  - `sell_candidates.csv`
  - `ranked_sell_list.csv`
  - `listings_draft.csv`
  - `fbmp_listings.xlsx`

## Phases

### 1) Scrape (data only)
Populates Title, Description, Category, RetailPrice, HD_URL and saves images.
```bash
python step1_scrape.py --master "/path/to/consolidated_skus_master.csv" --outdir "output" [--limit 50] [--headful]
```

### 2) Decide (sellability)
Applies pricing rules (retail×0.55, nudges, $20 floor, auto-lot), produces:
- `output/donate_trash.csv` (with reasons)
- `output/sell_candidates.csv`
Also writes `Decision`, `PriceSuggested`, `LotQty` into the master.
```bash
python step2_decide.py --master "/path/to/consolidated_skus_master.csv" --outdir "output"
```

### 3) Rank (GTO)
Ranks sell candidates by a time-to-sell heuristic balanced with price.
```bash
python step3_rank.py --sell "output/sell_candidates.csv" --out "output/ranked_sell_list.csv"
```

### 4) Titles & Descriptions
Generates Marketplace-ready titles/descriptions (with policy line).
```bash
python step4_titles.py --ranked "output/ranked_sell_list.csv" --out "output/listings_draft.csv"
```

### 6) Finalize (XLSX)
Converts drafts to the Facebook-ready XLSX (images are already downloaded to `output/images/<SKU or slug>/`).
```bash
python step6_finalize.py --drafts "output/listings_draft.csv" --outxlsx "output/fbmp_listings.xlsx"
```

> This project **does not** bypass CAPTCHAs/anti-bot. Use ScraperAPI or your own proxies via `.env`.
