import asyncio
import json
import re
from dataclasses import dataclass
from typing import List, Optional, Dict, Any

from playwright.async_api import async_playwright, Page, Browser

@dataclass
class ProductData:
    url: str
    title: Optional[str]
    description: Optional[str]
    retail_price: Optional[float]
    category: Optional[str]
    image_urls: List[str]
    # Structured notes describing which variant options were selected for
    # each variant group on the product page. Each entry maps the group name
    # (or index if no name is available) to the option text that was chosen.
    variant_note: Optional[List[Dict[str, str]]] = None

class HDScraper:
    def __init__(self, proxy_url: Optional[str] = None, headless: bool = True, timeout_sec: int = 45, action_delay_ms: int = 250):
        self.proxy_url = proxy_url
        self.headless = headless
        self.timeout_sec = timeout_sec
        self.action_delay_ms = action_delay_ms
        self.browser: Optional[Browser] = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

# --- clean, conflict-free ---
from typing import Optional, Dict, Any
from playwright.async_api import async_playwright, Browser

class HDScraper:
    def __init__(self, *, proxy_url: Optional[str] = None, headless: bool = True,
                 timeout_sec: int = 45, action_delay_ms: int = 250):
        self.proxy_url = proxy_url
        self.headless = headless
        self.timeout_sec = timeout_sec
        self.action_delay_ms = action_delay_ms
        self.browser: Optional[Browser] = None
        self.pw = None  # playwright instance

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    async def start(self):
        if self.browser:  # already started
            return self.browser

        self.pw = await async_playwright().start()
        launch_args: Dict[str, Any] = {"headless": self.headless}
        if self.proxy_url:
            launch_args["proxy"] = {"server": self.proxy_url}

        self.browser = await self.pw.chromium.launch(**launch_args)
        return self.browser

    async def close(self):
        try:
            if self.browser:
                await self.browser.close()
                self.browser = None
        finally:
            if self.pw:
                await self.pw.stop()
                self.pw = None
