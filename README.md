# Krite Account Manager

A Windows 11 account switcher with one bilingual desktop application. It reads saved Steam account metadata, displays avatars, and prepares sign-in from a token supplied by the user. The purple interface has smooth cards and top-right desktop status notifications with an animated glowing progress indicator.

## Amethyst interface

The app includes a Russian/English language switch. The installer installs one executable and lets you choose the installation language. Language changes preserve the current filter and unsaved form input in memory.

- Current Steam account panel on the right, with a large avatar and SteamID.
- The status indicates the local Steam session. It does not claim remote online presence.
- Accounts includes All accounts and From bulk import filters. Bulk import remains a separate workspace page.
- Add account slides into the right panel without resizing the account list.
- Groups opens a card overview and an editor for the selected group.
- Bulk import uses side-by-side input and results with save/launch mode above.
- Large notifications use the account avatar for successful sign-in and minimal symbols for other states.
- Cached neon navigation, smooth scrolling and transitions use a shared 60 Hz UI clock.
- A high-resolution Windows timer is active while the window is visible. There is no zero-delay repaint loop.

The native viewport is tested with 1000 synthetic profiles and reuses canvas row slots. Frame-rate targets are measured on the test machine and are not a guarantee for every PC.

Click the pin beside **Sign in** to keep an account at the top. **Pinned** filters the list, and search works within the filter. Pins are stored locally. Discord Rich Presence includes a **GitHub** button linking to this repository.

Булавка справа от «Войти» закрепляет аккаунт в начале списка. Повторное нажатие снимает закрепление. Фильтр «Закреплённые» работает вместе с поиском. В активности Discord есть кнопка GitHub со ссылкой на проект.

После обычного входа через логин и пароль Krite автоматически добавляет профиль,
когда Steam сохраняет его в `config/loginusers.vdf`. Список проверяется каждые
4 секунды, в том числе при свёрнутом окне. Поддерживаются SteamID64 за пределами
старого фильтра `7656119…`. У таких профилей отображаются отметка Steam и кнопка
«Войти», выбирающая сохранённый аккаунт и перезапускающая обычный клиент Steam.
Steam использует свою сохранённую сессию и при необходимости запрашивает пароль
или подтверждение. Группы и закрепления сохраняются, проверка токенов эти профили
пропускает. Аккаунты с импортированными токенами используют прежний способ входа.

After a normal password sign-in, Krite discovers the profile once Steam saves
it in `config/loginusers.vdf`. Discovery runs every 4 seconds, including while
minimized, and accepts SteamID64 values beyond the old `7656119…` filter. These
profiles show a Steam badge and a **Sign in** button that selects the saved account
and restarts the stock client. Steam uses its own saved session and may request a
password or confirmation. Groups and pins persist, and token checks skip these
profiles. Accounts with imported tokens retain their existing sign-in method.

## Token checker / Проверка токенов

Исправление сохранения токенов: проверка больше не отправляет `ClientLogOff`
после успеха и использует режим постоянной сессии. Ошибка присутствовала и в
1.0.41, и в 1.0.42; откат между ними её не устраняет. Старые результаты проверки
сбрасываются в «Не проверен» с сохранением прежней диагностики; токены, группы и
закрепления остаются на месте. Если Steam уже отозвал токен, потребуется новый
вход: обновление не восстанавливает отозванные сервером данные.

Перед проверкой Krite автоматически закрывает Steam в фоновом потоке и ждёт
завершения процессов. Если закрыть клиент или проверить процессы не удалось,
токены не отправляются. Steam остаётся закрытым после пакета; не запускайте его
во время проверки. Проверка выполняет отдельный вход и может затронуть сессию
того же аккаунта на другом компьютере; такие сессии локальная защита не обнаруживает.

**Проверить на валид** последовательно проверяет сохранённые токены коротким входом на серверы Steam (CM over TLS WebSocket). Клиент Steam для проверки запускать не требуется. Проверка не изменяет файлы клиента и не обновляет refresh token. Плашка на карточке проверяет один аккаунт; правая кнопка мыши показывает причину, EResult и время результата. Кнопка **Стоп** останавливает пакет; при лимите Steam пакет останавливается автоматически.

