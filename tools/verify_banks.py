"""
Скрипт верификации банков: сравнивает список банков на сайте bankinform.ru
с результатами парсера (xlsx).

Использует Playwright для навигации по сайту, собирает ВСЕ банки
со всех страниц пагинации для каждого периода, затем сравнивает
с данными из последнего xlsx-файла результата.

Запуск:
    python tests/verify_banks.py
    python tests/verify_banks.py --xlsx result/parsed_deposits_XXXX.xlsx
"""

import os
import sys
import glob
import time
import argparse
from collections import defaultdict

# Добавляем корень проекта
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Импортируем после добавления пути
import pandas as pd
from playwright.sync_api import sync_playwright


# ============================================================================
# Конфигурация
# ============================================================================

PERIODS = {
    '3': '3 месяца',
    '6': '6 месяцев',
    '12': '12 месяцев',
    '24': '24 месяца',
}

BASE_URL = 'https://bankinform.ru/services/deposits/find?period={period}'

# Слова-исключения из конфига парсера (должны совпадать с parser_config.json)
EXCLUDE_WORDS = ['финуслуги', 'накопительный счет', 'накопительный счёт', 'социальный']


# ============================================================================
# 1. Сбор данных с сайта через Playwright
# ============================================================================

def collect_banks_from_site():
    """
    Открывает каждый период на bankinform.ru, проходит все страницы пагинации,
    собирает названия банков и вкладов.
    
    Возвращает dict: { period_name: [ {bank, deposit, tags, rate_type} , ... ] }
    """
    site_data = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/120.0.0.0 Safari/537.36'
        )
        page = context.new_page()

        for period_key, period_name in PERIODS.items():
            print(f"\n{'='*60}")
            print(f"  PERIOD: {period_name} (period={period_key})")
            print(f"{'='*60}")

            url = BASE_URL.format(period=period_key)
            entries = []

            try:
                page.goto(url, wait_until='domcontentloaded', timeout=60000)
                page.wait_for_selector('table.b-table', timeout=30000)
            except Exception as e:
                print(f"  [ERROR] Could not load {url}: {e}")
                site_data[period_name] = entries
                continue

            # Определяем количество страниц
            max_page = 1
            try:
                page_elements = page.query_selector_all(
                    '.pagination .page-link, .pagination a, .pagination span'
                )
                for el in page_elements:
                    try:
                        num = int(el.inner_text().strip())
                        if num > max_page:
                            max_page = num
                    except ValueError:
                        pass
            except Exception:
                pass

            print(f"  Pages found: {max_page}")

            # Обходим все страницы
            for current_page in range(1, max_page + 1):
                if current_page > 1:
                    page_url = f"{url}&page={current_page}"
                    try:
                        page.goto(page_url, wait_until='domcontentloaded', timeout=60000)
                        page.wait_for_selector('table.b-table', timeout=30000)
                    except Exception as e:
                        print(f"  [ERROR] Page {current_page}: {e}")
                        continue

                # Собираем строки таблицы
                rows = page.query_selector_all('table.b-table tr')
                page_count = 0

                for row in rows:
                    try:
                        # Банк
                        bank_el = row.query_selector('td:nth-of-type(1) .minor a')
                        if not bank_el:
                            continue
                        bank_name = bank_el.inner_text().strip()

                        # Вклад
                        deposit_el = row.query_selector('td:nth-of-type(1) .major a')
                        deposit_name = deposit_el.inner_text().strip() if deposit_el else ''

                        # Теги
                        tag_elements = row.query_selector_all('td:nth-of-type(1) .minor ul.special li.item')
                        tags = ', '.join(el.inner_text().strip() for el in tag_elements if el.inner_text().strip())

                        # Тип ставки (5-я колонка span) — для фильтрации 'Ш'
                        rate_type_el = row.query_selector('td:nth-of-type(5) span')
                        rate_type = rate_type_el.inner_text().strip() if rate_type_el else ''

                        # Ставка
                        rate_el = row.query_selector('td:nth-of-type(2)')
                        rate = rate_el.inner_text().strip() if rate_el else ''

                        # Ссылка на детальную страницу
                        detail_link_el = row.query_selector('td:nth-of-type(1) .major a')
                        detail_link = detail_link_el.get_attribute('href') if detail_link_el else ''

                        if not bank_name:
                            continue

                        entries.append({
                            'bank': bank_name,
                            'deposit': deposit_name,
                            'tags': tags,
                            'rate_type': rate_type,
                            'rate': rate,
                            'detail_link': detail_link,
                        })
                        page_count += 1

                    except Exception as e:
                        continue

                print(f"    Page {current_page}/{max_page}: {page_count} entries")
                time.sleep(0.3)  # вежливая пауза

            site_data[period_name] = entries
            print(f"  TOTAL for {period_name}: {len(entries)} raw entries")

        browser.close()

    return site_data


