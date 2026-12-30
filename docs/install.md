# Установка NFS 2015 LCS Edition (0.1.0-dev)

Это **аддитивная установка новых файлов** в AC-root: `src/` из репозитория maps в root игры. Фильтр и скрипт из `src/NFS 2015 LCS Edition/...` кладутся в `system/cfg/ppfilters/...` (не в корневой `cfg/` игры); `src/extension/...` сохраняет путь. Нужны только Python 3.10+ (stdlib) для установщика и `.venv` для тестов.

## Сборка и проверка

Из корня репозитория, PowerShell:

```powershell
New-Item -ItemType Directory -Force dist | Out-Null
.\.venv\Scripts\python.exe install\build_release.py --source src --output dist\NFS2015-LCS-Edition-0.1.0-dev.zip
.\.venv\Scripts\python.exe -m pytest -q tests\test_installer.py
```

ZIP собирается детерминированно (фиксированный timestamp/mode, стабильный порядок, без лишних метаданных, stored members). Повторная сборка из другого пути с теми же байтами даёт тот же SHA-256. В корне ZIP лежит `NFS2015-LCS-manifest.json`, payload лежит в `payload/<AC-root relative path>`; установщик проверяет все размеры/хэши, состав и пути по манифесту до записи.

## Пробная установка и откат (только временная копия)

**Не запускайте apply в установленный AC, пока 0.1.0-dev не прошёл игровую приёмку.** В версии 0.1.0-dev байт-точный W-ресурс находится в `src/extension/textures/color_grading/NFS2015W.png` — перенесённый локальный ассет. Сборка проверяет этот белый список; устанавливать можно лишь в пустой тестовый каталог. Игровая версия не активирована. Это пример; замените `scratch-ac` на свой отдельный тестовый путь:

```powershell
$scratch = Join-Path $env:TEMP "nfs2015-lcs-ac-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory $scratch | Out-Null
.\.venv\Scripts\python.exe install\lcs_installer.py install --home $scratch --package dist\NFS2015-LCS-Edition-0.1.0-dev.zip --dry-run
.\.venv\Scripts\python.exe install\lcs_installer.py install --home $scratch --package dist\NFS2015-LCS-Edition-0.1.0-dev.zip
.\.venv\Scripts\python.exe install\lcs_installer.py uninstall --home $scratch
```

`--source src` доступен вместо `--package`. По умолчанию запускается только после вашего явного `install`; `--dry-run` проверяет источник/коллизии и печатает состав без записи. **Установщик никогда не перезаписывает отличающийся существующий файл**: любое отличающееся совпадение в плане даёт exit `2` и не вносит ни одного изменения. Уже установленный пакет требует `uninstall` перед повторной установкой. Совпадающие по байтам существующие файлы не трогаются и не считаются созданными установщиком (в rollback они остаются).

Источник содержит только новый ID и собственный W-ресурс. Устанавливается раздельно `NFS 2015 LCS Edition.ini` и `extension/textures/color_grading/NFS2015W.png` (дочерний ассет фильтра, не старый установленный файл). Запись с именем `NFS 2015.ini` или в старую папку отклоняется. Существующий чужой файл, включая старый `NFS 2015.ini` и прежний W, установка не перезаписывает и не удаляет; откат чужие файлы не трогает. Настройки пользователя установщик не читает; существующие чужие файлы также не попадают в ownership ledger. В staging `--source src` из копии репозитория в иное место: копируйте каталоги `src/extension` и `src/NFS 2015 LCS Edition` в один `source`-корень, иначе относительные ссылки/манифест не найдутся.

Установленные файлы удаляются только если их SHA-256/размер в точности совпадают с квитанцией; любое изменение после установки отклоняет весь откат с exit `2`, ничего не удаляя. Удаляются только созданные установщиком файлы и пустые созданные им директории; непустые директории не очищаются рекурсивно. Для прерванной установки (journal `claim.json`/`commit.json` под `install/NFS2015-LCS-Package/`) повторный `uninstall` проверяет journal и делает контролируемый откат. Если вручную изменены payload/файлы управления во время незавершённой операции, откат отказывает и оставляет дерево для разбора.

## Профиль no hesi: только проверка, вручную через UI

Установщик **не открывает и не пишет** `Documents\Assetto Corsa`, AppData, `video.ini`, `extension\config.ini` или чужие INI. Путь профиля здесь — только аргумент диагностической команды:

```powershell
.\.venv\Scripts\python.exe install\lcs_installer.py diagnose --profile "$HOME\Documents\Assetto Corsa" --home "D:\GRID\nfs2015-lcs"
```

Команда проверяет только существование путей/кандидатов, не их содержимое и не активный режим (поэтому вердикт `active_mode_verified: false`). В лаунчере/AC проверьте и вручную выберите: **Weather FX style — Pure LCS** (ориентир controller — Pure Static), **Pure PP app** оставлять включённым, **PP filter — NFS 2015 LCS Edition**, экспериментальные скрипт/HDR-контролы — OFF для первого passthrough. Если нужен откат или snapshot настроек — делайте его вручную вне установщика. **Лаунчер может перезаписать сохранённые style/controller/filter selections при запуске**: после запуска перепроверьте их и при необходимости выберите новый фильтр ещё раз; используйте новую сессию после ручного выбора. Документация не заявляет, что предпросмотр по путям доказывает работающий рендер или LCS-режим.

## Квитанция и ограничения

Apply кладёт `NFS2015-LCS-manifest.json` в AC-root и `install/NFS2015-LCS-Package/receipt.json` + `receipt-<uuid>.json`; journal (`claim.json`/`commit.json`) резервирует имена эксклюзивно и позволяет откатить прерывание. Это не бэкап произвольных настроек и не файловая транзакция через несколько дисков: защита действует на нашей операции и на проверенных по размеру/хэшу новых файлах. В тестах проверены temp-копии, вмешательства (fault injection), конфликты, zip corruption, rollback и read-only diagnostics; **реальная игра, GPU-рендер, профиль no hesi и применимость в живом AC этим не проверялись**. Установка не меняет платформенный runtime `Pure LCS`, `Pure Static` или CSP; pure-скрипт/HDR-модули работают только при поддерживаемом установленном стеке.
