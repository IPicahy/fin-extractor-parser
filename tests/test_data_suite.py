"""
Комплексный набор тестов данных (Data Test Suite) для парсера вкладов и накопительных счетов.
Проверяет:
1. Корректность парсинга текстовых сроков и диапазонов (_parse_term_to_day_range).
2. Охват временных диапазонов (PERIOD_DAY_RANGES и is_match_for_period_range).
3. Фильтрацию и маршрутизацию накопительных счетов vs вкладов.
4. Парсинг ставок из реальных таблиц детальных страниц.
5. Валидацию данных (DataValidator L1, L2, L3).
6. Формирование структуры и данных итогового Excel файла.
"""

import os
import sys
import re
import pytest
import pandas as pd
from bs4 import BeautifulSoup

# Добавляем корень проекта
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.parser.extractor import (
    PERIOD_DAY_RANGES,
    _parse_term_to_day_range,
    is_match_for_period_range,
    extract_period_info,
    parse_rate_value,
    calculate_effective_rate,
    parse_table_nlp,
    parse_table_match,
    clean_text
)
from src.parser.core import UniversalParser, DataValidator, _is_savings_account, _get_period_label
from src.parser.excel import save_to_excel
from src.utils.config import load_config


# ════════════════════════════════════════════════════════════════
# 1. ТЕСТЫ ПАРСИНГА СРОКОВ И ДИАПАЗОНОВ ДНЕЙ
# ════════════════════════════════════════════════════════════════
class TestTermParsing:
    """Тестирование функции _parse_term_to_day_range на различных формулировках."""

    @pytest.mark.parametrize("term_text, expected_min, expected_max", [
        # Точные сроки в днях
        ("91 день", 91, 91),
        ("181 дн.", 181, 181),
        ("367 дн.", 367, 367),
        ("730 дн.", 730, 730),
        ("1095 дн.", 1095, 1095),
        ("1098 дн.", 1098, 1098),
        ("1100 дн.", 1100, 1100),
        ("1460 дн.", 1460, 1460),
        ("1461 дн.", 1461, 1461),
        ("1500 дн.", 1500, 1500),
        ("1825 дн.", 1825, 1825),
        
        # Точные сроки в месяцах
        ("3 мес.", 90, 90),
        ("6 месяцев", 180, 180),
        ("12 месяцев", 360, 360),
        ("24 месяца", 720, 720),
        ("36 месяцев", 1080, 1080),
        ("37 мес.", 1110, 1110),
        ("48 месяцев", 1440, 1440),
        ("49 мес.", 1470, 1470),
        
        # Точные сроки в годах и сокращениях
        ("1 год", 365, 365),
        ("2 года", 730, 730),
        ("3 года", 1095, 1095),
        ("3 г.", 1095, 1095),
        ("3г", 1095, 1095),
        ("4 года", 1460, 1460),
        ("4 г.", 1460, 1460),
        ("4г", 1460, 1460),
        ("5 лет", 1825, 1825),
        
        # Дробные значения лет
        ("1.5 года", 547, 547),
        ("2,5 года", 912, 912),
        ("3.5 года", 1277, 1277),
        
        # Диапазоны через 'от ... до ...'
        ("от 120 дней до 3 лет", 120, 1095),
        ("от 181 до 1095 дней", 181, 1095),
        ("от 61 до 1100 дней", 61, 1100),
        ("от 91 до 731 дня", 91, 731),
        ("от 3 до 5 лет", 1095, 1825),
        ("от 36 до 48 месяцев", 1080, 1440),
        
        # Диапазоны через дефис (без 'от')
        ("3-4 года", 1095, 1460),
        ("3-5 лет", 1095, 1825),
        ("4-5 лет", 1460, 1825),
        ("2-3 года", 730, 1095),
        ("1095-1460 дней", 1095, 1460),
        ("1100 - 1500 дн", 1100, 1500),
        
        # Открытые диапазоны 'от X', 'свыше X', 'более X'
        ("от 3 лет", 1095, float('inf')),
        ("свыше 2 лет", 730, float('inf')),
        ("свыше 3 лет", 1095, float('inf')),
        ("более 4 лет", 1460, float('inf')),
        ("от 1095 дней", 1095, float('inf')),
        
        # Диапазоны 'до X'
        ("до 1100 дней", 1, 1100),
        ("до 36 месяцев", 1, 1080),
        ("до 3 лет", 1, 1095),
        ("до 5 лет", 1, 1825),
    ])
    def test_term_range_parsing(self, term_text, expected_min, expected_max):
        min_d, max_d = _parse_term_to_day_range(term_text)
        assert min_d == expected_min, f"Для '{term_text}' min_days: {min_d} != {expected_min}"
        assert max_d == expected_max, f"Для '{term_text}' max_days: {max_d} != {expected_max}"

    def test_bessrochno_returns_zero(self):
        assert _parse_term_to_day_range("бессрочно") == (0, 0)
        assert _parse_term_to_day_range("") == (0, 0)
        assert _parse_term_to_day_range(None or "") == (0, 0)

    def test_amount_strings_not_parsed_as_terms(self):
        """Проверяет, что диапазоны сумм в рублях без единиц времени не принимаются за сроки."""
        assert _parse_term_to_day_range("от 1500 до 3000000") == (0, 0)
        assert _parse_term_to_day_range("от 1500 до 3000000 8%") == (0, 0)
        assert _parse_term_to_day_range("от 50000 до 1500000") == (0, 0)
        assert _parse_term_to_day_range("1500000") == (0, 0)

    def test_effective_rate_no_astronomical_overflow(self):
        """Проверяет, что при любых входных данных эффективная ставка не превращается в 280-значное число."""
        rate = calculate_effective_rate("8%", 3000000, "ф еж/м")
        assert len(rate) < 15
        assert "%" in rate
        rate_val = parse_rate_value(rate)
        assert 0 < rate_val < 50


