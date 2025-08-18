import re
import json
import requests
from dataclasses import dataclass
from typing import List, Optional, Dict, Any
from bs4 import BeautifulSoup
import time
import random  # keep if used; remove later if unused
 codex

@dataclass
class ProductData:
    url: str
    title: Optional[str]
    description: Optional[str]
    retail_price: Optional[float]
    category: Optional[str]
    image_urls: List[str]
    variant_note: Optional[str] = None

class ScraperAPIScraper:
    def __init__(self, api_key: str, country_code: str = "us"):
        self.api_key = api_key
        self.country_code = country_code
        self.base_url = "https://api.scraperapi.com"
        
    def _make_request(self, url: str, retries: int = 3) -> Optional[str]:
        """Make a request to ScraperAPI"""
        params = {
            'api_key': self.api_key,
            'url': url,
            'render': 'true',  # Render JavaScript
            'country_code': self.country_code
        }
        
        last_error = None
        for attempt in range(retries):
            try:
                print(f"  ScraperAPI request attempt {attempt + 1}/{retries}")
                response = requests.get(self.base_url, params=params, timeout=60)

                if response.status_code == 200:
                    return response.text
                elif response.status_code == 404:
                    print(f"  Product not found (404)")
                    return None
                else:
                    error_msg = (
                        f"ScraperAPI error {response.status_code}: "
                        f"{response.text[:200]}"
                    )
                    last_error = RuntimeError(error_msg)
                    print(f"  {error_msg}")

            except Exception as e:
                last_error = e
                print(f"  Request error: {e}")

            if attempt < retries - 1:
                # Exponential backoff with jitter
                delay = (2 ** attempt) + random.uniform(0, 1)
                time.sleep(delay)

        if last_error:
            raise last_error
        return None
    
    def _extract_product_data(self, html: str, url: str) -> Optional[ProductData]:
        """Extract product data from HTML"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Extract JSON-LD structured data
        json_ld_data = {}
        scripts = soup.find_all('script', type='application/ld+json')
        for script in scripts:
            try:
                data = json.loads(script.string)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            json_ld_data.update(item)
                elif isinstance(data, dict):
                    json_ld_data.update(data)
            except:
                continue
        
        # Extract title
        title = None
        if 'name' in json_ld_data:
            title = json_ld_data['name']
        else:
            # Fallback to HTML title extraction
            h1_tag = soup.find('h1')
            if h1_tag:
                title = h1_tag.get_text(strip=True)
        
        # Extract description
        description = json_ld_data.get('description')
        if not description:
            # Try meta description
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            if meta_desc and hasattr(meta_desc, 'get'):
                description = meta_desc.get('content')
        
        # Ensure description is a string
        if isinstance(description, list):
            description = ' '.join(str(d) for d in description)
        elif description and not isinstance(description, str):
            description = str(description)
        
        # Extract price
        price = None
        offers = json_ld_data.get('offers', {})
        if isinstance(offers, dict):
            price_str = offers.get('price')
        elif isinstance(offers, list) and offers:
            price_str = offers[0].get('price', '') if offers else ''
        else:
            price_str = ''
            
        if price_str:
            try:
                price = float(re.sub(r'[^\d.]', '', str(price_str)))
            except:
                pass
                
        # If no structured price, try finding in HTML
        if price is None:
            price_patterns = [
                r'\$(\d+(?:,\d{3})*(?:\.\d{2})?)',  # $123.45 or $1,234.56
                r'price["\']?\s*:\s*["\']?\$?(\d+(?:\.\d{2})?)',  # price: $123.45
            ]
            for pattern in price_patterns:
                matches = re.findall(pattern, html, re.IGNORECASE)
                if matches:
                    try:
                        price = float(matches[0].replace(',', ''))
                        break
                    except:
                        continue
        
        # Extract category
        category = json_ld_data.get('category')
        if not category:
            # Try breadcrumb
            breadcrumb = json_ld_data.get('breadcrumb', [])
            if isinstance(breadcrumb, list) and breadcrumb:
                category = breadcrumb[-1] if isinstance(breadcrumb[-1], str) else None
        
        # Extract images
        image_urls = []
        
        # Try JSON-LD images first
        images = json_ld_data.get('image', [])
        if isinstance(images, str):
            images = [images]
        elif isinstance(images, dict):
            images = [images.get('url', '')]
        
        for img in images:
            if isinstance(img, str) and img:
                image_urls.append(img)
            elif isinstance(img, dict) and 'url' in img:
                image_urls.append(img['url'])
        
        # Fallback: extract from HTML
        if not image_urls:
            img_tags = soup.find_all('img')
            for img in img_tags:
                src = img.get('src', '')
                if src and ('product' in src.lower() or 'media' in src.lower()):
                    if src.startswith('//'):
                        src = 'https:' + src
                    elif src.startswith('/'):
                        src = 'https://www.homedepot.com' + src
                    if src not in image_urls:
                        image_urls.append(src)
        
        # Filter and clean image URLs
        filtered_images = []
        for img_url in image_urls:
            if img_url and 'http' in img_url and not any(skip in img_url.lower() for skip in ['sprite', 'icon', 'logo']):
                filtered_images.append(img_url)
        
        return ProductData(
            url=url,
            title=title,
            description=description,
            retail_price=price,
            category=category,
            image_urls=filtered_images[:10],  # Limit to first 10 images
        )
    
    def scrape_product(self, query_or_url: str) -> Optional[ProductData]:
        """Scrape a single product"""
        
        # Determine if it's a URL or search query
        if query_or_url.startswith('http'):
            target_url = query_or_url
        else:
            # Create search URL
            target_url = f"https://www.homedepot.com/s/{query_or_url.strip()}"
        
        print(f"  Scraping: {target_url}")
        
        # Get the HTML content
        html = self._make_request(target_url)
        if not html:
            return None
        
        # If we hit a search page, try to find the first product
        if '/s/' in target_url and '/p/' not in target_url:
            soup = BeautifulSoup(html, 'html.parser')
            
            # Look for product links in search results
            product_links = soup.find_all('a', href=re.compile(r'/p/[^/]+/\d+'))
            
            if product_links:
                first_product_href = product_links[0]['href']
                if first_product_href.startswith('/'):
                    product_url = 'https://www.homedepot.com' + first_product_href
                else:
                    product_url = first_product_href
                
                print(f"  Found product URL: {product_url}")
                
                # Scrape the actual product page
                product_html = self._make_request(product_url)
                if product_html:
                    return self._extract_product_data(product_html, product_url)
        
        # Direct product page or no search results found
        return self._extract_product_data(html, target_url)

def scrape_many_scraperapi(
    items: List[Dict[str, Any]],
    api_key: str,
    country_code: str = "us",
    concurrency: int = 5,
):
    """Scrape multiple products using ScraperAPI concurrently.

    Args:
        items: List of item dicts containing either ``query`` or ``url``.
        api_key: ScraperAPI key.
        country_code: Country code for ScraperAPI.
        concurrency: Maximum number of concurrent requests.
    """

    scraper = ScraperAPIScraper(api_key, country_code)

    async def scrape_item(item: Dict[str, Any], sem: asyncio.Semaphore):
        query = item.get("query") or item.get("url") or ""
        if not query:
            return (item, None)

        async with sem:
            try:
                product_data = await asyncio.to_thread(scraper.scrape_product, query)
                return (item, product_data)
            except Exception as e:
                print(f"  Error scraping {query}: {e}")
                return (item, None)

    async def run() -> List[Any]:
        sem = asyncio.Semaphore(max(1, concurrency))
        tasks = [scrape_item(it, sem) for it in items]
        return await asyncio.gather(*tasks)

    return asyncio.run(run())
