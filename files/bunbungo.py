#!/usr/bin/env python3
"""BunbunGo 3.0 — a calm, modern, ultra-light browser built on Qt WebEngine.

Design goals:
  * Native, pastel, silky-smooth UI (custom-painted icons and widgets, no web UI)
  * The new tab page is a native widget, so empty tabs cost no renderer process
  * Background tabs are frozen, then truly unloaded (their renderer is released)
  * Ad/tracker blocker, lightweight custom extensions, split view, emoji picker
  * Software rendering + capped JS heap + small disk cache
  * Real browser features: tabs, pretty suggestions, bookmarks, history,
    downloads with history, find in page, zoom, private windows, session restore
"""
import base64
import hashlib
import json
import os
import sys
import time

# ---------------------------------------------------------------- flags ----
CHROMIUM_FLAGS = [
    "--enable-low-end-device-mode",
    "--renderer-process-limit=3",
    "--process-per-site",
    "--in-process-gpu",
    "--aggressive-cache-discard",
    "--disable-background-networking",
    "--disable-background-mode",
    "--disable-sync",
    "--disable-breakpad",
    "--disable-extensions",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--disable-client-side-phishing-detection",
    "--no-pings",
    "--disable-features=TranslateUI,MediaRouter,OptimizationHints,InterestFeedContentSuggestions,AutofillServerCommunication",
    "--js-flags=--max-old-space-size=96",
    "--disk-cache-size=52428800",
]
if not (os.environ.get("BUNBUNGO_GPU") or os.environ.get("FEATHER_GPU")):
    # Software rendering: slower on heavy pages, but saves a lot of RAM.
    CHROMIUM_FLAGS.append("--disable-gpu")
if os.environ.get("BUNBUNGO_NO_SANDBOX") or os.environ.get("FEATHER_NO_SANDBOX"):
    # Needed only in environments without user namespaces / sandboxing (tests).
    CHROMIUM_FLAGS.append("--no-sandbox")

_existing_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (_existing_flags + " " + " ".join(CHROMIUM_FLAGS)).strip()

