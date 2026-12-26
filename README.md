<div align="center">
  <img src="files/assets/icon_256.png" width="128" height="128" alt="BunbunGo icon">
  <h1>BunbunGo</h1>
  <p><strong>Hop lightly across the web.</strong><br>
  A calm, modern, memory-conscious web browser for Linux.</p>
  <p>
    <a href="https://github.com/MortalSyndrome/bunbungo-browser/actions/workflows/ci.yml"><img src="https://github.com/MortalSyndrome/bunbungo-browser/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
    <a href="https://github.com/MortalSyndrome/bunbungo-browser/releases"><img src="https://img.shields.io/github/v/release/MortalSyndrome/bunbungo-browser?label=release" alt="Latest release"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
    <img src="https://img.shields.io/badge/python-3.10%2B-3776AB.svg" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/Qt-6-41CD52.svg" alt="Qt 6">
    <img src="https://img.shields.io/badge/platform-Linux-FCC624.svg" alt="Platform: Linux">
  </p>
  <p>
    <a href="https://mortalsyndrome.github.io/bunbungo-browser/">Website</a> ·
    <a href="README.fa.md">فارسی</a> ·
    <a href="GUIDE.md">راهنمای جامع فارسی</a> ·
    <a href="docs/ARCHITECTURE.md">Architecture</a> ·
    <a href="CONTRIBUTING.md">Contributing</a>
  </p>
</div>

<p align="center">
  <img src="docs/screenshots/newtab-light.png" width="820" alt="BunbunGo new tab page in light theme">
</p>

## What is BunbunGo?

**BunbunGo** is a native Linux desktop web browser written in Python with
PyQt6 and Qt WebEngine. It pairs a hand-crafted, pastel Qt Widgets interface
with the modern web engine Linux already ships, so everyday sites work while
the browser itself stays small, calm and gentle on RAM.

The browser chrome — title bar, elastic tabs, address bar, menus, dialogs,
new tab page, history, bookmarks, downloads, settings and about — is built
entirely from native Qt widgets and `QPainter` icons. There is **no HTML or
web view for the UI**. An empty tab is just a native widget, so opening new
tabs creates no extra renderer processes.

### Is it Chromium?

BunbunGo is **not** a Chromium fork and not an Electron app. Web pages are
rendered by **Qt WebEngine**, which wraps the Chromium engine (Blink layout,
V8 JavaScript, network stack, cookies and sandbox) supplied by your system's
Qt 6 packages. The browser shell around it is original PyQt6 code.

That gives you Chromium-grade compatibility with modern sites and the
security updates from your distribution's `qt6-webengine` package, without a
bundled Chromium binary, extension store, account system, sync or telemetry.
Qt WebEngine security fixes depend on updating that system package.

## Why BunbunGo?

| | |
| --- | --- |
| **Native, hand-crafted UI** | Custom title bar, elastic tab bar, suggestion popup, rounded dialogs, toasts and a full icon set drawn with QPainter. No QtSvg, no web UI. |
| **Actually light on memory** | New-tab pages create zero renderers; background tabs freeze after 20 s and **really go to sleep** after the configured idle timeout (120 s by default): the WebView and its renderer process are destroyed and recreated on wake. Renderer count, V8 heap, GPU process and disk cache are capped; `--process-per-site` shares renderers across same-site tabs. |
| **Private by design** | No account, telemetry, sync, background networking or auto-updates. Settings and browsing data are local JSON files; private windows keep cookies/cache in a memory-only profile. |
| **Ad blocker & custom extensions** | Built-in ABP-subset network + cosmetic ad/tracker blocker with a toolbar shield toggle and per-site counter, plus lightweight userscript, stylesheet and JSON extensions managed at `bunbungo://extensions`. |
| **Modern essentials** | Split view for two tabs side by side, native emoji picker with Persian/English search, ranked address-bar suggestions, clipboard-aware copy/paste everywhere, persistent download history with file manager actions, upload picker filters, find in page, per-tab zoom, PDF export, save page, view source, full screen, session restore, reopen closed tab, drag & drop and single-instance links from other apps. |
| **Light & dark themes** | Pastel light and midnight dark palettes with automatic system-palette mode, live theme switching and HiDPI icons. |
| **Honest footprint** | About 10,700 lines of Python in eleven modules, a POSIX installer, and a Void Linux xbps template. No hidden services. |

