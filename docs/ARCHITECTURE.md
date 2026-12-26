# BunbunGo architecture

This document explains how BunbunGo 3.0 is put together. It is the technical
companion to the English [README](../README.md) and the Persian user manual
[GUIDE.md](../GUIDE.md).

## Design goals

BunbunGo targets low-memory Linux systems (for example a 4 GB RAM machine with
an aggressive OOM killer) without giving up a polished, modern browser shell.

1. **Native chrome, not a web app.** Every visible control except the web page
   itself is a Qt widget painted by QPainter. There is no HTML chrome and no
   QtSvg dependency.
2. **The new tab page is free.** An empty tab is a native widget, not a
   `QWebEngineView`. Opening ten new tabs creates zero extra renderer processes.
3. **Reclaim memory automatically.** Background tabs are frozen after 20
   seconds hidden and truly put to sleep after the configurable idle timeout
   (120 seconds by default): their `QWebEngineView`/`QWebEnginePage` and
   renderer process are destroyed and recreated on wake. Chromium flags cap
   renderers, the JS heap and disk cache, and `--process-per-site` shares
   renderers across same-site tabs.
4. **Local-first and quiet.** No account, telemetry, sync or background
   network calls. Settings and browsing data are plain JSON files under
   `~/.config/bunbungo`.
5. **Stay compatible with modern sites.** Web content is rendered by the
   system's Qt WebEngine (Blink + V8), so standards, WebSockets, cookies,
   localStorage and modern JavaScript work like they do in Chromium.

## Layers

```text
+--------------------------------------------------------------------------+
| CLI / bootstrap      files/bunbungo.py: main(), parse_cli(), IPC         |
+--------------------------------------------------------------------------+
| Window & browser     files/bunbungo.py: BrowserWindow, TabContent,      |
|                      WebView, AppContext, split view, session restore,  |
|                      true tab sleep / wake, upload chooser               |
+-------------------------------------+------------------------------------+
| Widgets (native)                    | Internal pages (native)            |
| files/bunbungo_widgets.py           | files/bunbungo_pages.py            |
| TabBar, AddressBar, EmojiPicker,    | NewTabPage, HistoryPage,           |
| FindBar, menus, dialogs, toasts,    | BookmarksPage, DownloadsPage,      |
| switches, chips                     | ExtensionsPage, Settings, About    |
+-------------------------------------+------------------------------------+
| Theme & assets                      | Privacy, data & scripts             |
| files/bunbungo_theme.py             | files/bunbungo_store.py             |
| files/bunbungo_icons.py             | files/bunbungo_downloads.py         |
| files/assets/blocklist.txt          | files/bunbungo_blocker.py           |
| light/dark tokens, QSS, QPainter    | files/bunbungo_extensions.py        |
| icons, bundled images, rules        | files/bunbungo_emoji.py             |
|                                     | files/bunbungo_import.py            |
|                                     | JSON store, filters, userscripts    |
+-------------------------------------+------------------------------------+
| Qt WebEngine (Chromium: Blink, V8, network stack, disk/memory cache)     |
+--------------------------------------------------------------------------+
```

## Module map

