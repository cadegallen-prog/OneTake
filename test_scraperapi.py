#!/usr/bin/env python3
"""Test ScraperAPI directly to see if it works"""

import os
import requests
from dotenv import load_dotenv

def test_scraperapi():
    load_dotenv()
    api_key = os.getenv("SCRAPERAPI_KEY")
    
    if not api_key:
        print("❌ No SCRAPERAPI_KEY found in .env file")
        return
    
    # Test with a simple product URL
    target_url = "https://www.homedepot.com/p/Husky-4-1-4-in-Folding-Lock-Back-Utility-Knife-312147172/312147172"
    
    # ScraperAPI endpoint
    api_url = "http://api.scraperapi.com"
    
    params = {
        'api_key': api_key,
        'url': target_url,
        'render': 'true',  # Render JavaScript
        'country_code': 'us'
    }
    
    print(f"Testing ScraperAPI with URL: {target_url}")
    print(f"API Key: {api_key[:10]}...")
    
    try:
        response = requests.get(api_url, params=params, timeout=60)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            content = response.text
            print(f"Content length: {len(content)} characters")
            
            # Check if we got actual product data
            if "Husky" in content and ("price" in content.lower() or "$" in content):
                print("✅ ScraperAPI is working! Found product data.")
                # Save a sample for inspection
                with open("scraperapi_test.html", "w", encoding="utf-8") as f:
                    f.write(content)
                print("Saved response to scraperapi_test.html")
            else:
                print("⚠️ ScraperAPI responded but no product data found")
                print("First 500 chars:", content[:500])
        else:
            print(f"❌ ScraperAPI failed: {response.status_code}")
            print("Response:", response.text[:500])
            
    except Exception as e:
        print(f"❌ Error testing ScraperAPI: {e}")

if __name__ == "__main__":
    test_scraperapi()
