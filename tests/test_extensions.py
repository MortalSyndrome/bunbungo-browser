"""Unit tests for BunbunGo's lightweight native extension system."""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "files"))

from bunbungo_extensions import (  # noqa: E402
    MATCH_ALL,
    ExtensionManager,
    matches_url,
    normalize_extension,
    normalize_match,
    parse_userscript,
    pattern_matches,
    pattern_to_js_regex,
)
from bunbungo_store import Store  # noqa: E402


class PatternTestCase(unittest.TestCase):
    def test_normalize_match(self):
        self.assertEqual(normalize_match("*"), MATCH_ALL)
        self.assertEqual(normalize_match("<all_urls>"), MATCH_ALL)
        self.assertEqual(normalize_match("example.com"), "*://*.example.com/*")
        self.assertEqual(normalize_match("*.example.com"), "*://*.example.com/*")
        self.assertEqual(normalize_match("example.com/path/*"), "*://*.example.com/path/*")
        self.assertEqual(normalize_match("https://example.com/*"), "https://example.com/*")
        self.assertEqual(normalize_match("/https://.*\\.example\\.com/"), "/https://.*\\.example\\.com/")
        self.assertEqual(normalize_match(""), "")

    def test_pattern_to_regex_and_matching(self):
        src = pattern_to_js_regex("*://*.example.com/*")
        self.assertTrue(src.startswith("^"))
        self.assertTrue(pattern_matches("*://*.example.com/*", "https://example.com/a"))
        self.assertTrue(pattern_matches("*://*.example.com/*", "http://sub.example.com/a?b=1"))
        self.assertFalse(pattern_matches("*://*.example.com/*", "https://example.org/a"))
        self.assertTrue(pattern_matches("*://*.example.com/*", "https://badexample.com/a") is False)
        self.assertTrue(pattern_matches("https://example.com/docs/*", "https://example.com/docs/a"))
        self.assertFalse(pattern_matches("https://example.com/docs/*", "http://example.com/docs/a"))
        self.assertTrue(pattern_matches("/^https://[a-z]+\\.test\\//", "https://abc.test/x"))
        self.assertFalse(pattern_matches("", "https://example.com"))
        self.assertIsNone(pattern_to_js_regex(""))
        self.assertEqual(pattern_to_js_regex("<all_urls>"), r"^(https?|file|ftp)://.*$")

    def test_matches_url_with_exclusions(self):
        ext = {
            "matches": ["*://*.example.com/*", "https://special.test/*"],
            "exclude": ["*://admin.example.com/*"],
        }
        self.assertTrue(matches_url(ext, "https://www.example.com/page"))
        self.assertTrue(matches_url(ext, "https://special.test/"))
        self.assertFalse(matches_url(ext, "https://admin.example.com/panel"))
        self.assertFalse(matches_url(ext, "https://other.test/"))
        self.assertTrue(matches_url({}, "https://anything.test/"))


class UserscriptTestCase(unittest.TestCase):
    SCRIPT = """// ==UserScript==
// @name         Clean Example
// @namespace    test
// @version      2.3
// @description  Hides annoyances
// @match        *://*.example.com/*
// @include      https://extra.test/*
// @exclude      *://admin.example.com/*
// @run-at       document_start
// ==/UserScript==
(function () {
  // body with braces { }
  document.body.dataset.clean = '1';
})();
"""

    def test_parse_userscript_metadata(self):
        data = parse_userscript(self.SCRIPT, "clean-example.user.js")
        self.assertEqual(data["name"], "Clean Example")
        self.assertEqual(data["version"], "2.3")
        self.assertEqual(data["description"], "Hides annoyances")
        self.assertEqual(data["matches"], ["*://*.example.com/*", "https://extra.test/*"])
        self.assertEqual(data["exclude"], ["*://admin.example.com/*"])
        self.assertEqual(data["run_at"], "document_start")
        self.assertIn("dataset.clean", data["js"])
        self.assertNotIn("==UserScript==", data["js"])

    def test_parse_plain_script(self):
        data = parse_userscript("console.log('hi');", "My Script.js")
        self.assertEqual(data["name"], "My Script")
        self.assertEqual(data["matches"], [MATCH_ALL])
        self.assertEqual(data["js"], "console.log('hi');")


