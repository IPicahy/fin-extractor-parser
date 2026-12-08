"""
Live test for bankinform.ru:
Fetches 1 page for each configured URL (3m, 6m, 12m, 24m, 36m, 48m, savings)
and saves to a single Excel file, then asserts all sheets and data integrity.
"""
import os
import sys
import glob
import pandas as pd

# Add project root
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.parser.core import UniversalParser
from src.parser.excel import save_to_excel
from src.utils.config import load_config

def main():
    print("=== LIVE DATA TEST: bankinform.ru ===")
    cfg = load_config()
    parser = UniversalParser()
    # Set max_pages to 1 for quick live verification
    parser.config['sites'][0]['pagination']['max_pages'] = 1
    site_cfg = parser.config['sites'][0]
    
    # We pass the full multi-url string from config
    urls = site_cfg['url']
    print(f"Target URLs:\n{urls}")
    
    parsed_data = parser.run(urls)
    assert parsed_data, "No data parsed from live site!"
    print(f"\n[+] Total parsed raw records: {len(parsed_data)}")
    
    # Save to Excel
    excel_path = save_to_excel(parsed_data, cfg)
    assert excel_path and os.path.exists(excel_path), f"Excel file {excel_path} was not created!"
    print(f"[+] Saved output to {excel_path}")
    
    # Inspect Excel file
    with pd.ExcelFile(excel_path) as xls:
        sheets = xls.sheet_names
        print(f"\nSheets in single Excel workbook: {sheets}")
        
        expected_sheets = [
            "3 месяца",
            "6 месяцев",
            "12 месяцев",
            "24 месяца",
            "36 месяцев",
            "48 месяцев",
            "Спорные",
            "Накопительные счета"
        ]
        
        for exp in expected_sheets:
            assert exp in sheets, f"Sheet {exp} missing from workbook! Found: {sheets}"
            
        print("\n--- Sheet Summary ---")
        for s in sheets:
            df = pd.read_excel(xls, sheet_name=s)
            rows = len(df)
            is_stub = "Message" in df.columns
            if is_stub:
                print(f"Sheet '{s}': STUB ({df['Message'].iloc[0]})")
            else:
                print(f"Sheet '{s}': {rows} records. Columns: {list(df.columns)}")
                if rows > 0:
                    sample = df[['Банк', 'Вклад', 'Ставка, % годовых', 'Срок']].head(2).to_dict('records')
                    for r in sample:
                        print(f"    - {r['Банк']} | {r['Вклад']} | {r['Ставка, % годовых']} | {r['Срок']}")
                        
        # Specific assertions
        df_savings = pd.read_excel(xls, sheet_name="Накопительные счета")
        assert len(df_savings) > 0 and "Message" not in df_savings.columns, "Накопительные счета sheet is empty!"
        
        df_36 = pd.read_excel(xls, sheet_name="36 месяцев")
        print(f"\n[+] 36 месяцев count: {len(df_36)}")
        
        df_48 = pd.read_excel(xls, sheet_name="48 месяцев")
        print(f"[+] 48 месяцев count: {len(df_48)}")
        
    print("\n=== ALL LIVE DATA VERIFICATIONS PASSED SUCCESSFULLY ===")
    return excel_path

if __name__ == '__main__':
    main()
