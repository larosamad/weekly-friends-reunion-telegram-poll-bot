"""Shared, validated configuration. No Telegram credentials needed to load it."""
import json
from pathlib import Path

CONFIG_FILE = Path(__file__).with_name("bot_config.json")


def validate_config(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("La configurazione deve essere un oggetto JSON")
    options = data.get("OPTIONS")
    if not isinstance(options, list) or not 2 <= len(options) <= 10:
        raise ValueError("OPTIONS deve contenere da 2 a 10 opzioni")
    if any(not isinstance(o, str) or not o.strip() or len(o) > 100 for o in options):
        raise ValueError("Ogni opzione deve contenere da 1 a 100 caratteri")
    if len({o.strip() for o in options}) != len(options):
        raise ValueError("Le opzioni devono essere univoche")
    if data.get("EXCLUDED_OPTION") not in options:
        raise ValueError("EXCLUDED_OPTION deve corrispondere a una delle opzioni")
    votes = data.get("MIN_TIEBREAK_VOTES")
    if type(votes) is not int or votes < 1:
        raise ValueError("MIN_TIEBREAK_VOTES deve essere un intero positivo")
    for key, limit in [("FIRST_POLL_QUESTION", 300), ("TIEBREAK_QUESTION", 300), ("GROUP_NAME", 100)]:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{key} deve contenere da 1 a {limit} caratteri")
    return data


def load_config(path: Path = CONFIG_FILE) -> dict:
    with path.open(encoding="utf-8") as file:
        return validate_config(json.load(file))
