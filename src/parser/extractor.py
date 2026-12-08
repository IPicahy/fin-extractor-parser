import re
import math


def clean_text(text):
    if not text:
        return ""
    return text.replace('\xa0', ' ').strip()

def extract_field(element, field_def):
    if not element:
        return ""
    
    selectors = field_def.get('selector')
    if not isinstance(selectors, list):
        selectors = [selectors]

    found_elements = []
    for sel in selectors:
        if not sel:
            found_elements.append(element)
        else:
            found = element.select(sel)
            found_elements.extend(found)
    
    if not found_elements:
        return ""

    extract_type = field_def.get('extract', 'text')
    
    if extract_type == 'text':
        return clean_text(found_elements[0].text)
    elif extract_type == 'text_join':
        join_with = field_def.get('join_with', ' ')
        texts = [clean_text(el.text) for el in found_elements]
        return join_with.join(filter(None, texts))
    elif extract_type == 'attribute':
        attr = field_def.get('attribute')
        if attr:
            return found_elements[0].get(attr, "")
    elif extract_type == 'li_label' or extract_type == 'feature_label':
        label = field_def.get('label', '')
        include_commentary = field_def.get('include_commentary', False)
        for el in found_elements:
            # First try Bankinform's div.feature-title structure
            titles = el.find_all('div', class_='feature-title')
            for title in titles:
                text = title.get_text(separator=' ', strip=True)
                if label.lower() in text.lower():
                    # Collect the main value from feature-description
                    desc = title.find_next_sibling('div', class_='feature-description')
                    main_value = clean_text(desc.get_text(separator=' ', strip=True)) if desc else ''
                    
                    if include_commentary:
                        # Also collect text from div.commentary sibling
                        # commentary can be after feature-description OR directly after feature-title
                        parent_div = title.parent
                        if parent_div:
                            commentary = parent_div.find('div', class_='commentary')
                            if commentary:
                                comment_text = clean_text(commentary.get_text(separator=' ', strip=True))
                                if comment_text:
                                    if main_value:
                                        main_value = f"{main_value} | {comment_text}"
                                    else:
                                        main_value = comment_text
                    
                    if main_value:
                        return main_value
                        
            # Fallback to li tags
            lis = el.find_all('li') if el.name != 'li' else [el]
            for li in lis:
                text = li.get_text(separator=' ', strip=True)
                if label.lower() in text.lower():
                    idx = text.lower().find(label.lower())
                    if idx != -1:
                        value = text[idx + len(label):].strip()
                        if value.startswith(':'):
                            value = value[1:].strip()
                        return clean_text(value)
    elif extract_type == 'section_field':
        # Поиск поля внутри определенной секции (h3/h4)
        section_label = field_def.get('section_label', '')
        field_label = field_def.get('label', '')
        
        # 1. Находим секцию
        found_section = None
        for heading in element.find_all(['h3', 'h4']):
            if section_label.lower() in heading.get_text(strip=True).lower():
                found_section = heading
                break
        
        if found_section:
            # 2. Ищем поле внутри секции (проходим по сиблингам до следующего заголовка)
            for sib in found_section.find_next_siblings():
                if sib.name in ['h3', 'h4']:
                    break
                
                text = sib.get_text(separator=' ', strip=True)
                if field_label.lower() in text.lower():
                    # Извлекаем значение после лейбла
                    idx = text.lower().find(field_label.lower())
                    value = text[idx + len(field_label):].strip()
                    if value.startswith(':'):
                        value = value[1:].strip()
                    return clean_text(value)
        return ""                    
    elif extract_type == 'section_text':
        # Extract all text content under a specific h3 heading
        heading_label = field_def.get('label', '')
        if heading_label:
            for el in found_elements:
                headings = el.find_all(['h3', 'h4'])
                for heading in headings:
                    h_text = heading.get_text(strip=True)
                    if heading_label.lower() in h_text.lower():
                        parts = []
                        for sib in heading.find_next_siblings():
                            if sib.name in ['h3', 'h4']:
                                break
                            text = sib.get_text(separator=' ', strip=True)
                            if text:
                                parts.append(text)
                        if parts:
                            return clean_text(' '.join(parts))
                    
    elif extract_type == 'rate_table_text':
        for el in found_elements:
            tables = el.find_all('table') if el.name != 'table' else [el]
            for table in tables:
                text = table.get_text(separator=' ', strip=True)
                if 'Ставка % годовых' in text or 'Ставка' in text:
                    # Find all header cells
                    all_th = [th.get_text(separator=' ', strip=True) for th in table.find_all('th')]
                    
                    # Find the first row that contains only data (no th)
                    data_row = None
                    for tr in table.find_all('tr'):
                        if tr.find('td') and not tr.find('th'):
                            data_row = tr
                            break
                            
                    if data_row:
                        data_cells = [td.get_text(separator=' ', strip=True) for td in data_row.find_all('td')]
                        
                        formatted_parts = []
                        # Often the first column is amount (e.g. "от 1000") and we want to skip it 
                        # to match the user's requested format: "от 1 до 30 дн. 12,5%; ..."
                        if len(all_th) > len(data_cells):
                            header_pool = all_th[-len(data_cells):]
                        else:
                            header_pool = all_th
                            
                        for i, (h, d) in enumerate(zip(header_pool, data_cells)):
                            if d and d != '-':
                                # Skip the first column if it seems to be amount
                                if i == 0 and ('Сумма' in all_th[0] or 'Ставка' in h):
                                    continue
                                formatted_parts.append(f"{h} {d}")
                        return "; ".join(formatted_parts)
                        
    return ""