## Screenshots

| Light theme | Dark theme |
| :---: | :---: |
| ![New tab — light](docs/screenshots/newtab-light.png) | ![New tab — dark](docs/screenshots/newtab-dark.png) |
| **Settings** | **About BunbunGo** |
| ![Settings page](docs/screenshots/settings-light.png) | ![About page](docs/screenshots/about-light.png) |

All screenshots are captured from the native UI at 1180×780.

## Features

- **Tabs & windows:** elastic tab bar (movable, middle-click close, wheel to
  cycle, shrunken tabs with scroll buttons), reopen last closed tab
  (`Ctrl+Shift+T`, up to 12 HTTP/HTTPS URLs), private windows, drag tabs to
  reorder, new tab button, double-click empty tab bar.
- **Split view:** show two tabs side by side with `Ctrl+Shift+S` or the toolbar
  split button; clicking a pane focuses its tab, alt-tab / tab switching exits
  split, closing a pane keeps the other tab alive, and the split pair is saved
  with the session.
- **True tab sleeping (memory saver):** background tabs freeze after 20 s and
  after the idle timeout (default 120 s) their `QWebEngineView` and renderer
  are destroyed; a sleeping tab keeps its title/favicon/URL, shows a lightweight
  native placeholder, and wakes on click by reloading. "Free memory now"
  (`bunbungo://settings`, main menu) sleeps idle background tabs immediately.
  Audio-playing tabs are skipped.
- **Address bar:** display/edit states with pretty URLs, ranked suggestions
  (top search action, URL "Open" row for address-like input, bookmarks before
  history, recency tie-break, dedupe, max 8), paste button, emoji button,
  URL heuristics for domains, localhost, IP addresses and schemes, and a
  security indicator.
- **Search:** six built-in engines — DuckDuckGo Lite (default), DuckDuckGo,
  Google, Brave Search, Startpage and Bing.
- **Native new tab:** bunny-and-globe hero, time-aware greeting, date,
  search/URL field with emoji picker and editable quick links (up to 10; six
  defaults).
- **Built-in pages:** `bunbungo://history`, `bunbungo://bookmarks`,
  `bunbungo://downloads`, `bunbungo://extensions`, `bunbungo://settings`,
  `bunbungo://about` and `bunbungo://newtab`.
- **Ad blocker:** built-in filter list (`files/assets/blocklist.txt`) plus your
  own `.txt`/`.list` files in `~/.config/bunbungo/filters/`; supports host,
  wildcard, path, exception (`@@`), resource-type, third-party, domain and
  cosmetic (`##`) rules. Toggle from the toolbar shield or `Ctrl+Shift+A`;
  the shield tooltip shows the current site's blocked request count. Cosmetic
  filtering can be disabled separately in Settings.
- **Custom extensions:** `bunbungo://extensions` (`Ctrl+Shift+E`) manages
  lightweight extensions stored as JSON in `~/.config/bunbungo/extensions/`.
  Install from a `.user.js` userscript (metadata `@name`, `@match`, `@include`,
  `@exclude`, `@run-at`), a `.css` stylesheet pack, a `.json` extension
  (`name`, `matches`, `exclude`, `css`, `js`, `run_at`), a URL, or pasted text.
  Enable/disable/remove cards individually; a bundled "Clean YouTube — hide
  Shorts" example is one click. Extensions inject one combined script and only
  run on matching URLs.
- **Emoji picker:** native popup (`Ctrl+Shift+.`, `Ctrl+Alt+E`, toolbar or new
  tab smiley) with 430+ curated emoji in 9 categories, English and Persian
  keyword search, recent emoji, and insertion into the focused text field or
  the active page's input/contenteditable caret (falls back to copying).