| File | Responsibility |
| --- | --- |
| `files/bunbungo.py` | Entry point, CLI parsing, Chromium flags, `Store` bootstrap, `AppContext`, profiles/download managers, blocker and extension interceptors, `BrowserWindow`, `TabContent`, `WebView`, split view, address/search resolution, session save/restore (including split partner), true tab sleep/wake, emoji focus tracking, upload chooser, single-instance IPC, drag-and-drop, context menus, find bar, zoom, full screen. |
| `files/bunbungo_widgets.py` | Custom Qt widgets: elastic tab bar, address bar with paste/emoji buttons and ranked suggestion popup, `EmojiPicker`, find bar, security icon, zoom chip, bookmark chips, toggle switches, select buttons, custom rounded dialogs, toasts, menu helpers, shared theme binding. |
| `files/bunbungo_pages.py` | Native internal pages: new tab (bunny hero, search with emoji button, quick links), history, bookmarks, downloads (history, open folder, reveal), extensions & filters, settings (including performance, ad blocker, downloads, free-memory-now), about. |
| `files/bunbungo_store.py` | Persistent state in JSON with atomic writes; URL normalization (`to_url`, `normalize_url`, `pretty_url`); search engines; history/bookmark/session/quick-link operations; settings sanitisation; legacy Feather config migration. |
| `files/bunbungo_theme.py` | Light/dark design tokens, QSS template, palette application, font choice, automatic theme resolution, theme change signal. |
| `files/bunbungo_icons.py` | Hand-drawn 24×24 vector icon set rendered with `QPainter`, HiDPI pixmap cache, bundled asset loading. |
| `files/bunbungo_downloads.py` | `DownloadManager` per WebEngine profile, persisted download history (`downloads.json`, normal windows only, max 200, sanitised), `DownloadItem`, unique filenames, progress, speed sampling, open/reveal in file manager/open folder/cancel/clear operations. |
| `files/bunbungo_blocker.py` | Adblock Plus-subset parser and fast matcher (hosts, wildcard patterns, paths, exceptions, resource types, third-party, domain options), cosmetic-rule (`##`) script builder, per-site counters and WebEngine URL request interceptor. |
| `files/bunbungo_extensions.py` | Userscript (`.user.js`), CSS pack and JSON extension parser, JSON persistence in `<config>/extensions/`, pattern compiler, enable/disable/remove, URL install, combined script compiler. |
| `files/bunbungo_emoji.py` | Curated emoji catalogue (431 emoji, 9 categories) with English and Persian keyword search and recent emoji helpers. |
| `files/bunbungo_import.py` | Offline cookie import from local Brave/Chromium `Default` profiles; SQLite copy to temp, AES decryption, cookie-store transfer. |
| `files/bunbungo` | POSIX shell launcher that finds the source tree, per-user install or `/usr/share/bunbungo`. |
| `files/template` | Void Linux `xbps-src` package template (`bunbungo-browser`, architecture-independent). |
| `files/bunbungo.desktop` | Desktop entry / MIME handler for HTTP, HTTPS and local HTML files. |
| `files/assets/` | Application images (full icon, 256 px icon, bunny-and-globe hero) and the bundled `blocklist.txt` ad/tracker rules. |
| `files/icons/` | hicolor icon theme PNGs from 16 px through 512 px. |
| `install-user.sh` | Per-user installation into `$XDG_DATA_HOME` and `~/.local/bin` (no root). |
| `scripts/` | Packaging and uninstall helpers used by `make package` / `make uninstall`. |
| `tests/` | Headless unit and UI smoke tests run with Python's `unittest`. |

## UI architecture

- **Frameless window.** `BrowserWindow` uses `Qt.Window | FramelessWindowHint`.
  The root widget paints an opaque rectangle with rounded child surfaces, so
  it renders correctly on X11 without a compositor (for example XFCE).
  Edges have a 6 px resize hit area; the 40 px title bar drags the window and
  double-click toggles maximize.
- **Title bar and tabs.** A 40 px title bar contains the logo/menu button,
  `BunbunGoTabBar` (a `QTabBar` subclass), a `+` button, the private-mode
  badge and window controls. Tabs are movable, close on middle click, cycle on
  wheel scroll and shrink from 220 px down to 76 px based on available width.
  Close buttons hide below 100 px tab width; scroll buttons appear when tabs
  overflow. Closed tabs are remembered (up to 12 HTTP/HTTPS URLs) for
  `Ctrl+Shift+T` in non-private windows.
- **Address bar.** A small state machine switches between display mode
  (`pretty_url`: no scheme and no trailing slash for root URLs), edit mode
  (full URL selected) and suggestions. Suggestions are ranked: top search
  action, a URL "Open" row for address-like input, bookmarks before history,
  frequency/recency scoring, deduplication and at most 8 entries. Paste and
  emoji buttons sit at its right edge; its custom context menu offers
  Undo/Redo/Cut/Copy/Paste/Paste and go/Select all/Copy page address. `to_url`
  decides whether input is an internal URL, an explicit scheme, localhost/LAN
  HTTP, an implicit HTTPS domain, or a web search.
- **Native internal pages.** New tab, history, bookmarks, downloads,
  extensions & filters, settings and about are Qt widget trees rendered
  directly inside a `TabContent` stack. They never instantiate a web engine
  view.
