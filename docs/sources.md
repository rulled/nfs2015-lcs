# Источники и границы сравнения

Собрано 2026-12-30. Ниже — ссылки, по которым проверяются решения, а не подтверждённая матрица всех версий. Статус по конкретным версиям и ссылочным фильтрам будет подтверждён агентами и игровой проверкой.

| Источник | Что использовать | Ограничение |
| --- | --- | --- |
| [Пользовательский архив](../work/original/) | Исходные INI, README, PNG и фотопресет | Это входящий материал, не эталон LCS |
| [CSP: Linear Color Space](https://docs.acstuff.club/post-processing/linear-color-space/) | Разница сцен, шейдеров, цветовой обработки; `USE_LINEAR_COLOR_SPACE` | Статья перенесена со старой wiki и местами устарела; это не инструкция для конкретного Pure |
| [CSP: Extra Options](https://docs.acstuff.club/post-processing/extra-options/) | Автоэкспозиция, `EXT_COLOR_GRADING` для LDR после тонального отображения, `EXT_COLOR_CORRECTION_*` для HDR до него | Не путать старые и актуальные параметры PP с Pure-скриптами |
| [CSP PP filter SDK](https://raw.githubusercontent.com/ac-custom-shaders-patch/acc-lua-sdk/main/ac_pp_filters.lua) | Скрипт PP, `script.update(dt)` | Файл раскрывает объявления через локальный SDK CSP; публичный репозиторий не равен версии 0.3.1 |
| [CSP onPostProcessing SDK](https://raw.githubusercontent.com/ac-custom-shaders-patch/acc-lua-sdk/main/wfx_impl/ac_postprocessing.lua) | `params`, `exposure`, `mainPass`, `updateExposure`, `rtSize`, `dynamic::pp::hdr` и глубина | Проверить фактическую работу в Pure LCS и не забыть дополнительные канвасы/VR |
| [CSP Lua examples](https://github.com/ac-custom-shaders-patch/acc-lua-internal/tree/main/included-pp-filters) | Доступные штатные примеры `blur`, `curved`, `tunnel`, `vintage` и пр. | Примеры не гарантируют работу в LCS и не являются LUT-основой |
| [Pure 3.21](https://www.patreon.com/peterboese/posts/pure-3-21-153097210) / [Pure 3.59](https://www.patreon.com/peterboese/posts/pure-3-59-3-50-9-164418722) | Анонсированные обновления PP, reflections, Glare, speed DOF и LCS | Публикации в Patreon требуют учёта даты и фактического доступа; объявление не проверка установленного билда |
| [Ocular 1.5](https://www.patreon.com/Guaponso/posts/ocular-1-5-pp-168297851), [corneA](https://www.overtake.gg/downloads/cornea-pp-filter-for-pure-lcs-only.84751/), [PHOTOreal 3.25](https://www.overtake.gg/downloads/photoreal-ppfilter-for-pure-gamma-lcs.59474/) | Примеры архитектуры и поддержки LCS | Не копировать настройки, шейдеры или закрытые файлы без лицензии; поддержка заявлена авторами, не проверена здесь |
