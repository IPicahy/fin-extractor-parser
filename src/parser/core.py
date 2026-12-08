import os
import time
import re
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin, parse_qs
from playwright.sync_api import sync_playwright
from src.utils.config import load_config
from src.parser.extractor import (
    extract_field, parse_table_nlp, clean_text,
    normalize_term_to_period, calculate_effective_rate, 
    parse_rate_value, PERIOD_DAY_RANGES, _parse_term_to_day_range,
    is_match_for_period_range
)
from src.parser.excel import save_to_excel


MAX_WORKERS = 8  # Количество параллельных потоков для загрузки детальных страниц

# Ключевые слова для определения накопительных счетов по названию вклада
_SAVINGS_ACCOUNT_KEYWORDS = ['накопительн', 'копилк', 'сберегательн']

def _is_savings_account(record):
    """Проверяет, является ли запись накопительным счётом по названию вклада."""
    vklad = record.get('Вклад', '').lower()
    return any(kw in vklad for kw in _SAVINGS_ACCOUNT_KEYWORDS)

def _detect_is_savings_page(soup):
    """Определяет, является ли страница накопительным счетом по контенту."""
    # Проверяем заголовок
    title = soup.title.string.lower() if soup.title else ""
    if any(kw in title for kw in _SAVINGS_ACCOUNT_KEYWORDS):
        return True
    return False

# Маппинг значения period из URL в человекочитаемое название
PERIOD_NAMES = {
    '3': '3 месяца',
    '6': '6 месяцев',
    '12': '12 месяцев',
    '24': '24 месяца',
    '36': '36 месяцев',
    '48': '48 месяцев',
}

def _get_period_label(url):
    """Извлекает человекочитаемое название периода из URL."""
    clean_url = str(url).strip().split('\n')[0].strip()
    # Накопительные счета — отдельный тип страницы
    if 'nakopitelynie-scheta' in clean_url:
        return "Накопительные счета"
    try:
        params = parse_qs(urlparse(clean_url).query)
        period_val = params.get('period', [None])[0]
        if period_val and period_val in PERIOD_NAMES:
            return PERIOD_NAMES[period_val]
        elif period_val:
            return f"{period_val} мес"
    except Exception:
        pass
    return ""


