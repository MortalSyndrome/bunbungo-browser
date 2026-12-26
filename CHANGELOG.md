# Changelog

All notable changes to BunbunGo are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [3.0.0] - 2026-12-26

### Added

- **Real tab sleeping (memory saver 2.0):** background tabs that stay idle past
  the configured timeout now destroy their `QWebEngineView`/`QWebEnginePage`
  and free the renderer process; a lightweight native placeholder keeps the
  tab's title, favicon and URL, and clicking it reloads the page. Audio-playing
  tabs are skipped, tabs hidden by closing/opening are tracked, and titles/
  favicons survive sleep/wake.
- **Free memory now** action (main menu and Settings → Performance) to sleep
  idle background tabs immediately.
- **Native ad/tracker blocker** (`bunbungo_blocker.py`): ABP-subset parser
  supporting host, wildcard, path, exception (`@@`), resource-type,
  third-party, domain and cosmetic (`##`) rules; bundled
  `files/assets/blocklist.txt` (155 rules + cosmetic rules) and custom lists
  in `~/.config/bunbungo/filters/`. Toolbar shield shows per-site blocked
  request counts and toggles blocking (`Ctrl+Shift+A`); cosmetic filtering has
  its own toggle in Settings.
- **Custom lightweight extensions** (`bunbungo_extensions.py` and
  `bunbungo://extensions`, `Ctrl+Shift+E`): userscripts (`.user.js` with
  `@name`, `@match`, `@include`, `@exclude`, `@run-at`), CSS stylesheet packs
  and JSON extensions (`name`, `matches`, `exclude`, `css`, `js`, `run_at`).
  Install from file, URL or pasted text; enable/disable/remove; one-click
  "Clean YouTube — hide Shorts" example. Stored in
  `~/.config/bunbungo/extensions/` and injected as one combined script.
- **Split view:** show two tabs side by side (`Ctrl+Shift+S`, toolbar button,
  main menu or tab context menu) with independent panes, focus-synced active
  tab, clean exit when switching/creating tabs, safe pane closing and session
  persistence of the split partner.
- **Native emoji picker** (`bunbungo_emoji.py`, `bunbungo_widgets.EmojiPicker`):
  431 emoji in 9 categories, English and Persian keyword search, recent emoji,
  toolbar/new-tab buttons and `Ctrl+Shift+.` / `Ctrl+Alt+E`. Inserts into the
  focused text field (address bar, new tab search, dialogs) or the active
  page's focused input/contenteditable caret, and copies to clipboard when no
  editable target exists.
- **Better copy & paste:** custom context menus for address bar and text
  fields (Undo/Redo/Cut/Copy/Paste/Paste and go/Select all/Copy page address),
  address-bar paste button with clipboard-aware "Paste and go", page context
  menu honouring WebEngine edit flags, user-selection copy and "Search the web
  for …", plus image actions (open, copy image, save image, copy image
  address).
- **Better file manager for downloads and uploads:** download history persists
  in `~/.config/bunbungo/downloads.json` (max 200 entries, sanitised on load,
  private windows excluded); downloads page can open the file, reveal it in
  the system file manager (FileManager1 via D-Bus with folder fallback), open
  the downloads folder and clear finished entries; download folder is
  selectable in Settings. Custom `chooseFiles` upload dialog remembers the
  last folder, maps MIME types/extensions to compact filters and supports
  single/multiple/folder/save modes.
- **Smarter address bar suggestions:** ranked rows with a top search action, a
  URL "Open" row for address-like input, bookmarks ranked before history,
  frequency/recency scoring, deduplication and max 8 results, plus a redesigned
  suggestion popup.
- 9 new QPainter icons (shield, puzzle, smile, split, clipboard, bolt, upload,
  etc.), themed QSS for split panes, emoji popup, match pills and extension
  cards, and sanitisation of new settings (`recent_emojis`,
  `last_upload_dir`, `ad_blocker`, `cosmetic_filtering`).
- New automated tests: `tests/test_blocker.py`, `tests/test_extensions.py`,
  `tests/test_emoji.py`, plus expanded store, downloads and headless UI tests
  (split view, sleep/wake, emoji insertion, suggestion ranking, context menus,
  upload filters, extensions page, ad-blocker toggle).

### Changed

- Chromium flags add `--process-per-site` (share renderers across same-site
  tabs), `--disable-background-mode`, `--disable-domain-reliability`,
  `--disable-client-side-phishing-detection`, `--no-pings` and extra disabled
  features; the live RAM meter now avoids redundant process scans.
- Background-inactive tabs are marked hidden whenever another tab is created
  or selected so the memory saver can sleep them promptly.
- About, Settings, Downloads, New tab and README/documentation updated for
  3.0.0 (11 Python modules, ~10,700 lines).