- **Copy & paste everywhere:** text fields (address bar, find bar, new tab
  search, dialogs) have a custom Cut/Copy/Paste/Paste and go/Select all context
  menu; address bar has a paste button and clipboard-aware "Paste and go" plus
  "Copy page address"; page context menus honour WebEngine edit flags
  (Cut/Copy/Paste/Paste as plain text/Select all), selection copy and
  "Search the web for …", and image actions (open, copy image, save image,
  copy image address).
- **Bookmarks:** toggle with `Ctrl+D` or the star; searchable bookmarks page;
  optional bookmark bar (first 30 bookmarks) with quick open/copy/remove menu.
- **History:** HTTP/HTTPS visits in normal windows only, day grouping, search
  filter, per-row delete and confirmed clear; rapid revisits collapse; max
  3000 entries.
- **Downloads & file manager:** unique filenames, progress, live speed,
  open file, reveal in system file manager (FileManager1 D-Bus with folder
  fallback), open downloads folder, cancel, clear finished, toast
  notifications. History persists across runs in `downloads.json` (last 200
  entries) for normal windows; private windows keep an in-memory list only.
  The download folder can be changed from Settings.
- **Uploads:** custom file picker remembers the last upload folder, maps
  accepted MIME types/extensions to compact file filters, and supports single
  file, multiple files, folder upload and save dialogs.
- **Reading tools:** find in page (`Ctrl+F`, `F3`, `Shift+F3`), per-tab zoom
  levels from 25% to 500%, full screen (`F11`), Save as PDF (`Ctrl+P`), Save
  page (`Ctrl+S`), View source (`Ctrl+U`).
- **Rich context menus:** link, image, editable text and page actions plus
  bookmark, copy address and Inspect element.
- **Private windows:** memory-only profile shared by all private windows for
  the lifetime of the process; no history, session, closed-tab or geometry
  persistence. Downloads and extension/filter files still go to disk; download
  history is not written; the private badge and `Private` status prefix make
  it clear.
- **Session restore:** last normal window's tabs, active tab, optional split
  view partner, window geometry and maximized state are restored when enabled.
- **Single instance:** running `bunbungo <url>` sends the URL to the open
  window over a local socket (`bunbungo-browser-<sha1(config dir)[:12]>`);
  supports `-p`, `-n` and file paths.
- **Cookie import from Brave/Chromium:** optional offline importer for the
  `Default` profile in Settings → Privacy & data, with `v10`/`v11` AES
  decryption and `secret-tool` keyring lookup.
- **Respectful defaults:** software rendering on by default, WebGL/plugins/
  accelerated canvas/PDF viewer disabled, playback requires user gesture,
  spellcheck off, and Chromium's sandbox kept on.
- **Theme & icons:** light, dark and auto themes; entire icon set painted in
  24×24 vector coordinates with HiDPI support.
- **Legacy compatibility:** copies an existing `~/.config/feather` folder on
  first run if `~/.config/bunbungo` is absent, accepts legacy `feather://`
  internal links and `FEATHER_*` environment variables.

## Installation

### Requirements

- Linux with Python 3.10+ (tested on Python 3.14)
- Qt 6 with WebEngine (PyQt6, PyQt6-WebEngine) and optionally `cryptography`
  (used only when importing cookies from Brave/Chromium).

### Quick install — any Linux distro (one script, no root)

```sh
git clone https://github.com/MortalSyndrome/bunbungo-browser.git
cd bunbungo-browser
./install-user.sh   # installs to ~/.local — works on every distribution
bunbungo
```

`install-user.sh` is a plain POSIX script with no distro-specific commands:
it copies the eleven Python modules and assets to `$XDG_DATA_HOME/bunbungo`
(default `~/.local/share/bunbungo`), installs the launcher to
`~/.local/bin/bunbungo`, icons and the desktop entry into your home folder,
and compiles bytecode. It works identically on Void, Arch, Debian, Ubuntu,
Fedora, openSUSE, Alpine, Gentoo, NixOS (imperative) and anything else with
Python 3 + Qt 6.

### Distro-specific prerequisites

