\
import csv
import math
from pathlib import Path
from typing import Dict, Any, List, Optional
from PIL import Image
import httpx
from tenacity import retry, stop_after_attempt, wait_fixed

from .util import ensure_dir, make_slug, build_description, clamp_min, round_to, pick_category

def compute_price(retail: float, category: str, base_mult: float, floor: float, nudge_map: Dict[str, float]) -> float:
    nudge = nudge_map.get(category, nudge_map.get("Default", 0.0))
    price = retail * (base_mult + nudge)
    return max(floor, math.ceil(price))

def compute_lot_price(single_unit_price: float, qty: int, lot_discount: float, round_to_base: int) -> int:
    total_single_val = single_unit_price * qty
    lot_val = total_single_val * lot_discount
    return max(round_to(lot_val, round_to_base), round_to_base)

@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
def download_image(client: httpx.Client, url: str, out_path: Path, min_px: int, normalize_to_600: bool):
    r = client.get(url, timeout=30)
    r.raise_for_status()
    out_path.write_bytes(r.content)
    im = Image.open(out_path).convert("RGB")
    w, h = im.size
    if w < min_px or h < min_px:
        raise ValueError(f"Image too small: {w}x{h}")
    if normalize_to_600:
        im = im.copy()
        im.thumbnail((600, 600))
        bg = Image.new("RGB", (600, 600), (255, 255, 255))
        x = (600 - im.size[0]) // 2
        y = (600 - im.size[1]) // 2
        bg.paste(im, (x, y))
        bg.save(out_path, format="JPEG", quality=90)
    else:
        im.save(out_path, format="JPEG", quality=90)

def save_images(image_urls: List[str], base_dir: Path, slug_or_sku: str, proxy_url: Optional[str], min_px: int, normalize_to_600: bool) -> Optional[str]:
    folder = base_dir / slug_or_sku
    ensure_dir(folder)
    proxies = None
    if proxy_url:
        proxies = httpx.Proxy(proxy_url)
    with httpx.Client(proxy=proxies, headers={"User-Agent": "Mozilla/5.0 FBMP Lister"}) as client:
        saved = 0
        for idx, url in enumerate(image_urls, start=1):
            try:
                out_path = folder / f"img_{idx:02d}.jpg"
                download_image(client, url, out_path, min_px=min_px, normalize_to_600=normalize_to_600)
                saved += 1
            except Exception:
                continue
    if saved == 0:
        return None
    return f"images/{slug_or_sku}"

def write_unmatched(rows: List[Dict[str, Any]], out_csv: Path):
    if not rows:
        out_csv.write_text("", encoding="utf-8")
        return
    keys = sorted({k for r in rows for k in r.keys()})
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)
