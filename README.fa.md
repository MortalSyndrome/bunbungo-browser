<div dir="rtl">

# BunbunGo 3.0.0 🐰

مرورگر سبک، مدرن و بومی برای لینوکس بر پایهٔ PyQt6 / Qt WebEngine — با رابط کاربری کاملاً دست‌ساز (بدون HTML/وب برای رابط)، حالت روشن و تاریک، حالت خصوصی، خواب واقعی تب‌ها برای آزادسازی حافظه، مسدودساز تبلیغات، افزونه‌های اختصاصی، نمای دو تب هم‌زمان و صفحات داخلی بومی.

**وب‌سایت:** [وب‌سایت رسمی BunbunGo](https://mortalsyndrome.github.io/bunbungo-browser/) · **راهنمای جامع فارسی:** [GUIDE.md](GUIDE.md) · **معماری:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · **English:** [README.md](README.md)

## ویژگی‌ها

- **رابط کاربری مدرن و بومی**: نوار تب سفارشی با تب‌های کشسان، نوار آدرس با پیشنهادهای رتبه‌بندی‌شدهٔ هوشمند (بازکردن نشانی، نشانک‌ها، تاریخچه و جستجو)، دکمه‌های چسباندن و ایموجی، نوار نشانک‌ها، نوار یافتن در صفحه، اعلان‌های کشسان (Toast) و دیالوگ‌های گرد.
- **سبک و کم‌مصرف (خواب واقعی تب‌ها)**: تب‌های پس‌زمینه پس از ۲۰ ثانیه منجمد و پس از زمان تعیین‌شده (پیش‌فرض ۱۲۰ ثانیه) کاملاً خوابانده می‌شوند؛ نمای وب و پردازهٔ رندر آن‌ها تخریب می‌شود و با کلیک دوباره بیدار می‌شوند. تب جدید (صفحهٔ خانه) هیچ پردازهٔ رندری نمی‌سازد. پرچم `--process-per-site` رندر پردازه‌ها را میان تب‌های هم‌سایت مشترک می‌کند و گزینهٔ «Free memory now» حافظه را فوراً آزاد می‌کند. نشانگر زندهٔ مصرف RAM در نوار وضعیت.
- **نمای دو تب هم‌زمان (Split view)**: دو تب را کنار هم نشان دهید (`Ctrl+Shift+S`)؛ با کلیک روی هر pane همان تب فعال می‌شود، بستن یک pane تب دیگر را زنده نگه می‌دارد و جفت split در نشست ذخیره می‌شود.
- **مسدودساز تبلیغات و ردیاب‌ها**: لیست داخلی `files/assets/blocklist.txt` به‌همراه فایل‌های دلخواه شما در `~/.config/bunbungo/filters/`؛ پشتیبانی از قواعد میزبان، الگو، مسیر، استثنا (`@@`)، نوع منبع، شخص‌وثالث، دامنه و پنهان‌سازی عناصر (`##`). کلید سپر در نوار ابزار و `Ctrl+Shift+A` برای روشن/خاموش‌کردن و شمارندهٔ درخواست‌های مسدودشدهٔ هر سایت. پنهان‌سازی عناصر در تنظیمات جداگانه قابل خاموش‌کردن است.
- **افزونه‌های اختصاصی**: صفحهٔ `bunbungo://extensions` (`Ctrl+Shift+E`) مدیریت افزونه‌های سبک ذخیره‌شده به‌صورت JSON در `~/.config/bunbungo/extensions/`. نصب از فایل یا متن اسکریپت کاربری (`.user.js` با `@name`، `@match`، `@include`، `@exclude`، `@run-at`)، بستهٔ استایل (`.css`)، افزونهٔ JSON (`name`، `matches`، `exclude`، `css`، `js`، `run_at`)، نشانی اینترنتی یا متن چسبانده‌شده. هر افزونه را می‌توان جداگانه روشن، خاموش یا حذف کرد؛ نمونهٔ آمادهٔ «Clean YouTube — hide Shorts» با یک کلیک نصب می‌شود.
- **انتخابگر ایموجی بومی**: `Ctrl+Shift+.`، `Ctrl+Alt+E`، دکمهٔ ایموجی در نوار ابزار یا صفحهٔ خانه؛ بیش از ۴۳۰ ایموجی در ۹ دسته با جستجوی انگلیسی و فارسی، ایموجی‌های اخیر و درج در فیلد متنی یا محل مکان‌نمای ورودی/متن قابل‌ویرایش صفحهٔ وب (در غیر این صورت کپی به کلیپ‌بورد).
- **کپی و چسباندن در همه‌جا**: منوی راست‌کلیک سفارشی در همهٔ فیلدهای متنی (نوار آدرس، نوار یافتن، جستجوی صفحهٔ خانه و دیالوگ‌ها) با Cut/Copy/Paste/Paste and go/Select all؛ دکمهٔ چسباندن و «Paste and go» هوشمند و «Copy page address» در نوار آدرس؛ پشتیبانی کامل از پرچم‌های ویرایش WebEngine در صفحات وب، کپی انتخاب و «Search the web for …» و اقدامات تصویر (بازکردن، کپی تصویر، ذخیرهٔ تصویر، کپی نشانی تصویر).
- **صفحهٔ خانهٔ بومی**: جستجو با انتخابگر ایموجی، تاریخ و ساعت، میان‌برهای سریع قابل ویرایش.
- **صفحات داخلی**: `bunbungo://history`، `bunbungo://bookmarks`، `bunbungo://downloads`، `bunbungo://extensions`، `bunbungo://settings`، `bunbungo://about`.
- **حالت خصوصی**: پنجرهٔ خصوصی با پروفایل موقت در حافظه (بدون ذخیرهٔ کوکی، کش، تاریخچه یا نشست). فهرست دانلودهای پنجرهٔ خصوصی فقط در حافظه می‌ماند.
- **مدیر دانلود و پرونده‌ها**: نمایش پیشرفت، سرعت، تکمیل و خطا با اعلان؛ بازکردن فایل، نمایش در مدیر فایل سیستم (FileManager1 با جایگزین پوشه)، بازکردن پوشهٔ دانلود، لغو و پاک‌کردن موارد پایان‌یافته. تاریخچهٔ دانلود در `downloads.json` (حداکثر ۲۰۰ مورد) ذخیره می‌شود و پوشهٔ دانلود از تنظیمات قابل تغییر است.
- **آپلود فایل**: دیالوگ بومی آپلود که آخرین پوشه را به خاطر می‌سپارد، نوع‌های پذیرفته‌شدهٔ سایت را به فیلترهای فشرده تبدیل می‌کند و حالت‌های تک‌فایل، چندفایل، پوشه و ذخیره را پوشش می‌دهد.
- **جستجو در صفحه**، **بزرگ‌نمایی**، **ذخیره به PDF**، **ذخیرهٔ صفحه**، **مشاهدهٔ سورس**، **تمام‌صفحه**، **راست‌کلیک کامل** روی لینک‌ها/تصاویر/متن‌ها.
- **تک‌نمونه‌ای**: باز کردن لینک‌ها از سایر برنامه‌ها در تب جدید همان پنجره.
- **نشست**: بازیابی تب‌های قبلی (همراه با جفت split) در اجرای بعدی (قابل خاموش کردن).
- **واردکردن کوکی‌ها از Brave/Chromium** با `bunbungo_import.py`.
- **سازگاری با نسخهٔ قبلی (Feather)**: پوشهٔ `~/.config/feather` در نخستین اجرا کپی می‌شود و پیوندهای `feather://` و متغیرهای `FEATHER_*` همچنان کار می‌کنند.

راهنمای جامع کاربری، آموزش، معماری و پرسش‌های متداول در فایل [GUIDE.md](GUIDE.md) قرار دارد. تصاویر محیط برنامه در `docs/screenshots/` موجود است.

## میان‌برها

| کلید | کار |
| --- | --- |
| `Ctrl+T` | تب جدید |
| `Ctrl+N` / `Ctrl+Shift+N` | پنجرهٔ جدید / پنجرهٔ خصوصی |
| `Ctrl+W` | بستن تب |
| `Ctrl+Shift+T` | بازکردن تب بسته‌شده |
| `Ctrl+L` | پرش به نوار آدرس |
| `Ctrl+R` / `F5` | بارگذاری مجدد |
| `Ctrl+Shift+R` | بارگذاری بدون کش |
| `Alt+Left` / `Alt+Right` / `Alt+Home` | عقب / جلو / صفحهٔ خانه |
| `Ctrl+H` / `Ctrl+Shift+O` / `Ctrl+J` | تاریخچه / نشانک‌ها / دانلودها |
| `Ctrl+Shift+E` / `Ctrl+Shift+A` | افزونه‌ها و فیلترها / روشن و خاموش‌کردن مسدودساز تبلیغات |
| `Ctrl+Shift+S` | نمای دو تب هم‌زمان (Split view) |
| `Ctrl+Shift+.` یا `Ctrl+Alt+E` | انتخابگر ایموجی |
| `Ctrl+Shift+B` | نمایش/پنهان‌کردن نوار نشانک‌ها |
| `Ctrl+D` | نشانک‌گذاری صفحه (از نوار آدرس: ستاره) |
| `Ctrl+F` / `F3` / `Shift+F3` | یافتن در صفحه / بعدی / قبلی |
| `Ctrl+Plus` / `Ctrl+Minus` / `Ctrl+0` | بزرگ‌نمایی / کوچک‌نمایی / بازنشانی |
| `Ctrl+P` / `Ctrl+S` / `Ctrl+U` | ذخیره PDF / ذخیرهٔ صفحه / نمایش سورس |
| `F11` | تمام‌صفحه |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | تب بعدی / قبلی |
| `Ctrl+1..9` | انتخاب تب (۹ = آخرین تب) |
| `Ctrl+Q` | خروج |
| `Esc` | بستن نوار یافتن / خروج از تمام‌صفحه / توقف بارگذاری |

## نصب سریع — هر توزیع لینوکسی (یک اسکریپت، بدون root)

```sh
git clone https://github.com/MortalSyndrome/bunbungo-browser.git
cd bunbungo-browser
./install-user.sh
bunbungo
```

### پیش‌نیازها به تفکیک توزیع

| توزیع | دستور نصب پیش‌نیاز |
| --- | --- |
| **Void** | `sudo xbps-install -S python3 python3-PyQt6 python3-PyQt6-WebEngine qt6-webengine python3-cryptography` |
| **Arch / Manjaro** | `sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine qt6-webengine python-cryptography` |
| **Debian 13+ / Ubuntu 24.04+ / Mint** | `sudo apt install python3-pyqt6 python3-pyqt6-webengine python3-cryptography` |
| **Fedora** | `sudo dnf install python3-qt6 python3-qt6-webengine python3-cryptography` |
| **openSUSE** | `sudo zypper install python311-qt6 python311-qt6-webengine python3-cryptography` |
| **Alpine** | `sudo apk add py3-pyqt6 py3-pyqt6-webengine py3-cryptography` |
| **Gentoo** | `sudo emerge -av dev-python/PyQt6 dev-python/PyQt6-WebEngine dev-python/cryptography` |
| **هر توزیع (venv)** | `python3 -m venv .venv && . .venv/bin/activate && python3 -m pip install -r requirements-dev.txt` |

نکته: بستهٔ **WebEngine** مهم‌ترین بخش است (موتور Chromium را فراهم می‌کند)؛ pyqt6 معمولی کافی نیست. در توزیع‌هایی که PyQt6-WebEngine ندارند یا خیلی قدیمی است، روش venv همیشه کار می‌کند.

## نصب کاربری (بدون نیاز به root)

```sh
./install-user.sh
bunbungo
```

این اسکریپت فایل‌ها را در `~/.local/share/bunbungo`، اجراپذیر را در `~/.local/bin/bunbungo`، میان‌بر را در `~/.local/share/applications/bunbungo.desktop` و آیکون‌ها را در `~/.local/share/icons/hicolor/.../apps/bunbungo.png` نصب می‌کند. `~/.local/bin` در PATH شما جلوتر از `/usr/bin` است، بنابراین دستور `bunbungo` نسخهٔ جدید را اجرا می‌کند.

برای حذف نصب کاربری (تنظیمات و داده‌ها در `~/.config/bunbungo` حفظ می‌شوند):

```sh
./scripts/uninstall-user.sh
```

## اجرا از سورس

نیازمندی‌ها: Python 3.10+، Qt 6 WebEngine، `PyQt6`، `PyQt6-WebEngine` و `cryptography` (فقط برای واردکردن کوکی).

```sh
python3 files/bunbungo.py
make test    # آزمون‌های خودکار (بدون نمایشگر)
```

در Void Linux:

```sh
sudo xbps-install -S python3 python3-PyQt6 python3-PyQt6-WebEngine qt6-webengine python3-cryptography
```

## ساخت بستهٔ Void (xbps)

پوشهٔ `files/` و `template` با ساختار قالب‌های void-packages سازگارند. آرشیو `bunbungo-browser-void.tar.gz` حاوی `srcpkgs/bunbungo-browser/` است. برای ساخت آن `make package` را اجرا کنید یا آن را از صفحهٔ Releases دریافت کنید. پس از قرار دادن در `void-packages/srcpkgs/`:

```sh
./xbps-src pkg bunbungo-browser
sudo xbps-install -y -R hostdir/binpkgs bunbungo-browser
```

نیازمندی‌ها: `python3`، `python3-PyQt6`، `python3-PyQt6-WebEngine`، `qt6-webengine`، `python3-cryptography`.

## ساختار پروژه

- `files/bunbungo.py` — نقطهٔ ورود، پنجرهٔ اصلی، مدیریت تب‌ها، نشست، IPC و حالت خصوصی
- `files/bunbungo_theme.py` — پالت روشن/تاریک و QSS
- `files/bunbungo_icons.py` — آیکون‌های برداری دست‌ساز با QPainter
- `files/bunbungo_store.py` — تنظیمات، نشانک‌ها، تاریخچه، میان‌برها، نشست
- `files/bunbungo_widgets.py` — ویجت‌های سفارشی (نوار تب، نوار آدرس، دیالوگ‌ها و …)
- `files/bunbungo_pages.py` — صفحات داخلی بومی
- `files/bunbungo_downloads.py` — مدیر دانلود و تاریخچهٔ ماندگار دانلودها
- `files/bunbungo_blocker.py` — مسدودساز تبلیغات/ردیاب (قواعد ABP، پنهان‌سازی عناصر و رهگیر درخواست WebEngine)
- `files/bunbungo_extensions.py` — مدیر افزونه‌های اختصاصی (userscript، CSS و JSON)
- `files/bunbungo_emoji.py` — فهرست ایموجی‌ها و جستجوی فارسی/انگلیسی
- `files/bunbungo_import.py` — واردکردن کوکی از مرورگرهای Chromium
- `files/assets/` و `files/icons/` — تصاویر، آیکون‌ها و لیست مسدودسازی داخلی (blocklist.txt)
- `install-user.sh` — نصب‌کنندهٔ کاربری
- `scripts/` — ساخت بسته و حذف نصب کاربری
- `tests/` — آزمون‌های واحد و دودی رابط کاربری
- `docs/` — معماری، دارایی‌ها و تصاویر

## مجوز

این پروژه با مجوز [MIT](LICENSE) منتشر می‌شود. مشارکت‌ها از طریق [CONTRIBUTING.md](CONTRIBUTING.md) و با رعایت [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) پذیرفته می‌شوند؛ گزارش‌های امنیتی را طبق [SECURITY.md](SECURITY.md) خصوصی ارسال کنید.

</div>