| Distribution | Install command |
| --- | --- |
| **Void Linux** | `sudo xbps-install -S python3 python3-PyQt6 python3-PyQt6-WebEngine qt6-webengine python3-cryptography` |
| **Arch / Manjaro / EndeavourOS** | `sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine qt6-webengine python-cryptography` |
| **Debian 13+ / Ubuntu 24.04+ / Mint** | `sudo apt install python3-pyqt6 python3-pyqt6-webengine python3-cryptography` (`qt6-webengine` is pulled in automatically) |
| **Debian 12 / Ubuntu 22.04** | Qt 6 WebEngine packages are too old — use the venv method below |
| **Fedora** | `sudo dnf install python3-qt6 python3-qt6-webengine python3-cryptography` (enable RPM Fusion only if your release lacks `python3-qt6-webengine`) |
| **openSUSE** | `sudo zypper install python311-qt6 python311-qt6-webengine python3-cryptography` (adjust the python3XX prefix to your version) |
| **Alpine** | `sudo apk add py3-pyqt6 py3-pyqt6-webengine py3-cryptography` |
| **Gentoo** | `sudo emerge -av dev-python/PyQt6 dev-python/PyQt6-WebEngine dev-python/cryptography` |
| **Any distro (venv)** | `python3 -m venv .venv && . .venv/bin/activate && python3 -m pip install -r requirements-dev.txt` |

Notes:

- The Qt **WebEngine** package is the important one — it provides the
  Chromium engine. Plain `pyqt6` without `pyqt6-webengine` is not enough.
- On distros whose PyQt6-WebEngine is missing or too old, the venv row always
  works because pip wheels bundle Qt and Chromium.
- After the prerequisites, run `./install-user.sh` and start with `bunbungo`
  (make sure `~/.local/bin` is in `PATH`).

BunbunGo is developed and tested on Linux/X11 (including XFCE without a
compositing manager). HiDPI and dark/light palettes are supported.

### Run from source

```sh
git clone https://github.com/MortalSyndrome/bunbungo-browser.git
cd bunbungo-browser
python3 files/bunbungo.py
```

### Install for the current user (no root)

```sh
./install-user.sh
bunbungo
```

The installer copies the eleven Python modules and assets (including the ad
block list) to
`$XDG_DATA_HOME/bunbungo` (default `~/.local/share/bunbungo`), installs the
launcher to `~/.local/bin/bunbungo`, icons into
`$XDG_DATA_HOME/icons/hicolor/<size>/apps/bunbungo.png`, the desktop entry to
`$XDG_DATA_HOME/applications/bunbungo.desktop`, and a `BunbunGo.desktop`
shortcut on your desktop when available. It compiles bytecode and refreshes
desktop/icon caches. It refuses to run as root.

To remove the user install while keeping your settings and history:

```sh
./scripts/uninstall-user.sh
# or: make uninstall
```

### Void Linux xbps package

The repository contains a `xbps-src` template in `files/template` with an
architecture-independent package definition (`bunbungo-browser`).

```sh
make package
tar -xzf dist/bunbungo-browser-void.tar.gz -C ~/void-packages
cd ~/void-packages
./xbps-src pkg bunbungo-browser
sudo xbps-install -y -R hostdir/binpkgs bunbungo-browser
```

Tagged releases also attach `bunbungo-browser-<version>.tar.gz`,
`bunbungo-browser-void.tar.gz` and `SHA256SUMS`. A system package installs to
`/usr/share/bunbungo` and `/usr/bin/bunbungo`; a per-user install takes
priority when `~/.local/bin` precedes `/usr/bin` in `PATH`.

### Command line and environment variables

