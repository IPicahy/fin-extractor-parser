"""
Тесты на полноту данных (data completeness tests).

Проверяют, что спарсенные данные депозитов содержат все обязательные поля,
не имеют критических пропусков и соответствуют ожидаемой структуре.

Запуск:
    pytest tests/test_data_completeness.py -v
    pytest tests/test_data_completeness.py -v --xlsx result/parsed_deposits_XXXX.xlsx
"""

import os
import sys
import re
import glob
import pytest
import pandas as pd

# Добавляем корень проекта в путь
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.utils.config import load_config

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def xlsx_path(request):
    """Возвращает путь к последнему (или указанному) xlsx-файлу."""
    custom = request.config.getoption("--xlsx")
    if custom:
        assert os.path.exists(custom), f"Файл не найден: {custom}"
        return custom

    files = sorted(glob.glob("result/parsed_deposits_*.xlsx"))
    assert files, "Нет результирующих xlsx-файлов в папке result/"
    return files[-1]  # последний по дате


@pytest.fixture(scope="session")
def config():
    """Загружает config/parser_config.json."""
    cfg = load_config()
    assert cfg, "Конфигурация config/parser_config.json не загружена"
    return cfg


@pytest.fixture(scope="session")
def site_config(config):
    """Возвращает конфигурацию первого сайта."""
    sites = config.get("sites", [])
    assert sites, "Нет сайтов в конфигурации"
    return sites[0]


@pytest.fixture(scope="session")
def expected_columns(site_config):
    """Список обязательных колонок из конфигурации."""
    return site_config.get("excel_output", {}).get("base_columns", [])


@pytest.fixture(scope="session")
def expected_sheets(site_config):
    """Список ожидаемых листов (периодов)."""
    return site_config.get("excel_output", {}).get("sheets", [])


@pytest.fixture(scope="session")
def all_sheets_data(xlsx_path):
    """Загружает все листы из xlsx-файла в dict[sheet_name -> DataFrame]."""
    return pd.read_excel(xlsx_path, sheet_name=None)


# ---------------------------------------------------------------------------
# 1. Структурные тесты — наличие листов и колонок
# ---------------------------------------------------------------------------

class TestStructure:
    """Тесты на структурную полноту файла."""

    def test_xlsx_file_exists(self, xlsx_path):
        """Проверяет, что файл результата существует и не пуст."""
        assert os.path.exists(xlsx_path), f"Файл {xlsx_path} не найден"
        assert os.path.getsize(xlsx_path) > 0, f"Файл {xlsx_path} пуст"

    def test_all_expected_sheets_present(self, all_sheets_data, expected_sheets):
        """Все ожидаемые листы (3/6/12/24 мес) присутствуют в файле."""
        actual_sheets = set(all_sheets_data.keys())
        for sheet in expected_sheets:
            assert sheet in actual_sheets, (
                f"Лист '{sheet}' отсутствует. Имеющиеся: {actual_sheets}"
            )

    def test_no_extra_sheets(self, all_sheets_data, expected_sheets):
        """Нет неожиданных листов в файле."""
        actual = set(all_sheets_data.keys())
        expected = set(expected_sheets)
        extra = actual - expected
        assert not extra, f"Лишние листы: {extra}"

    def test_base_columns_present(self, all_sheets_data, expected_columns, expected_sheets):
        """Каждый лист содержит все обязательные колонки."""
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is None or "Message" in df.columns:
                continue  # пустой лист-заглушка
            actual_cols = set(df.columns)
            # Для накопительных счетов эффективная ставка не рассчитывается (бессрочные счета)
            cols_to_check = [c for c in expected_columns if not (sheet_name == "Накопительные счета" and c == "Эфф. ставка")]
            for col in cols_to_check:
                assert col in actual_cols, (
                    f"Лист '{sheet_name}': отсутствует колонка '{col}'. "
                    f"Имеющиеся: {sorted(actual_cols)}"
                )

    def test_period_column_present(self, all_sheets_data, expected_sheets):
        """Каждый лист содержит ставку (в 'Ставка, % годовых' или колонке периода)."""
        for sheet_name in expected_sheets:
            if sheet_name in ["Спорные", "Накопительные счета"]:
                continue
            df = all_sheets_data.get(sheet_name)
            if df is None or "Message" in df.columns:
                continue
            assert sheet_name in df.columns or "Ставка, % годовых" in df.columns, (
                f"Лист '{sheet_name}': нет колонки ставки"
            )