# ============================================================================
# 2. Фильтрация данных сайта (как делает парсер)
# ============================================================================

def apply_parser_filters(site_data):
    """
    Применяет те же фильтры, что и парсер:
    - Исключает записи с exclude_words
    - Исключает записи с типом ставки 'Ш' (кроме Солидарность)
    
    Возвращает отфильтрованные данные + информацию об исключениях.
    """
    filtered = {}
    exclusion_log = {}

    for period_name, entries in site_data.items():
        kept = []
        excluded = []

        for entry in entries:
            bank = entry['bank']
            deposit = entry['deposit']
            tags = entry['tags']
            rate_type = entry['rate_type']

            # Проверяем exclude_words по всем текстовым полям
            combined_text = f"{bank} {deposit} {tags}".lower()
            excluded_by_word = None
            for word in EXCLUDE_WORDS:
                if word in combined_text:
                    excluded_by_word = word
                    break

            if excluded_by_word:
                excluded.append({**entry, 'reason': f'exclude_word: {excluded_by_word}'})
                continue

            # Фильтр по типу ставки 'Ш' (шкала), кроме Солидарности
            if 'Ш' in rate_type and 'солид' not in bank.lower():
                excluded.append({**entry, 'reason': f'rate_type=Ш (bank={bank})'})
                continue

            kept.append(entry)

        filtered[period_name] = kept
        exclusion_log[period_name] = excluded
        print(f"  {period_name}: {len(entries)} raw -> {len(kept)} kept, {len(excluded)} excluded")

    return filtered, exclusion_log


# ============================================================================
# 3. Загрузка данных из xlsx
# ============================================================================

def load_xlsx_data(xlsx_path):
    """
    Загружает данные из xlsx и возвращает dict: { sheet_name: DataFrame }
    """
    print(f"\n  Loading xlsx: {xlsx_path}")
    all_sheets = pd.read_excel(xlsx_path, sheet_name=None)

    for name, df in all_sheets.items():
        if 'Message' in df.columns:
            print(f"    {name}: EMPTY (stub)")
        else:
            print(f"    {name}: {len(df)} rows")

    return all_sheets


# ============================================================================
# 4. Сравнение
# ============================================================================

def normalize_bank_name(name):
    """Нормализует название банка для сравнения."""
    if not name:
        return ''
    name = str(name).strip().lower()
    # Убираем кавычки, лишние пробелы
    for ch in ['«', '»', '"', '"', '"']:
        name = name.replace(ch, '')
    name = ' '.join(name.split())
    return name


