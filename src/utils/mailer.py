import json
import smtplib
import os
from email.message import EmailMessage

DEFAULT_EMAIL_CONFIG_PATH = os.path.join("config", "email_config.json")


def load_email_config(path=DEFAULT_EMAIL_CONFIG_PATH):
    if not os.path.exists(path):
        if path == DEFAULT_EMAIL_CONFIG_PATH and os.path.exists("email_config.json"):
            path = "email_config.json"
        else:
            return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)

def send_results_email(excel_path):
    config = load_email_config()
    
    if not config or not config.get("enabled", False):
        return False, "Отправка на почту отключена в настройках."
        
    sender = config.get("sender_email")
    password = config.get("sender_password")
    recipients = config.get("recipients", [])
    
    if not sender or not password or password in ("ВАШ_ПАРОЛЬ_ПРИЛОЖЕНИЯ", "YOUR_APP_PASSWORD"):
        return False, "Не настроены логин или пароль для почты в config/email_config.json."
        
    if not recipients:
        return False, "Не указаны получатели (recipients) в config/email_config.json."
        
    if not os.path.exists(excel_path):
        return False, f"Файл {excel_path} не найден."

    try:
        msg = EmailMessage()
        msg['Subject'] = 'Результаты парсинга вкладов (Bankinform)'
        msg['From'] = sender
        msg['To'] = ", ".join(recipients)
        
        filename = os.path.basename(excel_path)
        msg.set_content(f"Здравствуйте!\n\nПарсинг вкладов успешно завершен.\nВо вложении находится актуальный отчет: {filename}.")
        
        with open(excel_path, 'rb') as f:
            file_data = f.read()
            msg.add_attachment(file_data, maintype='application', subtype='vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename=filename)

        port = config.get("smtp_port", 465)
        server_str = config.get("smtp_server", "smtp.gmail.com")
        
        if port == 465:
            import ssl
            context = ssl.create_default_context()
            server = smtplib.SMTP_SSL(server_str, port, context=context)
        else:
            server = smtplib.SMTP(server_str, port)
            server.starttls()
            
        server.login(sender, password)
        server.send_message(msg)
        server.quit()
        
        return True, "Письмо успешно отправлено!"
    except Exception as e:
        return False, f"Ошибка при отправке письма: {str(e)}"
