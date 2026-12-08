"""
Conftest для тестов — регистрирует опцию --xlsx для выбора файла результата.
"""

import os
import sys
import glob
import pytest

# Добавляем корень проекта в путь
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


def pytest_addoption(parser):
    """Позволяет указать конкретный xlsx-файл через --xlsx."""
    parser.addoption(
        "--xlsx", action="store", default=None,
        help="Путь к конкретному xlsx-файлу для тестирования"
    )
