# Krite Account Manager

A Windows 11 account switcher with Russian and English desktop applications. It reads saved Steam account metadata, displays avatars, and prepares sign-in from a token supplied by the user. The purple interface has smooth cards and top-right desktop status notifications with an animated glowing progress indicator.

Click the pin beside **Sign in** to keep an account at the top. **Pinned** filters the list, and search works within the filter. Pins are stored locally. Discord Rich Presence includes a **GitHub** button linking to this repository.

Булавка справа от «Войти» закрепляет аккаунт в начале списка. Повторное нажатие снимает закрепление. Фильтр «Закреплённые» работает вместе с поиском. В активности Discord есть кнопка GitHub со ссылкой на проект.

## Bans / Блокировки

**Check bans** scans saved SteamIDs on demand. Krite makes direct requests to Steam without opening a browser. Click an account's badge for Steam Community, VAC CS2 and CS2 cooldown. Account-wide VAC and game bans are shown separately when their game is unknown. The optional environment variable `KRITE_STEAM_WEB_API_KEY` enables GetPlayerBans. The public profile alone cannot reliably rule out restrictions. Private matchmaking data normally requires authorization and will remain unavailable without it. No session tokens are used by the scanner.

**Проверить баны** запускает проверку всех сохранённых SteamID по кнопке. Нажмите на плашку в карточке, чтобы увидеть блокировку сообщества Steam, VAC CS2 и кулдаун CS2. Общий VAC и игровой бан указаны отдельно, если игра неизвестна. Переменная окружения `KRITE_STEAM_WEB_API_KEY` включает GetPlayerBans. Публичный профиль не позволяет надёжно исключить все блокировки. Закрытая статистика требует авторизации. Проверка не открывает браузер и не использует токены сессии.

## Install / Установка

Download `krite-account-manager-setup.exe` from [Releases](https://github.com/g8201/krite-account-manager/releases). Choose English or Russian in the installer; the Start menu shortcut launches the corresponding application. The installed folder contains both `krite-account-manager.exe` (Russian) and `krite-account-manager-en.exe` (English).

Скачайте установщик из раздела Releases. Выберите русский или английский язык: ярлык запустит соответствующую версию программы. В папке установки доступны обе языковые версии.

The app checks the latest public GitHub Release on launch. A visible **Check for updates** button repeats the check at any time. It downloads the installer and its SHA-256 checksum, verifies the file, and switches the button to **Install update**. Installing requires one click; a network failure leaves the existing version usable. Every push to `main` builds a Windows installer and publishes a new versioned Release through GitHub Actions. Changes made only in chat or on a local computer are not published until committed and pushed.

Updates started in Krite install in the background and reopen the same language. Removing an account closes Steam and removes the local entry from both lists. A stale copy restored by Steam stays hidden in Krite and is removed on refresh when Steam is closed. Add the account again in Krite to undo the exclusion.

Обновление из Krite устанавливается в фоне и снова открывает программу на выбранном языке. При удалении Krite закрывает Steam и убирает аккаунт из обоих локальных списков. Если Steam восстановит запись, Krite скроет её и удалит при обновлении списка с закрытым Steam. Чтобы вернуть аккаунт, добавьте его заново через Krite.

## Массовая загрузка / Bulk import

Вкладка **Массовая загрузка** принимает до 1000 токенов, каждый с новой строки (максимум 4 МБ). Два режима:

- **Без запуска Steam** — сохраняет аккаунты существующим способом в настройки Steam. Открытый клиент закрывается перед записью и остаётся закрытым. Выбор аккаунта для автологина сохраняется.
- **С запуском Steam** — сначала сохраняет пакет, затем один раз запускает Steam для последнего успешно сохранённого аккаунта.

Повторы SteamID внутри пакета пропускаются (используется первый корректный токен). Уже сохранённый аккаунт обновляется. Некорректные и просроченные токены пропускаются; ошибки показаны по номеру строки без токенов. Успешные строки удаляются из поля ввода, ошибочные остаются для исправления. При ошибке записи изменения текущего аккаунта откатываются; ранее сохранённые аккаунты остаются. Перед записью создаются резервные копии по существующему пути. Импорт не проверяет подпись токена и не подтверждает вход: это проверяет Steam при последующем входе. У новых аккаунтов имя временно имеет вид `user_<SteamID64>` до получения данных Steam.

The **Bulk import** tab accepts 1–1000 tokens, one per line, up to 4 MB. Save-only mode closes running Steam before writing and leaves it closed, preserving the selected auto-login account. Launch mode saves the batch, then starts Steam once for the last successfully saved account. Duplicate SteamIDs within a batch are skipped; existing accounts are updated. The report lists saved rows, duplicates and errors without exposing credentials. Successful rows leave the input; failed rows remain for retry. A failed account write rolls back that account, preserving prior successes. Token claims are checked locally; authenticity and sign-in still require Steam.

## Проверки этой ревизии / Validation

`python -m unittest discover -s . -q`, `python gui_smoke.py`, and `python gui_english_smoke.py` exercise synthetic accounts, both batch modes, no-launch behavior, selection preservation, duplicate detection, invalid input, partial write rollback, launch failure and the new UI. These checks use mocked Windows registry/DPAPI/process calls on Linux. No Windows executable or installer was built in this environment; real Steam sign-in and DPAPI on Windows remain unverified. Run `build.cmd` on Windows with Python 3.12 to build both executables and, when Inno Setup is present, the installer.

## Группы и источник аккаунта / Groups and import source

У аккаунтов из массовой загрузки отображается отметка «Массовая загрузка». Во вкладке **Группы** выбор аккаунта и состав группы показаны карточками с аватаркой, именем и SteamID. Выбранная карточка подсвечивается фиолетовым. Поиск и страницы по 24 аккаунта позволяют работать с большими списками. Вкладка **Группы** позволяет создать группу с собственным названием, переименовать или удалить её, выбрать аккаунт из списка и добавить его в группу либо убрать из неё. Один аккаунт состоит в одной группе. Удаление группы сохраняет аккаунты. На вкладке **Аккаунты** доступен фильтр по группе. Названия и состав сохраняются после перезапуска.

Для импортированных токенов Krite хранит отдельную копию, защищённую Windows DPAPI текущего пользователя, и повторно подготавливает её при нажатии «Войти». Старые записи массового импорта распознаются по служебному имени и восстанавливаются из существующего локального кэша, если он ещё доступен. Если Steam уже удалил этот токен, программа просит повторить импорт. Удаление аккаунта удаляет отдельную сохранённую копию. Подтверждение фактического входа требует проверки с настоящим аккаунтом в Steam.

The **Groups** tab supports named groups, renaming, deletion and assigning an account selected from the saved list. Each account belongs to at most one group. Removing a group keeps its accounts. The account list has a group filter and displays bulk-import origin. Imported credentials are saved separately using Windows user DPAPI and reapplied on sign-in. Legacy imports recover their credential from Steam's existing cache when available; missing credentials require reimport. Actual Steam sign-in remains target-dependent.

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

