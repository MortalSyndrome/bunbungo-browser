"""Unit tests for BunbunGo's native ad/tracker blocker."""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "files"))

from bunbungo_blocker import (  # noqa: E402
    Blocker,
    _abp_escape,
    _longest_needle,
    canonical_resource_type,
    host_matches_domain,
    host_variants,
    resource_type_name,
)
from bunbungo_store import Store  # noqa: E402


class HelperTestCase(unittest.TestCase):
    def test_host_helpers(self):
        self.assertEqual(host_variants("ads.a.example.com"), ("ads.a.example.com", "a.example.com", "example.com", "com"))
        self.assertEqual(host_variants("127.0.0.1"), ("127.0.0.1",))
        self.assertEqual(host_variants(""), ())
        self.assertTrue(host_matches_domain("cdn.example.com", "example.com"))
        self.assertTrue(host_matches_domain("example.com", "example.com"))
        self.assertFalse(host_matches_domain("notexample.com", "example.com"))
        self.assertFalse(host_matches_domain("", "example.com"))

    def test_resource_types(self):
        self.assertEqual(canonical_resource_type("ResourceTypeScript"), "script")
        self.assertEqual(canonical_resource_type("ResourceTypeSubFrame"), "sub_frame")
        self.assertEqual(canonical_resource_type("xmlhttprequest"), "xhr")
        self.assertEqual(canonical_resource_type("websocket"), "websocket")
        self.assertEqual(canonical_resource_type("bogus"), "other")
        self.assertEqual(canonical_resource_type("image"), "image")
        self.assertEqual(canonical_resource_type(None), "other")

        class RT:
            def __init__(self, name):
                self.name = name

        self.assertEqual(resource_type_name(RT("ResourceTypeImage")), "image")
        self.assertEqual(resource_type_name(RT("ResourceTypeMainFrame")), "main_frame")
        self.assertEqual(resource_type_name(RT("ResourceTypePing")), "ping")
        self.assertEqual(resource_type_name(RT("AnythingElse")), "other")

    def test_abp_escape_and_needle(self):
        self.assertEqual(_abp_escape("a*b^c"), r"a.*b(?:[^\w\-.%]|$)c")
        self.assertEqual(_longest_needle("/ads/banner-*.js"), "banner-")
        self.assertEqual(_longest_needle("ab*"), "")


class BlockerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bunbungo-blocker-", dir="/tmp")
        self.store = Store(os.path.join(self.tmp, "config"))
        self.blocker = Blocker(self.store)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_bundled_list_is_loaded(self):
        self.assertGreater(self.blocker.rule_count, 100)
        self.assertIn("blocklist.txt", self.blocker.sources)
        self.assertGreater(self.blocker.cosmetic_rule_count, 0)
        self.assertTrue(self.blocker.enabled)

    def test_host_and_subdomain_blocking(self):
        self.assertTrue(self.blocker.should_block("https://doubleclick.net/ad.js", "https://news.example", "script"))
        self.assertTrue(
            self.blocker.should_block("https://pagead2.googlesyndication.com/pagead/x.js", "https://news.example", "script")
        )
        self.assertFalse(self.blocker.should_block("https://example.com/app.js", "https://example.com", "script"))
        # Top-level navigation is never blocked.
        self.assertFalse(self.blocker.should_block("https://doubleclick.net/", "", "main_frame"))
        self.assertFalse(self.blocker.should_block("https://doubleclick.net/", "", "document"))
        # Non-network schemes are ignored.
        self.assertFalse(self.blocker.should_block("data:text/plain,hi", "https://news.example", "other"))
        self.assertFalse(self.blocker.should_block("", "", "script"))

    def test_custom_rules_parse(self):
        rules = """
! comment
[Adblock Plus 2.0]
||ads.example.com^
||cdn.example.com^/banners/*.js
/ads/banner-*.gif
@@||ads.example.com/allowed/
||tracker.example^$third-party,script,domain=news.example|~special.news.example
||images.example^$image
||xhr.example^$xmlhttprequest
||ignored.example^$csp=script-src
"""
        self.assertGreater(self.blocker.parse(rules), 4)
        b = self.blocker
        # Host rule with subdomains and any resource type.
        self.assertTrue(b.should_block("https://sub.ads.example.com/x", "https://site.test", "script"))
        self.assertFalse(b.should_block("https://ads.example.com/x", "https://site.test", "main_frame"))
        # Path rule.
        self.assertTrue(b.should_block("https://cdn.example.com/banners/a.js", "https://site.test", "script"))
        self.assertFalse(b.should_block("https://cdn.example.com/css/a.js", "https://site.test", "script"))
        # Generic wildcard pattern.
        self.assertTrue(b.should_block("https://img.test/ads/banner-123.gif", "https://site.test", "image"))
        self.assertFalse(b.should_block("https://img.test/content/pic.gif", "https://site.test", "image"))
        # Exception rule wins.
        self.assertFalse(b.should_block("https://ads.example.com/allowed/x.js", "https://site.test", "script"))
        # Type and first-party restrictions.
        self.assertTrue(b.should_block("https://tracker.example/t.js", "https://news.example", "script"))
        self.assertFalse(b.should_block("https://tracker.example/t.js", "https://other.example", "script"))
        self.assertFalse(b.should_block("https://tracker.example/t.js", "https://news.example", "image"))
        self.assertFalse(b.should_block("https://tracker.example/t.js", "https://special.news.example", "script"))
        self.assertTrue(b.should_block("https://tracker.example/t.js", "https://news.example", "xhr") is False)
        self.assertTrue(b.should_block("https://images.example/p.gif", "https://site.test", "image"))
        self.assertFalse(b.should_block("https://images.example/p.gif", "https://site.test", "script"))
        self.assertTrue(b.should_block("https://xhr.example/api", "https://site.test", "xhr"))
        self.assertFalse(b.should_block("https://xhr.example/api", "https://site.test", "image"))
        # Unsupported options skip the rule instead of over-blocking.
        self.assertFalse(b.should_block("https://ignored.example/x.js", "https://site.test", "script"))

    def test_counting_and_page_counts(self):
        b = self.blocker
        b.note_blocked(2, "https://news.example/article")
        b.note_blocked(1, "https://other.example/other")
        self.assertEqual(b.blocked_count, 3)
        self.assertEqual(b.blocked_for_url("https://news.example/article?x=1"), 2)
        self.assertEqual(b.blocked_for_url("https://news.example/other"), 2)
        self.assertEqual(b.blocked_for_url("https://other.example/"), 1)
        self.assertEqual(b.blocked_for_url("https://unknown.example/"), 0)
        b.reset_counts()
        self.assertEqual(b.blocked_count, 0)
        self.assertEqual(b.blocked_for_url("https://news.example/article"), 0)

    def test_page_count_map_is_bounded(self):
        b = self.blocker
        for i in range(700):
            b.note_blocked(1, f"https://site{i}.example/")
        self.assertLessEqual(len(b.page_blocked), 512)
        # Latest host is still counted.
        self.assertEqual(b.blocked_for_url("https://site699.example/"), 1)

    def test_cosmetic_rules_and_js(self):
        b = self.blocker
        count = b.parse(
            "\n".join(
                [
                    "example.com##.ad-box",
                    "example.com,~special.example.com##.sponsor",
                    "example.com#@#.ad-box",
                    "##.generic-ad",
                    "bad.example##div:has-text(Sponsored)",
                    "bad.example##.x { color: red }",
                    "/regex/##[data-ads]",
                ]
            )
        )
        self.assertEqual(count, 5)
        js = b.cosmetic_js()
        self.assertIn("ad-box", js)
        self.assertIn("sponsor", js)
        self.assertIn("generic-ad", js)
        self.assertIn("data-ads", js)
        self.assertNotIn(":has-text", js)
        self.assertNotIn("color: red", js)
        self.assertGreater(b.cosmetic_rule_count, 0)

        # Disabling the blocker disables cosmetic injection too.
        b.set_enabled(False)
        self.assertEqual(b.cosmetic_js(), "")
        self.assertFalse(b.should_block("https://doubleclick.net/a.js", "https://site.test", "script"))
        b.set_enabled(True)
        self.assertTrue(b.should_block("https://doubleclick.net/a.js", "https://site.test", "script"))

    def test_custom_filter_folder_and_reload(self):
        os.makedirs(self.blocker.custom_dir, exist_ok=True)
        with open(os.path.join(self.blocker.custom_dir, "mine.txt"), "w", encoding="utf-8") as f:
            f.write("||tracker.local^\nexample.org##.promo-slot\n")
        before = self.blocker.rule_count
        after = self.blocker.reload()
        self.assertEqual(after, before + 1)
        self.assertIn("mine.txt", self.blocker.sources)
        self.assertTrue(self.blocker.should_block("https://tracker.local/pixel", "https://site.test", "image"))
        self.assertIn("promo-slot", self.blocker.cosmetic_js())
        self.assertEqual(self.blocker.reload(), after)

    def test_third_party_option_direct(self):
        b = Blocker(self.store, None)
        b.parse("||cdn.test^$third-party\n||first.test^$~third-party\n||doc.test^/frame\n")
        # Same registrable domain → first-party.
        self.assertFalse(b.should_block("https://cdn.test/a.js", "https://www.cdn.test/", "script"))
        self.assertTrue(b.should_block("https://cdn.test/a.js", "https://other.test/", "script"))
        self.assertTrue(b.should_block("https://first.test/a.js", "https://www.first.test/", "script"))
        self.assertFalse(b.should_block("https://first.test/a.js", "https://other.test/", "script"))
        self.assertTrue(b.should_block("https://doc.test/frame/x.html", "https://site.test/", "sub_frame"))
        self.assertFalse(b.should_block("https://doc.test/other", "https://site.test/", "sub_frame"))


if __name__ == "__main__":
    unittest.main()