# ════════════════════════════════════════════════════════════════
#  Диапазоны дней для стандартных периодов
# ════════════════════════════════════════════════════════════════
PERIOD_DAY_RANGES = {
    "3 месяца":   {"min": 60,   "max": 125,  "typical": 90},
    "6 месяцев":  {"min": 130,  "max": 250,  "typical": 180},
    "12 месяцев": {"min": 270,  "max": 450,  "typical": 365},
    "24 месяца":  {"min": 500,  "max": 850,  "typical": 730},
    "36 месяцев": {"min": 800,  "max": 1350, "typical": 1095},
    "48 месяцев": {"min": 1300, "max": 2200, "typical": 1460},
}


def extract_period_info(text):
    """Извлекает количество дней и отформатированную строку из текста срока."""
    text = text.lower().replace('\xa0', ' ').strip()
    
    if not text or 'бессрочно' in text:
        return 0, ""
    
    numbers = [int(n) for n in re.findall(r'\d+', text)]
    if not numbers:
        return 0, ""
    
    first_val = numbers[0]
    last_val = numbers[-1]
    
    if re.search(r'\b(?:год|лет|года|г|г\.)\b', text) or any(u in text for u in ['год', 'лет', 'года']):
        days = first_val * 365
        formatted = f"{last_val} лет" if last_val > 4 else (f"{last_val} года" if last_val > 1 else f"{last_val} год")
    elif re.search(r'\b(?:мес|месяц|месяца|месяцев|м|м\.)\b', text) or any(u in text for u in ['мес', 'месяц']):
        days = first_val * 30
        formatted = f"{last_val} мес"
    else:
        days = first_val
        formatted = f"{last_val} дн"
        
    return days, formatted