# ════════════════════════════════════════════════════════════════
# 2. ТЕСТЫ ОХВАТА ВРЕМЕННЫХ ОТРЕЗКОВ ДЛЯ 36 И 48 МЕСЯЦЕВ
# ════════════════════════════════════════════════════════════════
class TestPeriodRangeCoverage:
    """Проверяет, что расширенные диапазоны 36 и 48 месяцев охватывают все целевые сроки."""

    def test_period_day_ranges_boundaries(self):
        """Проверка непрерывности и широты границ диапазонов."""
        r36 = PERIOD_DAY_RANGES["36 месяцев"]
        r48 = PERIOD_DAY_RANGES["48 месяцев"]
        
        assert r36["min"] <= 850, "Диапазон 36 мес должен захватывать от 850 дней (~2.3 года)"
        assert r36["max"] >= 1300, "Диапазон 36 мес должен захватывать до 1300 дней (~3.5 года)"
        assert r36["typical"] == 1095
        
        assert r48["min"] <= 1350, "Диапазон 48 мес должен начинаться от ~1300-1350 дней"
        assert r48["max"] >= 2000, "Диапазон 48 мес должен охватывать до 2000+ дней (5+ лет)"
        assert r48["typical"] == 1460

    @pytest.mark.parametrize("term_str", [
        "1000 дн.",
        "1080 дн.",
        "1095 дн.",
        "1096 дн.",
        "1098 дн.",
        "1100 дн.",
        "1150 дн.",
        "1200 дн.",
        "36 мес.",
        "37 мес.",
        "3 года",
        "3 г.",
        "от 2 до 3 лет",
        "от 181 до 1095 дней",
        "от 120 дней до 3 лет",
        "до 1100 дней",
        "3-4 года",
        "от 3 лет",
    ])
    def test_36_months_matches_variations(self, term_str):
        min_d, max_d = _parse_term_to_day_range(term_str)
        score = is_match_for_period_range(min_d, max_d, "36 месяцев")
        assert score > 0, f"Срок '{term_str}' ({min_d}-{max_d} дн) должен попадать в 36 месяцев (score={score})"

    @pytest.mark.parametrize("term_str", [
        "1400 дн.",
        "1440 дн.",
        "1460 дн.",
        "1461 дн.",
        "1500 дн.",
        "1800 дн.",
        "1825 дн.",
        "48 мес.",
        "49 мес.",
        "60 мес.",
        "4 года",
        "4 г.",
        "5 лет",
        "4-5 лет",
        "3-5 лет",
        "от 3 до 5 лет",
        "от 4 лет",
        "свыше 3 лет",
        "до 5 лет",
    ])
    def test_48_months_matches_variations(self, term_str):
        min_d, max_d = _parse_term_to_day_range(term_str)
        score = is_match_for_period_range(min_d, max_d, "48 месяцев")
        assert score > 0, f"Срок '{term_str}' ({min_d}-{max_d} дн) должен попадать в 48 месяцев (score={score})"

    def test_priority_proximity_to_typical(self):
        """Проверка, что exact срок 4 года имеет больший приоритет для 48 мес, чем 5 лет."""
        min4, max4 = _parse_term_to_day_range("4 года")
        min5, max5 = _parse_term_to_day_range("5 лет")
        
        score4 = is_match_for_period_range(min4, max4, "48 месяцев")
        score5 = is_match_for_period_range(min5, max5, "48 месяцев")
        
        assert score4 > score5, f"4 года ({score4}) должны иметь приоритет над 5 лет ({score5}) для 48 мес"