# ---------------------------------------------------------------------------
# 2. Тесты на полноту данных — отсутствие пропусков
# ---------------------------------------------------------------------------

class TestDataCompleteness:
    """Тесты, что критические поля заполнены."""

    # Поля, которые ОБЯЗАНЫ быть заполнены в каждой строке
    REQUIRED_FIELDS = ["Банк", "Вклад", "Ставка, % годовых", "Ссылка"]

    def _get_valid_dataframes(self, all_sheets_data, expected_sheets):
        """Возвращает только реальные (не пустые) листы."""
        result = []
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Message" not in df.columns and not df.empty:
                result.append((sheet_name, df))
        return result

    def test_required_fields_not_empty(self, all_sheets_data, expected_sheets):
        """Обязательные поля (Банк, Вклад, Ставка, Ссылка) заполнены во всех строках."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            for field in self.REQUIRED_FIELDS:
                if field not in df.columns:
                    continue
                empty_mask = df[field].isna() | (df[field].astype(str).str.strip() == "")
                empty_count = empty_mask.sum()
                assert empty_count == 0, (
                    f"Лист '{sheet_name}', поле '{field}': "
                    f"{empty_count} пустых значений из {len(df)} строк"
                )

    def test_bank_field_completeness(self, all_sheets_data, expected_sheets):
        """Поле 'Банк' заполнено на 100% на всех листах."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Банк" not in df.columns:
                continue
            filled = df["Банк"].notna().sum()
            total = len(df)
            pct = filled / total * 100 if total > 0 else 0
            assert pct == 100, (
                f"Лист '{sheet_name}': 'Банк' заполнен на {pct:.1f}% ({filled}/{total})"
            )

    def test_deposit_name_completeness(self, all_sheets_data, expected_sheets):
        """Поле 'Вклад' заполнено на 100% на всех листах."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Вклад" not in df.columns:
                continue
            filled = df["Вклад"].notna().sum()
            total = len(df)
            pct = filled / total * 100 if total > 0 else 0
            assert pct == 100, (
                f"Лист '{sheet_name}': 'Вклад' заполнен на {pct:.1f}% ({filled}/{total})"
            )

    def test_rate_field_completeness(self, all_sheets_data, expected_sheets):
        """Поле 'Ставка, % годовых' заполнено на 100%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            col = "Ставка, % годовых"
            if col not in df.columns:
                continue
            filled = df[col].notna().sum()
            total = len(df)
            pct = filled / total * 100 if total > 0 else 0
            assert pct == 100, (
                f"Лист '{sheet_name}': '{col}' заполнен на {pct:.1f}% ({filled}/{total})"
            )

    def test_period_rate_completeness_above_threshold(self, all_sheets_data, expected_sheets):
        """Колонка с периодной ставкой (3 мес, 6 мес…) заполнена хотя бы на 80%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if sheet_name not in df.columns:
                continue
            filled = df[sheet_name].notna() & (df[sheet_name].astype(str).str.strip() != "")
            fill_rate = filled.sum() / len(df) * 100 if len(df) > 0 else 0
            assert fill_rate >= 80, (
                f"Лист '{sheet_name}': колонка периода заполнена только на {fill_rate:.1f}% "
                f"(порог: 80%)"
            )

    def test_link_field_completeness(self, all_sheets_data, expected_sheets):
        """Поле 'Ссылка' заполнено на 100%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Ссылка" not in df.columns:
                continue
            filled = df["Ссылка"].notna().sum()
            total = len(df)
            pct = filled / total * 100 if total > 0 else 0
            assert pct == 100, (
                f"Лист '{sheet_name}': 'Ссылка' заполнен на {pct:.1f}% ({filled}/{total})"
            )

    def test_sum_field_completeness_above_threshold(self, all_sheets_data, expected_sheets):
        """Поле 'Сумма' заполнено хотя бы на 90%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Сумма" not in df.columns:
                continue
            filled = df["Сумма"].notna() & (df["Сумма"].astype(str).str.strip() != "")
            fill_rate = filled.sum() / len(df) * 100 if len(df) > 0 else 0
            assert fill_rate >= 90, (
                f"Лист '{sheet_name}': 'Сумма' заполнен на {fill_rate:.1f}% (порог: 90%)"
            )

    def test_term_field_completeness_above_threshold(self, all_sheets_data, expected_sheets):
        """Поле 'Срок' заполнено хотя бы на 90%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Срок" not in df.columns:
                continue
            filled = df["Срок"].notna() & (df["Срок"].astype(str).str.strip() != "")
            fill_rate = filled.sum() / len(df) * 100 if len(df) > 0 else 0
            assert fill_rate >= 90, (
                f"Лист '{sheet_name}': 'Срок' заполнен на {fill_rate:.1f}% (порог: 90%)"
            )

    def test_interest_payment_completeness_above_threshold(self, all_sheets_data, expected_sheets):
        """Поле 'Начисление %' заполнено хотя бы на 80%."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            col = "Начисление %"
            if col not in df.columns:
                continue
            filled = df[col].notna() & (df[col].astype(str).str.strip() != "")
            fill_rate = filled.sum() / len(df) * 100 if len(df) > 0 else 0
            assert fill_rate >= 80, (
                f"Лист '{sheet_name}': '{col}' заполнен на {fill_rate:.1f}% (порог: 80%)"
            )


# ---------------------------------------------------------------------------
# 3. Тесты на валидность данных
# ---------------------------------------------------------------------------

class TestDataValidity:
    """Тесты, что данные имеют корректный формат."""

    def _get_valid_dataframes(self, all_sheets_data, expected_sheets):
        result = []
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Message" not in df.columns and not df.empty:
                result.append((sheet_name, df))
        return result

    def test_links_are_valid_urls(self, all_sheets_data, expected_sheets):
        """Все ссылки — валидные HTTP(S) URL."""
        url_pattern = re.compile(r'^https?://.+')
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Ссылка" not in df.columns:
                continue
            invalid = []
            for idx, val in df["Ссылка"].items():
                if pd.notna(val) and not url_pattern.match(str(val).strip()):
                    invalid.append((idx, val))
            assert not invalid, (
                f"Лист '{sheet_name}': {len(invalid)} невалидных URL. "
                f"Примеры: {invalid[:5]}"
            )

    def test_rates_contain_numbers(self, all_sheets_data, expected_sheets):
        """Ставки содержат числовые значения (цифры)."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            col = "Ставка, % годовых"
            if col not in df.columns:
                continue
            invalid = []
            for idx, val in df[col].items():
                if pd.notna(val):
                    val_str = str(val).strip()
                    if val_str and not re.search(r'\d', val_str):
                        invalid.append((idx, val_str))
            assert not invalid, (
                f"Лист '{sheet_name}': {len(invalid)} ставок без чисел. "
                f"Примеры: {invalid[:5]}"
            )

    def test_period_rates_contain_numbers(self, all_sheets_data, expected_sheets):
        """Ставки по периодам (3 мес, 6 мес…) содержат числа."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if sheet_name not in df.columns:
                continue
            invalid = []
            for idx, val in df[sheet_name].items():
                if pd.notna(val):
                    val_str = str(val).strip()
                    if val_str and val_str != '-' and not re.search(r'\d', val_str):
                        invalid.append((idx, val_str))
            assert not invalid, (
                f"Лист '{sheet_name}': {len(invalid)} периодных ставок без чисел. "
                f"Примеры: {invalid[:5]}"
            )

    def test_no_completely_empty_rows(self, all_sheets_data, expected_sheets):
        """Нет полностью пустых строк."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            empty_rows = df.isna().all(axis=1) | (df.astype(str).map(lambda x: str(x).strip()) == "").all(axis=1)
            assert empty_rows.sum() == 0, (
                f"Лист '{sheet_name}': {empty_rows.sum()} полностью пустых строк"
            )

    def test_bank_names_not_suspicious(self, all_sheets_data, expected_sheets):
        """Названия банков не содержат мусорных данных (HTML-теги, числа вместо текста)."""
        html_tag_re = re.compile(r'<[^>]+>')
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Банк" not in df.columns:
                continue
            suspicious = []
            for idx, val in df["Банк"].items():
                if pd.notna(val):
                    val_str = str(val).strip()
                    if html_tag_re.search(val_str):
                        suspicious.append((idx, val_str[:50]))
                    elif val_str.isdigit():
                        suspicious.append((idx, val_str))
            assert not suspicious, (
                f"Лист '{sheet_name}': {len(suspicious)} подозрительных названий банков. "
                f"Примеры: {suspicious[:5]}"
            )

    def test_links_belong_to_expected_domain(self, all_sheets_data, expected_sheets, site_config):
        """Все ссылки ведут на ожидаемый домен (из конфигурации)."""
        expected_domain = site_config.get("domain", "")
        if not expected_domain:
            pytest.skip("Домен не указан в конфигурации")

        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Ссылка" not in df.columns:
                continue
            wrong_domain = []
            for idx, val in df["Ссылка"].items():
                if pd.notna(val):
                    val_str = str(val).strip()
                    if val_str and expected_domain not in val_str:
                        wrong_domain.append((idx, val_str[:80]))
            assert not wrong_domain, (
                f"Лист '{sheet_name}': {len(wrong_domain)} ссылок не на {expected_domain}. "
                f"Примеры: {wrong_domain[:5]}"
            )


