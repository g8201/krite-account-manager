"""Generate the English application from the same tested Russian source."""
import ast
from pathlib import Path

TRANSLATIONS = {
    'У аккаунта нет сохранённого логина. Войдите в него в Steam и обновите список.': 'The account has no saved login name. Sign in through Steam and refresh the list.',
    'Несколько аккаунтов — один пакет': 'Multiple accounts in one batch',
    'Список токенов': 'Token list',
    'Вставьте список токенов\nчерез кнопку или Ctrl+V': 'Paste your token list\nusing the button or Ctrl+V',
    'Здесь появится результат сохранения': 'Save results will appear here',
    'Каждый токен с новой строки': 'One token per line',
    'Режим сохранения': 'Save mode',
    'Steam останется закрытым': 'Keep Steam closed',
    'Последний аккаунт из пакета': 'Last account in the batch',
    'Перед сохранением пакета\nоткрытый Steam будет закрыт.': 'Running Steam will close\nbefore the batch is saved.',
    'Результат загрузки': 'Import result',
    'До 1000 токенов · 4 МБ': 'Up to 1000 tokens · 4 MB',
    'Войдите через Steam': 'Sign in through Steam',
    'Удалить аккаунтов: ': 'Delete accounts: ',
    'Steam закроется. Выбранные аккаунты и их токены\nбудут удалены из Krite. Игры и сохранения останутся.': 'Steam will close. Selected accounts and their tokens\nwill be removed from Krite. Games and saves will remain.',
    'Удалить выбранные': 'Delete selected',
    'Удалить выбранные (': 'Delete selected (',
    'Удалить все': 'Delete all',
    'Удаляю аккаунты…': 'Deleting accounts…',
    'Удалено аккаунтов: ': 'Accounts deleted: ',
    'Закрываю Steam перед проверкой на валид…': 'Closing Steam before checking validity…',
    'Для проверки токенов закройте Steam. Проверка выполняет отдельный вход.': 'Close Steam before checking tokens. The check performs a separate logon.',
    'Стоп: ': 'Stop: ',
    'Стоп: 0 / ': 'Stop: 0 / ',
    'Невалид': 'Invalid',
    'Проверить на валид': 'Check validity',
    'Не удалось сохранить результаты проверки токенов.': 'Could not save token check results.',
    'Текущий аккаунт': 'Current account',
    'Выполнение действия': 'Working',
    'Не удалось выполнить действие': 'Action failed',
    'Выберите аккаунт': 'Select an account',
    'Аккаунты группы': 'Group accounts',
    'В группе пока нет аккаунтов': 'No accounts in this group yet',

    'Не удалось прочитать сохранённый токен. Добавьте аккаунт повторно.': 'Could not read the saved token. Add the account again.',
    'Сохранённый токен отсутствует. Повторите массовую загрузку.': 'Saved token is missing. Repeat bulk import.',
    'SteamID сохранённого токена не совпадает с аккаунтом.': 'Saved token SteamID does not match the account.',
    'Выберите группу.': 'Select a group.',
    'Укажите уникальное название группы: 1–60 символов.': 'Enter a unique group name: 1–60 characters.',
    'Повреждён список групп.': 'Group list is corrupted.',
    'Группы': 'Groups',
    'Все группы': 'All groups',
    'Без группы': 'Ungrouped',
    ' · Массовая загрузка': ' · Bulk import',
    'Название группы': 'Group name',
    'Создать группу': 'Create group',
    'Переименовать': 'Rename',
    'Удалить группу': 'Delete group',
    'Добавить в группу': 'Add to group',
    'Убрать из группы': 'Remove from group',

    'Успешный вход в аккаунт «': 'Signed in to «',
    'Успешный вход в аккаунт': 'Signed in to Steam',
    'Steam не подтвердил вход · время ожидания истекло': 'Steam sign-in confirmation timed out',
    'Вход не подтверждён · проверьте окно Steam': 'Sign-in unconfirmed · check the Steam window',
    'Неверные данные аккаунта · вход не завершён': 'Incorrect account details · sign-in incomplete',
    'Загрузка ': 'Downloading ',
    'Не удалось скачать обновление': 'Could not download update',
    'Закреплённые': 'Pinned',
    'Дождитесь завершения операции': 'Wait for the current operation to finish',
    'Не удалось сохранить закрепление': 'Could not save pin settings',
    'Аккаунт закреплён': 'Account pinned',
    'Аккаунт откреплён': 'Account unpinned',
    'Нажмите на булавку рядом с «Войти», чтобы закрепить аккаунт': 'Click the pin beside Sign in to pin an account',
    'Удалить аккаунт?': 'Remove account?',
    'Steam закроется. Аккаунт исчезнет из списков\nKrite и Steam на этом компьютере.': 'Steam will close. This account will be removed\nfrom Krite and Steam on this computer.',
    'Дождитесь завершения входа': 'Wait for sign-in to finish',
    'Устанавливаю обновление…': 'Installing update…',
    'Ошибка проверки Steam · ': 'Steam check error · ',
    'Steam запущен · вход не подтверждён': 'Steam running · sign-in unconfirmed',
    'Процесс запуска Steam завершён · код ': 'Steam launcher exited · code ',

    'Слишком большой пакет: максимум 4 МБ.': 'Batch too large: maximum 4 MB.',
    'Вставьте от 1 до 1000 токенов, каждый с новой строки.': 'Paste 1 to 1000 tokens, one per line.',
    'Некорректный или просроченный токен': 'Malformed or expired token',
    'Массовая загрузка': 'Bulk import',
    'Каждый токен с новой строки. Открытый Steam будет закрыт перед сохранением.': 'One token per line. Running Steam will be closed before saving.',
    'Без запуска Steam': 'Without launching Steam',
    'С запуском Steam': 'Launch Steam after saving',
    'Один запуск для последнего сохранённого аккаунта': 'One launch for the last saved account',
    'Сохранить пакет': 'Save batch',
    'Сохраняю пакет…': 'Saving batch…',
    'Сохранено: ': 'Saved: ',
    ' · Повторы: ': ' · Duplicates: ',
    ' · Ошибки: ': ' · Errors: ',
    'Сохранён': 'Saved',
    'Повтор': 'Duplicate',
    'Ошибка': 'Error',
    '\nSteam запущен. Вход ещё не проверен.': '\nSteam launched. Sign-in has not been verified.',
    'Сохранение пакета: ': 'Saving batch: ',

    'Аккаунт невалид · вход не завершён': 'Account invalid · sign-in incomplete',
    'Нужен полный JWT из трёх частей.': 'A complete three-part JWT is required.',
    'Неверное содержимое токена.': 'Invalid token payload.',
    'Токен не предназначен для клиента Steam.': 'Token is not intended for the Steam client.',
    'Срок действия токена истёк или не указан.': 'Token expiry is missing or has passed.',
    'В токене отсутствует корректный SteamID64.': 'Token does not contain a valid SteamID64.',
    'Незавершённая строка VDF.': 'Unterminated VDF string.',
    'Неверный SteamID для статуса.': 'Invalid SteamID for status.',
    'Ошибка подготовки входа (': 'Sign-in preparation error (',
    'Требуется Windows и установленный клиент Steam.': 'Windows and an installed Steam client are required.',
    'Логин должен содержать 2–64 латинских символа, цифры или _.': 'Login must have 2–64 Latin letters, digits or _.',
    'Не найден steam.exe.': 'steam.exe was not found.',
    'Повреждена запись аккаунта Steam.': 'Steam account entry is corrupted.',
    'Steam доступен только на Windows.': 'Steam is available only on Windows.',
    'Не найден Steam. Установите и запустите клиент.': 'Steam not found. Install and start the client.',
    'Ошибка интерфейса. Перезапустите приложение.': 'Interface error. Restart the application.',
    'Не удалось разобрать VDF. Изменения отменены.': 'Could not parse VDF. Changes reverted.',
    'Незакрытый блок VDF.': 'Unclosed VDF block.',
    'Неожиданная структура настроек Steam.': 'Unexpected Steam settings structure.',
    'Windows DPAPI не смог сохранить токен.': 'Windows DPAPI could not protect the token.',
    'Не удалось закрыть Steam. Проверьте права доступа и повторите вход.': 'Could not close Steam. Check permissions and retry.',
    'ошибка Windows': 'Windows error',
    'ошибка доступа или запуска Steam': 'Steam access or launch error',
    'Повреждён список аккаунтов krite. Исходный файл сохранён.': 'Krite account list is corrupted. Original file was preserved.',
    'Повреждён список удалённых аккаунтов.': 'Deleted account list is corrupted.',
    'Неверный SteamID.': 'Invalid SteamID.',
    'Аккаунт не найден. Обновите список.': 'Account not found. Refresh the list.',
    'Повреждена запись аккаунта.': 'Account entry is corrupted.',
    'У аккаунта нет логина. Добавьте его входом по токену.': 'Account has no login. Add it with token sign-in.',
    '+  Добавить аккаунт': '+  Add account',
    'Поиск аккаунта': 'Search accounts',
    'Аккаунты': 'Accounts',
    'Вставьте токен аккаунта': 'Paste account token',
    'Вставить': 'Paste',
    'Войти по токену': 'Sign in with token',
    'Готов к работе': 'Ready',
    'Следующий аккаунт выбран · завершаю текущую подготовку': 'Next account selected · finishing current preparation',
    'Удаляю аккаунт…': 'Removing account…',
    'Подготавливаю вход…': 'Preparing sign-in…',
    'Неверная структура VDF.': 'Invalid VDF structure.',
    'Повторяющиеся ключи VDF. Изменения отменены.': 'Duplicate VDF keys. Changes reverted.',
    'файл не найден': 'file not found',
    'папка не найдена': 'folder not found',
    'файл занят другой программой': 'file is in use',
    'файл заблокирован': 'file is locked',
    'Не удалось подготовить вход: ': 'Could not prepare sign-in: ',
    ' (код ': ' (code ',
    'Повреждена запись истории krite. Исходный файл сохранён.': 'Krite history entry is corrupted. Original file was preserved.',
    'Повреждена запись аккаунта в loginusers.vdf.': 'Account entry in loginusers.vdf is corrupted.',
    'Сейчас · ': 'Current · ',
    'Успешно · аккаунт активен в Steam': 'Success · account active in Steam',
    'Удалить аккаунт из менеджера\nи сохранённого списка Steam?': 'Remove account from manager\nand Steam saved list?',
    'Отмена': 'Cancel',
    'Удалить': 'Remove',
    'Обновить': 'Refresh',
    'Токен некорректен · ': 'Invalid token · ',
    'Вход в Steam': 'Steam sign-in',
    'Готово': 'Done',
    'Ошибка входа': 'Sign-in error',
    'Ожидание': 'Waiting',
    'Повреждены настройки статуса Steam.': 'Steam status settings are corrupted.',
    'Steam недоступен': 'Steam unavailable',
    'Войти': 'Sign in',
    'Аккаунт удалён из списка': 'Account removed from list',
    'Проверяю аккаунт…': 'Checking account…',
    'Нет сохранённых аккаунтов': 'No saved accounts',
    'Ничего не найдено': 'No matches',
    'Не удалось прочитать настройки статуса Steam.': 'Could not read Steam status settings.',
    'Статус «Невидимка» не применён: настройки Steam недоступны': 'Invisible status not applied: Steam settings unavailable',
    'Вход не завершён': 'Sign-in incomplete',
    'Повреждена запись пользователя Steam.': 'Steam user entry is corrupted.',
    'Вы уверены?': 'Are you sure?',
    'Steam не запущен': 'Steam is not running',
    '●  Сейчас': '●  Current',
    'Отсутствует значение VDF.': 'VDF value is missing.',
    'нет доступа': 'access denied',
    'Установить обновление': 'Install update',
    'Обновить до ': 'Update to ',
    'Доступно обновление ': 'Update available ',
    'Проверить обновления': 'Check for updates',
    'Проверяю обновления…': 'Checking for updates…',
    'Установить ': 'Install ',
    'Не удалось проверить обновления': 'Could not check for updates',
    'Обновлений нет': 'Already up to date',
    'Проверяю аккаунт': 'Checking account',
}
KEYBOARD_SHORTCUTS = {'ф', 'с', 'м', 'ч'}


class English(ast.NodeTransformer):
    def visit_Assign(self, node):
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'LANGUAGE':
            node.value = ast.Constant('en')
            return node
        return self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str) and any('\u0400' <= c <= '\u04ff' for c in node.value):
            if node.value in KEYBOARD_SHORTCUTS:
                return node
            if node.value not in TRANSLATIONS:
                raise ValueError(f'Untranslated user-facing string: {node.value!r}')
            return ast.copy_location(ast.Constant(TRANSLATIONS[node.value]), node)
        return node


def build():
    source = Path(__file__).with_name('app.py')
    output = Path(__file__).with_name('app_en.py')
    tree = English().visit(ast.parse(source.read_text(encoding='utf-8')))
    ast.fix_missing_locations(tree)
    output.write_text('# Generated by make_english.py from app.py. Do not edit directly.\n' + ast.unparse(tree) + '\n', encoding='utf-8')
    compile(output.read_text(encoding='utf-8'), str(output), 'exec')


if __name__ == '__main__':
    build()