# ════════════════════════════════════════════════════════════════
# 3. ТЕСТЫ СЕГРЕГАЦИИ НАКОПИТЕЛЬНЫХ СЧЕТОВ И ВКЛАДОВ
# ════════════════════════════════════════════════════════════════
class TestSavingsAccountSegregation:
    """Проверяет, что накопительные счета корректно изолируются от вкладов."""

    @pytest.mark.parametrize("deposit_name, expected_savings", [
        ("Накопительный счёт «Ежедневный доход»", True),
        ("Накопительный счет «Промо»", True),
        ("«Накопительный счёт» на минимальный остаток", True),
        ("Накопительный «МТС Счёт»", True),
        ("Накопительный счёт «Солидная копилка+»", True),
        ("Вклад «Моя копилка»", True),
        ("Вклад «Копилка»", True),
        ("Накопительный счёт «РенКопилка»", True),
        ("Сберегательный счёт", True),
        # Классические срочные вклады (не накопительные)
        ("Вклад «Ключевой момент»", False),
        ("Вклад «Выгодный старт +»", False),
        ("Вклад «Мой дом»", False),
        ("«Альфа-Вклад. Ключевой»", False),
        ("Вклад «Щедрая осень»", False),
        ("Вклад «Новые деньги»", False),
        ("Вклад «Оптимальный»", False),
    ])
    def test_is_savings_account_filter(self, deposit_name, expected_savings):
        rec = {"Вклад": deposit_name}
        assert _is_savings_account(rec) == expected_savings, (
            f"'{deposit_name}' определен как накопительный={_is_savings_account(rec)}, ожидалось {expected_savings}"
        )