- **Emoji picker.** `EmojiPicker` is a native popup anchored to the toolbar,
  new-tab search or address bar. `BrowserWindow` tracks the last focused
  editable widget via `QApplication.focusChanged` (ignoring picker
  descendants, buttons and non-window widgets), and when no explicit target
  is passed it inserts into that remembered field or, failing that, into the
  active page's focused input/contenteditable caret through JavaScript;
  otherwise the emoji is copied to the clipboard.
- **Split view.** `BrowserWindow.show_split_view()` installs a two-pane
  `QSplitter` hosting the current tab and a chosen partner tab (`TabContent`
  widgets reparented into lightweight `SplitPane` frames with a small header
  and close button). Clicking a pane activates its tab and syncs toolbar,
  title and address; switching to a third tab, creating a tab or alt-tab exits
  split cleanly, closing one pane keeps the other tab alive, and
  `session.json` stores the split partner.
- **Theme system.** `ThemeManager` holds complete light and dark token maps.
  A single QSS `Template` substitutes the tokens into the application
  stylesheet; the Qt `QPalette` is updated as well for native dialogs,
  tooltips and file pickers. `auto` mode inspects the system palette's window
  lightness. Every widget subscribes to `theme.changed`, and `bind_theme`
  re-colors custom painted widgets and icons.
- **Icons.** No icon fonts and no SVG plugin. `bunbungo_icons.py` draws the
  whole icon set with `QPainter` paths and caches HiDPI pixmaps (`dpr=2`),
  which keeps icons crisp and dependency-free.

## Tab lifecycle and memory saver

Each tab is a `TabContent(QWidget)` with a `QStackedLayout`:

- On creation it builds only a native new-tab `NewTabPage` (`view is None`).
- `ensure_view()` lazily creates a `WebView(QWebEngineView)` on the first web
  navigation and removes the native page.
- Navigating to `bunbungo://...` destroys the web view and creates the
  matching native page, releasing the renderer when the tab no longer needs
  it.
- Closing a tab destroys the page/view; when the last tab is closed the
  window closes.

When a background tab is created or another tab is selected, the remaining
hidden tabs are marked hidden so the saver can act promptly. `BrowserWindow`
runs a 10-second sweep (`sweep_tabs`). For every tab that is not the current
tab, has a web view, has been hidden, is not loading and is not
`recentlyAudible()`:

- hidden longer than `FREEZE_AFTER` (20 s) → `Frozen`;
- hidden longer than `discard_seconds` (default 120 s; settings offer 60,
  120, 300, 600 s) → truly **sleeping**: `sleep_tab()` disconnects the view's
  signals, destroys the `QWebEngineView`/`QWebEnginePage`, tears down the
  renderer it owned, marks the tab `sleeping`, keeps the saved URL, title,
  favicon and zoom, and shows the lightweight native `SleepPage` placeholder
  ("Sleeping — click to wake").

Waking a sleeping tab (`wake_tab()`) recreates the view and loads the saved
URL. Because signals are guarded while no live view exists, stale title/icon
callbacks cannot overwrite the remembered values. The main menu and Settings
also expose **Free memory now** (`free_memory_now()`), which puts every
eligible background tab to sleep immediately; audio-playing tabs are skipped.
Disabling memory saver stops the sweep and unfreezes tabs without destroying
already sleeping ones (they wake when selected).

A separate 4-second timer (`update_ram`) sums PSS for the app process and its
descendants by reading `/proc/<pid>/smaps_rollup`, and shows
`RAM X MB · N tab(s) · ~Y MB/tab` in the 24 px status bar (with a `Private`
prefix in private windows).

## Profiles, privacy and settings

`AppContext` owns:

- **Default profile:** `QWebEngineProfile.defaultProfile()`, persistent on
  disk, HTTP disk cache limited to 50 MB, spellcheck off.
- **Private profile:** lazily created `QWebEngineProfile`, off-the-record,
  shared by all private windows for the lifetime of the process, HTTP memory
  cache limited to 16 MB. It is never flushed to disk and disappears when the
  process exits. Private windows do not push history, closed tabs, session
  tabs or window geometry into persistent state. Downloads still go to disk.

WebEngine attributes configured for both profiles: WebGL, accelerated 2D
canvas, plugins, built-in PDF viewer, scroll animator, DNS prefetch and
hyperlink auditing disabled; full screen support, script-opened windows and
"playback requires user gesture" enabled; `ForceDarkMode` follows the
`force_dark` setting.