- **Валид** — Steam подтвердил вход именно в этот аккаунт.
- **Невалид** — токен некорректен/истёк либо Steam явно отклонил его при входе.
- **Нет токена** — локальная копия отсутствует или недоступна; повторите импорт.
- **Не проверен** — сеть, таймаут, лимит, дополнительное подтверждение или неоднозначный ответ. Это не означает невалидность.

Результат и время сохраняются в `accounts.json`. Повторный импорт сбрасывает старую пометку. Это результат на момент проверки: Steam может отозвать токен позже. Импорт по-прежнему выполняет только локальные проверки; для серверной проверки нажмите **Проверить на валид** после импорта.

**Check tokens** validates saved client refresh tokens by a short Steam CM logon over TLS WebSocket, then disconnects. The desktop Steam client is not launched. Click a card's badge to check one account; right-click for reason, Steam EResult and timestamp. Stop cancels the batch. Steam throttling stops remaining requests. Results persist locally and are reset by reimport. Network failures, throttling, missing local credentials and confirmation requirements are never classified as invalid credentials.

Protocol sources, result mapping and verification limits: [TOKEN_CHECK.md](TOKEN_CHECK.md).

## Install / Установка

### Массовое удаление / Bulk deletion

Отмечайте аккаунты флажками слева в карточках (или нажатием на свободную часть
карточки). **Удалить выбранные** удаляет отмеченные аккаунты, включая скрытые
текущим поиском/фильтром. Выбор сохраняется при прокрутке и смене фильтра.
**Удалить все** удаляет весь список, независимо от поиска и группы. Обе кнопки
требуют одного подтверждения с количеством аккаунтов. Steam закрывается один
раз для всего пакета. Записи удаляются из Krite, списка Steam и хранилища
токенов Krite; игры и сохранения не удаляются. Создаётся резервная копия;
при ошибке записи откатывается весь пакет. Имена групп сохраняются.

Select accounts with the left checkbox or empty card area. **Delete selected**
includes selected accounts hidden by the current filter; **Delete all** targets
the entire list. Both show one confirmation and close Steam once. The batch
updates account history, Steam's list and Krite's token vault together, with
backup and rollback on write failure. Games, saves and group definitions remain.

Validation: all 126 Windows tests passed, including subset/all deletion,
rollback, preservation of other accounts and saves, cancellation of confirmation,
and native Russian/English selection and deletion controls.