def _parse_term_to_day_range(raw_term):
    """Конвертирует сырой текст срока в диапазон дней (min_days, max_days).
    
    Возвращает (min_days, max_days) или (0, 0) если не удалось распознать.
    Для точного значения min_days == max_days.
    """
    text = raw_term.lower().replace('\xa0', ' ').strip()
    
    if not text or 'бессрочно' in text:
        return 0, 0

    # Проверяем наличие маркеров времени в тексте
    has_year = bool(re.search(r'(?:\b(?:год|лет|года|г\.)\b|\d+\s*г\b)', text) or any(w in text for w in ['год', 'лет', 'года']))
    has_month = bool(re.search(r'(?:\b(?:мес|месяц|месяца|месяцев|м\.)\b|\d+\s*м\b)', text) or any(w in text for w in ['мес', 'месяц']))
    has_day = bool(re.search(r'(?:\b(?:дн|день|дня|дней|д\.)\b|\d+\s*д\b)', text) or any(w in text for w in ['дн', 'день', 'дня', 'дней']))
    has_any_time_unit = has_year or has_month or has_day

    # Если в тексте нет никаких единиц времени:
    # Диапазоны или числа больше 36 — это гарантированно суммы в рублях, а не сроки!
    if not has_any_time_unit:
        # Разрешаем только одиночные короткие числа (например, '3' или '6' месяцев)
        if text.isdigit() and int(text) <= 36:
            val = int(text)
            return val * 30, val * 30
        return 0, 0

    def to_days(val_str, unit_str, fallback_text):
        try:
            val = float(str(val_str).replace(',', '.'))
        except (ValueError, TypeError):
            return 0
        u = unit_str.lower().strip()
        target = u if len(u) > 0 else fallback_text.lower().strip()
        
        u_year = bool(re.search(r'\b(?:год|лет|года|г|г\.)\b', target) or any(w in target for w in ['год', 'лет', 'года']))
        u_month = bool(re.search(r'\b(?:мес|месяц|месяца|месяцев|м|м\.)\b', target) or any(w in target for w in ['мес', 'месяц']))
        u_day = bool(re.search(r'\b(?:дн|день|дня|дней|д|д\.)\b', target) or any(w in target for w in ['дн', 'день', 'дня', 'дней']))
        
        if u_year:
            return int(val * 365)
        elif u_month:
            return int(val * 30)
        elif u_day:
            return int(val) if val <= 3650 else 0
        elif has_any_time_unit:
            if has_year:
                return int(val * 365)
            elif has_month:
                return int(val * 30)
            elif has_day:
                return int(val) if val <= 3650 else 0
        
        # Если единиц времени вообще нет в тексте:
        # Числа > 1825 (5 лет) или <= 0 не могут быть сроком вклада (это сумма в рублях!)
        if val > 1825 or val <= 0:
            return 0
        return int(val)

    # 1. Диапазон: 'от X до Y', 'X - Y', 'с X по Y', 'X-Y лет/мес/дней'
    range_match = re.search(
        r'(?:от|с)?\s*(\d+(?:[.,]\d+)?)\s*([a-zA-Zа-яА-Я.]*)\s*(?:до|по|-|—|–)\s*(\d+(?:[.,]\d+)?)\s*([a-zA-Zа-яА-Я.]*)',
        text
    )
    if range_match:
        val1_str, unit1, val2_str, unit2 = range_match.groups()
        if not unit1.strip():
            unit1 = unit2
        d1 = to_days(val1_str, unit1, text)
        d2 = to_days(val2_str, unit2, text)
        if d1 > 0 and d2 > 0:
            return min(d1, d2), max(d1, d2)
        elif d1 > 0 and (has_any_time_unit or 'до inf' in text or 'до 999' in text):
            return d1, d1

    # 2. 'от X', 'свыше X', 'более X', 'больше X'
    from_match = re.search(r'(?:от|свыше|более|больше)\s+(\d+(?:[.,]\d+)?)\s*([a-zA-Zа-яА-Я.]*)', text)
    if from_match and 'до' not in text and 'по' not in text:
        val1_str, unit1 = from_match.groups()
        d1 = to_days(val1_str, unit1, text)
        return d1, float('inf')

    # 3. 'до X', 'менее X', 'не более X'
    to_match = re.search(r'(?:до|менее|не более)\s+(\d+(?:[.,]\d+)?)\s*([a-zA-Zа-яА-Я.]*)', text)
    if to_match and 'от' not in text:
        val2_str, unit2 = to_match.groups()
        d2 = to_days(val2_str, unit2, text)
        return 1, d2

    # 4. Точное одиночное значение
    single_match = re.search(r'(\d+(?:[.,]\d+)?)\s*([a-zA-Zа-яА-Я.]*)', text)
    if single_match:
        val_str, unit = single_match.groups()
        d = to_days(val_str, unit, text)
        return d, d

    return 0, 0


