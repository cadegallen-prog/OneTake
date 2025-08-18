\
import re
from pathlib import Path
from typing import Dict, List, Optional, Any

from slugify import slugify

def coalesce(d: Dict[str, Any], keys: List[str]):
    for k in keys:
        if k in d and d[k] is not None and str(d[k]).strip() != "":
            return d[k]
    return None

def detect_header(df_cols, aliases: List[str]):
    cols_lower = {c.lower(): c for c in df_cols}
    for alias in aliases:
        if alias.lower() in cols_lower:
            return cols_lower[alias.lower()]
    normalized = {re.sub(r"[\s_#]+", "", c.lower()): c for c in df_cols}
    for alias in aliases:
        key = re.sub(r"[\s_#]+", "", alias.lower())
        if key in normalized:
            return normalized[key]
    return None

def make_slug(*parts):
    joined = " ".join([str(p) for p in parts if p])
    s = slugify(joined)[:80]
    return s or "item"

def round_to(n: float, base: int):
    return int(base * round(float(n) / base))

def clamp_min(n: float, minimum: float) -> float:
    return n if n >= minimum else minimum

def to_float(x: Any) -> Optional[float]:
    """Convert messy numeric strings to float.

    Strips any non-numeric characters (except ``.`` and ``-``) and returns
    ``None`` if conversion fails or results in an empty string.
    """
    if x is None:
        return None
    s = re.sub(r"[^0-9.\-]+", "", str(x))
    if s in {"", ".", "-", "-.", ".-"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None

def ensure_dir(p: Path):
    p.mkdir(parents=True, exist_ok=True)

def pick_category(raw: Optional[str]) -> str:
    if not raw:
        return "Other"
    return raw.strip()

def build_description(title: str, features: Optional[str] = None) -> str:
    parts = []
    if title:
        parts.append(title.strip())
    if features:
        parts.append(features.strip())
    parts.append("Cash only. Pickup only – Cartersville, GA 30120. No shipping. No meetups.")
    return "\n\n".join(parts)