| Option / variable | Meaning |
| --- | --- |
| `-p`, `--private`, `--private-window`, `--incognito` | Open a private window. |
| `-n`, `--new-window` | Open a new normal window (or forward to the running instance). |
| `-v`, `--version` | Print `BunbunGo 3.0.0` and exit. |
| `-h`, `--help` | Show usage and common shortcuts. |
| `--` | Stop option parsing; remaining arguments are URLs/files. |
| `BUNBUNGO_GPU=1` | Use hardware rendering instead of `--disable-gpu` (legacy `FEATHER_GPU` accepted). |
| `BUNBUNGO_NO_SANDBOX=1` | Add `--no-sandbox`; only for tests/containers without user namespaces (legacy `FEATHER_NO_SANDBOX` accepted). |
| `BUNBUNGO_CONFIG_DIR=/path` | Override `~/.config/bunbungo` (legacy `FEATHER_CONFIG_DIR` accepted). |
| `QTWEBENGINE_CHROMIUM_FLAGS` | Preserved and appended with BunbunGo's memory-saving flags. |

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+T` / `Ctrl+W` | New tab / close tab |
| `Ctrl+N` / `Ctrl+Shift+N` | New window / new private window |
| `Ctrl+Shift+T` | Reopen closed tab |
| `Ctrl+L` | Focus address bar and select URL |
| `Ctrl+R` / `F5` | Reload |
| `Ctrl+Shift+R` | Reload bypassing cache |
| `Alt+Left` / `Alt+Right` / `Alt+Home` | Back / forward / home |
| `Ctrl+H` / `Ctrl+Shift+O` / `Ctrl+J` | History / bookmarks / downloads |
| `Ctrl+Shift+E` / `Ctrl+Shift+A` | Extensions & filters / toggle ad blocker |
| `Ctrl+Shift+S` | Toggle split view (two tabs side by side) |
| `Ctrl+Shift+.` or `Ctrl+Alt+E` | Open native emoji picker |
| `Ctrl+Shift+B` | Toggle bookmark bar |
| `Ctrl+D` | Bookmark/unbookmark current page |
| `Ctrl+F` / `F3` / `Shift+F3` | Find in page / next / previous |
| `Ctrl+Plus` / `Ctrl+Minus` / `Ctrl+0` | Zoom in / out / reset |
| `Ctrl+P` / `Ctrl+S` / `Ctrl+U` | Save as PDF / save page / view source |
| `F11` | Toggle full screen |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Next / previous tab |
| `Ctrl+1` … `Ctrl+8` | Select tab by position |
| `Ctrl+9` | Select last tab |
| `Ctrl+Q` | Quit BunbunGo |
| `Esc` | Close find bar / exit full screen / stop loading |

Mouse: middle-click closes a tab, wheel over the tab bar cycles tabs,
double-click the empty tab bar opens a new tab, dragging tabs reorders them,
and drag & drop of URLs/files/text onto the window opens them.

## Privacy and local data

BunbunGo has no server, user account, telemetry, sync or background updater.
Only the sites you visit and the search engine you choose receive network
requests through Qt WebEngine.

Data lives in `~/.config/bunbungo` (or `$BUNBUNGO_CONFIG_DIR`):

| File | Contents |
| --- | --- |
| `settings.json` | Theme, search engine, session restore, bars, memory saver, discard delay, force dark, download folder, ad-blocker/cosmetic toggles, recent emoji, last upload folder, window geometry. |
| `bookmarks.json` | Bookmark URLs, titles and timestamps. |
| `history.json` | Visited HTTP/HTTPS pages (max 3000, newest first). |
| `quicklinks.json` | New tab quick links. |
| `session.json` | Last normal session's tabs, active tab and optional split partner. |
| `downloads.json` | Download history for normal windows (max 200, sanitised on load). |
| `filters/*.txt`, `filters/*.list` | Optional custom Adblock Plus-syntax filter lists. |
| `extensions/*.json` | Optional custom extensions/userscripts/stylesheets created at `bunbungo://extensions`. |

Files are saved as JSON with temporary-file + atomic rename. Settings,
bookmarks, history, quick links, downloads, filters and extensions are **not
encrypted** — protect them with OS permissions and disk encryption. See
[SECURITY.md](SECURITY.md) for the full security model and private-window
details.

On first run, if `~/.config/bunbungo` does not exist, an existing
`~/.config/feather` folder is copied once, and a legacy `config.toml` dark
background selects the dark theme. Legacy `feather://` links map to
`bunbungo://`.

## Architecture

```text
CLI / bootstrap + single-instance IPC      files/bunbungo.py
Window, tabs, WebView, memory saver        files/bunbungo.py
Native widgets & custom dialogs            files/bunbungo_widgets.py
Native internal pages                      files/bunbungo_pages.py
Theme tokens, QSS, painted icons           files/bunbungo_theme.py, bunbungo_icons.py
JSON store, URL rules, legacy migration    files/bunbungo_store.py
Download manager & persisted history       files/bunbungo_downloads.py
Ad/tracker blocker + cosmetic filtering    files/bunbungo_blocker.py, files/assets/blocklist.txt
Custom extensions / userscripts            files/bunbungo_extensions.py
Emoji catalogue & Persian/English search   files/bunbungo_emoji.py
Brave/Chromium cookie import               files/bunbungo_import.py
Qt WebEngine (Chromium: Blink + V8)        system qt6-webengine / PyQt6-WebEngine
```

| Path | Purpose |
| --- | --- |
| `files/bunbungo.py` | Entry point, CLI, window/tab management, profiles, session, memory saver, IPC. |
| `files/bunbungo_widgets.py` | Elastic tab bar, address bar + suggestions, find bar, toasts, dialogs, switches, menus. |
| `files/bunbungo_pages.py` | Native new tab, history, bookmarks, downloads, extensions & filters, settings and about pages. |
| `files/bunbungo_store.py` | Atomic JSON persistence, URL normalization, search engines, history/bookmarks/session, legacy migration. |
| `files/bunbungo_theme.py` | Light/dark token palettes, QSS template, palette and font selection. |
| `files/bunbungo_icons.py` | QPainter vector icons with HiDPI cache and bundled asset lookup. |
| `files/bunbungo_downloads.py` | Per-profile `DownloadManager`, persisted history, file-manager actions and progress/speed helpers. |
| `files/bunbungo_blocker.py` | Native ABP-subset filter parser, fast host/pattern matcher, cosmetic rule injector and WebEngine request interceptor. |
| `files/bunbungo_extensions.py` | Userscript/CSS/JSON extension parser, manager, pattern compiler and combined injector. |
| `files/bunbungo_emoji.py` | Curated emoji catalogue (9 categories) with English and Persian keyword search. |
| `files/bunbungo_import.py` | Offline Brave/Chromium cookie DB copy, decryption and import. |
| `files/bunbungo` | Shell launcher for source, per-user and `/usr/share` installs. |
| `files/bunbungo.desktop`, `files/template` | Desktop entry and Void Linux package template. |
| `files/assets/`, `files/icons/` | Mascot, application icons and the bundled ad/tracker block list. |
| `tests/` | Unit tests and headless UI smoke tests. |
| `scripts/` | `build-package.sh` and `uninstall-user.sh`. |
| `docs/ARCHITECTURE.md` | Detailed technical architecture, Chromium flags, privacy model. |
| `GUIDE.md` | Comprehensive Persian manual: features, tutorial (12 steps), architecture, FAQ. |

Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full technical
breakdown.

## Development

```sh
make compile      # byte-compile sources and tests
make test         # headless Qt tests (offscreen)
make run          # run from source
make package      # build source + Void xbps archives into dist/
make clean        # remove build/pycache artifacts
```

Tests use only the standard library `unittest` runner and cover the store and
URL rules, migration from Feather config, download history/helpers, ad-blocker
filter matching, extension parsing/persistence/compiled JS, emoji search,
cookie crypto, suggestion ranking, context menus, upload filters, split view,
tab sleeping/waking and a headless UI smoke test. CI runs them on Linux across
multiple Python versions. Contributions are welcome — see
[CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## License and artwork

BunbunGo is released under the [MIT License](LICENSE).

The mascot icon and related artwork in `files/assets` and `files/icons` are
distributed with the project under the same MIT license; see
[docs/ASSETS.md](docs/ASSETS.md). Web content and Qt WebEngine remain under
their respective licenses.

Built with [Qt 6](https://www.qt.io/), [PyQt6](https://riverbankcomputing.com/software/pyqt/)
and [Qt WebEngine](https://doc.qt.io/qt-6/qtwebengine-overview.html).
