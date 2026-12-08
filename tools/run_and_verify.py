"""
Скрипт: запуск парсера для всех периодов + верификация результатов.

Делает то же, что GUI, но без GUI:
1. Загружает конфиг
2. Парсит все 4 URL (period=3,6,12,24) последовательно
3. Сохраняет xlsx
4. Запускает верификацию банков

Запуск:
    python tests/run_and_verify.py
"""

import os
import sys
import time
import glob
from datetime import datetime

# Корень проекта
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.parser.core import UniversalParser
from src.utils.config import load_config


def progress_callback(data):
    """Простой callback для вывода прогресса."""
    msg_type = data.get("type", "")
    if msg_type == "progress":
        pct = data.get("percent", 0)
        period = data.get("period_label", "")
        found = data.get("found_total", 0)
        analyzed = data.get("analyzed_current", 0)
        sys.stdout.write(f"\r  [{period}] {pct}% | found={found}, analyzed={analyzed}    ")
        sys.stdout.flush()
    elif msg_type == "error":
        print(f"\n  [ERROR] {data.get('message', '')}")


def main():
    print("=" * 60)
    print("  ZAPUSK PARSERA + VERIFIKACIYA")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # Загружаем конфиг
    config = load_config()
    if not config:
        print("[ERROR] config/parser_config.json not found")
        sys.exit(1)

    site_config = config.get('sites', [{}])[0]
    urls_raw = site_config.get('url', '')
    urls = [u.strip() for u in urls_raw.split('\n') if u.strip()]

    if not urls:
        print("[ERROR] No URLs in config")
        sys.exit(1)

    print(f"\n  URLs to parse ({len(urls)}):")
    for u in urls:
        print(f"    - {u}")

    # Запускаем парсер
    parser = UniversalParser()
    all_parsed_data = {}
    combined_data = []

    for idx, url in enumerate(urls):
        print(f"\n{'=' * 60}")
        print(f"  URL {idx + 1}/{len(urls)}: {url}")
        print(f"{'=' * 60}")

        total_urls = len(urls)

        def local_progress(data, i=idx, t=total_urls):
            if data.get("type") == "progress":
                local_pct = data.get("percent", 0)
                global_pct = int(((i / t) * 100) + (local_pct / t))
                data["percent"] = global_pct
            progress_callback(data)

        sheet_data = parser.run(url, progress_callback=local_progress)
        all_parsed_data[idx + 1] = sheet_data
        combined_data.extend(sheet_data)

        print(f"\n  -> Got {len(sheet_data)} records from this URL")

    all_parsed_data[0] = combined_data
    parser.parsed_data = all_parsed_data

    print(f"\n{'=' * 60}")
    print(f"  TOTAL RECORDS: {len(combined_data)}")
    print(f"{'=' * 60}")

    if not combined_data:
        print("[ERROR] No data parsed!")
        sys.exit(1)

    # Сохраняем
    custom_formulas = site_config.get("excel_output", {}).get("formulas", [])
    output_filename = parser.save(all_parsed_data, custom_formulas=custom_formulas)

    if output_filename:
        print(f"\n  [OK] Saved to: {output_filename}")
    else:
        print("\n  [ERROR] Failed to save xlsx")
        sys.exit(1)

    # Запускаем верификацию
    print(f"\n{'=' * 60}")
    print(f"  ZAPUSK VERIFIKACII...")
    print(f"{'=' * 60}")

    # Импортируем и запускаем верификацию
    from tests.verify_banks import (
        collect_banks_from_site,
        apply_parser_filters,
        load_xlsx_data,
        compare_banks,
        print_report,
    )

    print("\n[STEP 1] Collecting banks from site (Playwright)...")
    site_data = collect_banks_from_site()

    print("\n[STEP 2] Applying parser filters...")
    site_filtered, exclusion_log = apply_parser_filters(site_data)

    print("\n[STEP 3] Loading fresh xlsx...")
    xlsx_data = load_xlsx_data(output_filename)

    print("\n[STEP 4] Comparing...")
    results = compare_banks(site_filtered, xlsx_data)

    total_issues = print_report(results, exclusion_log)

    if total_issues > 0:
        print(f"\n[RESULT] FOUND {total_issues} MISSING BANKS")
    else:
        print(f"\n[RESULT] ALL BANKS VERIFIED OK")

    return total_issues


if __name__ == '__main__':
    issues = main()
    sys.exit(1 if issues > 0 else 0)