def compare_banks(site_filtered, xlsx_data):
    """
    Сравнивает банки из сайта с банками из xlsx по каждому периоду.
    Возвращает структуру с результатами.
    """
    results = {}

    for period_name, site_entries in site_filtered.items():
        # Собираем уникальные банки с сайта
        site_banks_raw = set()
        site_bank_deposits = defaultdict(set)  # bank -> set of deposits
        for entry in site_entries:
            bank = entry['bank']
            deposit = entry['deposit']
            site_banks_raw.add(bank)
            site_bank_deposits[bank].add(deposit)

        site_banks_norm = {normalize_bank_name(b): b for b in site_banks_raw}

        # Собираем банки из xlsx
        xlsx_banks_raw = set()
        xlsx_bank_deposits = defaultdict(set)
        df = xlsx_data.get(period_name)
        if df is not None and 'Message' not in df.columns and 'Банк' in df.columns:
            for _, row in df.iterrows():
                bank = str(row.get('Банк', '')).strip()
                deposit = str(row.get('Вклад', '')).strip()
                if bank:
                    xlsx_banks_raw.add(bank)
                    xlsx_bank_deposits[bank].add(deposit)

        xlsx_banks_norm = {normalize_bank_name(b): b for b in xlsx_banks_raw}

        # Находим разницу
        site_keys = set(site_banks_norm.keys())
        xlsx_keys = set(xlsx_banks_norm.keys())

        missing_in_xlsx = site_keys - xlsx_keys  # есть на сайте, нет в xlsx
        extra_in_xlsx = xlsx_keys - site_keys     # есть в xlsx, нет на сайте
        common = site_keys & xlsx_keys

        # Для общих банков проверяем вклады
        deposit_mismatches = {}
        for norm_bank in common:
            site_bank_original = site_banks_norm[norm_bank]
            xlsx_bank_original = xlsx_banks_norm[norm_bank]
            
            site_deps = site_bank_deposits[site_bank_original]
            xlsx_deps = xlsx_bank_deposits[xlsx_bank_original]
            
            # Нормализуем названия вкладов
            site_deps_norm = {normalize_bank_name(d): d for d in site_deps}
            xlsx_deps_norm = {normalize_bank_name(d): d for d in xlsx_deps}
            
            missing_deps = set(site_deps_norm.keys()) - set(xlsx_deps_norm.keys())
            if missing_deps:
                deposit_mismatches[site_bank_original] = {
                    'missing': [site_deps_norm[d] for d in missing_deps],
                    'site_count': len(site_deps),
                    'xlsx_count': len(xlsx_deps),
                }

        results[period_name] = {
            'site_bank_count': len(site_banks_raw),
            'xlsx_bank_count': len(xlsx_banks_raw),
            'site_entry_count': len(site_entries),
            'common_count': len(common),
            'missing_in_xlsx': {k: site_banks_norm[k] for k in sorted(missing_in_xlsx)},
            'extra_in_xlsx': {k: xlsx_banks_norm[k] for k in sorted(extra_in_xlsx)},
            'deposit_mismatches': deposit_mismatches,
        }

    return results


# ============================================================================
# 5. Отчёт
# ============================================================================