def normalize_term_to_period(raw_term, target_period):
    """Нормализует сырой текст срока к стандартному периоду.
    
    Args:
        raw_term: Сырой текст срока, например '91 день', 'от 91 до 731 дня', '3 месяца'
        target_period: Целевой период, например '3 месяца'
    
    Returns:
        Стандартное имя периода (например '3 месяца') если срок подходит,
        None если не подходит.
    """
    if not raw_term or not target_period:
        return None
    
    period_range = PERIOD_DAY_RANGES.get(target_period)
    if not period_range:
        return None
    
    min_days, max_days = _parse_term_to_day_range(raw_term)
    
    if min_days == 0 and max_days == 0:
        return None
    
    typical = period_range["typical"]
    p_min = period_range["min"]
    p_max = period_range["max"]
    
    # Случай 1: Точное значение — проверяем попадание в диапазон периода
    if min_days == max_days:
        if p_min <= min_days <= p_max:
            return target_period
        return None
    
    # Случай 2: Диапазон — проверяем, что типичное значение периода
    # входит в диапазон срока (т.е. депозит доступен на этот срок)
    if min_days <= typical <= max_days:
        return target_period
    
    return None


def is_match_for_period_range(min_days, max_days, target_name):
    """Проверяет, подходит ли диапазон дней для указанного периода (3, 6, 12, 24, 36, 48 мес)."""
    period_range = PERIOD_DAY_RANGES.get(target_name)
    if not period_range:
        # Фолбэк: ищем по подстроке
        for name, rng in PERIOD_DAY_RANGES.items():
            if name in target_name:
                period_range = rng
                break
    if not period_range:
        return False
        
    p_min = period_range["min"]
    p_max = period_range["max"]
    typical = period_range["typical"]
    
    if min_days == 0 and max_days == 0:
        return False
        
    # Считаем счет совпадения (чем больше, тем лучше)
    score = 0
    
    # 1. Точное значение попало в период (чем ближе к типичному, тем выше приоритет)
    if min_days == max_days and p_min <= min_days <= p_max:
        score = 3.0 + 1.0 / (1.0 + abs(min_days - typical) / 30.0)
        
    # 2. Типичное значение в точности совпадает с одной из границ диапазона
    elif min_days == typical or max_days == typical:
        score = 2.5
        
    # 3. Типичное значение попало в диапазон [min_days, max_days]
    elif min_days <= typical <= max_days:
        score = 2.0
        
    # 4. Диапазоны пересекаются (нижняя или верхняя граница в пределах периода)
    elif max(min_days, p_min) <= min(max_days, p_max):
        score = 1.0
        
    return score

def parse_amount(text):
    text_no_spaces = text.replace(' ', '').replace('\xa0', '')
    numbers = re.findall(r'\d+', text_no_spaces)
    if not numbers:
        return float('inf')
    return int(numbers[0])

def parse_table_match(element, field_def):
    """Специальная функция для поиска значения в таблице с нечетким поиском сроков и выбором минимальной суммы."""
    tables = element.select(field_def.get('selector', 'table'))
    if not tables:
        return {}
    table = tables[0]
    
    target_name = field_def.get('name', '')
    
    tr_elements = table.find_all('tr')
    header_tr = None
    col_idx = -1
    found_duration = ""
    best_score = 0
    
    for tr in tr_elements:
        ths = tr.find_all('th')
        for i, th in enumerate(ths):
            th_text = clean_text(th.text)
            min_days, max_days = _parse_term_to_day_range(th_text)
            
            score = 0
            if (min_days > 0 or max_days > 0):
                score = is_match_for_period_range(min_days, max_days, target_name)
                
            if score > best_score:
                best_score = score
                header_tr = tr
                col_idx = i
                found_duration = th_text
                
        if header_tr and best_score >= 1:
            break
            
    if not header_tr or col_idx < 0:
        # Fallback to the old method if fuzzy matching failed
        headers_to_find = [h.lower() for h in field_def.get('headers', [])]
        for tr in tr_elements:
            ths = tr.find_all('th')
            for i, th in enumerate(ths):
                th_text_lower = clean_text(th.text).lower().replace('.', '').replace(',', '')
                if any(h in th_text_lower for h in headers_to_find):
                    header_tr = tr
                    col_idx = i
                    _, duration_str = extract_period_info(clean_text(th.text))
                    found_duration = duration_str if duration_str else clean_text(th.text)
                    break
            if header_tr:
                break

    if not header_tr or col_idx < 0:
        return {}
        
    data_rows = []
    ths = header_tr.find_all('th')
    for tr in tr_elements:
        tds = tr.find_all('td')
        if len(tds) > 1:
            data_rows.append((tr, tds))
            
    if not data_rows:
        return {}
        
    min_amount = float('inf')
    best_rate = ""
    best_amount_text = ""
    
    for tr, tds in data_rows:
        amount_text = clean_text(tds[0].text)
        amount = parse_amount(amount_text)
        
        offset = len(tds) - len(ths)
        target_idx = col_idx + (offset if offset > 0 else 0)
        
        if target_idx < len(tds):
            rate_text = clean_text(tds[target_idx].text)
            if rate_text and rate_text != '-':
                if amount < min_amount:
                    min_amount = amount
                    best_rate = rate_text
                    best_amount_text = amount_text

    if best_rate:
        return {"rate": best_rate, "duration": found_duration, "amount": best_amount_text}
        
    return {}