# ---------------------------------------------------------------------------
# 4. Тесты на объём данных — количество записей
# ---------------------------------------------------------------------------

class TestDataVolume:
    """Тесты, что данных достаточно (не пропущен целый пласт)."""

    # Минимальное разумное количество вкладов на листе
    MIN_ROWS_PER_SHEET = 5

    def _get_valid_dataframes(self, all_sheets_data, expected_sheets):
        result = []
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Message" not in df.columns:
                result.append((sheet_name, df))
        return result

    def test_minimum_rows_per_sheet(self, all_sheets_data, expected_sheets):
        """Каждый лист содержит минимальное количество записей."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            row_count = len(df)
            assert row_count >= self.MIN_ROWS_PER_SHEET, (
                f"Лист '{sheet_name}': только {row_count} записей "
                f"(минимум: {self.MIN_ROWS_PER_SHEET})"
            )

    def test_total_records_above_minimum(self, all_sheets_data, expected_sheets):
        """Общее количество записей во всех листах >= 50."""
        total = sum(
            len(df) for _, df in (
                (s, all_sheets_data.get(s))
                for s in expected_sheets
            )
            if df is not None and "Message" not in df.columns
        )
        assert total >= 50, (
            f"Всего записей: {total} (ожидается >= 50)"
        )

    def test_no_empty_sheets(self, all_sheets_data, expected_sheets):
        """Ни один лист с депозитами и накопительными счетами не является пустой заглушкой."""
        for sheet_name in expected_sheets:
            if sheet_name == "Спорные":
                continue  # 'Спорные' может быть пустым при отсутствии ошибок классификации
            df = all_sheets_data.get(sheet_name)
            assert df is not None, f"Лист '{sheet_name}' отсутствует"
            is_stub = "Message" in df.columns and len(df) <= 1
            assert not is_stub, (
                f"Лист '{sheet_name}' — пустая заглушка"
            )

    def test_unique_banks_count(self, all_sheets_data, expected_sheets):
        """Присутствует разумное количество уникальных банков (>= 3)."""
        all_banks = set()
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Банк" in df.columns:
                banks = df["Банк"].dropna().unique()
                all_banks.update(banks)
        assert len(all_banks) >= 3, (
            f"Найдено всего {len(all_banks)} уникальных банков (ожидается >= 3)"
        )

    def test_unique_deposits_per_sheet(self, all_sheets_data, expected_sheets):
        """Каждый лист содержит хотя бы 3 уникальных вклада."""
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is None or "Вклад" not in df.columns or "Message" in df.columns:
                continue
            unique_deposits = df["Вклад"].dropna().nunique()
            assert unique_deposits >= 3, (
                f"Лист '{sheet_name}': только {unique_deposits} уникальных вкладов "
                f"(ожидается >= 3)"
            )


# ---------------------------------------------------------------------------
# 5. Тесты на дубликаты
# ---------------------------------------------------------------------------

class TestDuplicates:
    """Тесты на отсутствие полных дубликатов."""

    def _get_valid_dataframes(self, all_sheets_data, expected_sheets):
        result = []
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Message" not in df.columns and not df.empty:
                result.append((sheet_name, df))
        return result

    def test_full_duplicate_rows_within_threshold(self, all_sheets_data, expected_sheets):
        """Полных дубликатов не более 90% (записи могут повторяться из-за пагинации)."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            dup_count = df.duplicated().sum()
            dup_pct = dup_count / len(df) * 100 if len(df) > 0 else 0
            assert dup_pct <= 90, (
                f"Лист '{sheet_name}': {dup_count} полных дубликатов "
                f"({dup_pct:.1f}%, порог: 90%)"
            )

    def test_duplicate_bank_deposit_pairs_within_threshold(self, all_sheets_data, expected_sheets):
        """Дубликатов по паре (Банк, Вклад) не более 95% (из-за пагинации и нескольких условий)."""
        for sheet_name, df in self._get_valid_dataframes(all_sheets_data, expected_sheets):
            if "Банк" not in df.columns or "Вклад" not in df.columns:
                continue
            dup_count = df.duplicated(subset=["Банк", "Вклад"]).sum()
            dup_pct = dup_count / len(df) * 100 if len(df) > 0 else 0
            assert dup_pct <= 95, (
                f"Лист '{sheet_name}': {dup_count} дубликатов пар (Банк, Вклад) "
                f"({dup_pct:.1f}%, порог: 95%)"
            )