Download `krite-account-manager-setup.exe` from [Releases](https://github.com/g8201/krite-account-manager/releases). Choose English or Russian in the installer; the Start menu shortcut launches the corresponding application. The installed folder contains both `krite-account-manager.exe` (Russian) and `krite-account-manager-en.exe` (English).

Скачайте установщик из раздела Releases. Выберите русский или английский язык: ярлык запустит соответствующую версию программы. В папке установки доступны обе языковые версии.

The app checks the latest public GitHub Release on launch. A visible **Check for updates** button repeats the check at any time. It downloads the installer and its SHA-256 checksum, verifies the file, and switches the button to **Install update**. Installing requires one click; a network failure leaves the existing version usable. Every push to `main` builds a Windows installer and publishes a new versioned Release through GitHub Actions. Changes made only in chat or on a local computer are not published until committed and pushed.

Updates started in Krite install in the background and reopen the same language. Removing an account closes Steam and removes the local entry from both lists. A stale copy restored by Steam stays hidden in Krite and is removed on refresh when Steam is closed. Add the account again in Krite or sign in to that account in the running official Steam client to undo the exclusion.

Обновление из Krite устанавливается в фоне и снова открывает программу на выбранном языке. При удалении Krite закрывает Steam и убирает аккаунт из обоих локальных списков. Если Steam восстановит запись, Krite скроет её и удалит при обновлении списка с закрытым Steam. Чтобы вернуть аккаунт, добавьте его заново через Krite или войдите в него в работающем официальном клиенте Steam.

## Массовая загрузка / Bulk import

Поле токенов, выбор режима и результат загрузки оформлены отдельными панелями
в общей фиолетовой палитре. Кнопка «Вставить» использует существующий обработчик
буфера обмена. Компоновка проверяется в RU/EN при размерах окна 900×600 и 1180×760
и масштабе 100%, 125%, 150%, 200%. Логика импорта, сохранения и запуска Steam
остаётся прежней.

The redesigned bulk import page aligns the editor, mode cards and result panel.
Paste uses the existing clipboard handler. Layout checks cover both languages,
minimum and standard window sizes, and 100–200% scaling. Import processing and
persistence retain their existing implementation.

![Оформление массовой загрузки на тестовом запуске](ui-preview/screens/bulk-new.png)

Вкладка **Массовая загрузка** принимает до 1000 токенов, каждый с новой строки (максимум 4 МБ). Два режима:

- **Без запуска Steam** — сохраняет аккаунты существующим способом в настройки Steam. Открытый клиент закрывается перед записью и остаётся закрытым. Выбор аккаунта для автологина сохраняется.
- **С запуском Steam** — сначала сохраняет пакет, затем один раз запускает Steam для последнего успешно сохранённого аккаунта.

Повторы SteamID внутри пакета пропускаются (используется первый корректный токен). Уже сохранённый аккаунт обновляется. Некорректные и просроченные токены пропускаются; ошибки показаны по номеру строки без токенов. Успешные строки удаляются из поля ввода, ошибочные остаются для исправления. При ошибке записи изменения текущего аккаунта откатываются; ранее сохранённые аккаунты остаются. Перед записью создаются резервные копии по существующему пути. Импорт не подтверждает вход: после него используйте «Проверить на валид» для серверной проверки. У новых аккаунтов имя временно имеет вид `user_<SteamID64>` до получения данных Steam.

The **Bulk import** tab accepts 1–1000 tokens, one per line, up to 4 MB. Save-only mode closes running Steam before writing and leaves it closed, preserving the selected auto-login account. Launch mode saves the batch, then starts Steam once for the last successfully saved account. Duplicate SteamIDs within a batch are skipped; existing accounts are updated. The report lists saved rows, duplicates and errors without exposing credentials. Successful rows leave the input; failed rows remain for retry. A failed account write rolls back that account, preserving prior successes. Import checks token claims locally; use Check tokens afterward for server-side validation.

## Проверки этой ревизии / Validation

This change is based on `main` commit `a38ca7493c3bff2a3d79599a69652df505684929`, preserving its native account canvas, navigation, layout, animations and password-login preference fixes. The existing restriction button and badges now check token validity.

On Windows x64 / Python 3.12.16, `python -m unittest discover -s . -q` passed all 115 tests, including the current 1000-profile canvas smoke check and the Russian/English token-check UI tests. Both one-file executables were built with the pinned PyInstaller and were launched and closed successfully using isolated temporary application data. A live Steam probe rejected one synthetic token with EResult 5. A real valid token was not used, so successful target authentication remains unverified. Inno Setup was unavailable; no installer or GitHub release was produced. Run `build.cmd` on Windows with Python 3.12 to reproduce the normal build.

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

`build.cmd` builds both language variants and compiles the installer when Inno Setup is installed. `app_en.py` is generated from `app.py` and `make_english.py` so both versions share the same logic. Update `make_english.py` when adding visible Russian text. Do not edit the generated English source directly. Run `python -m unittest discover -s . -q` on Windows for the full suite, or `python gui_canvas_smoke.py` for the current viewport smoke check.

## Data and limitations

Account history and avatar cache stay under `%LOCALAPPDATA%\krite-token-login`; Steam data and backups stay on the user's computer. Never commit tokens, Steam data directories, caches, or `build_info.py` generated by CI. The displayed sign-in result reflects the observed Steam client session and can be inconclusive if Steam requires another confirmation. Windows/Steam runtime behavior must be checked on the target machine; Linux GUI checks cannot establish compatibility.

See [UPSTREAM.md](UPSTREAM.md) for implementation provenance. This project is licensed under GNU GPLv3; see [LICENSE](LICENSE). Third-party dependencies retain their own licenses.

