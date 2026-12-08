"""
Диагностика бага: почему все банки показывают 14,1% и 0 дн.
Загружает несколько детальных страниц и показывает что извлекает parse_table_match.
"""
import os, sys, re, requests
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from bs4 import BeautifulSoup
from src.parser.extractor import parse_table_match, parse_table_nlp, extract_period_info, clean_text
from src.utils.config import load_config

HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}

# Загружаем конфиг, чтобы достать определения полей для детальной страницы
config = load_config()
site_config = config['sites'][0]
detail_fields = site_config['detail_page']['fields']

# Берём несколько реальных детальных URL для тестирования
# (из каталога period=3)
from playwright.sync_api import sync_playwright

def get_sample_detail_urls(period=3, count=5):
    """Получает несколько детальных URL с каталожной страницы."""
    url = f"https://bankinform.ru/services/deposits/find?period={period}"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, wait_until='domcontentloaded', timeout=60000)
        page.wait_for_selector('table.b-table', timeout=30000)
        
        results = []
        rows = page.query_selector_all('table.b-table tr')
        for row in rows[:count * 3]:  # берем с запасом
            bank_el = row.query_selector('td:nth-of-type(1) .minor a')
            link_el = row.query_selector('td:nth-of-type(1) .major a')
            deposit_el = row.query_selector('td:nth-of-type(1) .major a')
            rate_el = row.query_selector('td:nth-of-type(2)')
            
            if not bank_el or not link_el:
                continue
            
            bank = bank_el.inner_text().strip()
            deposit = deposit_el.inner_text().strip() if deposit_el else ''
            href = link_el.get_attribute('href')
            catalog_rate = rate_el.inner_text().strip() if rate_el else ''
            
            if href and bank:
                full_url = f"https://bankinform.ru{href}" if href.startswith('/') else href
                results.append({
                    'bank': bank,
                    'deposit': deposit,
                    'catalog_rate': catalog_rate,
                    'url': full_url,
                })
            
            if len(results) >= count:
                break
        
        browser.close()
    return results


def analyze_detail_page(url, bank_name):
    """Загружает детальную страницу и показывает что парсер извлекает."""
    print(f"\n{'='*70}")
    print(f"  BANK: {bank_name}")
    print(f"  URL:  {url}")
    print(f"{'='*70}")
    
    resp = requests.get(url, headers=HEADERS, timeout=15)
    soup = BeautifulSoup(resp.text, 'html.parser')
    
    # Находим таблицы
    tables = soup.select('table.b-table, table.grid')
    print(f"\n  Found {len(tables)} tables on page")
    
    for t_idx, table in enumerate(tables):
        print(f"\n  --- Table {t_idx} ---")
        trs = table.find_all('tr')
        print(f"  Rows: {len(trs)}")
        
        for tr_idx, tr in enumerate(trs):
            ths = tr.find_all('th')
            tds = tr.find_all('td')
            
            if ths:
                th_texts = [clean_text(th.text) for th in ths]
                print(f"    TR[{tr_idx}] TH({len(ths)}): {th_texts}")
                
                # Проверяем extract_period_info для каждого заголовка
                for i, th_text in enumerate(th_texts):
                    days, dur_str = extract_period_info(th_text)
                    if days > 0:
                        print(f"           th[{i}] '{th_text}' -> days={days}, dur='{dur_str}'")
            
            if tds:
                td_texts = [clean_text(td.text) for td in tds]
                print(f"    TR[{tr_idx}] TD({len(tds)}): {td_texts}")
    
    # Теперь вызываем парсер для каждого периода
    print(f"\n  --- Parser results ---")
    for field in detail_fields:
        name = field['name']
        print(f"\n  Field: {name}")
        print(f"    headers: {field.get('headers', [])}")
        
        # parse_table_match
        result_match = parse_table_match(soup, field)
        print(f"    parse_table_match -> {result_match}")
        
        # parse_table_nlp
        result_nlp = parse_table_nlp(soup, field)
        print(f"    parse_table_nlp   -> {result_nlp}")


def main():
    print("DIAGNOSTIC: Checking detail page parsing")
    print("=" * 70)
    
    # Получаем образцы URL
    print("\n[1] Getting sample URLs from catalog (period=3)...")
    samples = get_sample_detail_urls(period=3, count=5)
    
    print(f"\n  Got {len(samples)} samples:")
    for s in samples:
        print(f"    {s['bank']}: {s['deposit']} (catalog_rate={s['catalog_rate']})")
        print(f"      URL: {s['url']}")
    
    # Анализируем каждую страницу
    print("\n[2] Analyzing detail pages...")
    for s in samples:
        try:
            analyze_detail_page(s['url'], f"{s['bank']} - {s['deposit']}")
        except Exception as e:
            print(f"  ERROR: {e}")
    
    print("\n\n" + "=" * 70)
    print("  DIAGNOSTIC COMPLETE")
    print("=" * 70)


if __name__ == '__main__':
    main()