# ════════════════════════════════════════════════════════════════
# 4. ТЕСТЫ ПАРСИНГА ТАБЛИЦ ДЕТАЛЬНЫХ СТРАНИЦ
# ════════════════════════════════════════════════════════════════
class TestTableParsingExtraction:
    """Тестирует parse_table_match на реальных HTML-фрагментах таблиц банков."""

    def test_gazprombank_table_extraction(self):
        """Газпромбанк: сроки 120 дн, 181 дн, 367 дн, 731 дн, 1095 дн."""
        html = """
        <table class="b-table">
            <tr>
                <th>Сумма, в рублях</th>
                <th>181 дн.</th>
                <th>367 дн.</th>
                <th>731 дн.</th>
                <th>1095 дн.</th>
            </tr>
            <tr>
                <td>от 100000</td>
                <td>13,7%</td>
                <td>13,8%</td>
                <td>15%</td>
                <td>16%</td>
            </tr>
        </table>
        """
        soup = BeautifulSoup(html, 'html.parser')
        field_36 = {'name': '36 месяцев', 'selector': 'table', 'extract': 'table_match',
                    'headers': ['1095 дн', '36 мес', '3 года']}
        res = parse_table_match(soup, field_36)
        assert res.get('rate') == '16%'
        assert '1095' in res.get('duration')

    def test_bbr_bank_49m_table_extraction(self):
        """ББР Банк: нестандартные сроки 37 мес. и 49 мес."""
        html = """
        <table class="b-table">
            <tr>
                <th>Сумма, в рублях</th>
                <th>24 мес.</th>
                <th>31 мес.</th>
                <th>37 мес.</th>
                <th>49 мес.</th>
            </tr>
            <tr>
                <td>от 100000</td>
                <td>10,8%</td>
                <td>10,6%</td>
                <td>10,4%</td>
                <td>7,9%</td>
            </tr>
        </table>
        """
        soup = BeautifulSoup(html, 'html.parser')
        field_36 = {'name': '36 месяцев', 'selector': 'table', 'extract': 'table_match',
                    'headers': ['36 мес', '37 мес', '3 года']}
        field_48 = {'name': '48 месяцев', 'selector': 'table', 'extract': 'table_match',
                    'headers': ['48 мес', '49 мес', '4 года']}
        
        res36 = parse_table_match(soup, field_36)
        res48 = parse_table_match(soup, field_48)
        
        assert res36.get('rate') == '10,4%'
        assert '37' in res36.get('duration')
        
        assert res48.get('rate') == '7,9%'
        assert '49' in res48.get('duration')

    def test_alpha_bank_year_words_table(self):
        """Альфа-Банк: сроки словами '1 год', '2 года', '3 года'."""
        html = """
        <table>
            <tr>
                <th>Сумма</th>
                <th>1 год</th>
                <th>2 года</th>
                <th>3 года</th>
            </tr>
            <tr>
                <td>от 10000</td>
                <td>12,5%</td>
                <td>12,5%</td>
                <td>13,0%</td>
            </tr>
        </table>
        """
        soup = BeautifulSoup(html, 'html.parser')
        field_36 = {'name': '36 месяцев', 'selector': 'table', 'extract': 'table_match',
                    'headers': ['36 мес', '3 года']}
        res = parse_table_match(soup, field_36)
        assert res.get('rate') == '13,0%'


# ════════════════════════════════════════════════════════════════
# 5. ТЕСТЫ ВАЛИДАЦИИ ДАННЫХ (DataValidator)
# ════════════════════════════════════════════════════════════════
class TestDataValidatorLogic:
    """Тестирование валидации L1, L2, L3."""

    def test_l1_missing_bank_or_vklad(self):
        val = DataValidator()
        ok, reason = val.validate_l1_structure({"Банк": "", "Вклад": "Вклад 1"})
        assert not ok
        assert "Банк" in reason

        ok, reason = val.validate_l1_structure({"Банк": "Сбер", "Вклад": ""})
        assert not ok
        assert "Вклад" in reason

        ok, reason = val.validate_l1_structure({"Банк": "Сбер", "Вклад": "Вклад 1"})
        assert ok

    def test_l2_bessrochno_rejected_for_deposits_allowed_for_savings(self):
        val = DataValidator()
        # Для вкладов бессрочно отклоняется
        ok, reason, _ = val.validate_l2_format({"Срок": "бессрочно"}, period_label="36 месяцев")
        assert not ok
        assert "Бессрочный" in reason

        # Для накопительных счетов бессрочно допустимо
        ok, reason, _ = val.validate_l2_format({"Срок": "бессрочно"}, period_label="Накопительные счета")
        assert ok

    def test_l3_deduplication(self):
        val = DataValidator()
        rec = {"Банк": "ВТБ", "Вклад": "Ключевой", "Срок": "36 месяцев"}
        ok1, _ = val.validate_l3_logic(rec)
        ok2, reason = val.validate_l3_logic(rec)
        assert ok1 is True
        assert ok2 is False
        assert "Дубликат" in reason


