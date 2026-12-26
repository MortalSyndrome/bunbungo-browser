"""Headless smoke tests for the Qt UI, CLI parser and app wiring.

Run with:
    QT_QPA_PLATFORM=offscreen BUNBUNGO_NO_SANDBOX=1 python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "files"))

# Isolate every Qt/WebEngine and BunbunGo path before importing the app.
_TMP = tempfile.mkdtemp(prefix="bunbungo-ui-", dir="/tmp")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["BUNBUNGO_NO_SANDBOX"] = "1"
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_CACHE_HOME"] = os.path.join(_TMP, "cache")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")
os.environ["BUNBUNGO_CONFIG_DIR"] = os.path.join(_TMP, "config", "bunbungo")

from PyQt6.QtCore import QEventLoop, QPoint, QTimer, QUrl  # noqa: E402
from PyQt6.QtWebEngineCore import QWebEngineContextMenuRequest, QWebEnginePage  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFileDialog  # noqa: E402

import bunbungo  # noqa: E402
from bunbungo import (  # noqa: E402
    APP_NAME,
    APP_VERSION,
    AppContext,
    BrowserWindow,
    WebPage,
    instance_key,
    parse_cli,
    show_window,
    upload_name_filter,
)
from bunbungo_pages import ExtensionsPage, NewTabPage  # noqa: E402
from bunbungo_store import Store  # noqa: E402
from bunbungo_theme import DARK, LIGHT, ThemeManager  # noqa: E402
from bunbungo_widgets import _looks_like_address, bind_theme, build_suggestions  # noqa: E402


def pump(ms=250):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


class CliTests(unittest.TestCase):
    def test_parse_cli(self):
        opts, urls = parse_cli(["-p", "https://example.com", "example.org"])
        self.assertTrue(opts["private"])
        self.assertFalse(opts["new_window"])
        self.assertEqual(urls, ["https://example.com", "example.org"])

        opts, urls = parse_cli(["--new-window", "-v", "file:///tmp/a.html"])
        self.assertTrue(opts["new_window"])
        self.assertTrue(opts["version"])
        self.assertEqual(urls, ["file:///tmp/a.html"])

        opts, urls = parse_cli(["--private-window", "--incognito", "-n"])
        self.assertTrue(opts["private"])
        self.assertTrue(opts["new_window"])
        self.assertEqual(urls, [])

        opts, urls = parse_cli(["--unknown-switch", "--", "--private", "-v"])
        self.assertFalse(opts["private"])
        self.assertFalse(opts["version"])
        self.assertEqual(urls, ["--private", "-v"])

        opts, urls = parse_cli(["-h", "--help"])
        self.assertTrue(opts["help"])

    def test_metadata_and_instance_key(self):
        self.assertEqual(APP_NAME, "BunbunGo")
        self.assertEqual(APP_VERSION, "3.0.0")
        store = Store(os.path.join(_TMP, "instance-key"))
        key = instance_key(store)
        self.assertTrue(key.startswith("bunbungo-browser-"))
        self.assertEqual(key, instance_key(store))
        self.assertEqual(len(key.split("-")[-1]), 12)


class UiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.makedirs(os.environ["BUNBUNGO_CONFIG_DIR"], exist_ok=True)
        cls.app = QApplication.instance() or QApplication(["bunbungo"])
        cls.store = Store(os.environ["BUNBUNGO_CONFIG_DIR"])
        cls.store.set("theme", "light")
        cls.store.set("restore_session", False)
        cls.theme = ThemeManager(cls.app, cls.store)
        bind_theme(cls.theme)
        cls.ctx = AppContext(cls.app, cls.store, cls.theme)

    @classmethod
    def tearDownClass(cls):
        for win in list(cls.ctx.windows):
            win.close()
        pump(200)
        shutil.rmtree(_TMP, ignore_errors=True)

    def tearDown(self):
        for win in list(self.ctx.windows):
            win.close()
        pump(150)

    def _window(self, private=False):
        win = BrowserWindow(self.ctx, private=private)
        win.resize(1180, 780)
        show_window(win)
        pump(250)
        return win

    def test_theme_manager(self):
        self.theme.set_mode("light")
        self.assertEqual(self.theme.tokens["bg"], LIGHT["bg"])
        self.assertTrue(self.app.styleSheet())

        self.theme.set_mode("dark")
        self.assertEqual(self.theme.tokens["bg"], DARK["bg"])

        self.theme.set_mode("light")
        self.assertEqual(self.theme.tokens["bg"], LIGHT["bg"])

    def test_home_tab_is_native_and_internal_navigation(self):
        win = self._window()
        self.assertEqual(len(win.tab_widgets), 1)
        self.assertEqual(win.windowTitle(), "BunbunGo")
        tab = win.current_tab()
        self.assertEqual(tab.url.toString(), "bunbungo://newtab")
        self.assertIsNone(tab.view)
        self.assertIsInstance(tab.native, NewTabPage)

        tab.navigate(QUrl("bunbungo://settings"))
        pump(300)
        self.assertEqual(tab.url.toString(), "bunbungo://settings")
        self.assertIsNone(tab.view)
        self.assertEqual(tab.internal_name, "settings")
        self.assertEqual(win.windowTitle(), "Settings \u2014 BunbunGo")

        tab.navigate(QUrl("bunbungo://about"))
        pump(300)
        self.assertEqual(tab.internal_name, "about")
        self.assertIsNone(tab.view)

        win.close()
        pump(150)
        self.assertEqual(self.ctx.windows, [])

    def test_new_and_close_tab(self):
        win = self._window()
        win.new_tab(QUrl("bunbungo://bookmarks"), activate=True)
        pump(250)
        self.assertEqual(len(win.tab_widgets), 2)
        self.assertEqual(win.current_tab().internal_name, "bookmarks")
        win.close_tab(win.current_index())
        pump(200)
        self.assertEqual(len(win.tab_widgets), 1)
        self.assertEqual(win.current_tab().url.toString(), "bunbungo://newtab")

    def test_private_window_title_and_no_session(self):
        session_path = self.store.session_path
        before = None
        if os.path.exists(session_path):
            with open(session_path, "rb") as f:
                before = f.read()
        win = self._window(private=True)
        self.assertTrue(win.is_private)
        self.assertEqual(win.windowTitle(), "BunbunGo Private")
        win.current_tab().navigate(QUrl("bunbungo://settings"))
        pump(250)
        self.assertEqual(win.windowTitle(), "Settings \u2014 BunbunGo Private")
        win.close()
        pump(200)
        after = None
        if os.path.exists(session_path):
            with open(session_path, "rb") as f:
                after = f.read()
        self.assertEqual(before, after)

    def test_extensions_internal_page_and_refresh(self):
        win = self._window()
        win.open_internal("extensions")
        pump(200)
        tab = win.current_tab()
        self.assertEqual(tab.internal_name, "extensions")
        self.assertIsInstance(tab.native, ExtensionsPage)
        self.assertIsNone(tab.view)
        page = tab.native
        ext = page.manager.install_text(
            '{"name":"UI Test Ext","matches":["ui-test.example"],"css":"body{outline:0}","js":""}',
            filename="ui-test.json",
        )
        pump(200)
        self.assertIsNotNone(page.manager.get(ext["id"]))
        self.assertIn("1 extension", page.subtitle_label.text())
        page.manager.remove(ext["id"])
        pump(200)
        self.assertIsNone(page.manager.get(ext["id"]))
        # Settings summary updates as well.
        win.open_internal("settings")
        pump(200)
        self.assertIn("None installed", win.current_tab().native._ext_summary.text())

    def test_split_view_lifecycle(self):
        win = self._window()
        base_tab = win.current_tab()
        tab2 = win.new_tab(None, activate=False)
        self.assertTrue(win.enter_split(tab2))
        pump(150)
        self.assertTrue(win.split_active())
        self.assertEqual({win.split_left, win.split_right}, {base_tab, tab2})
        self.assertIs(win.stack.currentWidget(), win.split_host)
        self.assertEqual(len(win._split_panes), 2)
        self.assertTrue(win.split_btn.toolTip().startswith("Exit split"))

        # Focusing the right pane makes it the active tab.
        win._focus_pane(tab2)
        pump(100)
        self.assertIs(win.current_tab(), tab2)
        win.on_view_focused(base_tab)
        pump(100)
        self.assertIs(win.current_tab(), base_tab)

        # Entering split again is idempotent; selecting a third tab exits split.
        self.assertTrue(win.enter_split(tab2))
        tab3 = win.new_tab(None, activate=True)
        pump(200)
        self.assertIs(win.current_tab(), tab3)
        self.assertFalse(win.split_active())
        self.assertIs(win.stack.currentWidget(), tab3)
        self.assertIsNone(win.split_host)
        self.assertIn(tab3, [win.stack.widget(i) for i in range(win.stack.count())])
        self.assertIn(base_tab, [win.stack.widget(i) for i in range(win.stack.count())])
        self.assertIn(tab2, [win.stack.widget(i) for i in range(win.stack.count())])

        # Closing a split-pane tab leaves split and keeps the other tab alive.
        self.assertTrue(win.enter_split(tab2))
        pump(100)
        win.close_tab(win.tab_index(tab2))
        pump(200)
        self.assertFalse(win.split_active())
        self.assertNotIn(tab2, win.tab_widgets)
        self.assertIn(base_tab, win.tab_widgets)

    def test_sleeping_tab_releases_and_wakes_view(self):
        win = self._window()
        page_path = os.path.join(_TMP, "sleep-test.html")
        with open(page_path, "w", encoding="utf-8") as f:
            f.write("<!doctype html><html><head><title>Sleepy</title></head><body><h1>Hello sleep</h1></body></html>")
        tab = win.new_tab(QUrl.fromLocalFile(page_path), activate=True)
        deadline = time.time() + 20.0
        while time.time() < deadline and (tab.view is None or tab.loading or tab.title != "Sleepy"):
            pump(100)
        self.assertIsNotNone(tab.view)
        self.assertFalse(tab.loading, "local page failed to load")
        self.assertEqual(tab.title, "Sleepy")
        other = win.new_tab(None, activate=True)
        pump(100)
        self.assertIs(win.current_tab(), other)
        freed = win.free_memory_now()
        self.assertGreaterEqual(freed, 1)
        self.assertTrue(tab.sleeping)
        self.assertIsNone(tab.view)
        self.assertFalse(tab.can_sleep())
        self.assertIn("Sleeping", tab.tooltip_text())
        self.assertEqual(tab.title, "Sleepy")

        win.select_tab(win.tab_index(tab))
        deadline = time.time() + 20.0
        while time.time() < deadline and (tab.view is None or tab.loading or tab.title != "Sleepy"):
            pump(100)
        self.assertFalse(tab.sleeping)
        self.assertIsNotNone(tab.view)
        self.assertFalse(tab.loading)
        self.assertEqual(win.current_tab(), tab)
        self.assertEqual(tab.title, "Sleepy")
        self.assertEqual(tab.tooltip_text(), "Sleepy\n" + tab.page_url_string())

    def test_emoji_picker_inserts_into_newtab_search(self):
        win = self._window()
        tab = win.current_tab()
        tab.native._open_emoji()
        pump(100)
        picker = win._emoji_picker
        self.assertIsNotNone(picker)
        self.assertTrue(picker.isVisible())
        self.assertIs(win._emoji_target, tab.native.search_input)
        win._insert_emoji("😀")
        self.assertEqual(tab.native.search_input.text(), "😀")
        picker.show_picker(win.emoji_btn, win.store.get("recent_emojis") or [])
        picker._choose("🔥")
        pump(50)
        self.assertFalse(picker.isVisible())
        self.assertIn("🔥", tab.native.search_input.text())
        self.assertEqual(win.store.get("recent_emojis")[0], "🔥")
        self.assertLessEqual(len(win.store.get("recent_emojis")), 24)
        # Toolbar path inserts into the last focused text field (address bar).
        win.address.input.setFocus()
        pump(80)
        win.show_emoji_picker()
        pump(80)
        self.assertIs(win._emoji_target, win.address.input)
        win._insert_emoji("🔥")
        self.assertEqual(win.address.input.text(), "🔥")
        win._emoji_picker.hide()

    def test_suggestions_ranking(self):
        self.assertTrue(_looks_like_address("example.com/path"))
        self.assertTrue(_looks_like_address("localhost:8000"))
        self.assertTrue(_looks_like_address("bunbungo://settings"))
        self.assertFalse(_looks_like_address("hello world"))
        self.assertFalse(_looks_like_address("python"))

        tmp = tempfile.mkdtemp(prefix="bunbungo-suggest-", dir="/tmp")
        try:
            s = Store(os.path.join(tmp, "config"))
            s.add_bookmark("https://docs.python.org/3/", "Python Docs")
            s.add_visit("https://docs.python.org/3/", "Python Docs")
            s.add_visit("https://www.python.org/", "Welcome to Python")
            self.assertEqual(build_suggestions(s, ""), [])
            items = build_suggestions(s, "python", limit=8)
            self.assertEqual(items[0]["kind"], "search")
            self.assertEqual(items[0]["subtitle"], f"Search with {s.search_engine_name()}")
            kinds = [(i["kind"], i.get("url")) for i in items[1:]]
            self.assertEqual(kinds[0][0], "bookmark")
            self.assertEqual(kinds[0][1], "https://docs.python.org/3/")
            urls = [u for _k, u in kinds]
            self.assertEqual(len(urls), len(set(urls)))
            self.assertIn("https://docs.python.org/3/", urls)
            self.assertIn("https://www.python.org/", urls)
            self.assertLessEqual(len(items), 8)

            addr = build_suggestions(s, "example.com/foo")
            self.assertEqual(addr[0]["kind"], "url")
            self.assertEqual(addr[0]["url"], "https://example.com/foo")
            self.assertEqual(addr[1]["kind"], "search")
            persian = build_suggestions(s, "سلام دنیا")
            self.assertEqual(persian[0]["kind"], "search")
            self.assertEqual(persian[0]["query"], "سلام دنیا")
            self.assertEqual(persian[0]["title"], "سلام دنیا")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_page_context_menu_entries(self):
        class FakeReq:
            def __init__(self, selected="", editable=False, flags=0, link="", image_url=""):
                self._selected = selected
                self._editable = editable
                self._flags = flags
                self._link = link
                self._image_url = image_url

            def selectedText(self):
                return self._selected

            def isContentEditable(self):
                return self._editable

            def editFlags(self):
                return self._flags

            def linkUrl(self):
                return QUrl(self._link) if self._link else QUrl()

            def mediaType(self):
                MT = QWebEngineContextMenuRequest.MediaType
                return MT.MediaTypeImage if self._image_url else MT.MediaTypeNone

            def mediaUrl(self):
                return QUrl(self._image_url) if self._image_url else QUrl()

        class FakeHistory:
            def canGoBack(self):
                return True

            def canGoForward(self):
                return False

        class FakePage:
            def __init__(self):
                self.actions = []

            def triggerAction(self, action):
                self.actions.append(action)

        class FakeView:
            def __init__(self, req, url="https://example.com/page"):
                self.req = req
                self._url = url
                self._page = FakePage()

            def page(self):
                return self._page

            def lastContextMenuRequest(self):
                return self.req

            def url(self):
                return QUrl(self._url)

            def history(self):
                return FakeHistory()

        win = self._window()
        captured = []
        win._exec_menu_clamped = lambda menu, pos: captured.append(menu)
        EF = QWebEngineContextMenuRequest.EditFlag

        # Non-editable selection: Copy + web search + normal page actions.
        req = FakeReq(selected="سلام دنیا", link="https://example.org/doc")
        view = FakeView(req)
        win.show_page_context_menu(view, QPoint(0, 0))
        labels = [a.text() for a in captured[-1].actions() if not a.isSeparator()]
        self.assertTrue(any(t.startswith("Open link in new tab") for t in labels), labels)
        self.assertIn("Copy", labels)
        self.assertIn("Search the web for “سلام دنیا”", labels)
        self.assertIn("Select all", labels)
        self.assertIn("Back", labels)
        self.assertIn("Forward", labels)
        self.assertIn("Bookmark this page", labels)
        self.assertIn("Inspect element", labels)
        copy_act = next(a for a in captured[-1].actions() if a.text() == "Copy")
        copy_act.trigger()
        self.assertEqual(QApplication.clipboard().text(), "سلام دنیا")
        # Action objects remain linked to fake page for page actions.
        back_act = next(a for a in captured[-1].actions() if a.text() == "Back")
        back_act.trigger()
        self.assertEqual(view._page.actions[-1], QWebEnginePage.WebAction.Back)

        # Editable field: paste/cut/copy/select all.
        req = FakeReq(
            selected="متن",
            editable=True,
            flags=EF.CanPaste | EF.CanCut | EF.CanCopy | EF.CanSelectAll,
        )
        view = FakeView(req)
        win._exec_menu_clamped = lambda menu, pos: captured.append(menu)
        # No-op menu runner keeps the reference without blocking.
        win._exec_menu_clamped = lambda menu, pos: captured.__setitem__(-1, menu)
        captured.append(None)
        win.show_page_context_menu(view, QPoint(0, 0))
        labels = [a.text() for a in captured[-1].actions() if not a.isSeparator()]
        for expected in ("Cut", "Copy", "Paste", "Paste as plain text", "Select all"):
            self.assertIn(expected, labels)
        self.assertNotIn("Reload", labels)
        paste_act = next(a for a in captured[-1].actions() if a.text() == "Paste")
        paste_act.trigger()
        self.assertEqual(view._page.actions[-1], QWebEnginePage.WebAction.Paste)

        # Editable detected purely from edit flags.
        req = FakeReq(flags=EF.CanPaste)
        view = FakeView(req)
        win.show_page_context_menu(view, QPoint(0, 0))
        labels = [a.text() for a in captured[-1].actions() if not a.isSeparator()]
        self.assertIn("Paste", labels)
        self.assertNotIn("Reload", labels)

        # Image entries.
        req = FakeReq(image_url="https://cdn.example.com/pic.png")
        view = FakeView(req)
        win.show_page_context_menu(view, QPoint(0, 0))
        labels = [a.text() for a in captured[-1].actions() if not a.isSeparator()]
        for expected in ("Open image in new tab", "Copy image", "Save image", "Copy image address"):
            self.assertIn(expected, labels)
        img_act = next(a for a in captured[-1].actions() if a.text() == "Save image")
        img_act.trigger()
        self.assertEqual(view._page.actions[-1], QWebEnginePage.WebAction.DownloadImageToDisk)

    def test_upload_filter_and_choose_files(self):
        self.assertIn("Images (*.png", upload_name_filter(["image/*"]))
        self.assertIn("Images (*.png", upload_name_filter(["image/png", "image/jpeg"]))
        self.assertIn("PDF documents (*.pdf)", upload_name_filter(["application/pdf"]))
        self.assertIn("PNG files (*.png)", upload_name_filter([".png"]))
        self.assertTrue(upload_name_filter([]).endswith("All files (*)"))

        class Holder:
            pass

        win = self._window()
        holder = Holder()
        holder._browser = win
        tmp = tempfile.mkdtemp(prefix="bunbungo-upload-", dir="/tmp")
        try:
            chosen = os.path.join(tmp, "picture.png")
            open(chosen, "w").close()
            win.store.set("last_upload_dir", tmp)
            with mock.patch.object(QFileDialog, "getOpenFileNames", return_value=([chosen], "")) as dlg:
                result = WebPage.chooseFiles(holder, QWebEnginePage.FileSelectionMode.FileSelectOpenMultiple, [], ["image/*"])
                self.assertEqual(result, [chosen])
                self.assertEqual(dlg.call_count, 1)
                self.assertEqual(win.store.get("last_upload_dir"), tmp)
            with mock.patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as dlg:
                result = WebPage.chooseFiles(holder, QWebEnginePage.FileSelectionMode.FileSelectOpen, [], [])
                self.assertEqual(result, [])
            with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=tmp) as dlg:
                result = WebPage.chooseFiles(holder, QWebEnginePage.FileSelectionMode.FileSelectUploadFolder, [], [])
                self.assertEqual(result, [tmp])
        finally:
            win.store.set("last_upload_dir", "")
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ad_blocker_toggle_updates_shield(self):
        win = self._window()
        previous = bool(self.store.get("ad_blocker"))
        try:
            self.store.set("ad_blocker", True)
            pump(100)
            self.assertIn("Ad blocker is on", win.shield_btn.toolTip())
            self.assertTrue(win.act_ad_blocker.text() == "Turn off ad blocker")
            win.toggle_ad_blocker()
            pump(100)
            self.assertFalse(self.store.get("ad_blocker"))
            self.assertIn("Ad blocker is off", win.shield_btn.toolTip())
            self.assertEqual(win.act_ad_blocker.text(), "Turn on ad blocker")
            self.assertEqual(win._action_icons[-1][0].text(), "Quit BunbunGo")  # icon list intact
            win.toggle_ad_blocker()
            pump(100)
            self.assertTrue(self.store.get("ad_blocker"))
        finally:
            self.store.set("ad_blocker", previous)
            pump(100)


if __name__ == "__main__":
    unittest.main()