from PyQt6.QtCore import (  # noqa: E402
    QByteArray,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PyQt6.QtGui import (  # noqa: E402
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
)  # noqa: E402
from PyQt6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PyQt6.QtWebEngineCore import (  # noqa: E402
    QWebEngineContextMenuRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedLayout,
    QStackedWidget,
    QTabBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import bunbungo_icons as icons_mod  # noqa: E402
from bunbungo_blocker import AdBlockerInterceptor, Blocker  # noqa: E402
from bunbungo_downloads import DownloadManager  # noqa: E402
from bunbungo_extensions import ExtensionManager  # noqa: E402
from bunbungo_icons import asset_path, icon_pixmap, make_icon  # noqa: E402
from bunbungo_pages import (  # noqa: E402
    AboutPage,
    BookmarksPage,
    DownloadsPage,
    ExtensionsPage,
    HistoryPage,
    NewTabPage,
    SettingsPage,
)
from bunbungo_store import INTERNAL_PAGES, Store  # noqa: E402
from bunbungo_theme import ThemeManager  # noqa: E402
from bunbungo_widgets import (  # noqa: E402
    AddressBar,
    BookmarkChip,
    ConfirmDialog,
    DragArea,
    BunbunGoTabBar,
    EmojiPicker,
    FindBar,
    IconButton,
    LogoButton,
    ProgressLine,
    TitleBar,
    Toast,
    bind_theme,
    clear_layout,
    elide,
    repolish,
    theme,
)

APP_NAME = "BunbunGo"
APP_VERSION = "3.0.0"
LifecycleState = QWebEnginePage.LifecycleState
FREEZE_AFTER = 20  # seconds hidden before a tab is frozen

HOME_URL = QUrl("bunbungo://newtab")
INTERNAL_TITLES = {
    "newtab": "New tab",
    "history": "History",
    "bookmarks": "Bookmarks",
    "downloads": "Downloads",
    "extensions": "Extensions & filters",
    "settings": "Settings",
    "about": "About BunbunGo",
}
INTERNAL_ICONS = {
    "newtab": "bunbungo",
    "history": "history",
    "bookmarks": "bookmark",
    "downloads": "download",
    "extensions": "puzzle",
    "settings": "settings",
    "about": "heart",
}
INTERNAL_COLORS = {
    "newtab": "accent",
    "history": "accent",
    "bookmarks": "pink",
    "downloads": "accent",
    "extensions": "yellow",
    "settings": "accent",
    "about": "pink",
}


# ------------------------------------------------------- memory helpers ----
def read_pss_mb(pid):
    """Proportional set size of a process in MB (0 if unreadable)."""
    try:
        with open(f"/proc/{pid}/smaps_rollup", "r", encoding="ascii", errors="ignore") as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def _proc_children(pid):
    """Direct children of ``pid`` using the tiny /proc/<pid>/task/<pid>/children file."""
    try:
        with open(f"/proc/{pid}/task/{pid}/children", "r", encoding="ascii") as f:
            return [int(x) for x in f.read().split() if x.isdigit()]
    except (OSError, ValueError):
        return None


def _scan_descendants(root):
    """Fallback: walk every /proc/<pid>/stat entry."""
    children = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return []
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "r", encoding="ascii", errors="ignore") as f:
                data = f.read()
            ppid = int(data.rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(ppid, []).append(int(name))
    result, stack = [], [root]
    while stack:
        for child in children.get(stack.pop(), []):
            result.append(child)
            stack.append(child)
    return result


def descendant_pids(root):
    """All descendant PIDs of root, read from /proc (fast children lookup)."""
    kids = _proc_children(root)
    if kids is None:
        return _scan_descendants(root)
    result, stack, seen = [], [root], {root}
    cache = {root: kids}
    while stack:
        pid = stack.pop()
        children = cache.get(pid)
        if children is None:
            children = _proc_children(pid) or []
            cache[pid] = children
        for child in children:
            if child not in seen:
                seen.add(child)
                result.append(child)
                stack.append(child)
    return result


# ------------------------------------------------------------------ CLI ----
def parse_cli(argv):
    """Parse command line arguments into (options, urls)."""
    opts = {"private": False, "new_window": False, "version": False, "help": False}
    urls = []
    no_more_opts = False
    for arg in argv:
        if not no_more_opts and arg == "--":
            no_more_opts = True
            continue
        if not no_more_opts and arg.startswith("-") and arg != "-":
            if arg in ("-p", "--private", "--private-window", "--incognito"):
                opts["private"] = True
            elif arg in ("-n", "--new-window"):
                opts["new_window"] = True
            elif arg in ("-v", "--version"):
                opts["version"] = True
            elif arg in ("-h", "--help"):
                opts["help"] = True
            # unknown switches (e.g. --no-sandbox) are ignored
            continue
        if arg:
            urls.append(arg)
    return opts, urls


USAGE = f"""{APP_NAME} {APP_VERSION} — a calm, ultra-light web browser

Usage: bunbungo [options] [url ...]

Options:
  -p, --private        Open a private window (nothing is saved)
  -n, --new-window     Open links in a new window
  -v, --version        Show version information
  -h, --help           Show this help

Shortcuts:
  Ctrl+T new tab      Ctrl+W close tab     Ctrl+Shift+T reopen tab
  Ctrl+L address bar  Ctrl+F find in page  Ctrl+J downloads
  Ctrl+H history      Ctrl+D bookmark      Ctrl+Shift+O bookmarks
  Ctrl+R reload       F11 full screen      Ctrl+Q quit
"""


def instance_key(store):
    digest = hashlib.sha1(os.path.abspath(store.dir).encode("utf-8")).hexdigest()[:12]
    return f"bunbungo-browser-{digest}"


# -------------------------------------------------------------- app context
class AppContext:
    """Shared state for the whole application (profiles, theme, downloads…)."""

    def __init__(self, app, store, theme):
        self.app = app
        self.store = store
        self.theme = theme
        self.windows = []
        self._private_profile = None
        self._downloads = {}
        self._dl_announced = {}
        self._closed_tabs = []
        self._toast = None
        self.blocker = Blocker(store, asset_path("blocklist.txt"))
        self.extensions = ExtensionManager(store)
        self.interceptor = AdBlockerInterceptor(self.blocker)
        self.default_profile = QWebEngineProfile("Default", app)
        self._configure_profile(self.default_profile, persistent=True)
        self._install_profile_scripts(self.default_profile)
        self.downloads = self.downloads_for(self.default_profile)
        self.blocker.changed.connect(self._on_blocker_changed)
        self.extensions.changed.connect(self._on_extensions_changed)
        store.settingsChanged.connect(self._on_setting_changed)
        app.aboutToQuit.connect(self._on_about_to_quit)

    # ---- profiles
    def _configure_profile(self, profile, persistent):
        if persistent:
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
            profile.setHttpCacheMaximumSize(50 * 1024 * 1024)
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        else:
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
            profile.setHttpCacheMaximumSize(16 * 1024 * 1024)
        try:
            profile.setSpellCheckEnabled(False)
        except Exception:
            pass
        try:
            profile.setUrlRequestInterceptor(self.interceptor)
        except Exception:
            pass
        s = profile.settings()
        attr = QWebEngineSettings.WebAttribute
        settings = [
            (attr.WebGLEnabled, False),
            (attr.Accelerated2dCanvasEnabled, False),
            (attr.PluginsEnabled, False),
            (attr.PdfViewerEnabled, False),
            (attr.ScrollAnimatorEnabled, False),
            (attr.DnsPrefetchEnabled, False),
            (attr.HyperlinkAuditingEnabled, False),
            (attr.FullScreenSupportEnabled, True),
            (attr.JavascriptCanOpenWindows, True),
            (attr.PlaybackRequiresUserGesture, True),
            (attr.ForceDarkMode, bool(self.store.get("force_dark"))),
        ]
        for a, value in settings:
            try:
                s.setAttribute(a, value)
            except Exception:
                pass

    # ---- injected scripts (cosmetic ad filtering + custom extensions)
    @staticmethod
    def _set_profile_script(profile, name, source):
        try:
            coll = profile.scripts()
            for old in coll.find(name):
                coll.remove(old)
            if not source:
                return
            script = QWebEngineScript()
            script.setName(name)
            script.setSourceCode(source)
            script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
            script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
            script.setRunsOnSubFrames(True)
            coll.insert(script)
        except (RuntimeError, TypeError, ValueError):
            pass

    def _cosmetic_js(self):
        if not self.store.get("cosmetic_filtering", True):
            return ""
        return self.blocker.cosmetic_js()

    def _install_profile_scripts(self, profile):
        self._set_profile_script(profile, "bunbungo-cosmetic", self._cosmetic_js())
        self._set_profile_script(profile, "bunbungo-extensions", self.extensions.script_js())

    def _refresh_profile_scripts(self):
        profiles = [self.default_profile]
        if self._private_profile is not None:
            profiles.append(self._private_profile)
        for p in profiles:
            try:
                self._install_profile_scripts(p)
            except RuntimeError:
                pass

    def _on_blocker_changed(self):
        self._refresh_profile_scripts()
        for w in list(self.windows):
            try:
                w.refresh_shield()
            except RuntimeError:
                pass

    def _on_extensions_changed(self):
        self._refresh_profile_scripts()
        for w in list(self.windows):
            try:
                w.refresh_extensions_page()
            except RuntimeError:
                pass
        self.reload_web_views()

    def reload_web_views(self):
        """Reload visible web views so script changes take effect (background tabs stay light)."""
        for w in list(self.windows):
            for tab in list(w._visible_tabs()):
                if tab.view is not None and not tab.loading:
                    try:
                        tab.view.reload()
                    except RuntimeError:
                        pass

    def private_profile(self):
        if self._private_profile is None:
            p = QWebEngineProfile(self.app)
            self._configure_profile(p, persistent=False)
            self._install_profile_scripts(p)
            self._private_profile = p
            self.downloads_for(p)
        return self._private_profile

    def downloads_for(self, profile):
        key = id(profile)
        mgr = self._downloads.get(key)
        if mgr is None:
            mgr = DownloadManager(profile, self.store, persist=profile is not self._private_profile)
            mgr.itemChanged.connect(self._on_download_item)
            mgr.listChanged.connect(self._on_downloads_list)
            self._downloads[key] = mgr
        return mgr

    def _on_setting_changed(self, key, value):
        if key == "force_dark":
            profiles = [self.default_profile]
            if self._private_profile is not None:
                profiles.append(self._private_profile)
            attr = QWebEngineSettings.WebAttribute.ForceDarkMode
            for p in profiles:
                try:
                    p.settings().setAttribute(attr, bool(value))
                except Exception:
                    pass
        elif key == "ad_blocker":
            self.blocker.set_enabled(bool(value))
            self._refresh_profile_scripts()
            for w in list(self.windows):
                try:
                    w.refresh_shield()
                except RuntimeError:
                    pass
            self.reload_web_views()
        elif key == "cosmetic_filtering":
            self._refresh_profile_scripts()
            self.reload_web_views()

    # ---- windows
    def register_window(self, win):
        if win not in self.windows:
            self.windows.append(win)

    def unregister_window(self, win):
        if win in self.windows:
            self.windows.remove(win)

    def active_window(self):
        w = self.app.activeWindow()
        if isinstance(w, BrowserWindow):
            return w
        visible = [x for x in self.windows if x.isVisible()]
        if visible:
            return visible[-1]
        return self.windows[-1] if self.windows else None

    def main_window(self):
        for w in reversed(self.windows):
            if not w.is_private:
                return w
        return self.active_window()

    def open_private_window(self, urls=None):
        win = BrowserWindow(self, private=True, initial_urls=urls or [])
        show_window(win)
        return win

    # ---- downloads notifications
    def _on_download_item(self, item):
        key = id(item)
        last = self._dl_announced.get(key)
        if last == item.state:
            return
        self._dl_announced[key] = item.state
        if item.state == "downloading" and last is None:
            self.toast(f"Downloading {item.name}")
        elif item.state == "completed":
            self.toast(f"Downloaded {item.name}")
        elif item.state == "interrupted":
            self.toast(f"Download failed: {item.name}")

    def _on_downloads_list(self):
        for w in list(self.windows):
            try:
                w.refresh_downloads_button()
            except RuntimeError:
                pass

    # ---- recently closed tabs
    def push_closed_tab(self, url, title):
        self._closed_tabs.insert(0, {"url": url, "title": title or url})
        del self._closed_tabs[12:]

    def pop_closed_tab(self):
        return self._closed_tabs.pop(0) if self._closed_tabs else None

    # ---- toast
    def toast(self, text):
        if self._toast is None:
            self._toast = Toast()
        self._toast.show_message(text, self.active_window())

    def _on_about_to_quit(self):
        try:
            self.store._flush_history()
        except Exception:
            pass
        try:
            self.store.save_settings()
        except Exception:
            pass


# ---------------------------------------------------------------- WebView --
_UPLOAD_MIME_FILTERS = {
    "image/": ("Images", "Image files (*.png *.jpg *.jpeg *.gif *.webp *.svg *.bmp *.avif *.ico)"),
    "video/": ("Videos", "Video files (*.mp4 *.webm *.mkv *.mov *.avi *.m4v *.ogv)"),
    "audio/": ("Audio", "Audio files (*.mp3 *.wav *.ogg *.flac *.m4a *.opus *.aac)"),
    "text/": ("Text", "Text files (*.txt *.md *.csv *.log *.json *.xml *.html *.css *.js)"),
    "application/pdf": ("PDF documents", "PDF documents (*.pdf)"),
    "application/zip": ("Archives", "Archives (*.zip *.tar *.gz *.xz *.7z *.rar)"),
    "application/": ("Documents", "Documents (*.pdf *.doc *.docx *.xls *.xlsx *.ppt *.pptx *.zip *.json *.txt)"),
}


def upload_name_filter(accepted_mime_types):
    """Turn Chromium's accepted MIME list into compact QFileDialog filters."""
    filters = []
    seen = set()
    for raw in accepted_mime_types or []:
        mime = str(raw or "").strip().lower()
        if not mime:
            continue
        if mime.startswith("."):
            ext = mime.lstrip(".")
            key = f".{ext}"
            if key not in seen:
                seen.add(key)
                filters.append(f"{ext.upper()} files (*.{ext})")
            continue
        label, pattern = "", ""
        if "/*" in mime:
            prefix = mime.split("*", 1)[0]
            entry = _UPLOAD_MIME_FILTERS.get(prefix)
            if entry:
                label, pattern = entry
        elif mime in _UPLOAD_MIME_FILTERS:
            label, pattern = _UPLOAD_MIME_FILTERS[mime]
        else:
            for prefix, entry in _UPLOAD_MIME_FILTERS.items():
                if prefix.endswith("/") and mime.startswith(prefix):
                    label, pattern = entry
                    break
        if label and pattern and label not in seen:
            seen.add(label)
            filters.append(f"{label} ({pattern[pattern.find('(') + 1 : -1]})")
    filters.append("All files (*)")
    return ";;".join(filters)


class WebPage(QWebEnginePage):
    def __init__(self, profile, parent=None, browser=None):
        super().__init__(profile, parent)
        self._browser = browser

    def javaScriptConsoleMessage(self, level, message, line_number, source_id):
        # Keep the terminal quiet; pages log plenty on their own.
        return

    def chooseFiles(self, mode, old_files, acceptedMimeTypes):
        """Native, lightweight upload picker that remembers the last folder."""
        browser = self._browser
        if browser is None:
            return []
        store = browser.store
        initial = WebPage._upload_dir(store)
        title = "Upload files"
        filters = upload_name_filter(acceptedMimeTypes)
        FM = QWebEnginePage.FileSelectionMode
        parent = browser
        options = QFileDialog.Option.DontUseNativeDialog
        if mode == FM.FileSelectUploadFolder:
            path = QFileDialog.getExistingDirectory(parent, "Upload folder", initial, options)
            paths = [path] if path else []
        elif mode == FM.FileSelectOpenMultiple:
            paths, _ = QFileDialog.getOpenFileNames(parent, title, initial, filters, options=options)
        elif mode == FM.FileSelectSave:
            path, _ = QFileDialog.getSaveFileName(parent, "Save file", initial, filters, options=options)
            paths = [path] if path else []
        else:
            path, _ = QFileDialog.getOpenFileName(parent, title, initial, filters, options=options)
            paths = [path] if path else []
        if paths:
            try:
                folder = os.path.dirname(os.path.abspath(paths[0]))
                if os.path.isdir(folder):
                    store.set("last_upload_dir", folder)
            except OSError:
                pass
        return paths

    @staticmethod
    def _upload_dir(store):
        for raw in (store.get("last_upload_dir"), store.get("download_dir")):
            if raw:
                path = os.path.abspath(os.path.expanduser(str(raw)))
                if os.path.isdir(path):
                    return path
        return os.path.expanduser("~")


class WebView(QWebEngineView):
    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab
        self.browser = tab.browser
        page = WebPage(tab.browser.profile, self, tab.browser)
        self.setPage(page)
        page.fullScreenRequested.connect(self.browser.handle_fullscreen_request)
        page.linkHovered.connect(self._on_link_hovered)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

    def createWindow(self, window_type):
        tab = self.browser.new_tab(None, activate=True, focus=False)
        view = tab.ensure_view()
        return view

    def _on_link_hovered(self, url):
        if self.tab.browser.current_tab() is self.tab:
            self.browser.set_hover_url(url)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self.browser.handle_escape():
                event.accept()
                return
        super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        try:
            self.browser.on_view_focused(self.tab)
        except RuntimeError:
            pass

    def contextMenuEvent(self, event):
        self.browser.show_page_context_menu(self, event.globalPos())


# ------------------------------------------------------------- TabContent --
class SleepPage(QWidget):
    """Placeholder shown for a tab whose renderer has been released."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(8)
        lay.addStretch(1)
        title = QLabel("This tab is sleeping")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("Memory was freed — switch back and it wakes up automatically.")
        sub.setObjectName("EmptyText")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addStretch(1)


class TabContent(QWidget):
    """One browser tab: either a native page or a lazily-created web view."""

    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.view = None
        self.native = None
        self.internal_name = None
        self.url = HOME_URL
        self.title = "New tab"
        self.favicon = None
        self.loading = False
        self.last_progress = 0
        self.hidden_since = None
        self.zoom = 1.0
        self.sleeping = False
        self._sleep_url = ""
        self._create_native("newtab")
        self.setAutoFillBackground(False)

    # ---- native pages
    def _create_native(self, name):
        page = self.browser.create_native_page(name)
        if page is None:
            page = NewTabPage(self.browser)
            name = "newtab"
        self.native = page
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        self.internal_name = name
        self.url = QUrl("bunbungo://" + name)
        self.title = INTERNAL_TITLES.get(name, "New tab")
        self.favicon = None
        self.loading = False
        self.last_progress = 0

    def _clear_native(self):
        page = self.native
        self.native = None
        if page is not None:
            try:
                self.stack.removeWidget(page)
            except Exception:
                pass
            page.hide()
            page.setParent(None)
            page.deleteLater()

    def _show_internal(self, name):
        self.sleeping = False
        self._sleep_url = ""
        self._destroy_view()
        self._clear_native()
        self._create_native(name)
        self.browser.on_tab_internal(self)

    # ---- web view
    def ensure_view(self):
        if self.view is not None:
            return self.view
        self._clear_native()
        self.internal_name = None
        view = WebView(self)
        self.view = view
        self.stack.addWidget(view)
        self.stack.setCurrentWidget(view)
        view.urlChanged.connect(lambda u, t=self: t.browser.on_tab_url(t, u))
        view.titleChanged.connect(lambda title, t=self: t.browser.on_tab_title(t, title))
        view.iconChanged.connect(lambda icon, t=self: t.browser.on_tab_icon(t, icon))
        view.loadStarted.connect(lambda t=self: t.browser.on_tab_load_started(t))
        view.loadProgress.connect(lambda p, t=self: t.browser.on_tab_load_progress(t, p))
        view.loadFinished.connect(lambda ok, t=self: t.browser.on_tab_load_finished(t, ok))
        view.page().findTextFinished.connect(lambda res, t=self: t.browser.on_find_finished(t, res))
        try:
            view.setZoomFactor(self.zoom)
        except Exception:
            pass
        return view

    def _destroy_view(self):
        view = self.view
        self.view = None
        if view is not None:
            try:
                view.blockSignals(True)
            except RuntimeError:
                pass
            try:
                self.stack.removeWidget(view)
            except Exception:
                pass
            view.hide()
            view.setParent(None)
            page = view.page()
            if page is not None:
                page.deleteLater()
            view.deleteLater()

    # ---- navigation
    def navigate(self, url):
        if isinstance(url, str):
            url = self.browser.store.to_url(url)
        if not isinstance(url, QUrl) or not url.isValid() or url.isEmpty():
            return
        if url.scheme().lower() in ("bunbungo", "feather"):
            name = (url.host() or url.path().strip("/") or "newtab").lower()
            if name not in INTERNAL_PAGES:
                name = "newtab"
            self._show_internal(name)
            return
        self.sleeping = False
        self._sleep_url = ""
        self._clear_native()
        view = self.ensure_view()
        view.setUrl(url)

    def is_newtab(self):
        return self.native is not None and self.internal_name == "newtab" and self.view is None

    # ---- lifecycle
    def activate(self):
        self.hidden_since = None
        if self.sleeping:
            self.wake()
        view = self.view
        if view is None:
            return
        try:
            page = view.page()
            if page is not None and page.lifecycleState() != LifecycleState.Active:
                page.setLifecycleState(LifecycleState.Active)
        except RuntimeError:
            pass

    def deactivate(self, now):
        if self.hidden_since is None:
            self.hidden_since = now

    # ---- true memory saver: release the whole web view/renderer
    def can_sleep(self):
        if self.view is None or self.sleeping:
            return False
        if self.loading:
            return False
        url = self.page_url_string()
        if not url or url.startswith(("bunbungo://", "feather://", "about:blank", "about:srcdoc")):
            return False
        try:
            page = self.view.page()
            if page is not None and page.recentlyAudible():
                return False
        except RuntimeError:
            return False
        return True

    def _show_sleep_placeholder(self):
        self._clear_native()
        page = SleepPage(self)
        self.native = page
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)

    def sleep(self, force=False):
        """Destroy the WebView (and its renderer) and remember the URL."""
        if not force and not self.can_sleep():
            return False
        if self.view is None:
            return False
        url = self.page_url_string()
        if not url or url.startswith(("bunbungo://", "feather://", "about:blank")):
            return False
        if not force and self.loading:
            return False
        self._sleep_url = url
        self.sleeping = True
        self._destroy_view()
        self.loading = False
        self.last_progress = 0
        self.hidden_since = None
        if self.isVisible():
            self._show_sleep_placeholder()
        return True

    def wake(self):
        if not self.sleeping:
            return False
        url = self._sleep_url
        self.sleeping = False
        self._sleep_url = ""
        if not url:
            self._clear_native()
            self._create_native("newtab")
            self.browser.on_tab_internal(self)
            return False
        view = self.ensure_view()
        view.setUrl(QUrl(url))
        return True

    def page_state(self):
        if self.view is None:
            return None
        try:
            page = self.view.page()
            return page.lifecycleState() if page is not None else None
        except RuntimeError:
            return None

    def set_page_state(self, state):
        if self.view is None:
            return
        try:
            page = self.view.page()
            if page is not None and page.lifecycleState() != state:
                page.setLifecycleState(state)
        except RuntimeError:
            pass

    # ---- misc
    def focus_default(self):
        if self.native is not None:
            if isinstance(self.native, NewTabPage):
                self.native.focus_search()
            else:
                self.native.setFocus()
        elif self.view is not None:
            self.view.setFocus()

    def set_zoom_factor(self, factor):
        self.zoom = max(0.25, min(5.0, float(factor)))
        if self.view is not None:
            try:
                self.view.setZoomFactor(self.zoom)
            except RuntimeError:
                pass

    def zoom_percent(self):
        return int(round(self.zoom * 100))

    def page_url_string(self):
        if self.view is not None:
            try:
                s = self.view.url().toString()
                if s and s != "about:blank":
                    return s
            except RuntimeError:
                pass
        return self.url.toString()

    def tooltip_text(self):
        url = self.page_url_string()
        if url.startswith("bunbungo://newtab"):
            return "New tab"
        if url.startswith("bunbungo://"):
            return self.title
        title = (self.title or url).strip()
        base = f"{title}\n{url}" if url else title
        if self.sleeping:
            base += "\nSleeping — memory freed (click to wake)"
        return base

    def dispose(self):
        self._destroy_view()
        self._clear_native()


# ------------------------------------------------------------- split pane --
class SplitPane(QFrame):
    """One side of the split view: a tiny header plus its tab content."""

    def __init__(self, browser, tab):
        super().__init__()
        self.browser = browser
        self.tab = tab
        self.setObjectName("PaneFrame")
        self.setProperty("split", "true")
        self.setProperty("active", "false")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        header = QFrame()
        header.setObjectName("PaneHeader")
        header.setFixedHeight(28)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(8, 0, 4, 0)
        hl.setSpacing(2)
        self.title_label = QLabel("")
        self.title_label.setObjectName("PaneTitle")
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hl.addWidget(self.title_label, 1)
        self.unsplit_btn = IconButton("split", "Exit split view (Ctrl+Shift+S)", 24, 13, "text_muted")
        self.unsplit_btn.clicked.connect(lambda: browser.exit_split())
        self.close_btn = IconButton("close", "Close this tab", 24, 12, "text_muted", color_role_hover="red")
        self.close_btn.clicked.connect(lambda: browser.close_tab(browser.tab_index(tab)))
        hl.addWidget(self.unsplit_btn)
        hl.addWidget(self.close_btn)
        lay.addWidget(header)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        if tab is not None:
            self.body.addWidget(tab)
        lay.addLayout(self.body, 1)
        self.refresh(False)

    def refresh(self, active):
        self.setProperty("active", "true" if active else "false")
        repolish(self)
        self.title_label.setProperty("active", "true" if active else "false")
        repolish(self.title_label)
        if self.browser is not None and self.tab is not None:
            self.title_label.setText(self.browser._tab_label(self.tab))
            self.title_label.setToolTip(self.tab.tooltip_text() or "")

    def take_tab(self):
        tab = self.tab
        if tab is not None:
            self.body.removeWidget(tab)
            tab.setParent(None)
        self.tab = None
        return tab


# ----------------------------------------------------------- BrowserWindow
ZOOM_LEVELS = [25, 33, 50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500]


class BrowserWindow(QMainWindow):
    def __init__(self, context, private=False, initial_urls=None):
        super().__init__()
        self.context = context
        self.store = context.store
        self.theme = context.theme
        self.is_private = bool(private)
        self.profile = context.private_profile() if private else context.default_profile
        self.downloads = context.downloads_for(self.profile)
        self.tab_widgets = []
        self._action_icons = []
        self._fs_restore_max = False
        self._page_fullscreen = False
        self._hover_url = ""
        self._status_text = "Ready"
        self._find_open = False
        self._resize_cursor_widget = None
        self._resize_orig_cursor = None
        self._closed = False
        self.split_left = None
        self.split_right = None
        self.split_host = None
        self._split_panes = {}
        self._emoji_picker = None
        self._last_text_target = None

        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("BunbunGo Private" if self.is_private else "BunbunGo")
        self.setWindowIcon(QIcon(asset_path("icon.png")))
        self.setMinimumSize(760, 500)
        self.setAcceptDrops(True)

        self._build_ui()
        self._build_actions()
        self._connect_store()

        # window geometry
        restored = False
        geo = self.store.get("window_geometry")
        if geo:
            try:
                restored = self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except Exception:
                restored = False
        if not restored:
            self.resize(1180, 780)
            self._center_on_screen()
        self._start_maximized = bool(
            restored and not self.is_private and self.store.get("was_maximized")
        )

        # timers
        self.sweep_timer = QTimer(self)
        self.sweep_timer.setInterval(10_000)
        self.sweep_timer.timeout.connect(self.sweep_tabs)
        self.ram_timer = QTimer(self)
        self.ram_timer.setInterval(4_000)
        self.ram_timer.timeout.connect(self.update_ram)
        self.ram_timer.start()

        # initial tabs & chrome state
        self._open_initial_tabs(initial_urls or [])
        self._apply_initial_settings()
        self.refresh_bookmark_bar()
        self.refresh_downloads_button()
        self.refresh_shield()
        self._sync_max_button()
        self.update_ram()
        self.theme.changed.connect(self._on_theme_changed)
        self.context.register_window(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            app.focusChanged.connect(self._on_app_focus_changed)

    # ================================================================ UI
    def _center_on_screen(self):
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            x = g.x() + max(0, (g.width() - self.width()) // 2)
            y = g.y() + max(0, (g.height() - self.height()) // 2 - 20)
            self.move(x, y)

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        self._root = root

        # ---- title bar
        self.titlebar = TitleBar()
        self.titlebar.setObjectName("TitleBar")
        self.titlebar.setFixedHeight(40)
        tl = QHBoxLayout(self.titlebar)
        tl.setContentsMargins(6, 0, 0, 0)
        tl.setSpacing(2)

        self.logo_btn = LogoButton(30, 24)
        self.logo_btn.setToolTip("BunbunGo menu")
        self.logo_btn.clicked.connect(lambda: self.show_main_menu(self.logo_btn))
        tl.addWidget(self.logo_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.tabs = BunbunGoTabBar()
        self.tabs.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabMoved.connect(self._on_tab_moved)
        self.tabs.tabContextMenu.connect(self.show_tab_context_menu)
        self.tabs.newTabRequested.connect(lambda: self.new_tab(None, focus=True))
        self.tabs.stepRequested.connect(self.cycle_tab)
        tl.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignVCenter)

        self.new_tab_btn = IconButton("plus", "New tab (Ctrl+T)", 30, 16, "text_muted")
        self.new_tab_btn.clicked.connect(lambda: self.new_tab(None, focus=True))
        tl.addWidget(self.new_tab_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.drag_area = DragArea()
        self.drag_area.setMinimumWidth(24)
        tl.addWidget(self.drag_area, 1)

        self.private_badge = QLabel("Private")
        self.private_badge.setObjectName("PrivateBadge")
        self.private_badge.setVisible(self.is_private)
        tl.addWidget(self.private_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        tl.addSpacing(6)

        self.min_btn = IconButton("minimize", "Minimize", 38, 15, "text_muted")
        self.min_btn.clicked.connect(self.showMinimized)
        self.max_btn = IconButton("maximize", "Maximize", 38, 14, "text_muted")
        self.max_btn.clicked.connect(self.toggle_maximize)
        self.close_btn = IconButton("close", "Close", 38, 14, color_role="close")
        self.close_btn.clicked.connect(self.close)
        tl.addWidget(self.min_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        tl.addWidget(self.max_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        tl.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(self.titlebar)

        # ---- toolbar
        self.toolbar = QFrame()
        self.toolbar.setObjectName("Toolbar")
        self.toolbar.setFixedHeight(48)
        bl = QHBoxLayout(self.toolbar)
        bl.setContentsMargins(8, 5, 8, 5)
        bl.setSpacing(2)

        self.back_btn = IconButton("back", "Back (Alt+Left)", 34, 18)
        self.back_btn.clicked.connect(self.go_back)
        self.fwd_btn = IconButton("forward", "Forward (Alt+Right)", 34, 18)
        self.fwd_btn.clicked.connect(self.go_forward)
        self.reload_btn = IconButton("reload", "Reload (Ctrl+R)", 34, 17)
        self.reload_btn.clicked.connect(self.reload_or_stop)
        self.home_btn = IconButton("home", "New tab (Home)", 34, 18)
        self.home_btn.clicked.connect(self.go_home)
        bl.addWidget(self.back_btn)
        bl.addWidget(self.fwd_btn)
        bl.addWidget(self.reload_btn)
        bl.addWidget(self.home_btn)

        self.address = AddressBar(self.store)
        self.address.submitted.connect(self.navigate_text)
        self.address.bookmarkToggled.connect(self._toggle_bookmark)
        self.address.zoomResetRequested.connect(self.zoom_reset)
        self.address.escaped.connect(self.focus_current_content)
        self.address.securityClicked.connect(self._show_security_info)
        addr_wrap = QHBoxLayout()
        addr_wrap.setContentsMargins(4, 0, 4, 0)
        addr_wrap.addWidget(self.address)
        bl.addLayout(addr_wrap, 1)

        self.emoji_btn = IconButton("smile", "Emoji picker (Ctrl+Shift+.)", 34, 18)
        self.emoji_btn.clicked.connect(lambda: self.show_emoji_picker())
        self.shield_btn = IconButton("shield", "Ad blocker", 34, 17, "accent")
        self.shield_btn.clicked.connect(self.toggle_ad_blocker)
        self.split_btn = IconButton("split", "Split view (Ctrl+Shift+S)", 34, 18)
        self.split_btn.clicked.connect(self.toggle_split_view)
        self.downloads_btn = IconButton("download", "Downloads (Ctrl+J)", 34, 18)
        self.downloads_btn.clicked.connect(lambda: self.open_internal("downloads"))
        self.menu_btn = IconButton("menu", "Menu", 34, 18)
        self.menu_btn.clicked.connect(lambda: self.show_main_menu(self.menu_btn))
        bl.addWidget(self.emoji_btn)
        bl.addWidget(self.shield_btn)
        bl.addWidget(self.split_btn)
        bl.addWidget(self.downloads_btn)
        bl.addWidget(self.menu_btn)
        outer.addWidget(self.toolbar)

        # ---- progress line
        self.progress = ProgressLine()
        outer.addWidget(self.progress)

        # ---- bookmarks bar
        self.bookmark_bar = QFrame()
        self.bookmark_bar.setObjectName("BookmarkBar")
        self.bookmark_bar.setFixedHeight(36)
        bbl = QHBoxLayout(self.bookmark_bar)
        bbl.setContentsMargins(8, 2, 8, 2)
        bbl.setSpacing(0)
        self.bookmark_scroll = QScrollArea()
        self.bookmark_scroll.setWidgetResizable(True)
        self.bookmark_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.bookmark_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bookmark_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bookmark_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.bookmark_scroll.viewport().setAutoFillBackground(False)
        self.bookmark_scroll.setFixedHeight(31)
        self.bookmark_chips_host = QWidget()
        self.bookmark_chips_host.setStyleSheet("background: transparent;")
        self.bookmark_chips = QHBoxLayout(self.bookmark_chips_host)
        self.bookmark_chips.setContentsMargins(2, 0, 2, 0)
        self.bookmark_chips.setSpacing(2)
        self.bookmark_scroll.setWidget(self.bookmark_chips_host)
        bbl.addWidget(self.bookmark_scroll)
        outer.addWidget(self.bookmark_bar)

        # ---- find bar
        self.find_bar = FindBar()
        self.find_bar.searchChanged.connect(self._on_find_text_changed)
        self.find_bar.nextRequested.connect(self.find_next)
        self.find_bar.closed.connect(self.close_find)
        self.find_bar.hide()
        outer.addWidget(self.find_bar)

        # ---- content
        self.stack = QStackedWidget()
        self.stack.setObjectName("ContentArea")
        outer.addWidget(self.stack, 1)

        # ---- status bar
        self.status_bar = QFrame()
        self.status_bar.setObjectName("StatusBar")
        self.status_bar.setFixedHeight(24)
        sl = QHBoxLayout(self.status_bar)
        sl.setContentsMargins(10, 0, 10, 0)
        sl.setSpacing(10)
        self.status_left = QLabel("Ready")
        self.status_left.setObjectName("StatusText")
        self.status_left.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.ram_label = QLabel("")
        self.ram_label.setObjectName("StatusText")
        self.ram_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        sl.addWidget(self.status_left, 1)
        sl.addWidget(self.ram_label, 0)
        outer.addWidget(self.status_bar)

    def _build_actions(self):
        self.act_new_tab = self._make_action("New tab", "Ctrl+T", lambda: self.new_tab(None, focus=True), "plus")
        self.act_new_window = self._make_action("New window", "Ctrl+N", self.open_new_window, "window")
        self.act_private = self._make_action("New private window", "Ctrl+Shift+N", lambda: self.context.open_private_window(), "private", "accent", checkable=False)
        self.act_reopen = self._make_action("Reopen closed tab", "Ctrl+Shift+T", self.reopen_closed_tab, "history")
        self.act_close_tab = self._make_action("Close tab", "Ctrl+W", lambda: self.close_tab(self.current_index()), "close")
        self.act_focus_url = self._make_action("Open address bar", "Ctrl+L", self.focus_address, "search")
        self.act_back = self._make_action("Back", "Alt+Left", self.go_back, "back")
        self.act_forward = self._make_action("Forward", "Alt+Right", self.go_forward, "forward")
        self.act_reload = self._make_action("Reload", ["Ctrl+R", "F5"], self.reload_or_stop, "reload")
        self.act_hard_reload = self._make_action("Reload and bypass cache", "Ctrl+Shift+R", self.hard_reload)
        self.act_home = self._make_action("New tab / Home", "Alt+Home", self.go_home, "home")
        self.act_history = self._make_action("History", "Ctrl+H", lambda: self.open_internal("history"), "history")
        self.act_bookmarks = self._make_action("Bookmarks", "Ctrl+Shift+O", lambda: self.open_internal("bookmarks"), "bookmark", "pink")
        self.act_bbar = self._make_action("Show bookmarks bar", "Ctrl+Shift+B", self.toggle_bookmarks_bar, "bookmark")
        self.act_downloads = self._make_action("Downloads", "Ctrl+J", lambda: self.open_internal("downloads"), "download")
        self.act_extensions = self._make_action("Extensions & filters", "Ctrl+Shift+E", lambda: self.open_internal("extensions"), "puzzle", "yellow")
        self.act_ad_blocker = self._make_action("Toggle ad blocker", "Ctrl+Shift+A", self.toggle_ad_blocker, "shield")
        self.act_split = self._make_action("Split view", "Ctrl+Shift+S", self.toggle_split_view, "split")
        self.act_emoji = self._make_action("Emoji picker", ["Ctrl+Shift+.", "Ctrl+Alt+E"], self.show_emoji_picker, "smile")
        self.act_free_memory = self._make_action("Free memory now", None, lambda: self.free_memory_now(toast=True), "bolt")
        self.act_find = self._make_action("Find in page", "Ctrl+F", self.show_find, "search")
        self.act_find_next = self._make_action("Find next", "F3", lambda: self.find_next(False))
        self.act_find_prev = self._make_action("Find previous", "Shift+F3", lambda: self.find_next(True))
        self.act_zoom_in = self._make_action("Zoom in", ["Ctrl+Plus", "Ctrl+="], lambda: self.zoom_step(1), "zoom_in")
        self.act_zoom_out = self._make_action("Zoom out", "Ctrl+Minus", lambda: self.zoom_step(-1), "zoom_out")
        self.act_zoom_reset = self._make_action("Reset zoom", "Ctrl+0", self.zoom_reset)
        self.act_print = self._make_action("Print / Save as PDF…", "Ctrl+P", self.save_pdf, "external")
        self.act_save = self._make_action("Save page as…", "Ctrl+S", self.save_page, "download")
        self.act_source = self._make_action("View page source", "Ctrl+U", self.view_source, "window")
        self.act_fullscreen = self._make_action("Full screen", "F11", self.toggle_fullscreen, "maximize")
        self.act_settings = self._make_action("Settings", None, lambda: self.open_internal("settings"), "settings")
        self.act_about = self._make_action("About BunbunGo", None, lambda: self.open_internal("about"), "heart", "pink")
        self.act_quit = self._make_action("Quit BunbunGo", "Ctrl+Q", self.quit_app, "close", "red")
        self.act_next_tab = self._make_action("Next tab", ["Ctrl+Tab", "Ctrl+PageDown"], lambda: self.cycle_tab(1))
        self.act_prev_tab = self._make_action("Previous tab", ["Ctrl+Shift+Tab", "Ctrl+PageUp"], lambda: self.cycle_tab(-1))
        self._tab_number_actions = []
        for i in range(9):
            act = self._make_action(f"Tab {i + 1}", f"Ctrl+{i + 1}", lambda idx=i: self.select_tab_number(idx))
            self._tab_number_actions.append(act)
        # Initially disabled until a web view exists.
        self.act_back.setEnabled(False)
        self.act_forward.setEnabled(False)

    def _make_action(self, text, shortcuts, slot, icon_name=None, role="text", checkable=False):
        act = QAction(text, self)
        if shortcuts:
            if isinstance(shortcuts, str):
                shortcuts = [shortcuts]
            act.setShortcuts([QKeySequence(s) for s in shortcuts])
        if icon_name:
            act.setIcon(make_icon(icon_name, self.theme.color(role), 16))
            self._action_icons.append((act, icon_name, role))
        act.setCheckable(checkable)
        act.triggered.connect(lambda checked=False: slot())
        self.addAction(act)
        return act

    def _connect_store(self):
        self.store.settingsChanged.connect(self._on_setting_changed)
        self.store.bookmarksChanged.connect(self._on_bookmarks_changed)

    def _apply_initial_settings(self):
        self.bookmark_bar.setVisible(bool(self.store.get("bookmarks_bar")))
        self.status_bar.setVisible(bool(self.store.get("show_status_bar")))


    # ============================================================ tab helpers
    def current_index(self):
        idx = self.tabs.currentIndex()
        return idx if 0 <= idx < len(self.tab_widgets) else -1

    def current_tab(self):
        idx = self.current_index()
        return self.tab_widgets[idx] if idx >= 0 else None

    def tab_index(self, tab):
        try:
            return self.tab_widgets.index(tab)
        except ValueError:
            return -1

    # ============================================================ split view
    def split_active(self):
        return (
            self.split_host is not None
            and self.split_left is not None
            and self.split_right is not None
            and self.split_left is not self.split_right
            and self.split_left in self.tab_widgets
            and self.split_right in self.tab_widgets
        )

    def _visible_tabs(self):
        if self.split_active():
            return [self.split_left, self.split_right]
        cur = self.current_tab()
        return [cur] if cur is not None else []

    def enter_split(self, other_tab=None):
        """Show the current tab next to another tab, side by side."""
        cur = self.current_tab()
        if cur is None:
            return False
        if self.split_active():
            return True
        if other_tab is None:
            if len(self.tab_widgets) < 2:
                other_tab = self.new_tab(None, activate=False)
            else:
                idx = self.current_index()
                other_tab = self.tab_widgets[(idx + 1) % len(self.tab_widgets)]
        if other_tab is None or other_tab is cur or other_tab not in self.tab_widgets:
            return False
        li, ri = self.tab_index(cur), self.tab_index(other_tab)
        left, right = (cur, other_tab) if li <= ri else (other_tab, cur)
        for t in (left, right):
            if t.sleeping:
                t.wake()
            t.activate()
        host = QSplitter(Qt.Orientation.Horizontal)
        host.setObjectName("SplitHost")
        host.setChildrenCollapsible(False)
        host.setHandleWidth(4)
        self.split_left, self.split_right = left, right
        self.split_host = host
        self._split_panes = {}
        for tab in (left, right):
            self.stack.removeWidget(tab)
            pane = SplitPane(self, tab)
            self._split_panes[tab] = pane
            host.addWidget(pane)
        host.setStretchFactor(0, 1)
        host.setStretchFactor(1, 1)
        host.setSizes([10000, 10000])
        self.stack.addWidget(host)
        self.stack.setCurrentWidget(host)
        self.split_btn.set_icon_name("split", filled=True, color_role="accent", tip="Exit split view (Ctrl+Shift+S)")
        self._refresh_split_panes()
        self._on_current_tab_changed(self.current_index())
        QTimer.singleShot(0, self._balance_split)
        return True

    def _balance_split(self):
        host = self.split_host
        if host is None or not self.split_active():
            return
        try:
            total = host.width()
            if total > 20:
                host.setSizes([total // 2, total - total // 2])
        except RuntimeError:
            pass

    def exit_split(self):
        """Return both split tabs to the normal stacked layout."""
        if self.split_host is None and self.split_left is None and self.split_right is None:
            return
        left, right = self.split_left, self.split_right
        host = self.split_host
        panes = dict(self._split_panes)
        self.split_left = None
        self.split_right = None
        self.split_host = None
        self._split_panes = {}
        for pane in panes.values():
            try:
                pane.take_tab()
            except RuntimeError:
                pass
        if host is not None:
            self.stack.removeWidget(host)
            host.setParent(None)
            host.deleteLater()
        for tab in (left, right):
            if tab is not None and self.tab_index(tab) >= 0:
                self.stack.addWidget(tab)
        self.split_btn.set_icon_name("split", filled=False, color_role="text", tip="Split view (Ctrl+Shift+S)")
        cur = self.current_tab()
        if cur is not None:
            self.stack.setCurrentWidget(cur)
        visible = set(self._visible_tabs())
        now = time.monotonic()
        for t in self.tab_widgets:
            if t in visible:
                t.activate()
            else:
                t.deactivate(now)
        self.refresh_shield()

    def toggle_split_view(self):
        if self.split_active():
            self.exit_split()
            self.toast("Split view closed")
        elif self.enter_split(None):
            self.toast("Split view — click a pane to make it active")

    def _split_from_menu(self, index):
        if not (0 <= index < len(self.tab_widgets)):
            return
        tab = self.tab_widgets[index]
        if tab is self.current_tab():
            self.toggle_split_view()
        else:
            self.enter_split(tab)

    def replace_split_pane(self, tab):
        if not self.split_active() or tab is None or tab not in self.tab_widgets:
            return
        if tab in (self.split_left, self.split_right):
            return
        cur = self.current_tab()
        if cur is None or tab is cur:
            return
        self.exit_split()
        idx = self.tab_index(cur)
        if idx >= 0:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(idx)
            self.tabs.blockSignals(False)
        self.enter_split(tab)

    def sleep_tab_from_menu(self, tab):
        idx = self.tab_index(tab)
        if idx < 0:
            return
        if tab.sleep(force=True):
            self._refresh_tab(idx)
            self.toast("Tab is sleeping — memory freed")
        else:
            self.toast("This tab can't sleep right now")

    def _refresh_split_panes(self):
        if not self.split_active():
            return
        cur = self.current_tab()
        for tab, pane in list(self._split_panes.items()):
            try:
                pane.refresh(tab is cur)
            except RuntimeError:
                pass

    def _focus_pane(self, tab):
        if not self.split_active() or tab not in (self.split_left, self.split_right):
            return
        idx = self.tab_index(tab)
        if idx >= 0 and idx != self.tabs.currentIndex():
            self.tabs.setCurrentIndex(idx)

    def on_view_focused(self, tab):
        if self._closed or not self.split_active():
            return
        if tab in (self.split_left, self.split_right):
            self._focus_pane(tab)

    def _tab_for_widget(self, obj):
        w = obj
        for _ in range(14):
            if isinstance(w, TabContent):
                return w
            if not isinstance(w, QWidget) or isinstance(w, BrowserWindow):
                break
            w = w.parentWidget()
        return None

    # ============================================================== ad blocker
    def refresh_shield(self):
        if not hasattr(self, "shield_btn"):
            return
        enabled = bool(self.store.get("ad_blocker", True))
        self.shield_btn.set_icon_name(
            "shield" if enabled else "shield_off",
            color_role="accent" if enabled else "text_muted",
        )
        tab = self.current_tab()
        blocked = 0
        if enabled and tab is not None and tab.view is not None:
            try:
                blocked = self.context.blocker.blocked_for_url(tab.page_url_string())
            except Exception:
                blocked = 0
        if not enabled:
            tip = "Ad blocker is off — click to turn it on"
        elif blocked:
            tip = f"Ad blocker on — {blocked} request{'s' if blocked != 1 else ''} blocked on this page"
        else:
            tip = "Ad blocker is on — click to pause it"
        self.shield_btn.setToolTip(tip)
        try:
            self.act_ad_blocker.setText("Turn off ad blocker" if enabled else "Turn on ad blocker")
        except Exception:
            pass

    def toggle_ad_blocker(self):
        enabled = not bool(self.store.get("ad_blocker", True))
        self.store.set("ad_blocker", enabled)
        self.refresh_shield()
        self.toast("Ad blocker on" if enabled else "Ad blocker off")

    def refresh_extensions_page(self):
        # Keep the extensions page and settings summary in sync.
        for tab in list(self.tab_widgets):
            page = tab.native
            if page is None:
                continue
            refresh = getattr(page, "_refresh_extensions", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:
                    pass

    # ============================================================== emoji
    def _emoji_picker_widget(self):
        if self._emoji_picker is None:
            self._emoji_picker = EmojiPicker(self)
            self._emoji_picker.emojiChosen.connect(self._insert_emoji)
        return self._emoji_picker

    @staticmethod
    def _is_text_input(widget):
        return isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit))

    def _on_app_focus_changed(self, _old, new):
        """Remember the last text field so toolbar clicks don't lose the target."""
        if new is None:
            return
        try:
            picker = self._emoji_picker
            if picker is not None and (new is picker or picker.isAncestorOf(new)):
                return
            if new is self or not self.isAncestorOf(new):
                return
            if isinstance(new, QAbstractButton):
                return
            if self._is_text_input(new):
                self._last_text_target = new
            else:
                # Focus moved to page content / other chrome: don't reuse a
                # stale input field; the page's focused element gets it instead.
                self._last_text_target = None
        except RuntimeError:
            pass

    def show_emoji_picker(self, anchor=None, target=None):
        picker = self._emoji_picker_widget()
        if target is None:
            target = QApplication.focusWidget()
            if target is picker or (target is not None and picker.isAncestorOf(target)):
                target = None
            if not self._is_text_input(target):
                remembered = getattr(self, "_last_text_target", None)
                use_remembered = False
                if remembered is not None:
                    try:
                        use_remembered = (
                            self._is_text_input(remembered)
                            and remembered.isVisible()
                            and self.isAncestorOf(remembered)
                        )
                    except RuntimeError:
                        use_remembered = False
                target = remembered if use_remembered else None
        else:
            if target is picker or (target is not None and picker.isAncestorOf(target)):
                target = None
        self._emoji_target = target
        self._emoji_picker_target_tab = self.current_tab()
        picker.show_picker(anchor or self.emoji_btn, self.store.get("recent_emojis") or [])

    def _remember_emoji(self, emoji):
        recents = [e for e in (self.store.get("recent_emojis") or []) if e != emoji]
        recents.insert(0, emoji)
        self.store.set("recent_emojis", recents[:24])

    def _insert_emoji(self, emoji):
        self._remember_emoji(emoji)
        target = getattr(self, "_emoji_target", None)
        if target is not None:
            try:
                if isinstance(target, QLineEdit):
                    target.insert(emoji)
                    target.setFocus()
                    return
                if isinstance(target, QPlainTextEdit):
                    target.insertPlainText(emoji)
                    target.setFocus()
                    return
                if isinstance(target, QTextEdit):
                    target.insertPlainText(emoji)
                    target.setFocus()
                    return
            except RuntimeError:
                target = None
        # Insert into the active web page's focused input/contenteditable area.
        tab = self.current_tab()
        if tab is not None and tab.view is not None:
            js = (
                "(function(e){try{var a=document.activeElement;if(!a)return false;"
                "var tag=(a.tagName||'').toUpperCase();"
                "if(tag==='INPUT'||tag==='TEXTAREA'){"
                "var start=typeof a.selectionStart==='number'?a.selectionStart:a.value.length;"
                "var end=typeof a.selectionEnd==='number'?a.selectionEnd:start;"
                "if(a.value.slice(start,end)!==''||a.value.length===0||!a.value){"
                "try{if(document.execCommand('insertText',false,e)){a.dispatchEvent(new Event('input',{bubbles:true}));return true;}}catch(_e){}"
                "}"
                "a.value=a.value.slice(0,start)+e+a.value.slice(end);"
                "var pos=start+e.length;try{a.selectionStart=a.selectionEnd=pos;}catch(_2){}"
                "a.dispatchEvent(new Event('input',{bubbles:true}));return true;}"
                "if(a.isContentEditable){try{if(document.execCommand('insertText',false,e))return true;}catch(_3){}"
                "var sel=window.getSelection();if(sel&&sel.rangeCount){var r=sel.getRangeAt(0);"
                "r.deleteContents();var t=document.createTextNode(e);r.insertNode(t);r.setStartAfter(t);r.collapse(true);"
                "sel.removeAllRanges();sel.addRange(r);return true;}}"
                "return false;}catch(_4){return false;}})"
            )
            import json as _json

            try:
                tab.view.page().runJavaScript(
                    f"({js})({_json.dumps(emoji)})",
                    lambda ok, b=self: b._emoji_js_done(bool(ok), emoji),
                )
                return
            except Exception:
                pass
        self._emoji_copied(emoji)

    def _emoji_js_done(self, ok, emoji):
        if ok:
            self.focus_current_content()
        else:
            self._emoji_copied(emoji)

    def _emoji_copied(self, emoji):
        try:
            QApplication.clipboard().setText(emoji)
        except Exception:
            pass
        self.toast(f"{emoji} copied — paste with Ctrl+V")

    def _search_for(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.new_tab(self.store.search_url(text), activate=True, focus=False)

    def _copy_text(self, text):
        try:
            QApplication.clipboard().setText(text or "")
        except Exception:
            pass

    def create_native_page(self, name):
        if name == "history":
            return HistoryPage(self)
        if name == "bookmarks":
            return BookmarksPage(self)
        if name == "downloads":
            return DownloadsPage(self)
        if name == "extensions":
            return ExtensionsPage(self)
        if name == "settings":
            return SettingsPage(self)
        if name == "about":
            return AboutPage(self)
        return NewTabPage(self)

    def _tab_label(self, tab):
        title = " ".join((tab.title or "").split())
        if not title:
            url = tab.page_url_string()
            if url.startswith("bunbungo://"):
                return INTERNAL_TITLES.get(tab.internal_name or "", "New tab")
            title = self.store.pretty_url(url) or "New tab"
        if len(title) > 80:
            title = title[:79] + "…"
        return title

    def _tab_icon(self, tab):
        if tab.view is None and tab.internal_name:
            role = INTERNAL_COLORS.get(tab.internal_name, "accent")
            name = INTERNAL_ICONS.get(tab.internal_name, "bunbungo")
            return make_icon(name, self.theme.color(role), 16, filled=(name == "bookmark"))
        if tab.favicon is not None:
            try:
                if not tab.favicon.isNull():
                    return tab.favicon
            except Exception:
                pass
        return make_icon("globe", self.theme.color("text_muted"), 16)

    def _refresh_tab(self, index):
        if not (0 <= index < len(self.tab_widgets)):
            return
        tab = self.tab_widgets[index]
        self.tabs.setTabText(index, self._tab_label(tab))
        self.tabs.setTabIcon(index, self._tab_icon(tab))
        self.tabs.setTabToolTip(index, tab.tooltip_text())
        if self.split_active() and tab in self._split_panes:
            try:
                self._split_panes[tab].refresh(tab is self.current_tab())
            except RuntimeError:
                pass

    def _arg_to_url(self, raw):
        raw = (raw or "").strip()
        if not raw:
            return None
        if os.path.exists(raw):
            return QUrl.fromLocalFile(os.path.abspath(raw))
        return self.store.to_url(raw)

    def _open_initial_tabs(self, urls):
        session = None
        if not self.is_private and self.store.get("restore_session"):
            session = self.store.load_session()
        restored = False
        if session:
            for entry in session.get("tabs", []):
                u = self.store.to_url(entry.get("url") or "")
                if u is None:
                    continue
                self.new_tab(u, activate=False)
                restored = True
            if restored:
                idx = max(0, min(session.get("active", 0), len(self.tab_widgets) - 1))
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(idx)
                self.tabs.blockSignals(False)
                self._on_current_tab_changed(idx)
                split_idx = session.get("split")
                if isinstance(split_idx, int) and 0 <= split_idx < len(self.tab_widgets):
                    partner = self.tab_widgets[split_idx]
                    if partner is not self.tab_widgets[idx]:
                        self.enter_split(partner)
        urls = [u for u in urls if u]
        if urls:
            start = 0
            if not self.tab_widgets:
                u = self._arg_to_url(urls[0])
                if u is not None:
                    self.new_tab(u, activate=True)
                    start = 1
            for raw in urls[start:]:
                u = self._arg_to_url(raw)
                if u is not None:
                    self.new_tab(u, activate=True)
        if not self.tab_widgets:
            self.new_tab(None, activate=True)

    def new_tab(self, url=None, activate=True, focus=False, index=None):
        tab = TabContent(self)
        pos = len(self.tab_widgets) if index is None else max(0, min(index, len(self.tab_widgets)))
        self.tab_widgets.insert(pos, tab)
        self.tabs.blockSignals(True)
        self.tabs.insertTab(pos, self._tab_icon(tab), self._tab_label(tab))
        self.tabs.setTabToolTip(pos, tab.tooltip_text())
        self._install_tab_close_button(pos, tab)
        self.tabs.blockSignals(False)
        self.tabs.relayout_tabs()
        self._update_tabs_budget()
        self.stack.addWidget(tab)
        self._refresh_tab(pos)
        if not activate and self.tabs.count() > 1:
            tab.hidden_since = time.monotonic()
        target = self.store.to_url(url) if isinstance(url, str) else url
        if target is not None and target.toString() != "bunbungo://newtab":
            tab.navigate(target)
            idx = self.tab_index(tab)
            if idx >= 0:
                self._refresh_tab(idx)
        if activate or self.tabs.count() == 1:
            if self.tabs.currentIndex() != pos:
                self.tabs.blockSignals(True)
                self.tabs.setCurrentIndex(pos)
                self.tabs.blockSignals(False)
            self._on_current_tab_changed(pos)
        if focus and activate:
            QTimer.singleShot(0, self.focus_current_content)
        return tab

    def _install_tab_close_button(self, index, tab):
        btn = IconButton("close", "Close tab", 22, 11, "text_faint", color_role_hover="red")
        btn.clicked.connect(lambda: self.close_tab(self.tab_index(tab)))
        self.tabs.setTabButton(index, QTabBar.ButtonPosition.RightSide, btn)

    def close_tab(self, index):
        if not (0 <= index < len(self.tab_widgets)):
            return
        if len(self.tab_widgets) <= 1:
            self.close()
            return
        tab = self.tab_widgets[index]
        was_current = index == self.current_index()
        if self.split_active() and tab in (self.split_left, self.split_right):
            self.exit_split()
            was_current = True
        if not self.is_private:
            url_str = tab.page_url_string()
            if url_str.startswith(("http://", "https://")):
                self.context.push_closed_tab(url_str, tab.title)
        self.tab_widgets.pop(index)
        self.tabs.blockSignals(True)
        self.tabs.removeTab(index)
        new_idx = self.tabs.currentIndex()
        self.tabs.blockSignals(False)
        self.tabs.relayout_tabs()
        self._update_tabs_budget()
        self.stack.removeWidget(tab)
        tab.dispose()
        tab.hide()
        tab.setParent(None)
        tab.deleteLater()
        if was_current and 0 <= new_idx < len(self.tab_widgets):
            self._on_current_tab_changed(new_idx)

    def _on_tab_moved(self, from_index, to_index):
        if 0 <= from_index < len(self.tab_widgets) and 0 <= to_index < len(self.tab_widgets):
            tab = self.tab_widgets.pop(from_index)
            self.tab_widgets.insert(to_index, tab)

    def select_tab(self, index):
        if 0 <= index < len(self.tab_widgets) and index != self.tabs.currentIndex():
            self.tabs.setCurrentIndex(index)

    def select_tab_number(self, i):
        n = len(self.tab_widgets)
        if n <= 0:
            return
        if i >= 8:
            self.select_tab(n - 1)
        else:
            self.select_tab(min(i, n - 1))

    def cycle_tab(self, delta):
        n = len(self.tab_widgets)
        if n <= 1:
            return
        self.select_tab((self.current_index() + delta) % n)

    def reopen_closed_tab(self):
        entry = self.context.pop_closed_tab()
        if entry is None:
            self.toast("No recently closed tabs")
            return
        self.new_tab(entry["url"], activate=True, focus=True)

    def _on_current_tab_changed(self, index):
        if not (0 <= index < len(self.tab_widgets)):
            return
        if self._closed:
            return
        tab = self.tab_widgets[index]
        if self.split_active() and tab not in (self.split_left, self.split_right):
            # Selecting a third tab leaves split view.
            self.exit_split()
        if self.split_active():
            self.stack.setCurrentWidget(self.split_host)
        else:
            self.stack.setCurrentWidget(tab)
        visible = self._visible_tabs()
        for t in visible:
            t.activate()
        now = time.monotonic()
        for other in self.tab_widgets:
            if other not in visible:
                other.deactivate(now)
        if self.split_active():
            self._refresh_split_panes()
        self.refresh_shield()
        # close find bar when switching pages
        if self._find_open:
            self.close_find()
        # chrome state
        self.address.set_url(tab.url)
        self._update_bookmark_state()
        self._update_nav_buttons()
        self._update_zoom_ui()
        self._hover_url = ""
        if tab.loading and tab.view is not None:
            self.progress.start()
            self.progress.set_progress(max(tab.last_progress, 12))
            self.reload_btn.set_icon_name("close", tip="Stop loading (Esc)")
            self._set_status("Loading…")
        else:
            self.progress.abort()
            self.reload_btn.set_icon_name("reload", tip="Reload (Ctrl+R)")
            self._set_status("Ready")
        self._update_window_title()
        QTimer.singleShot(0, lambda t=tab: self._focus_if_current(t))

    def _focus_if_current(self, tab):
        if self._closed:
            return
        if self.current_tab() is tab and not self.address.input.hasFocus():
            tab.focus_default()

    def open_internal(self, name):
        url = QUrl("bunbungo://" + name)
        tab = self.current_tab()
        if tab is not None and tab.is_newtab():
            tab.navigate(url)
            self.focus_current_content()
        else:
            self.new_tab(url, activate=True, focus=True)

    def open_new_window(self):
        win = BrowserWindow(self.context)
        show_window(win)
        return win

    def focus_address(self):
        self.address.focus_url()

    def focus_current_content(self):
        tab = self.current_tab()
        if tab is not None:
            tab.focus_default()

    # ====================================================== tab signal slots
    def on_tab_internal(self, tab):
        idx = self.tab_index(tab)
        if idx < 0:
            return
        self._refresh_tab(idx)
        if tab is self.current_tab():
            self.address.set_url(tab.url, force=True)
            self._update_bookmark_state()
            self._update_nav_buttons()
            self._update_zoom_ui()
            self.progress.abort()
            self.reload_btn.set_icon_name("reload", tip="Reload (Ctrl+R)")
            self._hover_url = ""
            self._set_status("Ready")
            self._update_window_title()

    def on_tab_url(self, tab, url):
        if tab.view is None or tab.sleeping:
            return
        tab.url = url
        idx = self.tab_index(tab)
        if idx < 0:
            return
        self._refresh_tab(idx)
        if tab is self.current_tab():
            self.address.set_url(url, force=not self.address.input.hasFocus())
            self._update_bookmark_state()
            self._update_nav_buttons()
            self._update_window_title()
            self.refresh_shield()

    def on_tab_title(self, tab, title):
        if tab.view is None or tab.sleeping:
            return
        tab.title = (title or "").strip() or self.store._title_from_url(tab.page_url_string())
        idx = self.tab_index(tab)
        if idx < 0:
            return
        self._refresh_tab(idx)
        if tab is self.current_tab():
            self._update_window_title()

    def on_tab_icon(self, tab, icon):
        if tab.view is None or tab.sleeping:
            return
        tab.favicon = icon if (icon is not None and not icon.isNull()) else None
        idx = self.tab_index(tab)
        if idx >= 0:
            self._refresh_tab(idx)

    def on_tab_load_started(self, tab):
        if self.tab_index(tab) < 0 or tab.view is None or tab.sleeping:
            return
        tab.loading = True
        tab.last_progress = 0
        if tab is self.current_tab():
            self.progress.start()
            self.reload_btn.set_icon_name("close", tip="Stop loading (Esc)")
            self._hover_url = ""
            self._set_status("Loading…")
            self._update_nav_buttons()

    def on_tab_load_progress(self, tab, p):
        if tab.view is None or tab.sleeping:
            return
        tab.last_progress = p
        if tab is self.current_tab():
            self.progress.set_progress(p)

    def on_tab_load_finished(self, tab, ok):
        if tab.view is None or tab.sleeping:
            return
        tab.loading = False
        idx = self.tab_index(tab)
        if idx < 0:
            return
        if tab is self.current_tab():
            self.progress.finish()
            self.reload_btn.set_icon_name("reload", tip="Reload (Ctrl+R)")
            self._set_status("Ready")
            self._update_nav_buttons()
            self._update_zoom_ui()
            self.refresh_shield()
        if not self.is_private and tab.view is not None:
            url = tab.page_url_string()
            if ok and url.startswith(("http://", "https://")):
                self.store.add_visit(url, tab.title)

    # ============================================================== navigation
    def navigate_text(self, text):
        url = self.store.to_url(text)
        if url is None:
            return
        tab = self.current_tab()
        if tab is None:
            self.new_tab(url, activate=True, focus=True)
            return
        tab.navigate(url)
        QTimer.singleShot(0, self.focus_current_content)

    def go_back(self):
        tab = self.current_tab()
        if tab is not None and tab.view is not None:
            tab.view.back()

    def go_forward(self):
        tab = self.current_tab()
        if tab is not None and tab.view is not None:
            tab.view.forward()

    def reload_or_stop(self):
        tab = self.current_tab()
        if tab is None:
            return
        if tab.view is None:
            if tab.internal_name == "newtab":
                tab.focus_default()
            return
        if tab.loading:
            tab.view.stop()
        else:
            tab.view.reload()

    def hard_reload(self):
        tab = self.current_tab()
        if tab is not None and tab.view is not None:
            tab.view.page().triggerAction(QWebEnginePage.WebAction.ReloadAndBypassCache)

    def go_home(self):
        tab = self.current_tab()
        if tab is None:
            self.new_tab(None, activate=True, focus=True)
            return
        if tab.view is None and tab.internal_name == "newtab":
            tab.focus_default()
            return
        tab.navigate(HOME_URL)
        QTimer.singleShot(0, self.focus_current_content)

    # ============================================================== chrome state
    def _update_window_title(self):
        tab = self.current_tab()
        base = "BunbunGo Private" if self.is_private else "BunbunGo"
        if tab is None or (tab.view is None and tab.internal_name in ("newtab", None)):
            self.setWindowTitle(base)
            return
        title = " ".join((tab.title or "").split())
        if len(title) > 60:
            title = title[:57] + "…"
        if title:
            self.setWindowTitle(f"{title} — {base}")
        else:
            self.setWindowTitle(base)

    def _update_nav_buttons(self):
        tab = self.current_tab()
        can_back = can_fwd = False
        has_view = tab is not None and tab.view is not None
        if has_view:
            try:
                h = tab.view.history()
                can_back = h.canGoBack()
                can_fwd = h.canGoForward()
            except Exception:
                can_back = can_fwd = False
        self.back_btn.setEnabled(can_back)
        self.fwd_btn.setEnabled(can_fwd)
        self.act_back.setEnabled(can_back)
        self.act_forward.setEnabled(can_fwd)
        self.reload_btn.setEnabled(has_view)
        self.act_reload.setEnabled(has_view)
        self.act_hard_reload.setEnabled(has_view)
        self.act_print.setEnabled(has_view)
        self.act_save.setEnabled(has_view)
        self.act_source.setEnabled(has_view)
        self.act_zoom_in.setEnabled(has_view)
        self.act_zoom_out.setEnabled(has_view)
        self.act_zoom_reset.setEnabled(has_view)

    def _update_bookmark_state(self):
        tab = self.current_tab()
        if tab is not None and tab.view is not None:
            url = tab.page_url_string()
            self.address.set_bookmarked(self.store.is_bookmarked(url) if url.startswith(("http://", "https://")) else False)
        else:
            self.address.set_bookmarked(False)

    def _update_zoom_ui(self):
        tab = self.current_tab()
        pct = tab.zoom_percent() if (tab is not None and tab.view is not None) else 100
        self.address.set_zoom(pct)

    def _toggle_bookmark(self, url):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            self.toast("Bookmarks work on web pages")
            return
        current = tab.page_url_string()
        if not current.startswith(("http://", "https://")):
            self.toast("Bookmarks work on web pages")
            return
        if self.store.is_bookmarked(current):
            self.store.remove_bookmark(current)
            self.toast("Bookmark removed")
        else:
            self.store.add_bookmark(current, tab.title)
            self.toast("Bookmark added")
        self._update_bookmark_state()

    def _remove_bookmark(self, url):
        self.store.remove_bookmark(url)
        self.toast("Bookmark removed")

    def _on_bookmarks_changed(self):
        self.refresh_bookmark_bar()
        self._update_bookmark_state()

    def refresh_bookmark_bar(self):
        clear_layout(self.bookmark_chips)
        if not self.store.bookmarks:
            lbl = QLabel("Bookmarks you add appear here — press Ctrl+D on any page")
            lbl.setObjectName("StatusText")
            lbl.setStyleSheet("background: transparent; padding-left: 6px;")
            self.bookmark_chips.addWidget(lbl)
        else:
            for b in self.store.bookmarks[:30]:
                chip = BookmarkChip(b)
                chip.activated.connect(self.navigate_text)
                chip.removeRequested.connect(self._remove_bookmark)
                self.bookmark_chips.addWidget(chip)
        self.bookmark_chips.addStretch(1)

    def refresh_downloads_button(self):
        try:
            active = sum(1 for i in self.downloads.items if i.is_active)
        except RuntimeError:
            return
        if active:
            self.downloads_btn.setToolTip(f"Downloads — {active} active (Ctrl+J)")
        else:
            self.downloads_btn.setToolTip("Downloads (Ctrl+J)")

    def toggle_bookmarks_bar(self):
        self.store.set("bookmarks_bar", not bool(self.store.get("bookmarks_bar")))

    # ============================================================== zoom
    def zoom_step(self, direction):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            return
        pct = tab.zoom_percent()
        if direction > 0:
            nxt = next((l for l in ZOOM_LEVELS if l > pct + 1), ZOOM_LEVELS[-1])
        else:
            nxt = next((l for l in reversed(ZOOM_LEVELS) if l < pct - 1), ZOOM_LEVELS[0])
        if nxt == pct:
            return
        tab.set_zoom_factor(nxt / 100.0)
        self._update_zoom_ui()
        self.toast(f"Zoom {nxt}%")

    def zoom_reset(self):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            return
        if tab.zoom_percent() == 100:
            return
        tab.set_zoom_factor(1.0)
        self._update_zoom_ui()
        self.toast("Zoom reset to 100%")

    def _show_security_info(self):
        mode, url = self.address.security_info()
        if mode == "secure":
            self.toast("Secure connection — this page uses HTTPS")
        elif mode == "insecure":
            self.toast("Not secure — this page uses plain HTTP")
        elif mode == "internal":
            self.toast("BunbunGo page — stored on this device")
        elif mode == "newtab":
            self.toast("BunbunGo — hop lightly across the web")
        else:
            self.toast(url or "Page info")

    # ============================================================== status bar
    def _set_status(self, text):
        self._status_text = text or "Ready"
        self._apply_status()

    def set_hover_url(self, url):
        self._hover_url = (url or "").strip()
        self._apply_status()

    def _apply_status(self):
        text = self._hover_url or self._status_text or "Ready"
        width = self.status_left.width() - 4
        if width > 20:
            text = elide(text, self.status_left.font(), width)
        if self.status_left.text() != text:
            self.status_left.setText(text)

    def _update_tabs_budget(self):
        try:
            fixed = (
                self.logo_btn.width()
                + self.new_tab_btn.width()
                + self.min_btn.width()
                + self.max_btn.width()
                + self.close_btn.width()
            )
            if not self.private_badge.isHidden():
                fixed += self.private_badge.width() + 6
            budget = max(120, self.width() - 2 - fixed - 16 - 24)
            self.tabs.set_width_budget(budget)
        except RuntimeError:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._update_tabs_budget)
        QTimer.singleShot(0, self.tabs.relayout_tabs)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_status()
        self._update_tabs_budget()

    def toast(self, text):
        self.context.toast(text)


    # ============================================================== menus
    def _exec_menu_clamped(self, menu, pos):
        menu.adjustSize()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        if screen is not None:
            g = screen.availableGeometry()
            x = max(g.left() + 4, min(pos.x(), g.right() - menu.width() - 4))
            y = pos.y()
            if y + menu.height() > g.bottom() - 4:
                y = max(g.top() + 4, g.bottom() - menu.height() - 4)
            pos = QPoint(x, y)
        menu.exec(pos)

    def _populate_main_menu(self, menu):
        menu.addAction(self.act_new_tab)
        menu.addAction(self.act_new_window)
        menu.addAction(self.act_private)
        menu.addAction(self.act_reopen)
        menu.addSeparator()
        menu.addAction(self.act_history)
        menu.addAction(self.act_bookmarks)
        menu.addAction(self.act_downloads)
        menu.addAction(self.act_extensions)
        menu.addAction(self.act_emoji)
        menu.addAction(self.act_free_memory)
        menu.addSeparator()
        menu.addAction(self.act_split)
        menu.addAction(self.act_ad_blocker)
        menu.addSeparator()
        menu.addAction(self.act_find)
        zoom_menu = menu.addMenu(make_icon("zoom_in", self.theme.color("text_muted"), 16), "Zoom")
        zoom_menu.addAction(self.act_zoom_in)
        zoom_menu.addAction(self.act_zoom_out)
        zoom_menu.addAction(self.act_zoom_reset)
        menu.addAction(self.act_fullscreen)
        menu.addSeparator()
        menu.addAction(self.act_bbar)
        menu.addAction(self.act_settings)
        menu.addAction(self.act_about)
        menu.addSeparator()
        menu.addAction(self.act_quit)

    def show_main_menu(self, anchor):
        menu = QMenu(self)
        self._populate_main_menu(menu)
        menu.adjustSize()
        if anchor is self.menu_btn:
            pos = anchor.mapToGlobal(QPoint(anchor.width() - menu.width(), anchor.height() + 4))
        else:
            pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        self._exec_menu_clamped(menu, pos)

    def show_tab_context_menu(self, index, global_pos):
        if not (0 <= index < len(self.tab_widgets)):
            return
        tab = self.tab_widgets[index]
        t = self.theme
        muted = t.color("text_muted")
        menu = QMenu(self)

        def add(text, icon_name, slot, enabled=True, role=None):
            act = menu.addAction(make_icon(icon_name, t.color(role) if role else muted, 15), text)
            act.setEnabled(enabled)
            act.triggered.connect(lambda checked=False: slot())
            return act

        add("New tab to the right", "plus", lambda: self.new_tab(None, activate=True, index=index + 1, focus=True))
        if tab.view is not None:
            add("Reload", "reload", lambda: tab.view.reload())
        add("Duplicate", "copy", lambda: self.new_tab(tab.page_url_string(), activate=True, index=index + 1, focus=True))
        url_str = tab.page_url_string()
        add(
            "Copy page address",
            "copy",
            lambda: QApplication.clipboard().setText(url_str),
            enabled=bool(url_str and not url_str.startswith("bunbungo://")),
        )
        menu.addSeparator()
        if self.split_active():
            if tab in (self.split_left, self.split_right):
                add("Exit split view", "split", self.exit_split)
            else:
                add("Open in split view", "split", lambda: self.replace_split_pane(tab))
        else:
            add("Open in split view", "split", lambda: self._split_from_menu(index))
        visible = self._visible_tabs()
        if tab.view is not None:
            add(
                "Sleep tab (free memory)",
                "moon",
                lambda: self.sleep_tab_from_menu(tab),
                enabled=tab not in visible,
            )
        elif tab.sleeping:
            add("Tab is sleeping — memory freed", "moon", lambda: None, enabled=False)
        menu.addSeparator()
        add("Close tab", "close", lambda: self.close_tab(index))
        add(
            "Close other tabs",
            "trash",
            lambda: self._close_other_tabs(index),
            enabled=len(self.tab_widgets) > 1,
            role="red",
        )
        self._exec_menu_clamped(menu, global_pos)

    def _close_other_tabs(self, keep_index):
        if not (0 <= keep_index < len(self.tab_widgets)):
            return
        keep = self.tab_widgets[keep_index]
        for i in range(len(self.tab_widgets) - 1, -1, -1):
            if self.tab_widgets[i] is not keep:
                self.close_tab(i)
        self.select_tab(self.tab_index(keep))

    def show_page_context_menu(self, view, global_pos):
        page = view.page()
        try:
            req = view.lastContextMenuRequest()
        except Exception:
            req = None
        t = self.theme
        muted = t.color("text_muted")
        WA = QWebEnginePage.WebAction
        menu = QMenu(self)

        def add(text, icon_name, slot, enabled=True, role=None):
            act = menu.addAction(make_icon(icon_name, t.color(role) if role else muted, 15), text)
            act.setEnabled(enabled)
            act.triggered.connect(lambda checked=False: slot())
            return act

        def add_action(text, icon_name, action, enabled=True):
            return add(text, icon_name, lambda: page.triggerAction(action), enabled=enabled)

        def edit_flag(name):
            try:
                return bool(req.editFlags() & getattr(QWebEngineContextMenuRequest.EditFlag, name))
            except Exception:
                return False

        selected_text = ""
        if req is not None:
            try:
                selected_text = req.selectedText() or ""
            except Exception:
                selected_text = ""

        def copy_selection():
            if selected_text:
                self._copy_text(selected_text)
            else:
                page.triggerAction(WA.Copy)

        link_url = ""
        if req is not None:
            try:
                u = req.linkUrl()
                if u.isValid() and not u.isEmpty() and not u.toString().startswith("javascript:"):
                    link_url = u.toString()
            except Exception:
                link_url = ""
        if link_url:
            add("Open link in new tab", "external", lambda: self.new_tab(QUrl(link_url), activate=False), role="accent")
            add("Open link in private window", "private", lambda: self.context.open_private_window([link_url]))
            add("Copy link address", "copy", lambda: self._copy_text(link_url))
            menu.addSeparator()

        media_url = ""
        if req is not None:
            try:
                if req.mediaType() == QWebEngineContextMenuRequest.MediaType.MediaTypeImage:
                    mu = req.mediaUrl()
                    if mu.isValid() and not mu.isEmpty():
                        media_url = mu.toString()
            except Exception:
                media_url = ""
        if media_url:
            add("Open image in new tab", "external", lambda: self.new_tab(QUrl(media_url), activate=False))
            add("Copy image", "copy", lambda: page.triggerAction(WA.CopyImageToClipboard))
            add("Save image", "download", lambda: page.triggerAction(WA.DownloadImageToDisk))
            add("Copy image address", "copy", lambda: self._copy_text(media_url))
            menu.addSeparator()

        editable = False
        if req is not None:
            try:
                editable = bool(req.isContentEditable())
            except Exception:
                editable = False
            if not editable:
                editable = any(edit_flag(n) for n in ("CanPaste", "CanCut", "CanDelete", "CanUndo", "CanRedo"))
        snippet = " ".join((selected_text or "").split())
        if editable:
            add("Cut", "copy", lambda: page.triggerAction(WA.Cut), enabled=bool(selected_text) or edit_flag("CanCut"))
            add("Copy", "copy", copy_selection, enabled=bool(selected_text) or edit_flag("CanCopy"))
            add("Paste", "clipboard", lambda: page.triggerAction(WA.Paste))
            add("Paste as plain text", "clipboard", lambda: page.triggerAction(WA.PasteAndMatchStyle))
            add("Select all", "check", lambda: page.triggerAction(WA.SelectAll))
            if snippet:
                label = snippet[:28] + ("…" if len(snippet) > 28 else "")
                add(f"Search the web for “{label}”", "search", lambda: self._search_for(selected_text))
            menu.addSeparator()
        else:
            if snippet:
                label = snippet[:28] + ("…" if len(snippet) > 28 else "")
                add("Copy", "copy", copy_selection, role="accent")
                add(f"Search the web for “{label}”", "search", lambda: self._search_for(selected_text))
                menu.addSeparator()
            add_action("Select all", "check", WA.SelectAll)
            try:
                h = view.history()
                can_back = h.canGoBack()
                can_fwd = h.canGoForward()
            except Exception:
                can_back = can_fwd = False
            add_action("Back", "back", WA.Back, can_back)
            add_action("Forward", "forward", WA.Forward, can_fwd)
            add_action("Reload", "reload", WA.Reload)
            menu.addSeparator()
            add_action("Save page as…", "download", WA.SavePage)
            add("Print / Save as PDF…", "external", self.save_pdf)
            add_action("View page source", "window", WA.ViewSource)
            menu.addSeparator()
        web_url = view.url().toString()
        if web_url.startswith(("http://", "https://")):
            bookmarked = self.store.is_bookmarked(web_url)
            add(
                "Remove bookmark" if bookmarked else "Bookmark this page",
                "star_filled" if bookmarked else "star",
                lambda: self._toggle_bookmark(web_url),
                role="pink",
            )
            add("Copy page address", "copy", lambda: self._copy_text(web_url))
            menu.addSeparator()
        add_action("Inspect element", "settings", WA.InspectElement)
        self._exec_menu_clamped(menu, global_pos)

    # ============================================================== find bar
    def show_find(self):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            self.toast("Find works on web pages")
            return
        self._find_open = True
        self.find_bar.show()
        text = self.find_bar.input.text()
        self.find_bar.open(text or "")
        if self.find_bar.input.text():
            self._run_find(self.find_bar.input.text(), False)

    def close_find(self):
        was_open = self._find_open or self.find_bar.isVisible()
        self._find_open = False
        self.find_bar.close_bar()
        self.find_bar.hide()
        if was_open:
            tab = self.current_tab()
            if tab is not None and tab.view is not None:
                try:
                    tab.view.findText("")
                except Exception:
                    pass
            self.focus_current_content()

    def _on_find_text_changed(self, text, backward):
        if self._find_open:
            self._run_find(text, backward)

    @staticmethod
    def _find_flags(backward):
        flag = getattr(QWebEnginePage, "FindFlag", None)
        if flag is not None:
            return flag.FindBackward if backward else flag(0)
        return 0

    def _run_find(self, text, backward):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            return
        if not text:
            try:
                tab.view.findText("")
            except Exception:
                pass
            self.find_bar.set_result(0, 0, False)
            return
        try:
            tab.view.findText(text, self._find_flags(backward))
        except Exception:
            pass

    def find_next(self, backward):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            return
        if not self._find_open:
            self.show_find()
            return
        text = self.find_bar.input.text()
        if text:
            self._run_find(text, backward)

    def on_find_finished(self, tab, result):
        if tab is not self.current_tab() or not self._find_open:
            return
        text = self.find_bar.input.text()
        try:
            total = result.numberOfMatches()
            active = result.activeMatch()
        except Exception:
            total, active = 0, 0
        self.find_bar.set_result(active + 1, total, bool(text))

    # ============================================================== print/save
    @staticmethod
    def _safe_title(title):
        keep = []
        for ch in (title or ""):
            if ch.isalnum() or ch in " -_.":
                keep.append(ch)
            elif ch in "/\\:*?\"<>|":
                keep.append("_")
        out = "".join(keep).strip(" .")
        return out[:60] or "page"

    def save_pdf(self):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            self.toast("Not available on BunbunGo pages")
            return
        downloads = os.path.abspath(os.path.expanduser(self.store.get("download_dir") or "~/Downloads"))
        try:
            os.makedirs(downloads, exist_ok=True)
        except OSError:
            pass
        suggested = os.path.join(downloads, self._safe_title(tab.title) + ".pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Save as PDF", suggested, "PDF files (*.pdf)")
        if not path:
            self.focus_current_content()
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        page = tab.view.page()

        def finished(file_path, ok):
            try:
                page.pdfPrintingFinished.disconnect(finished)
            except Exception:
                pass
            if ok:
                self.toast(f"Saved PDF to {os.path.basename(file_path)}")
            else:
                self.toast("Could not save PDF")

        page.pdfPrintingFinished.connect(finished)
        try:
            page.printToPdf(path)
        except Exception:
            try:
                page.pdfPrintingFinished.disconnect(finished)
            except Exception:
                pass
            self.toast("Could not save PDF")
        self.focus_current_content()

    def save_page(self):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            self.toast("Not available on BunbunGo pages")
            return
        tab.view.page().triggerAction(QWebEnginePage.WebAction.SavePage)

    def view_source(self):
        tab = self.current_tab()
        if tab is None or tab.view is None:
            self.toast("Not available on BunbunGo pages")
            return
        tab.view.page().triggerAction(QWebEnginePage.WebAction.ViewSource)

    # ============================================================== window state
    def toggle_maximize(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        elif self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_max_button()

    def _sync_max_button(self):
        if not hasattr(self, "max_btn"):
            return
        if self.isFullScreen() or self.isMaximized():
            self.max_btn.set_icon_name("restore", tip="Restore")
        else:
            self.max_btn.set_icon_name("maximize", tip="Maximize")

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "max_btn"):
            self._sync_max_button()
        super().changeEvent(event)

    def _enter_fullscreen(self):
        if self.isFullScreen():
            return
        self._fs_restore_max = self.isMaximized()
        self.showFullScreen()

    def _exit_fullscreen(self):
        if not self.isFullScreen():
            return
        if self._fs_restore_max:
            self.showMaximized()
        else:
            self.showNormal()
        self._sync_max_button()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self._enter_fullscreen()
        self._sync_max_button()

    def handle_fullscreen_request(self, request):
        try:
            request.accept()
            on = bool(request.toggleOn())
        except Exception:
            return
        self._page_fullscreen = on
        if on:
            self.raise_()
            self.activateWindow()
            self._enter_fullscreen()
        else:
            self._exit_fullscreen()
        self._sync_max_button()

    def handle_escape(self):
        if self._find_open:
            self.close_find()
            return True
        if self._page_fullscreen:
            tab = self.current_tab()
            if tab is not None and tab.view is not None:
                try:
                    tab.view.page().triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
                except Exception:
                    self._page_fullscreen = False
                    self._exit_fullscreen()
                return True
        if self.isFullScreen():
            self._exit_fullscreen()
            return True
        tab = self.current_tab()
        if tab is not None and tab.view is not None and tab.loading:
            tab.view.stop()
            return True
        return False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.handle_escape():
            event.accept()
            return
        super().keyPressEvent(event)

    def quit_app(self):
        for w in list(self.context.windows):
            try:
                w.close()
            except RuntimeError:
                pass

    # ============================================================== settings/theme
    def _on_setting_changed(self, key, value):
        if key == "bookmarks_bar":
            self.bookmark_bar.setVisible(bool(value))
        elif key == "show_status_bar":
            self.status_bar.setVisible(bool(value))
        elif key == "memory_saver" and not value:
            self._unfreeze_all()
        elif key in ("ad_blocker", "cosmetic_filtering"):
            self.refresh_shield()

    def _unfreeze_all(self):
        for tab in self.tab_widgets:
            if tab.page_state() == LifecycleState.Frozen:
                tab.set_page_state(LifecycleState.Active)

    def _on_theme_changed(self):
        for act, icon_name, role in self._action_icons:
            try:
                act.setIcon(make_icon(icon_name, self.theme.color(role), 16))
            except RuntimeError:
                pass
        for i in range(len(self.tab_widgets)):
            self._refresh_tab(i)
        self._apply_status()
        self.update()

    # ============================================================== memory saver
    def sweep_tabs(self):
        if self._closed or not self.store.get("memory_saver", True):
            return
        try:
            discard_after = float(self.store.get("discard_seconds", 120))
        except (TypeError, ValueError):
            discard_after = 120.0
        now = time.monotonic()
        visible = set(self._visible_tabs())
        for tab in self.tab_widgets:
            if tab in visible or tab.view is None or tab.hidden_since is None:
                continue
            page = tab.view.page()
            if page is None:
                continue
            try:
                if page.recentlyAudible():
                    continue
                idle = now - tab.hidden_since
                state = page.lifecycleState()
                if idle > discard_after:
                    # Real memory saver: release the WebView and its renderer.
                    if tab.sleep():
                        self._refresh_tab(self.tab_index(tab))
                        continue
                    if state != LifecycleState.Discarded:
                        page.setLifecycleState(LifecycleState.Discarded)
                elif idle > FREEZE_AFTER and state == LifecycleState.Active:
                    page.setLifecycleState(LifecycleState.Frozen)
            except RuntimeError:
                continue

    def free_memory_now(self, toast=False):
        """Immediately sleep every background tab we safely can."""
        visible = set(self._visible_tabs())
        count = 0
        for tab in self.tab_widgets:
            if tab in visible or tab.view is None:
                continue
            try:
                if tab.sleep():
                    count += 1
            except RuntimeError:
                continue
        if toast:
            if count:
                self.toast(f"Freed memory from {count} background tab{'s' if count != 1 else ''}")
            else:
                self.toast("No background tabs to free right now")
        return count

    def update_ram(self):
        if self._closed:
            return
        pids = [os.getpid()] + descendant_pids(os.getpid())
        total = sum(read_pss_mb(pid) for pid in pids)
        tabs = max(len(self.tab_widgets), 1)
        prefix = "Private  ·  " if self.is_private else ""
        self.ram_label.setText(
            f"{prefix}RAM {total:.0f} MB  ·  {tabs} tab{'s' if tabs != 1 else ''}  ·  ~{total / tabs:.0f} MB/tab"
        )

    # ============================================================== drag & drop
    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasUrls() or md.hasText():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        md = event.mimeData()
        if md.hasUrls() or md.hasText():
            event.acceptProposedAction()

    def dropEvent(self, event):
        md = event.mimeData()
        urls = []
        if md.hasUrls():
            for u in md.urls():
                if u.isValid() and not u.isEmpty():
                    urls.append(u)
        if not urls and md.hasText():
            u = self.store.to_url(md.text().strip())
            if u is not None:
                urls.append(u)
        if not urls:
            return
        event.acceptProposedAction()
        tab = self.current_tab()
        if tab is not None and tab.is_newtab():
            tab.navigate(urls[0])
            for u in urls[1:]:
                self.new_tab(u, activate=False)
            self.focus_current_content()
        else:
            for u in urls:
                self.new_tab(u, activate=True, focus=True)

    # ============================================================== edge resize
    def _edges_at(self, gp):
        r = self.frameGeometry()
        m = 6
        x, y = gp.x(), gp.y()
        if not (r.left() <= x <= r.right() and r.top() <= y <= r.bottom()):
            return None
        edges = None

        def add(edge):
            nonlocal edges
            edges = edge if edges is None else (edges | edge)

        if x < r.left() + m:
            add(Qt.Edge.LeftEdge)
        elif x > r.right() - m:
            add(Qt.Edge.RightEdge)
        if y < r.top() + m:
            add(Qt.Edge.TopEdge)
        elif y > r.bottom() - m:
            add(Qt.Edge.BottomEdge)
        return edges

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            if isinstance(obj, QWidget) and obj.window() is self and event.button() == Qt.MouseButton.LeftButton:
                if self.split_active() and not self._closed:
                    tab = self._tab_for_widget(obj)
                    if tab is not None and tab in (self.split_left, self.split_right):
                        self._focus_pane(tab)
                if not (self.isFullScreen() or self.isMaximized() or self._closed):
                    edges = self._edges_at(event.globalPosition().toPoint())
                    if edges is not None:
                        wh = self.windowHandle()
                        if wh is not None:
                            try:
                                if wh.startSystemResize(edges):
                                    return True
                            except Exception:
                                pass
        return False

    # ============================================================== session/close
    def _save_state(self):
        if self.is_private:
            return
        try:
            tabs = []
            for tab in self.tab_widgets:
                url = tab.page_url_string() or "bunbungo://newtab"
                tabs.append({"url": url, "title": tab.title})
            active = max(0, self.current_index())
            split = None
            if self.split_active():
                ci = self.current_index()
                other = self.split_right if self.current_tab() is self.split_left else self.split_left
                si = self.tab_index(other)
                if si >= 0 and si != ci:
                    split = si
            if self.store.get("restore_session"):
                self.store.save_session(tabs, active, split=split)
            else:
                self.store.save_session([], 0)
            geo = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.store.set_silent("window_geometry", geo)
            maximized = self.isMaximized() or (self.isFullScreen() and self._fs_restore_max)
            self.store.set_silent("was_maximized", bool(maximized))
            self.store.save_settings()
        except Exception:
            pass

    def closeEvent(self, event):
        if self._closed:
            event.accept()
            return
        self._save_state()
        self._closed = True
        self.sweep_timer.stop()
        self.ram_timer.stop()
        try:
            self.address.hide_popup()
        except Exception:
            pass
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        for tab in list(self.tab_widgets):
            try:
                tab.dispose()
            except Exception:
                pass
        self.context.unregister_window(self)
        super().closeEvent(event)
        QTimer.singleShot(0, self._quit_if_no_windows)

    def _quit_if_no_windows(self):
        if self.context.windows:
            return
        toast = self.context._toast
        if toast is not None:
            try:
                toast.hide()
            except RuntimeError:
                pass
        QApplication.quit()


# ---------------------------------------------------------------- windows --
def show_window(win):
    if getattr(win, "_start_maximized", False):
        win.showMaximized()
    else:
        win.show()
    win.raise_()
    win.activateWindow()
    if win.current_tab() is not None:
        QTimer.singleShot(0, win.focus_current_content)


def resolve_payload_urls(context, payload):
    cwd = payload.get("cwd") or os.getcwd()
    raw_args = payload.get("args") or []
    opts, urls = parse_cli(raw_args)
    resolved = []
    for raw in urls:
        if os.path.exists(raw):
            resolved.append(QUrl.fromLocalFile(os.path.abspath(raw)).toString())
        elif not os.path.isabs(raw):
            candidate = os.path.abspath(os.path.join(cwd, raw))
            if os.path.exists(candidate):
                resolved.append(QUrl.fromLocalFile(candidate).toString())
            else:
                resolved.append(raw)
        else:
            resolved.append(raw)
    return opts, resolved


def handle_payload(context, payload):
    """Handle a request forwarded from a second BunbunGo process."""
    opts, urls = resolve_payload_urls(context, payload)
    if opts.get("private"):
        context.open_private_window(urls)
        return
    if opts.get("new_window") or not context.windows:
        win = BrowserWindow(context, initial_urls=urls)
        show_window(win)
        return
    win = context.active_window() or context.main_window()
    if win is None:
        win = BrowserWindow(context, initial_urls=urls)
        show_window(win)
        return
    if win.isMinimized():
        win.showNormal()
    win.raise_()
    win.activateWindow()
    if not urls:
        win.focus_current_content()
        return
    cur = win.current_tab()
    if cur is not None and cur.is_newtab() and len(win.tab_widgets) == 1:
        u = win.store.to_url(urls[0])
        if u is not None:
            cur.navigate(u)
            urls = urls[1:]
    for raw in urls:
        u = win.store.to_url(raw)
        if u is not None:
            win.new_tab(u, activate=True, focus=True)
    if win.current_tab() is cur and cur is not None:
        QTimer.singleShot(0, win.focus_current_content)


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    opts, urls = parse_cli(argv[1:])
    if opts["version"]:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if opts["help"]:
        print(USAGE)
        return 0

    app = QApplication(argv)
    app.setApplicationName("bunbungo")
    app.setDesktopFileName("bunbungo")
    app.setWindowIcon(QIcon(asset_path("icon.png")))
    app.setQuitOnLastWindowClosed(False)

    store = Store()
    server_name = instance_key(store)

    # Single instance: forward arguments to the running browser and exit.
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(180):
        payload = {"args": argv[1:], "cwd": os.getcwd()}
        sock.write((json.dumps(payload) + "\n").encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return 0

    theme = ThemeManager(app, store)
    bind_theme(theme)
    context = AppContext(app, store, theme)

    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(server_name)
    started = server.listen(server_name)

    def on_new_connection():
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            state = {"data": b"", "done": False}

            def read_conn(c=conn, st=state):
                if st["done"]:
                    return
                try:
                    st["data"] += bytes(c.readAll())
                except RuntimeError:
                    return
                if b"\n" in st["data"]:
                    st["done"] = True
                    line = st["data"].split(b"\n", 1)[0]
                    try:
                        c.disconnectFromServer()
                    except RuntimeError:
                        pass
                    try:
                        payload = json.loads(line.decode("utf-8"))
                        handle_payload(context, payload)
                    except Exception as exc:
                        print(f"bunbungo: could not handle request: {exc}", file=sys.stderr)
                    c.deleteLater()

            conn.readyRead.connect(read_conn)
            conn.disconnected.connect(conn.deleteLater)

    if started:
        server.newConnection.connect(on_new_connection)
    context.server = server

    if opts["private"]:
        win = BrowserWindow(context, private=True, initial_urls=urls)
    else:
        win = BrowserWindow(context, private=False, initial_urls=urls)
    show_window(win)
    rc = app.exec()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    if started:
        try:
            server.close()
        except Exception:
            pass
    return rc


if __name__ == "__main__":
    sys.exit(main())