# ════════════════════════════════════════════════════════════════
# 6. ТЕСТЫ СОХРАНЕНИЯ В EXCEL И СТРУКТУРЫ РЕЗУЛЬТАТА
# ════════════════════════════════════════════════════════════════
class TestExcelStructureAndExport:
    """Проверяет сохранение всех листов в единый Excel-файл."""

    def test_single_file_contains_all_sheets_including_savings(self, tmp_path):
        cfg = load_config()
        
        # Подготавливаем тестовые записи
        mock_data = [
            {"Банк": "СберБанк", "Вклад": "Вклад 3 мес", "Ставка, % годовых": "19%", "Срок": "3 мес.", "Ссылка": "http://test/1", "_source_period": "3 месяца"},
            {"Банк": "ВТБ", "Вклад": "Вклад 6 мес", "Ставка, % годовых": "14%", "Срок": "6 мес.", "Ссылка": "http://test/2", "_source_period": "6 месяцев"},
            {"Банк": "Газпромбанк", "Вклад": "Вклад 12 мес", "Ставка, % годовых": "13.8%", "Срок": "1 год", "Ссылка": "http://test/3", "_source_period": "12 месяцев"},
            {"Банк": "ПСБ", "Вклад": "Вклад 24 мес", "Ставка, % годовых": "12.5%", "Срок": "2 года", "Ссылка": "http://test/4", "_source_period": "24 месяца"},
            {"Банк": "Газпромбанк", "Вклад": "Вклад Ключевой момент", "Ставка, % годовых": "16%", "Срок": "1095 дн.", "Ссылка": "http://test/5", "_source_period": "36 месяцев"},
            {"Банк": "ББР Банк", "Вклад": "Вклад Яркая звезда", "Ставка, % годовых": "7.9%", "Срок": "49 мес.", "Ссылка": "http://test/6", "_source_period": "48 месяцев"},
            {"Банк": "УБРиР", "Вклад": "Накопительный счёт Ежедневный доход", "Ставка, % годовых": "14.25%", "Срок": "бессрочно", "Ссылка": "http://test/7", "_source_period": "Накопительные счета"},
        ]
        
        excel_path = save_to_excel(mock_data, cfg)
        assert excel_path is not None
        assert os.path.exists(excel_path)
        
        # Проверяем листы
        with pd.ExcelFile(excel_path) as xls:
            sheet_names = xls.sheet_names
            # Проверяем, что накопительные счета находятся именно на своем листе
            df_sav = pd.read_excel(xls, sheet_name="Накопительные счета")
            assert len(df_sav) >= 1
            assert "Накопительный счёт" in str(df_sav["Вклад"].iloc[0])
            
            # Проверяем, что 36 и 48 месяцев содержат соответствующие записи
            df_36 = pd.read_excel(xls, sheet_name="36 месяцев")
            assert len(df_36) >= 1
            assert df_36["Ставка, % годовых"].iloc[0] == "16%"
            
            df_48 = pd.read_excel(xls, sheet_name="48 месяцев")
            assert len(df_48) >= 1
            assert df_48["Ставка, % годовых"].iloc[0] == "7.9%"
        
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
            assert exp in sheet_names, f"Ожидаемый лист '{exp}' не найден в {sheet_names}"
        
        # Удаляем временный тестовый файл
        if os.path.exists(excel_path):
            os.remove(excel_path)