# ---------------------------------------------------------------------------
# 6. Тесты на согласованность между листами
# ---------------------------------------------------------------------------

class TestCrossSheetConsistency:
    """Тесты на согласованность данных между периодами."""

    def _get_valid_dataframes(self, all_sheets_data, expected_sheets):
        result = []
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is not None and "Message" not in df.columns and not df.empty:
                result.append((sheet_name, df))
        return result

    def test_columns_consistent_across_sheets(self, all_sheets_data, expected_sheets):
        """Базовые колонки одинаковы на листах вкладов (без накопительных счетов и спорных)."""
        deposit_sheets = [s for s in expected_sheets if s not in ["Спорные", "Накопительные счета"]]
        valid = self._get_valid_dataframes(all_sheets_data, deposit_sheets)
        if len(valid) < 2:
            pytest.skip("Меньше 2 валидных листов вкладов")

        # Берём общие колонки (исключая колонку периода, которая уникальна)
        base_cols_sets = []
        for sheet_name, df in valid:
            cols = set(df.columns) - set(expected_sheets)
            base_cols_sets.append((sheet_name, cols))

        reference_name, reference_cols = base_cols_sets[0]
        for sheet_name, cols in base_cols_sets[1:]:
            missing = reference_cols - cols
            extra = cols - reference_cols
            assert not missing and not extra, (
                f"Несоответствие колонок между '{reference_name}' и '{sheet_name}': "
                f"отсутствуют={missing}, лишние={extra}"
            )

    def test_same_banks_overlap_between_periods(self, all_sheets_data, expected_sheets):
        """Между периодами есть пересечение по банкам (хотя бы 2 общих)."""
        valid = self._get_valid_dataframes(all_sheets_data, expected_sheets)
        if len(valid) < 2:
            pytest.skip("Меньше 2 валидных листов")

        bank_sets = []
        for sheet_name, df in valid:
            if "Банк" in df.columns:
                banks = set(df["Банк"].dropna().unique())
                bank_sets.append((sheet_name, banks))

        for i in range(len(bank_sets)):
            for j in range(i + 1, len(bank_sets)):
                name_i, banks_i = bank_sets[i]
                name_j, banks_j = bank_sets[j]
                overlap = banks_i & banks_j
                assert len(overlap) >= 2, (
                    f"Между '{name_i}' и '{name_j}' только {len(overlap)} общих банков "
                    f"(ожидается >= 2). Общие: {overlap}"
                )