Both profiles also share the native privacy layers:

- **Ad/tracker blocker:** `Blocker` loads the module-relative
  `assets/blocklist.txt` plus user `*.txt`/`*.list` files from `<config>/filters/`,
  parses ABP-subset rules (including `$` option tokens, exceptions and cosmetic
  `##` rules) and registers an `AdBlockerInterceptor` on the profile's request
  interceptor. Navigation requests (`main-frame`/top-level) are never blocked.
  Per-host blocked counts feed the toolbar shield tooltip and Settings stats.
- **Cosmetic filtering & extensions:** `AppContext` injects one combined
  `QWebEngineScript` at `DocumentReady` for active cosmetic rules and one for
  all enabled custom extensions, re-injecting when filters or extensions
  change. Extension scripts only execute when the page URL matches the
  extension's `matches`/`exclude` patterns.

Supported command-line options: `-p` / `--private` / `--private-window` /
`--incognito`, `-n` / `--new-window`, `-v` / `--version`, `-h` / `--help`,
and `--` to end option parsing. Unknown switches are ignored. Internal URLs
use `bunbungo://newtab`, `.../history`, `.../bookmarks`, `.../downloads`,
`.../extensions`, `.../settings`, `.../about`. Legacy `feather://` internal
links are still recognized and mapped to `bunbungo://`.

## Persistence and migration

The store lives in `$XDG_CONFIG_HOME/bunbungo` (typically
`~/.config/bunbungo`), overridable with `BUNBUNGO_CONFIG_DIR` (legacy alias
`FEATHER_CONFIG_DIR` is accepted when the new variable is unset).

| File | Contents |
| --- | --- |
| `settings.json` | Theme, search engine, restore session, bookmarks bar, status bar, memory saver, discard seconds, force dark, download directory, `ad_blocker`, `cosmetic_filtering`, `recent_emojis`, `last_upload_dir`, window geometry (base64) and maximized flag. |
| `bookmarks.json` | `{url, title, added}` list. |
| `history.json` | `{url, title, ts}` list, newest first, at most 3000 entries. Only successful HTTP/HTTPS visits in normal windows are recorded; consecutive visits to the same URL within 180 s are collapsed. Writes are debounced by 600 ms and flushed on quit. |
| `quicklinks.json` | New-tab quick links (max 10 in UI). |
| `session.json` | Tabs, active index and optional split-view partner saved when the last normal window closes. |
| `downloads.json` | Download history for normal windows (max 200 entries, sanitised on load). Private windows never write it. |
| `filters/*.txt`, `filters/*.list` | Optional user Adblock Plus filter lists, loaded alongside the bundled list. |
| `extensions/*.json` | Optional user extensions/userscripts/stylesheet packs managed at `bunbungo://extensions`. |

All JSON writes go to a temporary file followed by `os.replace` so a crash
cannot leave a half-written file. Invalid or corrupt files fall back to
defaults.

**Legacy migration:** if the default config folder does not exist yet and
`~/.config/feather` does, the old folder is copied once into
`~/.config/bunbungo`. If there is no `settings.json` but a legacy
`config.toml` with a `[ui]` `bg` color exists, the weighted luminance decides
whether the initial theme should be dark (luminance < 110) or light. The old
`config.toml` is never modified. Legacy environment variables
`FEATHER_GPU`, `FEATHER_NO_SANDBOX` and `FEATHER_CONFIG_DIR` continue to work
as fallbacks.

## Startup, single instance and IPC

`main()` parses the CLI, answers `--version` / `--help` immediately, then
creates `QApplication` with application name `bunbungo`. It opens a
`QLocalSocket` named `bunbungo-browser-<sha1(abs(config_dir))[:12]>`. If a
running instance answers, the second process sends a single JSON line
`{"args": [...], "cwd": "..."}` and exits 0.

The first process listens on the same name with `UserAccessOption`. Incoming
arguments are resolved relative to the sender's cwd: existing files and
relative paths become `file://` URLs; `-p` opens a private window, `-n` opens
a new window, otherwise URLs go to the active normal window (reusing its
untouched new tab for the first URL). Startup restores `session.json` when
`restore_session` is enabled, then appends any CLI URLs.

