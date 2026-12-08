import sys
import os
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from src.utils.config import load_config

def main():
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    }
    urls = [
        "https://bankinform.ru/services/deposits/find?period=3",
        "https://bankinform.ru/services/deposits/find?period=6",
        "https://bankinform.ru/services/deposits/find?period=12",
        "https://bankinform.ru/services/deposits/find?period=24"
    ]
    
    config = load_config()
    site_config = config.get('sites', [])[0]
    detail_config = site_config.get('detail_page')
    
    found_headers = set()
    found_rows = []
    
    for url in urls:
        print(f"Scanning catalog: {url}")
        resp = requests.get(url, headers=headers)
        soup = BeautifulSoup(resp.text, 'html.parser')
        
        links = soup.select('td:nth-of-type(1) .major a')
        for link in links:
            detail_url = urljoin(url, link.get('href'))
            print(f"  Fetching: {detail_url}")
            try:
                detail_resp = requests.get(detail_url, headers=headers, timeout=5)
                detail_soup = BeautifulSoup(detail_resp.text, 'html.parser')
                tables = detail_soup.select("table.b-table, table.grid")
                if tables:
                    table = tables[0]
                    trs = table.find_all('tr')
                    for tr in trs:
                        ths = tr.find_all('th')
                        if ths:
                            for th in ths:
                                text = th.text.strip().replace('\xa0', ' ')
                                if text:
                                    found_headers.add(text)
                        
                        tds = tr.find_all('td')
                        if tds:
                            row_texts = [td.text.strip().replace('\xa0', ' ') for td in tds]
                            found_rows.append(row_texts)
            except Exception as e:
                print(f"Error on {detail_url}: {e}")
                
    print("\n--- FOUND HEADERS ---")
    for h in sorted(list(found_headers)):
        print(repr(h))
        
    print("\n--- ROW AMOUNTS SAMPLES ---")
    for r in found_rows[:20]:
        print(r)

if __name__ == '__main__':
    main()
