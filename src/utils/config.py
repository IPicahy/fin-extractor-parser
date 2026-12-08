import json
import os

DEFAULT_CONFIG_PATH = os.path.join("config", "parser_config.json")


def _resolve_config_path(path=None):
    if path and os.path.exists(path):
        return path
    if path == "parser_config.json" and os.path.exists(DEFAULT_CONFIG_PATH):
        return DEFAULT_CONFIG_PATH
    if not path:
        if os.path.exists(DEFAULT_CONFIG_PATH):
            return DEFAULT_CONFIG_PATH
        if os.path.exists("parser_config.json"):
            return "parser_config.json"
    return path or DEFAULT_CONFIG_PATH


def load_config(path=DEFAULT_CONFIG_PATH):
    resolved = _resolve_config_path(path)
    if not os.path.exists(resolved):
        return {}
    with open(resolved, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(config, path=DEFAULT_CONFIG_PATH):
    target = path or DEFAULT_CONFIG_PATH
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4, ensure_ascii=False)
