import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pandas as pd
from src.utils.mailer import send_results_email


def main():
    os.makedirs("result", exist_ok=True)
    df = pd.DataFrame([{"Тест": "Это тестовое сообщение из парсера"}])
    test_file = os.path.join("result", "test_email.xlsx")
    df.to_excel(test_file, index=False)

    success, msg = send_results_email(test_file)
    if success:
        print("УСПЕХ! Тестовое письмо отправлено.")
    else:
        print(f"ОШИБКА: {msg}")


if __name__ == "__main__":
    main()
