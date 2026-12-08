# FinExtractor — Парсер и аналитика банковских вкладов

Инструмент автоматизированного сбора, валидации и аналитики процентных ставок по вкладам и накопительным счетам (ETL + Desktop GUI на PySide6 + экспорт в Excel + SMTP-рассылка).

## Стек технологий

- **Язык:** Python 3.10+
- **Сбор данных:** Playwright (обход AJAX-пагинации), Requests (`Session` + пул соединений), BeautifulSoup4, `ThreadPoolExecutor`
- **Обработка и экспорт:** Pandas, OpenPyXL
- **Desktop GUI и графики:** PySide6, QtCharts (тёмная/светлая темы QSS)
- **Тестирование:** pytest

## Структура проекта

```text
Parser/
├── main.py                  # Точка входа (GUI и --no-gui CLI)
├── requirements.txt         # Зависимости проекта
├── config/
│   ├── parser_config.json   # Конфигурация селекторов, периодов и Excel-выгрузки
│   └── email_config.example.json  # Шаблон настроек SMTP-рассылки
├── src/
│   ├── parser/              # Ядро парсера, DataValidator (L1-L3), экспорт Excel
│   ├── ui/                  # Интерфейс PySide6, фоновый QThread-воркер, модели
│   └── utils/               # Конфигурация и SMTP-рассылка
├── static/
│   └── qss/                 # Темы оформления (dark_theme.qss, light_theme.qss)
├── tests/                   # Автотесты pytest
└── tools/                   # Вспомогательные CLI-утилиты проверки и диагностики
```

## Быстрый старт

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

### Настройка SMTP (опционально)
Скопируйте `config/email_config.example.json` в `config/email_config.json` и укажите ваши параметры (файл `config/email_config.json` исключён из Git).

### Запуск
- **Графический интерфейс:**
  ```bash
  python main.py
  ```
- **Консольный режим (CLI):**
  ```bash
  python main.py --no-gui
  ```
- **Запуск тестов:**
  ```bash
  pytest tests/test_data_suite.py -v
  ```