# ---------------------------------------------------------------------------
# 7. Сводный отчёт о полноте (не фейлит — выводит статистику)
# ---------------------------------------------------------------------------

class TestCompletenessReport:
    """Генерация сводного отчёта о полноте данных (информационный, не фейлит)."""

    def test_print_completeness_summary(self, all_sheets_data, expected_sheets, xlsx_path, capsys):
        """Печатает сводку по полноте данных."""
        print(f"\n{'=' * 70}")
        print(f"OTCHET O POLNOTE DANNYH: {os.path.basename(xlsx_path)}")
        print(f"{'=' * 70}")

        total_rows = 0
        for sheet_name in expected_sheets:
            df = all_sheets_data.get(sheet_name)
            if df is None or "Message" in df.columns:
                print(f"\n[SHEET] {sheet_name}: PUSTO (zaglushka)")
                continue

            row_count = len(df)
            total_rows += row_count
            print(f"\n[SHEET] {sheet_name}: {row_count} zapisej")
            print(f"   {'Pole':<25} {'Zapolneno':>10} {'%':>8}")
            print(f"   {'-' * 45}")

            for col in df.columns:
                if col.startswith("_"):
                    continue
                filled = (df[col].notna() & (df[col].astype(str).str.strip() != "")).sum()
                pct = filled / row_count * 100 if row_count > 0 else 0
                marker = "[OK]" if pct >= 95 else ("[!!]" if pct >= 80 else "[XX]")
                print(f"   {marker} {col:<23} {filled:>6}/{row_count:<4} {pct:>6.1f}%")

        print(f"\n{'=' * 70}")
        print(f"ITOGO: {total_rows} zapisej na {len(expected_sheets)} listah")
        print(f"{'=' * 70}")