# ════════════════════════════════════════════════════════════════
#  Многоуровневая валидация данных
# ════════════════════════════════════════════════════════════════
class DataValidator:
    """Трёхуровневый валидатор записей вкладов.
    
    L1 (Структура): Обязательные поля заполнены
    L2 (Формат): Данные в правильном формате (ставка — число, срок — в диапазоне)
    L3 (Логика): Дубликаты, разумные значения
    """
    
    REQUIRED_FIELDS = ['Банк', 'Вклад']
    
    def __init__(self):
        self._seen_keys = set()  # для L3 проверки дубликатов
        self.stats = {
            'total_input': 0,
            'passed_l1': 0,
            'passed_l2': 0,
            'passed_l3': 0,
            'rejected_l1': 0,
            'rejected_l2': 0,
            'rejected_l3': 0,
            'warnings': [],
        }
    
    def validate_l1_structure(self, record):
        """L1: Проверяет наличие обязательных полей.
        
        Returns: (bool, str) — (пройдено, причина отказа)
        """
        self.stats['total_input'] += 1
        
        for field in self.REQUIRED_FIELDS:
            val = record.get(field, '').strip()
            if not val:
                self.stats['rejected_l1'] += 1
                return False, f"Отсутствует обязательное поле '{field}'"
        
        self.stats['passed_l1'] += 1
        return True, ""
    
    def validate_l2_format(self, record, period_label=""):
        """L2: Проверяет формат данных.
        
        - Ставка должна содержать число от 0 до 100
        - Срок не должен быть 'бессрочно' (кроме накопительных счетов)
        
        Returns: (bool, str, dict_fixes) — (пройдено, причина/предупреждение, исправления)
        """
        fixes = {}
        warnings = []
        
        # Проверяем ставку
        rate_str = record.get('Ставка, % годовых', '')
        rate_val = parse_rate_value(rate_str)
        if rate_str and rate_val is None:
            warnings.append(f"Подозрительная ставка: '{rate_str}'")
        
        # Проверяем срок — для накопительных счетов бессрочность допустима
        srok = record.get('Срок', '').strip().lower()
        if srok == 'бессрочно' and period_label != "Накопительные счета":
            self.stats['rejected_l2'] += 1
            return False, "Бессрочный вклад", {}
        
        if warnings:
            self.stats['warnings'].extend(warnings)
        
        self.stats['passed_l2'] += 1
        return True, "", fixes
    
    def validate_l3_logic(self, record, period_label=""):
        """L3: Логические проверки — дубликаты, разумность значений, соответствие периоду.
        
        Returns: (bool, str)
        """
        # Ключ дедупликации: Банк + Вклад + Срок
        dedup_key = (
            record.get('Банк', '').strip().lower(),
            record.get('Вклад', '').strip().lower(),
            record.get('Срок', '').strip().lower(),
        )
        if dedup_key in self._seen_keys:
            self.stats['rejected_l3'] += 1
            return False, "Дубликат записи"
        self._seen_keys.add(dedup_key)
        
        # Убрана строгая проверка срока, так как банки могут отдавать вклады 
        # с общим сроком "730 дней" в каталоге на 3 месяца. Мы будем принудительно
        # привязывать их к нужному периоду на этапе парсинга каталога.
        
        # Проверяем разумность ставки
        rate_val = parse_rate_value(record.get('Ставка, % годовых', ''))
        if rate_val is not None and rate_val > 50:
            self.stats['warnings'].append(
                f"Высокая ставка {rate_val}% у {record.get('Банк', '?')}/{record.get('Вклад', '?')}"
            )
        
        self.stats['passed_l3'] += 1
        return True, ""
    
    def validate_full(self, record, period_label=""):
        """Полная валидация L1 + L2 + L3.
        
        Returns: (bool, str)
        """
        ok, reason = self.validate_l1_structure(record)
        if not ok:
            return False, reason
        
        ok, reason, fixes = self.validate_l2_format(record, period_label)
        if not ok:
            return False, reason
        for k, v in fixes.items():
            record[k] = v
        
        ok, reason = self.validate_l3_logic(record, period_label)
        if not ok:
            return False, reason
        
        return True, ""
    
    def get_summary(self):
        """Возвращает сводку валидации."""
        return (
            f"Валидация: вход={self.stats['total_input']}, "
            f"L1+={self.stats['passed_l1']}, L1-={self.stats['rejected_l1']}, "
            f"L2+={self.stats['passed_l2']}, L2-={self.stats['rejected_l2']}, "
            f"L3+={self.stats['passed_l3']}, L3-={self.stats['rejected_l3']}, "
            f"предупреждений={len(self.stats['warnings'])}"
        )