def parse_table_nlp(element, field_def):
    """Парсинг таблиц с использованием spaCy для нестандартной верстки."""
    target_name = field_def.get('name', '')
    tables = element.select(field_def.get('selector', 'table'))
    if not tables:
        return {}
    
    # 1. Сначала используем parse_table_match как быстрый фильтр, он отлично работает для нормальных таблиц
    result = parse_table_match(element, field_def)
    if result and 'rate' in result:
        return result
        
    # 2. Если стандартный не справился - используем эвристический подход
    # Собираем весь текст из таблицы
    table = tables[0]
    
    # Очень простой эвристический подход с NLP:
    # Ищем строки, где упоминается нужный срок, и затем ищем процентную ставку в той же или соседней колонке.
    
    tr_elements = table.find_all('tr')
    best_rate = ""
    found_duration = ""
    min_amount = float('inf')
    best_amount_text = ""
    current_min_days = 0
    current_max_days = 0
    
    for tr in tr_elements:
        row_text = clean_text(tr.text)
        if not row_text:
            continue
            
        # Поиск срока (только если в строке есть явные маркеры времени, чтобы не принять сумму денег за срок)
        has_time = bool(re.search(r'\b(?:год|лет|года|г|г\.|мес|месяц|месяца|месяцев|м|м\.|дн|день|дня|дней|д|д\.)\b', row_text.lower()))
        if has_time:
            min_days, max_days = _parse_term_to_day_range(row_text)
            if min_days > 0 or max_days > 0:
                current_min_days = min_days
                current_max_days = max_days
        
        if (current_min_days > 0 or current_max_days > 0) and is_match_for_period_range(current_min_days, current_max_days, target_name):
            # В этой строке или предыдущей есть подходящий срок!
            # Теперь ищем сумму и процент
            tds = tr.find_all(['td', 'th'])
            
            row_amount = 0
            row_rate = ""
            row_amount_text = ""
            
            for td in tds:
                td_text = clean_text(td.text)
                
                # Ищем процент (содержит % или похож на дробное число)
                if '%' in td_text or re.search(r'\d+,\d+', td_text):
                    # Проверяем, что это не сумма
                    if not ('от' in td_text.lower() and len(re.sub(r'\D', '', td_text)) > 3):
                        rate_match = re.search(r'\d+(?:,\d+)?', td_text)
                        if rate_match:
                            row_rate = rate_match.group(0) + '%'
                
                # Ищем сумму (число > 1000)
                amount = parse_amount(td_text)
                if amount > 1000 and amount != float('inf'):
                    row_amount = amount
                    row_amount_text = td_text
            
            if row_rate:
                if row_amount < min_amount or min_amount == float('inf'):
                    min_amount = row_amount if row_amount > 0 else min_amount
                    best_rate = row_rate
                    best_amount_text = row_amount_text if row_amount > 0 else best_amount_text
                    # Генерируем красивую строку вместо всей слипшейся строки
                    if current_min_days == current_max_days:
                        found_duration = f"{current_min_days} дн."
                    else:
                        found_duration = f"от {current_min_days} до {current_max_days} дн."
                    
    if best_rate:
        return {"rate": best_rate, "duration": found_duration, "amount": best_amount_text}
        
    return {}