- Version bumped to `3.0.0` in the app, Void template, CI checks, docs and
  tests.

### Fixed

- Download history now persists correctly even when the default WebEngine
  profile reports `isOffTheRecord()`; persistence is controlled explicitly per
  manager (normal vs private).
- Sleeping tabs no longer overwrite their saved title/icon with stale signals
  (view signals are ignored while a tab has no live view and blocked before
  destroying it).
## [2.0.1] - 2026-12-19

### Changed

- Renamed the project brand from BunBunGo to **BunbunGo** across the
  application, CLI, desktop entry, installer, documentation and tests.
- Renamed the repository to `bunbungo-browser`; release downloads and the
  website now live under the new name (old links redirect).
- Rebuilt the project website with a Material 3 design system and added an
  English edition alongside the Persian site.

## [2.0.0] - 2026-12-18

First public release under the BunbunGo name, continuing the earlier Feather
2.0 codebase.

### Added

- Native Qt 6 / PyQt6 browser shell: frameless window, custom title bar,
  elastic tab bar, toolbar, bookmark bar, find bar, 24 px status bar and live
  PSS memory meter.
- Native new tab page with bunny-and-globe hero, time-aware greeting, date,
  search/URL field and editable quick links (up to 10).
- Native internal pages in `bunbungo://` namespace: `newtab`, `history`,
  `bookmarks`, `downloads`, `settings` and `about`.
- Address bar with URL heuristics (`to_url`), pretty URL display, suggestions
  from bookmarks/history/search and six search engines (DuckDuckGo Lite by
  default, DuckDuckGo, Google, Brave Search, Startpage, Bing).
- Memory saver: background tabs freeze after 20 seconds and are discarded
  after a configurable timeout (60/120/300/600 s, default 120 s).
- Private windows with a shared memory-only WebEngine profile, private title
  and badge, and no history/session persistence.
- Download manager with unique filenames, progress, speed, open/reveal,
  cancel and clear-finished actions.
- Find in page (`Ctrl+F`, `F3`, `Shift+F3`), per-tab zoom levels, Save as
  PDF (`Ctrl+P`), Save page (`Ctrl+S`), View source (`Ctrl+U`), full screen
  (`F11`).
- Bookmarks (up to 30 shown in the bookmark bar), searchable history with
  grouping and clear confirmation, session restore, reopen closed tabs
  (`Ctrl+Shift+T`) and single-instance local IPC.
- Offline cookie import from Brave and Chromium `Default` profiles,
  including `v10`/`v11` AES decryption and keyring lookup via `secret-tool`.
- Light, dark and automatic themes with a pastel palette, QSS token system,
  QPainter-drawn icon set and bundled HiDPI icons/assets.
- Drag-and-drop of URLs/files/text, `-p/--private`, `-n/--new-window`,
  `-v/--version`, `-h/--help` CLI options.
- Per-user installer (`install-user.sh`), uninstaller, Void Linux
  `xbps-src` template and packaging scripts.
- Automated test suite (store, URL rules, downloads, cookie crypto, CLI and
  headless UI smoke tests) and GitHub Actions CI.
- Documentation: English README and architecture notes, Persian README and
  comprehensive Persian guide (`GUIDE.md`).

### Changed

- Renamed project and installed application from Feather to BunbunGo
  (`bunbungo` command, `bunbungo://` internal URLs, `~/.config/bunbungo`
  default config folder).
- One-time migration copies an existing legacy `~/.config/feather` folder
  when the new config folder does not exist; legacy `feather://` links and
  `FEATHER_*` environment variables remain accepted.
- Pure-Python Void Linux package template (`bunbungo-browser`) with updated
  metadata and homepage; no architecture-specific code.

### Fixed

- Private windows no longer record visited HTTP/HTTPS pages into history.
- Download progress/state callbacks use default-argument lambdas to avoid
  PyQt signal-arity issues.
- Qt popups, dialogs and the suggestion list render with rounded masks on
  X11 without a compositing manager.
- Window geometry/maximized state is omitted from private windows and the
  session store is left untouched when private windows close.

### Security

- Chromium sandbox remains enabled by default; `--no-sandbox` requires an
  explicit environment variable (`BUNBUNGO_NO_SANDBOX` / legacy
  `FEATHER_NO_SANDBOX`).
- Added [SECURITY.md](SECURITY.md) with vulnerability reporting guidance.

[Unreleased]: https://github.com/MortalSyndrome/bunbungo-browser/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/MortalSyndrome/bunbungo-browser/releases/tag/v3.0.0
[2.0.1]: https://github.com/MortalSyndrome/bunbungo-browser/releases/tag/v2.0.1
[2.0.0]: https://github.com/MortalSyndrome/bunbungo-browser/releases/tag/v2.0.0