class NormalizeTestCase(unittest.TestCase):
    def test_normalize_json_extension(self):
        ext = normalize_extension(
            {
                "name": "  Tint  ",
                "matches": ["example.com", "example.com", "https://other.test/*"],
                "exclude": ["admin.example.com"],
                "css": "#app { color: red; }",
                "js": "console.log('tint');",
                "version": "1.2",
                "description": "desc",
            }
        )
        self.assertEqual(ext["name"], "Tint")
        self.assertEqual(ext["matches"], ["*://*.example.com/*", "https://other.test/*"])
        self.assertEqual(ext["exclude"], ["*://*.admin.example.com/*"])
        self.assertEqual(ext["run_at"], "document_end")
        self.assertTrue(ext["enabled"])
        self.assertRegex(ext["id"], r"^[a-z0-9][a-z0-9._-]*$")
        # Same content produces the same generated id.
        ext2 = normalize_extension(
            {"name": "  Tint  ", "matches": ["example.com"], "css": "#app { color: red; }", "js": "console.log('tint');"}
        )
        self.assertEqual(ext["id"], ext2["id"])

    def test_normalize_rejects_bad_extensions(self):
        with self.assertRaises(ValueError):
            normalize_extension("not a dict")
        with self.assertRaises(ValueError):
            normalize_extension({"name": "Empty"})
        with self.assertRaises(ValueError):
            normalize_extension({"name": "Too big", "js": "x" * (600 * 1024)})

    def test_normalize_css_or_js_only(self):
        css = normalize_extension({"name": "CSS only", "css": "body { background: #fff; }"})
        self.assertEqual(css["js"], "")
        js = normalize_extension({"name": "JS only", "js": "1 + 1;"})
        self.assertEqual(js["css"], "")
        self.assertEqual(js["matches"], [MATCH_ALL])


class ExtensionManagerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bunbungo-ext-", dir="/tmp")
        self.store = Store(os.path.join(self.tmp, "config"))
        self.mgr = ExtensionManager(self.store)
        self.changes = 0
        self.mgr.changed.connect(self._changed)

    def _changed(self):
        self.changes += 1

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_install_userscript_css_json_and_persist(self):
        us = self.mgr.install_text(
            "// ==UserScript==\n// @name Hello\n// @match example.com\n// ==/UserScript==\nconsole.log('hello');",
            filename="hello.user.js",
        )
        self.assertEqual(us["name"], "Hello")
        self.assertEqual(us["matches"], ["*://*.example.com/*"])

        css = self.mgr.install_text("body { color: red !important; }", filename="dark-fix.css")
        self.assertEqual(css["name"], "dark-fix")
        self.assertEqual(css["css"], "body { color: red !important; }")
        self.assertEqual(css["matches"], [MATCH_ALL])

        ext = self.mgr.install_text(
            json.dumps({"name": "JSON Ext", "matches": ["json.test"], "css": ".ad{display:none}", "js": "window.x=1;"}),
            filename="json-ext.json",
        )
        self.assertEqual(ext["name"], "JSON Ext")

        self.assertEqual(self.mgr.count(), 3)
        self.assertEqual(self.mgr.enabled_count(), 3)
        self.assertGreaterEqual(self.changes, 3)
        # Avoid accidental duplicate on reinstall with different content? (id differs by content)
        # Persisted on disk and reloaded.
        mgr2 = ExtensionManager(self.store)
        self.assertEqual(mgr2.count(), 3)
        names = {e["name"] for e in mgr2.all()}
        self.assertEqual(names, {"Hello", "dark-fix", "JSON Ext"})
        self.assertEqual({e["id"] for e in mgr2.all()}, {e["id"] for e in self.mgr.all()})

    def test_install_file(self):
        path = os.path.join(self.tmp, "file-ext.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write("// ==UserScript==\n// @name File Ext\n// @match example.org\n// ==/UserScript==\ndocument.title='x';")
        ext = self.mgr.install_file(path)
        self.assertEqual(ext["name"], "File Ext")
        self.assertEqual(self.mgr.get(ext["id"])["name"], "File Ext")

    def test_invalid_text_raises(self):
        with self.assertRaises(ValueError):
            self.mgr.install_text("{ not valid json", filename="bad.json")
        with self.assertRaises(ValueError):
            self.mgr.install_text("   ", filename="empty.js")
        self.assertEqual(self.mgr.count(), 0)

    def test_toggle_and_remove(self):
        ext = self.mgr.install_text(
            json.dumps({"name": "Toggle", "matches": ["toggle.test"], "css": "body{color:blue}", "js": "console.log(1);"}),
            filename="toggle.json",
        )
        eid = ext["id"]
        before = self.changes
        self.mgr.set_enabled(eid, False)
        self.assertEqual(self.changes, before + 1)
        self.assertFalse(self.mgr.get(eid)["enabled"])
        self.assertEqual(self.mgr.enabled_count(), 0)
        self.assertEqual(self.mgr.script_js(), "")
        self.assertEqual(self.mgr.build_scripts(), [])
        # Toggling to same value emits nothing.
        self.mgr.set_enabled(eid, False)
        self.assertEqual(self.changes, before + 1)
        self.mgr.set_enabled(eid, True)
        self.assertIn("body{color:blue}", self.mgr.script_js())

        ext_file = os.path.join(self.mgr.dir, eid + ".json")
        self.assertTrue(os.path.exists(ext_file))
        self.assertTrue(self.mgr.remove(eid))
        self.assertFalse(os.path.exists(ext_file))
        self.assertIsNone(self.mgr.get(eid))
        self.assertFalse(self.mgr.remove(eid))
        self.assertEqual(ExtensionManager(self.store).count(), 0)

    def test_replacing_same_id_preserves_enabled_state(self):
        data = {"name": "Same", "matches": ["same.test"], "css": "a{}", "js": ""}
        ext = self.mgr.add(data)
        self.mgr.set_enabled(ext["id"], False)
        # Re-add same content (same id) without explicit enabled key keeps disabled state.
        again = self.mgr.add(data)
        self.assertEqual(again["id"], ext["id"])
        self.assertFalse(again["enabled"])
        self.assertEqual(self.mgr.count(), 1)
        self.assertEqual(self.mgr.script_js(), "")
        # Explicit enabled=True in payload re-enables.
        again2 = self.mgr.add(dict(data, enabled=True))
        self.assertTrue(again2["enabled"])

    def test_script_compilation_contains_only_enabled_matching_code(self):
        on = self.mgr.install_text(
            json.dumps({"name": "On", "matches": ["on.test"], "css": ".on{display:none}", "js": "window.on=1;"}),
            filename="on.json",
        )
        off = self.mgr.install_text(
            json.dumps({"name": "Off", "matches": ["off.test"], "css": ".off{display:none}", "js": "window.off=1;"}),
            filename="off.json",
        )
        self.mgr.set_enabled(off["id"], False)
        js = self.mgr.script_js()
        self.assertIn(".on{display:none}", js)
        self.assertIn("window.on=1;", js)
        self.assertNotIn(".off{display:none}", js)
        self.assertNotIn("window.off=1;", js)
        self.assertIn("on\\\\.test", js)
        self.assertNotIn("off\\\\.test", js)
        self.assertEqual(self.mgr.build_scripts(), [("bunbungo-extensions", js)])
        # The generated code must be syntactically valid (checked with node when available).
        node = shutil.which("node")
        if node:
            import subprocess

            script_path = os.path.join(self.tmp, "combined.js")
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(js)
            proc = subprocess.run([node, "--check", script_path], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(js.startswith("(function(){try{"))

    def test_replace_invalid_does_not_break(self):
        self.mgr.install_text(json.dumps({"name": "Keep", "js": "1;"}), filename="keep.json")
        with self.assertRaises(ValueError):
            self.mgr.install_text(json.dumps({"name": "Bad", "matches": ["x.test"], "css": "", "js": ""}), filename="bad.json")
        self.assertEqual(self.mgr.count(), 1)

    def test_example_install_is_valid(self):
        data = {
            "name": "Clean YouTube — hide Shorts",
            "version": "1.0",
            "description": "Hides YouTube Shorts shelves, buttons and recommendation clutter.",
            "matches": ["youtube.com"],
            "css": "ytd-reel-shelf-renderer { display: none !important; }",
        }
        ext = self.mgr.install_text(json.dumps(data), filename="clean-youtube.json")
        self.assertTrue(matches_url(ext, "https://www.youtube.com/"))
        self.assertFalse(matches_url(ext, "https://example.com/"))


if __name__ == "__main__":
    unittest.main()
