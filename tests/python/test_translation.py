"""Only local test doubles, no API or model downloads."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/python"))
from translation import build_dictionary, save_dictionary
from mv_mz.translate_safe_v3 import load_translation
from rgss.rgss_patch import load_dict


class Sample:
    def __init__(self, *lines):
        self.lines = lines

    def extract(self, game):
        return iter(self.lines)


class LocalProvider:
    def __init__(self, table):
        self.table = table
        self.calls = []

    def translate(self, texts, *, source, target):
        self.calls.append((texts, source, target))
        return self.table


class TranslationTests(unittest.TestCase):
    def test_roundtrip(self):
        originals = Sample("Continue", "", "Continue", "  ", r"\C[2]Shop\C[0]")
        mapping = {r"\C[2]Shop\C[0]": r"\C[2]商店\C[0]", "Continue": "继续"}
        provider = LocalProvider(mapping)
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / "测试.json"
            result = build_dictionary(Path(root), originals, provider, source="en", target="zh")
            self.assertEqual(provider.calls, [(("Continue", r"\C[2]Shop\C[0]"), "en", "zh")])
            self.assertEqual(list(result), ["Continue", r"\C[2]Shop\C[0]"])
            save_dictionary(result, dest)
            self.assertEqual(load_translation(dest), mapping)
            self.assertEqual(load_dict(dest), mapping)

    def test_empty_skips_provider(self):
        provider = LocalProvider({})
        self.assertEqual(build_dictionary(Path("."), Sample(" \n"), provider, source="ja", target="en"), {})
        self.assertFalse(provider.calls)

    def test_incomplete_or_unrequested_translations(self):
        for table in [{}, {"x": "a", "y": "b"}, {"x": " "}, {"x": None}]:
            with self.assertRaises(ValueError):
                build_dictionary(Path("."), Sample("x"), LocalProvider(table), source="en", target="ja")

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "old.json"
            path.write_bytes(b"old")
            with self.assertRaises(FileExistsError):
                save_dictionary({"x": "y"}, path)
            self.assertEqual(path.read_bytes(), b"old")