class UniversalParser:
    def __init__(self, config_path=os.path.join('config', 'parser_config.json')):
        self.config = load_config(config_path)
        # Используем Session для переиспользования TCP-соединений (connection pooling)
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        })
        # Кэш детальных страниц: url -> detail_data dict
        # Одна и та же детальная страница вклада содержит данные для ВСЕХ периодов,
        # поэтому нет смысла загружать её заново для каждого period=3/6/12/24
        self._detail_cache = {}

    def get_site_config(self, url):
        domain = urlparse(url).netloc.replace('www.', '')
        for site in self.config.get('sites', []):
            if site['domain'] in domain:
                return site
        return None

    def parse_detail_page(self, url, detail_config, period_label=""):
        cache_key = (url, period_label)
        
        if cache_key in self._detail_cache:
            print(f"  [ok] Из кэша: {url} (period={period_label})")
            return self._detail_cache[cache_key]
        
        html_cache_key = f"_html_{url}"
            
        if html_cache_key in self._detail_cache:
            print(f"  [+] HTML из кэша, парсим для period={period_label}: {url}")
            html_text = self._detail_cache[html_cache_key]
            soup = BeautifulSoup(html_text, 'html.parser')
        else:
            print(f"  [>] Загрузка детальной страницы: {url}")
            try:
                response = self.session.get(url, timeout=15)
                response.raise_for_status()
                html_text = response.text
                soup = BeautifulSoup(html_text, 'html.parser')
                # Кэшируем сырой HTML для повторного использования
                self._detail_cache[html_cache_key] = html_text
            except Exception as e:
                print(f"  [!] Ошибка при парсинге {url}: {e}")
                return {}
        
        # Определяем тип счета, если он не передан
        if not period_label and _detect_is_savings_page(soup):
            period_label = "Накопительные счета"
        
        try:
            detail_data = {}
            for field in detail_config.get('fields', []):
                only_for = field.get('only_for')
                if only_for and only_for != period_label:
                    continue
                    
                name = field['name']
                if field.get('extract') == 'table_match':
                    match_result = parse_table_nlp(soup, field)
                    if isinstance(match_result, dict) and 'rate' in match_result:
                        detail_data[name] = match_result['rate']
                        detail_data[f"{name}_duration"] = match_result['duration']
                        detail_data[f"{name}_amount"] = match_result.get('amount', '')
                    else:
                        detail_data[name] = match_result if not isinstance(match_result, dict) else ""
                else:
                    value = extract_field(soup, field)
                    detail_data[name] = value
            
            # Сохраняем в кэш с ключом (url, period_label)
            self._detail_cache[cache_key] = detail_data
            return detail_data
        except Exception as e:
            print(f"  [!] Ошибка при парсинге {url}: {e}")
            return {}

    def parse_catalog_page(self, url, site_config, progress_callback=None, page_info="1/1", period_label="", html_content=None):
        print(f"=== Анализ страницы {page_info}: {url} ===")
        try:
            if html_content is not None:
                soup = BeautifulSoup(html_content, 'html.parser')
            else:
                response = self.session.get(url, timeout=15)
                response.raise_for_status()
                soup = BeautifulSoup(response.text, 'html.parser')
            
            list_page = site_config.get('list_page', {})
            container_sel = list_page.get('container_selector', 'body')
            item_sel = list_page.get('row_selector', 'div')
            
            container = soup.select_one(container_sel)
            if not container:
                print(f"[-] Не найден контейнер {container_sel}")
                return []
                
            items = container.select(item_sel)
            print(f"Найдено строк для анализа: {len(items)}")
            
            exclude_words = [w.lower() for w in list_page.get('exclude_words', []) if w.strip()]
            detail_config = site_config.get('detail_page')
            
            total_rows = len(items)
            
            # --- Фаза 1: Быстрый разбор каталожных строк (без сетевых запросов) ---
            candidates = []  # (record, raw_record, detail_link)
            for i, item in enumerate(items):
                record = {}
                raw_record = {}
                is_excluded = False
                is_empty = True
                
                if progress_callback:
                    progress_callback({
                        "type": "progress",
                        "found_total": total_rows,
                        "analyzed_current": i + 1,
                        "percent": int((i + 1) / total_rows * 50),  # первые 50% — разбор каталога
                        "period_label": period_label
                    })
                
                for field in list_page.get('fields', []):
                    name = field['name']
                    is_detail_url = field.get('is_detail_url', False)
                    
                    if field.get('type') == 'table_match' or field.get('extract') == 'table_match':
                        val_res = parse_table_nlp(item, field)
                        val = val_res.get('rate', '') if isinstance(val_res, dict) else (val_res if isinstance(val_res, str) else "")
                    else:
                        val = extract_field(item, field)
                        
                    raw_record[name] = val
                    
                    if is_detail_url:
                        continue
                        
                    if val.strip():
                        is_empty = False
                        
                    for word in exclude_words:
                        if word in val.lower():
                            if word == "социальный" and period_label == "Накопительные счета":
                                continue
                            is_excluded = True
                            break
                        
                    if not name.startswith('_'):
                        record[name] = val
                        
                if 'Ш' in raw_record.get('_rate_type', '') and 'солид' not in record.get('Банк', '').lower() and period_label != "Накопительные счета":
                    continue
                    
                if is_empty or is_excluded:
                    continue
                
                # Определяем ссылку на детальную страницу
                detail_link = None
                if detail_config:
                    detail_url_field = detail_config.get('url_field')
                    raw_link = raw_record.get(detail_url_field)
                    if raw_link:
                        detail_link = urljoin(url, raw_link)
                
                candidates.append((record, raw_record, detail_link))
            
            # --- Фаза 2: Параллельная загрузка детальных страниц ---
            parsed_data = []
            validator = DataValidator()
            
            if detail_config and any(c[2] for c in candidates):
                # Для каждой строки определяем целевой период детального парсинга:
                # если вклад по названию является накопительным счётом, парсим его сразу
                # с period_label="Накопительные счета", чтобы извлечь все поля с only_for="Накопительные счета"
                tasks_to_fetch = set()
                cached_count = 0
                for record, _, detail_link in candidates:
                    if detail_link:
                        target_period = (
                            "Накопительные счета"
                            if (period_label == "Накопительные счета" or _is_savings_account(record))
                            else period_label
                        )
                        if (detail_link, target_period) not in self._detail_cache:
                            tasks_to_fetch.add((detail_link, target_period))
                        else:
                            cached_count += 1
                
                fetch_count = len(tasks_to_fetch)
                
                if cached_count > 0:
                    print(f"  [i] Из кэша: {cached_count}, загрузка: {fetch_count} страниц")
                
                # Параллельно загружаем только те, которых нет в кэше
                if tasks_to_fetch:
                    detail_futures = {}
                    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                        for detail_url, target_period in tasks_to_fetch:
                            future = executor.submit(
                                self.parse_detail_page,
                                detail_url,
                                detail_config,
                                period_label=target_period,
                            )
                            detail_futures[(detail_url, target_period)] = future
                        
                        # Отслеживаем прогресс по мере готовности
                        completed = 0
                        total_to_fetch = len(detail_futures)
                        for future in as_completed(detail_futures.values()):
                            completed += 1
                            if progress_callback:
                                progress_callback({
                                    "type": "progress",
                                    "found_total": total_rows,
                                    "analyzed_current": completed,
                                    "percent": 50 + int(completed / max(total_to_fetch, 1) * 50),
                                    "period_label": period_label
                                })
                elif progress_callback:
                    # Всё из кэша — сразу 100%
                    progress_callback({
                        "type": "progress",
                        "found_total": total_rows,
                        "analyzed_current": len(candidates),
                        "percent": 100,
                        "period_label": period_label
                    })
                
                # Применяем результаты в правильном порядке
                for idx, (record, raw_record, detail_link) in enumerate(candidates):
                    target_period = (
                        "Накопительные счета"
                        if (period_label == "Накопительные счета" or _is_savings_account(record))
                        else period_label
                    )
                    if detail_link:
                        detail_data = self._detail_cache.get((detail_link, target_period), {})
                        for k, v in detail_data.items():
                            if not k.startswith('_'):
                                record[k] = v
                        record['Ссылка'] = detail_link
                    
                    if 'Ссылка' not in record:
                        record['Ссылка'] = url
                    
                    # ═══ Привязка срока и ставки к запрашиваемому периоду ═══
                    if period_label == "Накопительные счета":
                        # Накопительные счета — без привязки к периоду, сразу на свой лист
                        record['_source_period'] = "Накопительные счета"
                        if 'Ссылка' not in record:
                            record['Ссылка'] = url
                        
                        # ═══ Валидация ═══
                        ok, reason = validator.validate_full(record, period_label)
                        if not ok:
                            print(f"  [~] Отброшено: {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            continue
                        
                        parsed_data.append(record)
                    elif _is_savings_account(record):
                        # Накопительный счёт попал на страницу вкладов — 
                        # перенаправляем на лист «Накопительные счета»
                        record['_source_period'] = "Накопительные счета"
                        
                        ok, reason = validator.validate_full(record, "Накопительные счета")
                        if not ok:
                            print(f"  [~] Отброшено (накоп. в вкладах): {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            continue
                        
                        print(f"  [->] Перенаправлено в 'Накопительные счета': {record.get('Банк', '?')} / {record.get('Вклад', '?')}")
                        parsed_data.append(record)
                    elif period_label:
                        record['_source_period'] = period_label
                        # Если детальная страница была успешно прочитана, но в ней нет нужного периода,
                        # проверяем, не подтверждает ли исходный срок из каталога этот период.
                        if detail_link and detail_data and not record.get(period_label):
                            cat_term = raw_record.get('Срок', '') or record.get('Срок', '')
                            cat_min, cat_max = _parse_term_to_day_range(cat_term)
                            if (cat_min > 0 or cat_max > 0) and is_match_for_period_range(cat_min, cat_max, period_label) > 0:
                                catalog_rate = record.get('Ставка, % годовых', '')
                                if catalog_rate:
                                    record[period_label] = catalog_rate
                            else:
                                print(f"  [-] Отброшено в 'Спорные' (нет периода '{period_label}'): {record.get('Банк', '?')} / {record.get('Вклад', '?')} — Найдено на стр: {list(detail_data.keys())}")
                                record['_source_period'] = 'Спорные'
                                record['Срок'] = f"Искали {period_label}, но нашли только {list(detail_data.keys())}"
                                parsed_data.append(record)
                                continue
                            
                        # Убедимся, что колонка для периода заполнена, если детальная страница её не спарсила
                        if not record.get(period_label):
                            catalog_rate = record.get('Ставка, % годовых', '')
                            if catalog_rate:
                                record[period_label] = catalog_rate
                        
                        # Подставляем точные значения из детальной страницы
                        actual_rate = record.get(period_label)
                        if actual_rate:
                            record['Ставка, % годовых'] = actual_rate
                            
                        actual_duration = record.get(f"{period_label}_duration")
                        if actual_duration:
                            record['Срок'] = actual_duration
                        else:
                            record['Срок'] = period_label
                            
                        actual_amount = record.get(f"{period_label}_amount")
                        if actual_amount:
                            record['Сумма'] = actual_amount
                    
                        # ═══ Эффективная ставка ═══
                        self._compute_effective_rate(record, period_label)
                        
                        # Check if there is any data in the 'sheets' columns
                        sheets = site_config.get('excel_output', {}).get('sheets', [])
                        if sheets:
                            has_period_data = False
                            for sheet in sheets:
                                val = record.get(sheet, '')
                                if val and str(val).strip() and str(val).strip() != '-':
                                    has_period_data = True
                                    break
                            if not has_period_data:
                                continue
                        
                        # ═══ Валидация ═══
                        ok, reason = validator.validate_full(record, period_label)
                        if not ok:
                            print(f"  [~] Отброшено в 'Спорные': {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            record['_source_period'] = 'Спорные'
                            record['Срок'] = f"Искали {period_label} ({reason})"
                            parsed_data.append(record)
                            continue
                        
                        # Определяем подходящие периоды как по диапазону срока, так и по наличию ставок на детальной странице
                        catalog_term = raw_record.get('Срок', '') or record.get('Срок', '')
                        cat_min, cat_max = _parse_term_to_day_range(catalog_term)
                        cur_min, cur_max = _parse_term_to_day_range(record.get('Срок', ''))
                        min_days = min(cat_min, cur_min) if (cat_min > 0 and cur_min > 0) else max(cat_min, cur_min)
                        max_days = max(cat_max, cur_max)
                        
                        added_periods = set()
                        all_target_periods = ["3 месяца", "6 месяцев", "12 месяцев", "24 месяца", "36 месяцев", "48 месяцев"]
                        
                        for other_period in all_target_periods:
                            other_rate = record.get(other_period)
                            has_explicit_rate = bool(other_rate and str(other_rate).strip() and str(other_rate).strip() != '-')
                            score = is_match_for_period_range(min_days, max_days, other_period) if (min_days > 0 or max_days > 0) else 0
                            
                            if score > 0 or has_explicit_rate:
                                dup_record = record.copy()
                                dup_record['_source_period'] = other_period
                                if has_explicit_rate:
                                    dup_record['Ставка, % годовых'] = other_rate
                                    if dup_record.get(f"{other_period}_duration"):
                                        dup_record['Срок'] = dup_record[f"{other_period}_duration"]
                                    else:
                                        dup_record['Срок'] = other_period
                                    if dup_record.get(f"{other_period}_amount"):
                                        dup_record['Сумма'] = dup_record[f"{other_period}_amount"]
                                    self._compute_effective_rate(dup_record, other_period)
                                parsed_data.append(dup_record)
                                added_periods.add(other_period)
                                
                        if period_label and period_label not in added_periods and period_label != "Накопительные счета":
                            record['_source_period'] = period_label
                            parsed_data.append(record)
            else:
                # Нет детальных страниц — просто фильтруем
                for record, raw_record, detail_link in candidates:
                    if 'Ссылка' not in record:
                        record['Ссылка'] = url
                    
                    # ═══ Привязка срока и ставки к запрашиваемому периоду ═══
                    if period_label == "Накопительные счета":
                        # Накопительные счета — без привязки к периоду, сразу на свой лист
                        record['_source_period'] = "Накопительные счета"
                        
                        # ═══ Валидация ═══
                        ok, reason = validator.validate_full(record, period_label)
                        if not ok:
                            print(f"  [~] Отброшено: {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            continue
                        
                        parsed_data.append(record)
                    elif _is_savings_account(record):
                        # Накопительный счёт попал на страницу вкладов — 
                        # перенаправляем на лист «Накопительные счета»
                        record['_source_period'] = "Накопительные счета"
                        
                        ok, reason = validator.validate_full(record, "Накопительные счета")
                        if not ok:
                            print(f"  [~] Отброшено (накоп. в вкладах): {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            continue
                        
                        print(f"  [->] Перенаправлено в 'Накопительные счета': {record.get('Банк', '?')} / {record.get('Вклад', '?')}")
                        parsed_data.append(record)
                    elif period_label:
                        if not record.get(period_label):
                            catalog_rate = record.get('Ставка, % годовых', '')
                            if catalog_rate:
                                record[period_label] = catalog_rate
                        
                        record['Срок'] = period_label
                        
                        # ═══ Эффективная ставка ═══
                        self._compute_effective_rate(record, period_label)
                        
                        sheets = site_config.get('excel_output', {}).get('sheets', [])
                        if sheets:
                            has_period_data = False
                            for sheet in sheets:
                                val = record.get(sheet, '')
                                if val and str(val).strip() and str(val).strip() != '-':
                                    has_period_data = True
                                    break
                            if not has_period_data:
                                continue
                        
                        # ═══ Валидация ═══
                        ok, reason = validator.validate_full(record, period_label)
                        if not ok:
                            print(f"  [~] Отброшено: {record.get('Банк', '?')} / {record.get('Вклад', '?')} — {reason}")
                            continue
                        
                        cat_min, cat_max = _parse_term_to_day_range(raw_record.get('Срок', '') or record.get('Срок', ''))
                        added_periods = set()
                        if cat_min > 0 or cat_max > 0:
                            for other_period in ["3 месяца", "6 месяцев", "12 месяцев", "24 месяца", "36 месяцев", "48 месяцев"]:
                                if is_match_for_period_range(cat_min, cat_max, other_period) > 0:
                                    dup_record = record.copy()
                                    dup_record['_source_period'] = other_period
                                    dup_record['Срок'] = other_period
                                    self._compute_effective_rate(dup_record, other_period)
                                    parsed_data.append(dup_record)
                                    added_periods.add(other_period)
                                    
                        if period_label not in added_periods:
                            parsed_data.append(record)

            print(f"Успешно обработано полезных записей всего: {len(parsed_data)}")
            print(f"  {validator.get_summary()}")
            return parsed_data
            
        except Exception as e:
            print(f"[-] Ошибка при парсинге каталога: {e}")
            if progress_callback:
                progress_callback({"type": "error", "message": str(e)})
            return []


    def run(self, url, progress_callback=None):
        if isinstance(url, (list, tuple)):
            urls = [str(u).strip() for u in url if str(u).strip()]
        elif '\n' in str(url):
            urls = [u.strip() for u in str(url).split('\n') if u.strip()]
        else:
            urls = [str(url).strip()]
            
        if len(urls) > 1:
            all_records = []
            for u in urls:
                res = self.run(u, progress_callback=progress_callback)
                if res:
                    all_records.extend(res)
            return all_records
            
        url = urls[0] if urls else ""
        if not url:
            return []
            
        print(f"=== Запуск парсера для {url} ===")
        site_config = self.get_site_config(url)
        if not site_config:
            msg = f"Конфигурация для сайта не найдена"
            print(msg)
            if progress_callback: progress_callback({"type": "error", "message": msg})
            return []
        
        period_label = _get_period_label(url)
        all_data = []
        
        try:
            with sync_playwright() as p:
                launch_kwargs = {"headless": True}
                chrome_candidates = [
                    os.environ.get("CHROME_EXECUTABLE_PATH", "").strip(),
                    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                ]
                for candidate in chrome_candidates:
                    if candidate and os.path.exists(candidate):
                        launch_kwargs["executable_path"] = candidate
                        break
                browser = p.chromium.launch(**launch_kwargs)
                # Маскируемся под обычный браузер
                context = browser.new_context(
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
                )
                page = context.new_page()
                
                print(f"  [>] Загрузка начальной страницы: {url}")
                page.goto(url, wait_until='domcontentloaded', timeout=60000)
                page.wait_for_selector('table.b-table', timeout=30000)
                
                # 1. Determine max_pages automatically
                max_page = 1
                try:
                    # Ищем элементы пагинации
                    page_elements = page.query_selector_all('.pagination .page-link, .pagination a, .pagination span')
                    for el in page_elements:
                        try:
                            num = int(el.inner_text().strip())
                            if num > max_page:
                                max_page = num
                        except ValueError:
                            pass
                    print(f"[i] Найдено страниц: {max_page}")
                except Exception as e:
                    print(f"[-] Ошибка определения страниц: {e}")
                    
                # 2. Обрабатываем первую страницу (она уже загружена)
                html_content = page.content()
                
                def page_progress(data, p=1, m=max_page):
                    if progress_callback and data.get("type") == "progress":
                        local_pct = data.get("percent", 0)
                        global_pct = int(((p - 1) / m * 100) + (local_pct / m))
                        progress_callback({
                            "type": "progress",
                            "found_total": len(all_data) + data.get("found_total", 0),
                            "analyzed_current": len(all_data) + data.get("analyzed_current", 0),
                            "percent": global_pct,
                            "period_label": data.get("period_label", period_label)
                        })
                    elif progress_callback:
                        progress_callback(data)
                        
                try:
                    for current_page in range(1, max_page + 1):
                        if current_page > 1:
                            print(f"  [>] Переход на страницу {current_page}...")
                            try:
                                # Кликаем по номеру страницы, так как сайт использует AJAX пагинацию
                                # Пробуем несколько селекторов: page-link (вклады) и обычный span (накопительные счета)
                                clicked = False
                                for selector in [
                                    f"xpath=//span[contains(@class, 'page-link') and text()='{current_page}']",
                                    f"xpath=//div[contains(@class, 'pagination')]//span[text()='{current_page}']",
                                    f"xpath=//span[text()='{current_page}']",
                                ]:
                                    try:
                                        loc = page.locator(selector)
                                        if loc.count() > 0:
                                            loc.first.click(timeout=5000)
                                            clicked = True
                                            break
                                    except Exception:
                                        continue
                                
                                if not clicked:
                                    print(f"  [!] Не удалось найти кнопку страницы {current_page}")
                                    break
                                    
                                # Ждем пока AJAX обновит таблицу
                                page.wait_for_timeout(3000)
                                page.wait_for_selector('table.b-table', timeout=30000)
                                html_content = page.content()
                            except Exception as e:
                                print(f"  [!] Ошибка при клике на страницу {current_page}: {e}")
                                break
                            
                        page_data = self.parse_catalog_page(
                            url, site_config, 
                            progress_callback=lambda d, p=current_page: page_progress(d, p), 
                            page_info=f"{current_page}/{max_page}",
                            period_label=period_label,
                            html_content=html_content
                        )
                        all_data.extend(page_data)
                        time.sleep(0.5)
                finally:
                    browser.close()
                    
        except Exception as e:
            print(f"[-] Ошибка Playwright: {e}")
            if progress_callback:
                progress_callback({"type": "error", "message": f"Ошибка браузера: {e}"})
                
        if progress_callback:
            progress_callback({
                "type": "progress",
                "found_total": len(all_data),
                "analyzed_current": len(all_data),
                "percent": 100,
                "period_label": period_label
            })
            
        return all_data

    def _compute_effective_rate(self, record, period_label=""):
        """Вычисляет и добавляет эффективную ставку к записи."""
        rate_str = record.get('Ставка, % годовых', '')
        if not rate_str:
            return
        
        # Определяем срок в днях
        srok = record.get('Срок', '')
        _, max_days = _parse_term_to_day_range(srok)
        if max_days == 0 or max_days > 3650:
            # Фолбэк: используем типичное значение для периода
            if period_label and period_label in PERIOD_DAY_RANGES:
                max_days = PERIOD_DAY_RANGES[period_label]["typical"]
            else:
                return
        
        # Определяем капитализацию из поля "Начисление %"
        cap_str = record.get('Начисление %', '')
        
        eff_rate = calculate_effective_rate(rate_str, max_days, cap_str)
        if eff_rate:
            record['Эфф. ставка'] = eff_rate

    def save(self, data, custom_formulas=None):
        return save_to_excel(data, self.config, custom_formulas)