# ════════════════════════════════════════════════════════════════
#  Утилиты для ставок
# ════════════════════════════════════════════════════════════════

def parse_rate_value(rate_str):
    """Парсит строку ставки в числовое значение.
    
    Примеры: '22%' -> 22.0, '16,5%' -> 16.5, '19' -> 19.0, 'до 15%' -> 15.0, 'от 8% до 12%' -> 12.0
    Если найдено несколько чисел, возвращает максимальное.
    Возвращает None если не удалось.
    """
    if not rate_str:
        return None
    import re
    # Найти все числа (целые или с запятой/точкой)
    matches = re.findall(r'(\d+(?:[.,]\d+)?)', str(rate_str))
    if not matches:
        return None
        
    max_val = -1.0
    for m in matches:
        num_str = m.replace(',', '.')
        try:
            val = float(num_str)
            if 0 < val <= 100 and val > max_val:
                max_val = val
        except (ValueError, TypeError):
            continue
            
    return max_val if max_val > 0 else None



def calculate_effective_rate(nominal_rate_str, term_days, capitalization_str=""):
    """Рассчитывает эффективную годовую ставку.
    
    Формула: r_eff = (1 + r_nom / (100 * n))^n - 1
    где n = количество периодов капитализации за год
    
    Args:
        nominal_rate_str: Номинальная ставка, например '22%' или '16,5'
        term_days: Срок вклада в днях
        capitalization_str: Описание капитализации ('ежемесячно', 'ежеквартально', 'к/ср' и т.д.)
    
    Returns:
        Строка с эффективной ставкой, например '22,5%', или '' если расчёт невозможен.
    """
    nom = parse_rate_value(nominal_rate_str)
    if nom is None or term_days is None or term_days <= 0:
        return "-"
    
    cap = capitalization_str.lower().strip() if capitalization_str else ""
    
    # Определяем количество периодов капитализации в год
    if any(kw in cap for kw in ['ежемес', 'месяц', 'каждый месяц', 'еж/м']):
        # Ежемесячная капитализация
        periods_per_year = 12
    elif any(kw in cap for kw in ['ежекварт', 'квартал']):
        periods_per_year = 4
    elif any(kw in cap for kw in ['ежедн', 'каждый день', 'еж/д']):
        periods_per_year = 365
    elif any(kw in cap for kw in ['конц', 'конец', 'без кап', 'фикс', 'в конце', 'к/ср', 'к/сч']):
        # Без капитализации — эффективная = номинальная
        return f"{nom:.2f}%".replace('.', ',')
    else:
        # Если не можем определить тип капитализации — 
        # предполагаем ежемесячную (наиболее частый случай для вкладов)
        periods_per_year = 12
    
    # Формула эффективной ставки (аннуализированная простая доходность за весь срок, как на сайте)
    r = nom / 100.0
    n = periods_per_year
    
    try:
        if term_days == float('inf'):
            years = 1.0
        else:
            # Срок вклада не может превышать 10 лет (3650 дней)
            term_days_capped = min(term_days, 3650)
            years = term_days_capped / 365.0
            
        # Количество периодов капитализации за весь срок
        total_periods = n * years
        # Общий доход с учетом сложного процента за весь срок
        total_yield = (1 + r / n) ** total_periods - 1
        # Простой годовой доход
        r_eff = total_yield / years
        
        r_eff_pct = r_eff * 100
        
        # Защита от аномальных значений (эффективная ставка депозита не может быть > 50% или > nom * 2.5)
        if r_eff_pct > max(nom * 2.5, 50.0) or r_eff_pct < 0:
            return f"{nom:.2f}%".replace('.', ',')
            
        return f"{r_eff_pct:.2f}%".replace('.', ',')
    except (OverflowError, ZeroDivisionError):
        return f"{nom:.2f}%".replace('.', ',')