# --- end clean block ---

    async def _sleep(self, ms: int):
        await asyncio.sleep(ms/1000)

    async def _extract_jsonld(self, page: Page) -> Dict[str, Any]:
        scripts = await page.locator("script[type='application/ld+json']").all()
        result = {}
        for s in scripts:
            try:
                txt = await s.text_content(timeout=1000)
                if not txt:
                    continue
                data = json.loads(txt)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            result.update(item)
                elif isinstance(data, dict):
                    result.update(data)
            except Exception:
                continue
        return result

    async def _maybe_accept_cookies(self, page: Page):
        for sel in ["button:has-text('Accept')", "button:has-text('I Agree')", "[data-qa='accept-cookie']"]:
            try:
                if await page.locator(sel).first.is_visible(timeout=1000):
                    await page.locator(sel).first.click()
                    await self._sleep(self.action_delay_ms)
                    break
            except Exception:
                pass

    async def navigate_product(self, page: Page, url: str):
        await page.goto(url, timeout=self.timeout_sec*1000, wait_until="domcontentloaded")
        await self._maybe_accept_cookies(page)
        if "search" in page.url.lower() or "/s/" in page.url.lower():
            first_card = page.locator("[data-automation='product-card'] a, .product-pod a").first
            if await first_card.count() > 0:
                href = await first_card.get_attribute("href")
                if href:
                    if href.startswith("/"):
                        href = f"https://www.homedepot.com{href}"
                    await page.goto(href, timeout=self.timeout_sec*1000, wait_until="domcontentloaded")
                    await self._sleep(self.action_delay_ms)

    async def pick_default_variant(self, page: Page) -> Optional[List[Dict[str, str]]]:
        """Select the first available option in each variant group.

        Returns a list of notes describing which option was chosen for each
        group, or ``None`` if no variant selectors were present.
        """
        try:
            containers = page.locator(
                "[data-automation='variant-selector'], [data-qa='variant-selector']"
            )
            container_count = await containers.count()
            if container_count == 0:
                return None

            notes: List[Dict[str, str]] = []

            for i in range(container_count):
                cont = containers.nth(i)
                options = cont.locator("button, [role='option'], .variant__option")
                opt_count = await options.count()
                for j in range(opt_count):
                    opt = options.nth(j)
                    if not await opt.is_visible():
                        continue
                    # Skip disabled/unavailable options
                    try:
                        if not await opt.is_enabled():
                            continue
                    except Exception:
                        # Some elements may not support is_enabled; fall back
                        attr_disabled = await opt.get_attribute("disabled")
                        aria_disabled = await opt.get_attribute("aria-disabled")
                        if attr_disabled is not None or aria_disabled == "true":
                            continue

                    try:
                        await opt.click(timeout=1500)
                        await self._sleep(self.action_delay_ms)
                        group_name = (
                            await cont.get_attribute("data-automation")
                            or await cont.get_attribute("data-qa")
                            or f"group_{i}"
                        )
                        value = (
                            await opt.text_content()
                            or await opt.get_attribute("aria-label")
                            or f"option_{j}"
                        )
                        if value:
                            value = value.strip()
                        notes.append({"group": group_name, "value": value})
                        # Only select the first available option in each group
                        break
                    except Exception:
                        continue

            return notes if notes else None
        except Exception:
            return None

    async def gather_images(self, page: Page) -> List[str]:
        def _parse_srcset(srcset: str) -> Optional[str]:
            candidates: List[Tuple[int, str]] = []
            for item in srcset.split(","):
                part = item.strip()
                if not part:
                    continue
                bits = part.split()
                url = bits[0]
                size = 0
                if len(bits) > 1:
                    m = re.match(r"(\d+)(w|x)?", bits[1])
                    if m:
                        size = int(m.group(1))
                candidates.append((size, url))
            if candidates:
                candidates.sort(key=lambda x: x[0])
                return candidates[-1][1]
            return None

        async def _best_src(img_locator) -> Optional[str]:
            for attr in ["srcset", "data-srcset"]:
                srcset = await img_locator.get_attribute(attr)
                if srcset:
                    best = _parse_srcset(srcset)
                    if best:
                        return best
            for attr in [
                "data-highres",
                "data-full",
                "data-full-src",
                "data-large",
                "data-large-src",
                "data-original",
                "data-src",
                "data-image-url",
                "src",
            ]:
                val = await img_locator.get_attribute(attr)
                if val:
                    return val
            return None

        urls: List[str] = []
        thumbs = page.locator(
            "[data-automation='media-gallery'] button, [data-automation='media-gallery'] [role='button'], .product-media__thumbs button, .media-gallery__thumbnail button"
        )
        count = await thumbs.count()
        if count == 0:
            thumbs = page.locator("img[alt*='thumbnail'], img[width='100'], img[height='100']")
            count = await thumbs.count()

        main_img = page.locator("img[src*='600'], img[srcset*='600']").first
        if await main_img.count() > 0:
            try:
                await page.wait_for_function(
                    "img => img.complete && img.naturalWidth > 0",
                    main_img,
                    timeout=4000,
                )
                src = await _best_src(main_img)
                if src and src not in urls:
                    urls.append(src)
            except Exception:
                pass

        for i in range(count):
            try:
                t = thumbs.nth(i)
                await t.scroll_into_view_if_needed()
                await t.click(timeout=2000)
                await self._sleep(self.action_delay_ms)
                img = page.locator("img[src*='600'], img[srcset*='600']").first
                await img.wait_for(timeout=2000)
                await page.wait_for_function(
                    "img => img.complete && img.naturalWidth > 0",
                    img,
                    timeout=4000,
                )
                src = await _best_src(img)
                if src and src not in urls:
                    urls.append(src)
            except Exception:
                continue

        return list(dict.fromkeys(urls))

    async def scrape_product(self, url_or_query: str) -> Optional["ProductData"]:
        # Ensure the browser has been started before trying to create a new page
        if self.browser is None:
            raise Exception("Browser has not been initialized. Call start() before scraping.")
        page = await self.browser.new_page()
        try:
            if url_or_query.startswith("http"):
                target = url_or_query
            else:
                q = re.sub(r"\s+", "%20", url_or_query.strip())
                target = f"https://www.homedepot.com/s/{q}"
            await self.navigate_product(page, target)
            if "captcha" in page.url.lower() or "verify" in page.url.lower():
                return None
            variant_note = await self.pick_default_variant(page)
            jsonld = await self._extract_jsonld(page)
            title = jsonld.get("name") or (await page.locator("h1").first.text_content() if await page.locator("h1").count() else None)
            description = jsonld.get("description")
            offers = jsonld.get("offers") or {}
            price = None
            if isinstance(offers, dict):
                price = offers.get("price")
            elif isinstance(offers, list) and offers:
                price = offers[0].get("price")
            if price is not None:
                try:
                    price = float(re.sub(r"[^\d.]", "", str(price)))
                except Exception:
                    price = None
            category = jsonld.get("category")
            if not category:
                bc = jsonld.get("breadcrumb")
                if isinstance(bc, list) and bc:
                    category = bc[-1]
            image_urls = await self.gather_images(page)
            return ProductData(
                url=page.url,
                title=title,
                description=description,
                retail_price=price,
                category=category,
                image_urls=image_urls,
                variant_note=variant_note,
            )
        finally:
            await page.close()

async def scrape_many(
    items: List[Dict[str, Any]],
    proxy_url: Optional[str],
    headless: bool,
    timeout_sec: int,
    action_delay_ms: int,
    concurrency: int = 3,
):
    sem = asyncio.Semaphore(concurrency)
    async with HDScraper(
        proxy_url=proxy_url,
        headless=headless,
        timeout_sec=timeout_sec,
        action_delay_ms=action_delay_ms,
    ) as s:
        await s.start()

        async def scrape_itm(itm: Dict[str, Any]):
            async with sem:
                query = itm.get("query") or itm.get("url") or ""
                pd = await s.scrape_product(query)
                return itm, pd

        tasks = [asyncio.create_task(scrape_itm(itm)) for itm in items]
        out = await asyncio.gather(*tasks)
    return out