def print_report(results, exclusion_log):
    """Печатает подробный отчёт."""

    print("\n")
    print("=" * 70)
    print("   OTCHET PO VERIFIKACII BANKOV")
    print("   (Sravnenie sajta bankinform.ru s rezultatom parsera)")
    print("=" * 70)

    all_missing = {}  # bank_norm -> {periods, original_name}
    total_issues = 0

    for period_name, res in results.items():
        print(f"\n{'-' * 70}")
        print(f"  {period_name}")
        print(f"{'-' * 70}")
        print(f"  Bankov na sajte (posle filtrov): {res['site_bank_count']}")
        print(f"  Bankov v xlsx:                   {res['xlsx_bank_count']}")
        print(f"  Sovpadenie:                      {res['common_count']}")

        missing = res['missing_in_xlsx']
        extra = res['extra_in_xlsx']

        if missing:
            print(f"\n  [!!] PROPUSCHENY v xlsx ({len(missing)} bankov):")
            for norm_name, original in sorted(missing.items(), key=lambda x: x[1]):
                print(f"       - {original}")
                if norm_name not in all_missing:
                    all_missing[norm_name] = {'name': original, 'periods': []}
                all_missing[norm_name]['periods'].append(period_name)
            total_issues += len(missing)
        else:
            print(f"\n  [OK] Vse banki sajta prisutstvuyut v xlsx")

        if extra:
            print(f"\n  [??] LISHNIE v xlsx ({len(extra)} bankov, net na sajte):")
            for norm_name, original in sorted(extra.items(), key=lambda x: x[1]):
                print(f"       - {original}")
        else:
            print(f"  [OK] Net lishnih bankov v xlsx")

        # Пропущенные вклады
        dm = res['deposit_mismatches']
        if dm:
            print(f"\n  [!!] Propuschennye vklady ({len(dm)} bankov):")
            for bank, info in sorted(dm.items()):
                missing_list = info['missing']
                print(f"       {bank}: sajt={info['site_count']}, xlsx={info['xlsx_count']}, "
                      f"propuscheno={len(missing_list)}")
                for d in missing_list[:5]:
                    print(f"         - {d}")
                if len(missing_list) > 5:
                    print(f"         ... i eshchyo {len(missing_list) - 5}")

    # Сводка по исключениям
    print(f"\n{'-' * 70}")
    print(f"  ISKLYUCHYONNYE ZAPISI (filtry parsera)")
    print(f"{'-' * 70}")
    for period_name, excluded in exclusion_log.items():
        if excluded:
            reasons = defaultdict(int)
            for ex in excluded:
                reasons[ex['reason']] += 1
            print(f"  {period_name}:")
            for reason, count in sorted(reasons.items()):
                print(f"    {reason}: {count}")
        else:
            print(f"  {period_name}: net isklyuchenij")

    # Итоговая сводка
    print(f"\n{'=' * 70}")
    print(f"   ITOG")
    print(f"{'=' * 70}")

    if all_missing:
        print(f"\n  [!!] VSEGO PROPUSCHENO BANKOV: {len(all_missing)}")
        print(f"  Spisok propuschennyh bankov i periody:")
        for norm_name, info in sorted(all_missing.items(), key=lambda x: x[1]['name']):
            periods_str = ', '.join(info['periods'])
            print(f"    - {info['name']}  [{periods_str}]")
    else:
        print(f"\n  [OK] Vse banki na meste! Propuskov net.")

    return total_issues


# ============================================================================
# Main
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description='Verify bank completeness')
    parser.add_argument('--xlsx', type=str, default=None,
                        help='Path to specific xlsx result file')
    args = parser.parse_args()

    # Определяем xlsx файл
    if args.xlsx:
        xlsx_path = args.xlsx
    else:
        files = sorted(glob.glob('result/parsed_deposits_*.xlsx'))
        if not files:
            print("[ERROR] No xlsx files found in result/")
            sys.exit(1)
        xlsx_path = files[-1]

    print("=" * 70)
    print("  VERIFICATION SCRIPT: Bank Completeness Check")
    print(f"  xlsx: {xlsx_path}")
    print("=" * 70)

    # Шаг 1: Собираем данные с сайта
    print("\n[STEP 1] Collecting banks from bankinform.ru via Playwright...")
    site_data = collect_banks_from_site()

    # Шаг 2: Применяем фильтры парсера
    print("\n[STEP 2] Applying parser filters...")
    site_filtered, exclusion_log = apply_parser_filters(site_data)

    # Шаг 3: Загружаем xlsx
    print("\n[STEP 3] Loading xlsx data...")
    xlsx_data = load_xlsx_data(xlsx_path)

    # Шаг 4: Сравниваем
    print("\n[STEP 4] Comparing...")
    results = compare_banks(site_filtered, xlsx_data)

    # Шаг 5: Отчёт
    total_issues = print_report(results, exclusion_log)

    # Код выхода
    if total_issues > 0:
        print(f"\n[RESULT] FOUND {total_issues} MISSING BANKS")
        sys.exit(1)
    else:
        print(f"\n[RESULT] ALL BANKS VERIFIED OK")
        sys.exit(0)


if __name__ == '__main__':
    main()
