import os
import pandas as pd
from datetime import datetime
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def _format_worksheet(worksheet, df, base_cols, sheets_info, custom_formulas, sheet_name):
    """Форматирование листа Excel: автоширина, заголовки, формулы."""
    for col_idx, col in enumerate(df.columns):
        # Safely get max length, ignoring NaNs
        str_col = df[col].dropna().map(str)
        col_max = str_col.map(len).max() if not str_col.empty else 0
        max_len = max(col_max, len(str(col))) + 2
        worksheet.column_dimensions[get_column_letter(col_idx + 1)].width = min(max_len, 50)
        
    # Оформление заголовка
    header_fill = PatternFill(start_color="10b981", end_color="10b981", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        
    # Применение формул
    if custom_formulas:
        for formula_data in custom_formulas:
            f_sheet = formula_data.get('sheet', '')
            f_cell = formula_data.get('cell', '')
            f_val = formula_data.get('value', '')
            
            if f_sheet == sheet_name or f_sheet == "Все":
                if f_cell and f_val:
                    try:
                        worksheet[f_cell] = f_val
                    except Exception as e:
                        print(f"Ошибка применения формулы {f_val} в {f_cell}: {e}")


def _prepare_sheet_df(raw_data, sheet_name, base_cols, sheets_info):
    """Подготовка DataFrame для одного листа: фильтрация, дедупликация, упорядочивание колонок."""
    sheet_data = []
    norm_sheet_name = sheet_name.strip().lower()
    
    if raw_data:
        for row in raw_data:
            source = str(row.get('_source_period', '')).strip().lower()
            if source == norm_sheet_name:
                row_copy = row.copy()
                sheet_data.append(row_copy)
    
    if not sheet_data:
        sheet_data = [{"Message": "Нет данных для этой вкладки"}]
        
    df = pd.DataFrame(sheet_data)
    
    # Убираем дубликаты по Банку и Вкладу, оставляя наиболее заполненную запись
    if 'Банк' in df.columns and 'Вклад' in df.columns:
        non_empty_counts = df.apply(
            lambda row: sum(
                1 for k, v in row.items()
                if not str(k).startswith('_') and pd.notna(v) and str(v).strip() != ''
            ),
            axis=1,
        )
        df = (
            df.assign(_orig_idx=range(len(df)), _non_empty=non_empty_counts)
            .sort_values(by=['_non_empty', '_orig_idx'], ascending=[False, True])
            .drop_duplicates(subset=['Банк', 'Вклад'], keep='first')
            .sort_values(by='_orig_idx', ascending=True)
            .drop(columns=['_orig_idx', '_non_empty'])
            .reset_index(drop=True)
        )
    
    # Переупорядочиваем колонки
    existing_cols = []
    for col in base_cols:
        if col in df.columns:
            existing_cols.append(col)
    for col in df.columns:
        if col not in existing_cols and not col.startswith('_'):
            if col not in sheets_info and not col.endswith('_duration'):
                existing_cols.append(col)
                
    df = df[existing_cols]
    return df


def save_to_excel(parsed_data, config, custom_formulas=None):
    if not parsed_data:
        print("Нет данных для сохранения.")
        return None
        
    os.makedirs('result', exist_ok=True)
    timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    filename = f"result/parsed_deposits_{timestamp}.xlsx"
    
    site_config = config.get("sites", [{}])[0]
    excel_output = site_config.get("excel_output", {})
    base_cols = excel_output.get("base_columns", [])
    sheets_info = excel_output.get("sheets", [])
    
    if not sheets_info:
        sheets_info = ["Данные"]
    
    # Гарантируем наличие вкладки "Накопительные счета", если она была в данных или настройках
    if "Накопительные счета" not in sheets_info:
        sheets_info.append("Накопительные счета")
    
    # Извлекаем сырые данные
    if isinstance(parsed_data, dict):
        raw_data = parsed_data.get(0, [])
    else:
        raw_data = parsed_data
    
    with pd.ExcelWriter(filename, engine='openpyxl') as writer:
        for sheet_name in sheets_info:
            df = _prepare_sheet_df(raw_data, sheet_name, base_cols, sheets_info)
            df.to_excel(writer, sheet_name=sheet_name, index=False)

            worksheet = writer.sheets[sheet_name]
            _format_worksheet(worksheet, df, base_cols, sheets_info, custom_formulas, sheet_name)
    
    print(f"[+] Все данные (включая лист 'Накопительные счета') успешно сохранены в один файл: {filename}")
    return filename
