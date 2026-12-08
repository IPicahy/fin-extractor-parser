import os
import sys
import glob


def main():
    if '--no-gui' in sys.argv:
        # Консольный режим (CLI)
        from src.parser.core import UniversalParser
        from src.parser.excel import save_to_excel
        from src.utils.config import load_config

        os.makedirs('result', exist_ok=True)

        # Удаляем старые отчёты
        for old_file in glob.glob('result/*.xlsx'):
            try:
                os.remove(old_file)
            except OSError:
                pass

        cfg = load_config()
        site_cfg = cfg.get('sites', [{}])[0]
        target_url = site_cfg.get('url') or 'https://bankinform.ru/services/deposits'

        parser = UniversalParser()
        parsed_data = parser.run(target_url)
        output_file = save_to_excel(parsed_data, cfg)
        if output_file:
            print(f"Готово: {output_file}")
    else:
        # GUI режим (по умолчанию)
        from src.ui.main_window import run_gui
        run_gui()


if __name__ == '__main__':
    main()
