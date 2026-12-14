import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from config import load_config, validate_config


class ConfigTests(unittest.TestCase):
    def test_load_defaults(self):
        config = load_config()
        self.assertEqual(config["MIN_TIEBREAK_VOTES"], 3)
        self.assertIn(config["EXCLUDED_OPTION"], config["OPTIONS"])

    def test_load_updated_file(self):
        config = {**load_config(), "GROUP_NAME": "Amici 🍿", "MIN_TIEBREAK_VOTES": 5}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "bot_config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            self.assertEqual(load_config(path), config)

    def test_reject_invalid_config(self):
        for patch in [
            {"OPTIONS": ["Solo una"]}, {"OPTIONS": ["Non posso", "Non posso"]},
            {"EXCLUDED_OPTION": "Assente"}, {"MIN_TIEBREAK_VOTES": True},
            {"MIN_TIEBREAK_VOTES": 0}, {"MIN_TIEBREAK_VOTES": 1.5},
            {"FIRST_POLL_QUESTION": " "},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate_config({**load_config(), **patch})


if __name__ == "__main__":
    unittest.main()
