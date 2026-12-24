# Krite Account Manager

A Windows 11 account switcher with Russian and English desktop applications. It reads saved Steam account metadata, displays avatars, and prepares sign-in from a token supplied by the user. The purple interface has smooth cards and top-right desktop status notifications with an animated glowing progress indicator.

Click the pin beside **Sign in** to keep an account at the top. **Pinned** filters the list, and search works within the filter. Pins are stored locally. Discord Rich Presence includes a **GitHub** button linking to this repository.

Булавка справа от «Войти» закрепляет аккаунт в начале списка. Повторное нажатие снимает закрепление. Фильтр «Закреплённые» работает вместе с поиском. В активности Discord есть кнопка GitHub со ссылкой на проект.

## Bans / Блокировки

**Check bans** queries public Steam Community profiles in the current filtered list. VAC is account-wide. Game bans are shown only when Steam displays a notice. Unknown results do not imply a clean account. Click a badge for details. To see CS2 and SCP:SL details, open Steam Support or CS2 stats in your browser, save the English page as HTML and import it for the matching account. Cooldown times use your local time zone. Imports stay in memory until exit. The checker uses no login tokens.

**Проверить баны** запрашивает открытые профили Steam в текущем списке с учётом поиска и фильтра. VAC относится к аккаунту в целом. Игровая блокировка отображается при наличии отметки Steam. «Нет данных» не означает отсутствие бана. Для проверки конкретной игры нажмите плашку в карточке, откройте Steam Support или статистику CS2, сохраните английскую страницу в HTML и выберите «Импорт HTML». Можно загрузить оба отчёта по очереди. Время окончания кулдауна указано в вашем часовом поясе. Импортированные результаты хранятся в памяти до выхода. Чекер не использует токены.

## Install / Установка

Download `krite-account-manager-setup.exe` from [Releases](https://github.com/g8201/krite-account-manager/releases). Choose English or Russian in the installer; the Start menu shortcut launches the corresponding application. The installed folder contains both `krite-account-manager.exe` (Russian) and `krite-account-manager-en.exe` (English).

Скачайте установщик из раздела Releases. Выберите русский или английский язык: ярлык запустит соответствующую версию программы. В папке установки доступны обе языковые версии.

The app checks the latest public GitHub Release on launch. A visible **Check for updates** button repeats the check at any time. It downloads the installer and its SHA-256 checksum, verifies the file, and switches the button to **Install update**. Installing requires one click; a network failure leaves the existing version usable. Every push to `main` builds a Windows installer and publishes a new versioned Release through GitHub Actions. Changes made only in chat or on a local computer are not published until committed and pushed.

Updates started in Krite install in the background and reopen the same language. Removing an account closes Steam and removes the local entry from both lists. A stale copy restored by Steam stays hidden in Krite and is removed on refresh when Steam is closed. Add the account again in Krite to undo the exclusion.

Обновление из Krite устанавливается в фоне и снова открывает программу на выбранном языке. При удалении Krite закрывает Steam и убирает аккаунт из обоих локальных списков. Если Steam восстановит запись, Krite скроет её и удалит при обновлении списка с закрытым Steam. Чтобы вернуть аккаунт, добавьте его заново через Krite.

## Build

On Windows with Python 3.12 and Inno Setup 6.7.4:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe make_english.py
.venv\Scripts\python.exe -m unittest discover -s . -q
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name krite-account-manager --icon assets\krite.ico --add-data "assets;assets" --collect-data customtkinter app.py
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name krite-account-manager-en --icon assets\krite.ico --add-data "assets;assets" --collect-data customtkinter app_en.py
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
```

`build.cmd` builds both language variants and compiles the installer when Inno Setup is installed. `app_en.py` is generated from `app.py` and `make_english.py` so both versions share the same logic. Update `make_english.py` when adding visible Russian text. Do not edit the generated English source directly. Source changes can be tested locally with `python -m unittest discover -s . -q` and `python gui_smoke.py` on a Linux test display.

## Data and limitations

Account history and avatar cache stay under `%LOCALAPPDATA%\krite-token-login`; Steam data and backups stay on the user's computer. Never commit tokens, Steam data directories, caches, or `build_info.py` generated by CI. The displayed sign-in result reflects the observed Steam client session and can be inconclusive if Steam requires another confirmation. Windows/Steam runtime behavior must be checked on the target machine; Linux GUI checks cannot establish compatibility.

See [UPSTREAM.md](UPSTREAM.md) for implementation provenance. This project is licensed under GNU GPLv3; see [LICENSE](LICENSE). Third-party dependencies retain their own licenses.
