"""Unit tests for BunbunGo's native emoji catalogue and search."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "files"))

from bunbungo_emoji import (  # noqa: E402
    ALL_EMOJIS,
    CATEGORY_BY_NAME,
    GROUPS,
    emoji_name,
    search_emojis,
)


class EmojiCatalogueTestCase(unittest.TestCase):
    def test_catalogue_structure(self):
        self.assertGreaterEqual(len(GROUPS), 8)
        self.assertGreater(len(ALL_EMOJIS), 350)
        names = [name for name, _glyph, _entries in GROUPS]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("Smileys", names)
        self.assertIn("Flags", names)
        for name, glyph, entries in GROUPS:
            self.assertTrue(glyph)
            self.assertTrue(entries)
            self.assertIs(CATEGORY_BY_NAME[name][0], glyph)
            self.assertEqual(len(CATEGORY_BY_NAME[name][1]), len(entries))

    def test_emojis_are_unique(self):
        seen = set()
        for emoji, _kw, _cat in ALL_EMOJIS:
            self.assertNotIn(emoji, seen, emoji)
            self.assertTrue(emoji)
            seen.add(emoji)

    def test_english_search(self):
        hits = [e for e, _kw, _cat in search_emojis("heart")]
        self.assertIn("❤️", hits)
        self.assertIn("💔", hits)
        dog = [e for e, _kw, _cat in search_emojis("dog puppy")]
        self.assertEqual(dog, ["🐶"])
        self.assertTrue(all("dog" in kw and "puppy" in kw for _e, kw, _c in search_emojis("dog puppy")))
        self.assertTrue(search_emojis("zzzzz-no-such-emoji") == [])

    def test_persian_search(self):
        laughs = [e for e, _kw, _cat in search_emojis("خنده")]
        self.assertIn("😀", laughs)
        self.assertIn("😂", laughs)
        cats = [e for e, _kw, _cat in search_emojis("گربه")]
        self.assertIn("🐱", cats)
        hearts = [e for e, _kw, _cat in search_emojis("قلب")]
        self.assertIn("❤️", hearts)
        iran = [e for e, _kw, _cat in search_emojis("ایران")]
        self.assertIn("🇮🇷", iran)

    def test_empty_query_returns_everything(self):
        self.assertEqual(len(search_emojis("")), len(ALL_EMOJIS))
        self.assertEqual(len(search_emojis("   ")), len(ALL_EMOJIS))

    def test_emoji_name(self):
        self.assertEqual(emoji_name("🐶"), "dog")
        self.assertEqual(emoji_name("❤️"), "red")
        self.assertEqual(emoji_name("not-an-emoji"), "not-an-emoji")


if __name__ == "__main__":
    unittest.main()