## Chromium flags

At import time `bunbungo.py` appends these flags to
`QTWEBENGINE_CHROMIUM_FLAGS` (preserving any flags already set by the user or
environment):

| Flag | Purpose |
| --- | --- |
| `--enable-low-end-device-mode` | Lower memory defaults. |
| `--renderer-process-limit=3` | Cap renderer processes. |
| `--process-per-site` | Share one renderer across same-site tabs instead of one per tab. |
| `--in-process-gpu` | Avoid a separate GPU process. |
| `--disable-gpu` | Software rendering by default (omitted when `BUNBUNGO_GPU` / `FEATHER_GPU` is set). |
| `--aggressive-cache-discard` | Reclaim cache memory aggressively. |
| `--disable-background-networking` | Stop non-user background traffic. |
| `--disable-background-mode` | Stop Chromium from continuing background work. |
| `--disable-sync` | Disable Chromium sync. |
| `--disable-breakpad` | Disable crash reporter. |
| `--disable-extensions` | Disable Chromium extensions (BunbunGo's own lightweight extensions are injected separately). |
| `--disable-component-update` | Disable component updates. |
| `--disable-domain-reliability` | Disable domain reliability reporting. |
| `--disable-client-side-phishing-detection` | Disable client-side phishing checks. |
| `--no-pings` | Disable hyperlink ping tracking requests. |
| `--disable-features=TranslateUI,MediaRouter,OptimizationHints,InterestFeedContentSuggestions,AutofillServerCommunication` | Remove unneeded features. |
| `--js-flags=--max-old-space-size=96` | Cap V8 old-space heap per renderer. |
| `--disk-cache-size=52428800` | 50 MB disk cache. |
| `--no-sandbox` | Only when `BUNBUNGO_NO_SANDBOX` / `FEATHER_NO_SANDBOX` is set (tests / restricted environments). |

## Cookie import

`bunbungo_import.py` supports the `Default` profile of Brave
(`~/.config/BraveSoftware/Brave-Browser/Default`) and Chromium
(`~/.config/chromium/Default`). It copies the Cookies SQLite database to a
temporary directory so the live database lock is untouched, then reads cookie
rows. Values encrypted with `v10` use PBKDF2-HMAC-SHA1 (iteration 1, salt
`"saltysalt"`, password `"peanuts"`, 16-byte key); `v11` uses the Safe Storage
password retrieved via `secret-tool lookup application brave|chromium` with
the same derivation. Decryption is AES-128-CBC with the 16-space IV and
PKCS#7 padding. Newer Chromium prefixes the plaintext with
`SHA-256(host_key)`, which is stripped. Partitioned cookies, expired cookies
and undecryptable values are skipped; session cookies receive a 30-day
expiry. Accepted cookies are inserted into BunbunGo's default cookie store via
`store.setCookie(cookie, origin)`. Everything happens locally; no network is
used.

## Tests and CI

- `tests/test_store.py` covers settings defaults/sanitisation, URL rules,
  bookmarks, history, quick links, sessions (including split), extensions page
  and legacy migration.
- `tests/test_downloads.py` covers human-readable sizes, unique filenames,
  progress/speed math, persisted/restored history, sanitisation, reveal/open
  fallbacks and private-window no-persistence.
- `tests/test_blocker.py` covers ABP option parsing/matching, host rules,
  exceptions, resource types, third-party/domain options and cosmetic rules.
- `tests/test_extensions.py` covers userscript/CSS/JSON parsing, validation,
  persistence, enable state, ID stability and combined script compilation.
- `tests/test_emoji.py` covers catalogue groups, English/Persian search and
  recents.
- `tests/test_import.py` covers cookie key derivation and AES decryption.
- `tests/test_ui.py` runs a headless Qt smoke test of the CLI parser, version,
  theme manager, native tabs, internal navigation, private-window titles,
  session isolation, extension page refresh, split view lifecycle,
  sleep/wake renderer release, emoji insertion, ranked suggestions, context
  menus, upload filters and ad-blocker toggle.

Local commands:

```sh
make compile
make test
make package
```

CI runs compile checks and the test suite on Linux with `QT_QPA_PLATFORM=offscreen`.
