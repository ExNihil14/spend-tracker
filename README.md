# Spendtrack

[![CI](https://github.com/ExNihil14/spend-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/ExNihil14/spend-tracker/actions/workflows/ci.yml)
[![License: AGPL v3](https://img.shields.io/badge/license-AGPLv3-blue.svg)](LICENSE)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/ExNihil14/spend-tracker)

**Трекер личных расходов, который живёт на вашем компьютере.** Закиньте выписку из банка — получите
категории, бюджеты, список подписок и короткий отчёт о необычных тратах. Без облака, без подписки
и без передачи данных третьим лицам — пока вы сами не подключите ИИ.

![Демо за 15 секунд: импорт выписки → подтверждение очереди → дайджест недели](landing/assets/demo.gif)

Сайт: **<https://exnihil14.github.io/spend-tracker/>** · Статус: **бета** — проект активно развивается;
перед обновлениями делайте `spendtrack backup` (данные не покидают ваш компьютер).

**Содержание:** [Что умеет](#что-умеет) · [Кому подойдёт](#кому-подойдёт) · [Установка](#установка) ·
[Первые шаги](#первые-шаги) · [Частые вопросы](#частые-вопросы) · [Демо](#демо-без-своих-данных) ·
[Настройка](#настройка) · [С телефона](#быстрый-ввод-с-телефона-опционально) ·
[Автозапуск](#работа-в-фоне-автозапуск) · [Обновление](#обновление-и-удаление) · [Команды](#команды) ·
[Браузеры](#поддерживаемые-браузеры) · [Разработка](#разработка) · [English](#english) ·
[Лицензия](#лицензия-и-поддержка).

## Что умеет

- **Импорт выписок** Т-Банка (Тинькофф), ЮMoney (Яндекс), Сбера (там, где у вас есть CSV-экспорт:
  у физлиц Сбер присылает его по e-mail и не у всех, выписка в приложении — PDF) и Приорбанка
  (выписка — PDF; локальный конвертер `scripts/priorbank_pdf_to_csv.py` → CSV): файл можно перетащить,
  выбрать или вставить как текст; формат определяется автоматически, повторный импорт того же файла
  не создаёт дубликатов.
- **Ручное добавление и поиск** — форма «Добавить» на главной, фильтры по месяцу, категории и описанию,
  сортировка по дате или сумме; состояние фильтров сохраняется в URL.
- **Категории почти без ручной работы:** сначала срабатывают ваши правила и «память» о магазинах, затем — ИИ
  (если подключите), а спорные операции попадают в очередь «Подтвердить». Одобренная правка запоминается;
  очередь разбирается и с клавиатуры (`j`/`k`, `Enter`, `s`, `1–9`).
- **Подсказки правил** — если вы раз за разом исправляете одно и то же, приложение покажет, какие правила
  добавить: `spendtrack suggest-rules` (read-only, ничего не меняет само).
- **Свои правила и категории** — редактор в «Настройках»: правила с живым превью и диагностикой
  («мёртвое» правило, дубли), категории с цветом и иконкой.
- **Бюджеты по категориям** — месячные лимиты и прогресс: видно, где ещё есть запас, а где перерасход.
- **Копилки и цели** — «виртуальный конверт»: отметьте, сколько отложено на цель (отпуск, подушка…), следите
  за прогрессом, ведите журнал взносов, изымайте в один клик, убирайте в архив. Деньги на счёте не блокируются.
  Есть страница «Цели» и CLI `spendtrack goal` (создать, внести или изъять, отправить в архив).
- **Подписки** — приложение само находит регулярные списания и предупреждает, если цена выросла.
- **Дайджест недели** — расходы и доходы, топ-категории, самые дорогие дни и аномалии (крупные суммы,
  возможные дубликаты, скачки цен).
- **Ответы по цифрам без ИИ** — `spendtrack ask "топ-5 категорий за этот месяц"` отвечает
  детерминированными шаблонами по вашей базе: итог, категория, бюджеты, тренд, топ. Без сети и ключей.
- **Экспорт без потерь** — CSV одной кнопкой на главной, Excel — командой `spendtrack export --format xlsx`;
  данные всегда можно забрать с собой.
- **Валюты не смешиваются** — операции в валюте показываются с кодом (USD, EUR…), но бюджеты и итоги
  считаются только в базовой валюте (по умолчанию рубль; настраивается).
- **Светлая и тёмная тема** — переключатель в шапке, выбор запоминается браузером.
- **Проверка данных** — встроенный `doctor` проверяет целостность базы и состояние бэкапов.

![Список транзакций: категории, фильтры по месяцу и поиск, экспорт CSV](assets/screenshot-transactions.png)

## Кому подойдёт

- Тем, кто **не хочет отдавать банковские данные в облако** и готов раз в месяц загрузить CSV-выписку.
- Тем, кому нужны бюджеты, подписки и отчёт об аномалиях **без подписки и bank-API**.
- Пользователям Windows, macOS и Linux — приложение работает локально, интернет не обязателен.

**Не подойдёт:** тем, кто ждёт автоматическую синхронизацию с банком или мобильное приложение из магазина;
семьям с общим бюджетом (приложение на одного пользователя); учёту инвестиций и мультивалютным портфелям.

## Установка

### Одна команда

Windows (PowerShell):

```powershell
powershell -c "irm https://raw.githubusercontent.com/ExNihil14/spend-tracker/main/install.ps1 | iex"
```

macOS / Linux / WSL:

```bash
curl -LsSf https://raw.githubusercontent.com/ExNihil14/spend-tracker/main/install.sh | sh
```

Скрипт поставит `uv` и Python и запустит интерфейс. Для установки из git-источника (по умолчанию)
нужен Git в `PATH`; альтернатива — wheel-файл (`install.ps1 -Source <wheel>` или `install.sh <wheel>`).
Дальше приложение открывается командой `spendtrack serve --open`, а `spendtrack paths` покажет,
где лежат база и настройки.

### Docker (если так удобнее)

```bash
docker build -t spendtrack .
docker run --rm -p 127.0.0.1:8766:8766 -v spendtrack-data:/data spendtrack
```

Данные — в томе `spendtrack-data`. **⚠ `--rm` без `-v spendtrack-data:/data` создаст анонимный том и удалит
его вместе с контейнером — данные пропадут.** **Публикуйте порт только с префиксом `127.0.0.1:`** — вариант
`-p 8766:8766` открыл бы интерфейс (без пароля) всей локальной сети.

Бэкап из тома на хост и проверка:

```bash
docker run --rm -v spendtrack-data:/data -v "$PWD:/out" spendtrack \
  /app/.venv/bin/spendtrack backup --copy-to /out
docker run --rm -v spendtrack-data:/data spendtrack /app/.venv/bin/spendtrack doctor
```

### Из исходников (для разработки)

Нужны Python 3.13+ и [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/ExNihil14/spend-tracker.git
cd spend-tracker
uv sync
uv run spendtrack serve      # или .\run.ps1 на Windows
```

Приложение откроется на <http://127.0.0.1:8766>; база создастся сама.

## Первые шаги

1. **Импортируйте выписку** — кнопка «Импорт CSV» на главной: перетащите файл, выберите его или вставьте текст.
2. **Пройдите «Подтвердить»** — подтвердите или исправьте категории, которые не удалось определить
   автоматически (ИИ выключен или не был уверен). Клавиши: `j`/`k` — строки, `Enter` — одобрить,
   `s` — пропустить, `1–9` — категория.
3. **Задайте бюджеты** — «Настройки» → «Бюджеты», по категориям.
4. **Поставьте цель** — «Цели» → «Создать»: название, сумма, необязательный срок; взносы и изъятия
   учитываются отдельно от операций на счёте.
5. **Смотрите «Дашборд»** — бюджеты, подписки, дайджест недели и графики.

![Очередь «Подтвердить»: предложение ИИ, уверенность и клавиши j/k/Enter/s](assets/screenshot-approve.png)

Подробная справка со словарём терминов и легендой значков — на странице **«Помощь»** внутри приложения
(меню → Помощь).

## Частые вопросы

<details>
<summary><strong>Нужен ли API-ключ или интернет?</strong></summary>
Нет. По умолчанию ИИ выключен, и приложение работает полностью офлайн — на правилах и ваших правках.
</details>

<details>
<summary><strong>Как импортировать выписку и что с дубликатами?</strong></summary>
«Импорт CSV» на главной → перетащите файл, выберите его или вставьте текст; формат банка определяется
автоматически. Отчёт покажет, сколько строк добавлено, сколько пропущено (и почему) и что показалось
подозрительным. У каждой операции есть невидимый отпечаток, поэтому повторная загрузка того же файла
ничего не добавляет.
</details>

<details>
<summary><strong>Банк изменил формат выписки — что делать?</strong></summary>
Импорт честно скажет, каких колонок не хватает, и не тронет базу. Пришлите обезличенный образец (первые строки)
в <a href="https://github.com/ExNihil14/spend-tracker/issues/new">issue</a> — адаптер обновим.
Обезличить: `spendtrack anonymize выписка.csv` (или `.xlsx`) — описания, магазины и номера карт заменятся
псевдонимами, формат выписки сохранится; по умолчанию остаются первые 5 строк (`--rows 0` — весь файл).
Legacy `.xls` сконвертируйте в `.xlsx`/CSV (Excel/LibreOffice). Даты и суммы
не обезличиваются — просмотрите файл перед отправкой (issue публичный).
</details>

<details>
<summary><strong>Почему операции попадают в «Подтвердить»?</strong></summary>
Это строки, которые не удалось разложить уверенно: правил и «памяти» магазинов не хватило, а ИИ
выключен или его уверенность ниже порога (по умолчанию 0.9). Вы подтверждаете или меняете категорию —
приложение запоминает выбор для этого магазина.
</details>

<details>
<summary><strong>Как разобрать очередь быстрее?</strong></summary>
С клавиатуры: `j`/`k` — перейти к следующей/предыдущей строке, `Enter` — одобрить предложенное,
`s` — пропустить, `1–9` — выбрать категорию по номеру. Или одной кнопкой принять всё, в чём ИИ уверен
не меньше чем на 60% — записи с низкой уверенностью останутся в очереди.
</details>

<details>
<summary><strong>Что с операциями в валюте?</strong></summary>
Они видны в списке с кодом валюты (`USD`, `EUR`…), но в итоги и бюджеты не попадают — считаются только
операции базовой валюты (`base_currency`, по умолчанию рубль); курсы не смешиваются. Если в месяце такие
операции есть, в итогах появляется сноска «не учтено N операций в валюте».
</details>

<details>
<summary><strong>Куда уходят мои данные?</strong></summary>
Никуда, пока вы сами не подключите ИИ. Сервер по умолчанию слушает только `127.0.0.1`,
телеметрии нет. Что именно уходит
при включённом ИИ — в [PRIVACY.md](PRIVACY.md); модель угроз — в [SECURITY.md](SECURITY.md).
Поделиться анонимной статистикой (сколько операций и т.п.) можно только вручную — `spendtrack doctor --share`
печатает сводку и ссылку на **публичный** issue; приложение само ничего не отправляет.
</details>

<details>
<summary><strong>Как сделать бэкап или забрать данные?</strong></summary>
Экспорт CSV — кнопкой на главной; Excel-файл — `spendtrack export --format xlsx`. Бэкап базы — `spendtrack backup`
(консистентный снимок через `VACUUM INTO`, работает при запущенном приложении); путь к базе — `spendtrack paths`.

<b>Копия вне компьютера</b> (защита от поломки диска): `spendtrack backup --copy-to E:\spendtrack-backup`
— команда откажется писать копию на тот же диск, что и база, проверит контрольную сумму и оставит отметку.
`spendtrack doctor` проверит и локальный бэкап, и внешнюю копию (файл на месте, не повреждена, свежее 7 дней).
</details>

<details>
<summary><strong>Как обновить приложение и что будет с данными при удалении?</strong></summary>
Обновление — `uv tool upgrade spendtrack` (перед этим остановите автозапуск и сделайте `spendtrack backup`);
удаление — `uv tool uninstall spendtrack`. Данные и настройки при удалении **остаются** на диске — где именно,
покажет `spendtrack paths`. Перед миграцией схемы автоматически создаётся снимок `backup/pre-migration-*`.
Порядок восстановления из бэкапа — в разделе «Обновление и удаление».
</details>

## Демо без своих данных

Синтетическая витрина (~5 месяцев): подписки со скачком цены, аномалии, бюджеты с перерасходом, очередь
подтверждения. Реальная база не затрагивается — кадры выше сняты как раз на ней.

```bash
uv run python scripts/demo_data.py seed     # данные в data/demo.db
uv run python scripts/demo_data.py status   # что засеяно
uv run python scripts/demo_data.py clean    # убрать демо
```

**Посмотреть в браузере без установки:** [создать Codespace](https://codespaces.new/ExNihil14/spend-tracker) —
контейнер сам всё поставит, запустит приложение и засеет демо-данные (квота GitHub Free: 120 core-часов/мес).
Порт приватный: приложение увидите только вы.

<details>
<summary><strong>Codespaces: если что-то не так</strong></summary>

- **Приложение не открылось:** вкладка **PORTS** → порт `8766` → «Open in Browser». Сервер стартует автоматически
  при подключении к codespace; лог — `tail -f /tmp/spendtrack.log`, ручной запуск — `bash .devcontainer/start-app.sh`.
- **После обновления кода страница отдаёт 500:** работает старый процесс (шаблоны Jinja горячие, Python — нет):
  `pkill -f "uvicorn spendtrack" && bash .devcontainer/start-app.sh` или Stop/Start codespace.
- **Страница порта отдаёт GitHub 404:** проверьте, что codespace запущен и вы вошли в GitHub (порт приватный);
  после Rebuild Container порт мог «переехать» — Stop → Start и откройте порт заново.
- **Страница порта отдаёт 400:** прокси Codespaces сохраняет публичный Host (`…-8766.app.github.dev`) — приложение
  принимает его при `CODESPACES=true` (см. `SECURITY.md`). Если 400 остался — обновите код codespace (Rebuild)
  и перезапустите приложение.
- **В консоли редактора CSP-предупреждения про `githubassets`/`vscode-cdn`/`githubcopilot`:** это внутренние
  ресурсы VS Code Web/Copilot (CSP ставит GitHub) — приложение их не запрашивает и повлиять на них не может;
  на работу spendtrack не влияют.
</details>


## Настройка

- `config/settings.toml` — порт, **базовая валюта** (итоги/бюджеты), порог авто-приёма категорий, адреса LLM-серверов.
- `config/taxonomy.toml` — категории и правила (удобнее править через «Настройки» в интерфейсе).
- `config/taxonomy.by.toml` — opt-in BY-пакет правил (Евроопт, Белоруснефть, A1, ЕРИП…): `taxonomy_overlay = "by"` в settings.toml.
- `SPENDTRACK_DB_PATH` — путь к базе. По умолчанию: из исходников — `data/spend.db`; при установке
  одной командой — папка данных (`%LOCALAPPDATA%\spendtrack` на Windows, `~/.local/share/spendtrack`
  на macOS/Linux). Точный путь всегда покажет `spendtrack paths`.
- `SPENDTRACK_BASE_CURRENCY` — базовая валюта итогов и бюджетов (ISO 4217, по умолчанию `RUB`;
  для Беларуси — `BYN`). Не-базовые валюты видны в списке, но в итоги не входят.

**ИИ — необязателен.** Режимы (проверить: `spendtrack llm-status`):

1. **Выключен (по умолчанию).** Никаких сетевых вызовов; спорные операции ждут подтверждения.
2. **Свой сервер (BYO, рекомендуется).** Любой OpenAI-совместимый сервер:
   `SPENDTRACK_LLM_BASE_URL` + `SPENDTRACK_LLM_MODEL` + `SPENDTRACK_LLM_API_KEY`. Данные уходят только
   на указанный вами сервер, автоматических фолбэков в чужие каналы нет.
3. **Ollama (полностью локально).** `SPENDTRACK_LLM_PROVIDER=ollama`; модель — из `llm.offline`
   (по умолчанию `qwen2.5-coder:3b`). Запросы не покидают машину.
4. **Бесплатные каналы** — осознанный opt-in: `SPENDTRACK_OPENROUTER_API_KEY` сам включает канал
   OpenRouter (чужой сервер); `SPENDTRACK_FREEL_LLM_API_KEY` сам по себе не включает ничего — он нужен
   лишь вашему локальному прокси при `SPENDTRACK_ALLOW_LOCAL_LLM=1`. Матрица «ключ → канал» —
   в [PRIVACY.md](PRIVACY.md).

![Настройки](assets/screenshot-settings.png)

## Быстрый ввод с телефона (опционально)

Главный интерфейс и база остаются на компьютере: `spendtrack serve` по умолчанию слушает
только `127.0.0.1`.
Для добавления трат с телефона есть отдельный режим — `spendtrack capture-serve`: он отдаёт только
страницу `/capture`, её статику и `POST /api/transactions`, а `/`, `/approve`, `/settings` и чтение
API возвращают `403`. POST требует токен (`SPENDTRACK_CAPTURE_TOKEN` или `--token-file`), лимит —
10 POST в минуту на клиента.

```bash
# токен храните вне репозитория; значение не печатайте
spendtrack capture-serve --port 8767 --token-file <файл-с-токеном>
```

На самой странице код доступа вводится один раз и хранится только в текущей сессии браузера.
Наружу capture-порт публикуйте только через HTTPS-прокси (Tailscale Serve/Caddy) и указывайте
в нём **8767, а не 8766**; для прокси задайте `SPENDTRACK_TRUSTED_HOSTS=<ваш-host>`.
Не включайте Funnel и не пробрасывайте порт в LAN. Это не полноценная PWA: offline-очереди,
service worker и установки в магазин приложений нет. Подробности и модель угроз —
[spec/PWA_CAPTURE.md](spec/PWA_CAPTURE.md).

## Работа в фоне (автозапуск)

Приложение можно запускать автоматически — при входе в систему или загрузке компьютера. Сервер по умолчанию
слушает только `127.0.0.1`; где лежат база и настройки — покажет `spendtrack paths`. Путь к `spendtrack.exe`
в примерах ниже — стандартный для установки одной командой (`uv tool`); если ставили иначе, подставьте свой.

### Windows — Планировщик заданий

Проще всего и не требует прав администратора; запуск при входе в систему (PowerShell):

```powershell
$exe = "$env:USERPROFILE\.local\bin\spendtrack.exe"
$log = "$env:LOCALAPPDATA\spendtrack\serve.log"
Register-ScheduledTask -TaskName spendtrack -Force `
  -Action  (New-ScheduledTaskAction -Execute "powershell" `
             -Argument "-NoProfile -WindowStyle Hidden -Command `"& '$exe' serve *>> '$log'`"") `
  -Trigger (New-ScheduledTaskTrigger -AtLogOn)
Start-ScheduledTask spendtrack
```

Логи запуска — в `%LOCALAPPDATA%\spendtrack\serve.log` (если приложение «не открывается», смотрите его первым).
Остановить/убрать: `Stop-ScheduledTask spendtrack` / `Unregister-ScheduledTask spendtrack -Confirm:$false`.
Проверка: <http://127.0.0.1:8766/health>.

### Windows — NSSM (служба, работает до входа в систему)

Нужны права администратора. Служба выполняется от LocalSystem — это **избыточные права**; для одного
пользователя безопаснее вариант с Планировщиком (выше). Один раз поставьте [NSSM](https://nssm.cc/)
(`winget install nssm`), затем:

```powershell
nssm install spendtrack "$env:USERPROFILE\.local\bin\spendtrack.exe" serve
nssm set spendtrack AppEnvironmentExtra "SPENDTRACK_CONFIG_DIR=$env:APPDATA\spendtrack" "SPENDTRACK_DATA_DIR=$env:LOCALAPPDATA\spendtrack"
nssm set spendtrack AppStdout "$env:LOCALAPPDATA\spendtrack\serve.log"
nssm set spendtrack AppStderr "$env:LOCALAPPDATA\spendtrack\serve.log"
nssm set spendtrack Start SERVICE_AUTO_START
nssm start spendtrack
```

Служба работает от системной учётной записи, поэтому папки данных и настроек передаются ей явно (те же, что
показывает `spendtrack paths`). Управление: `nssm restart spendtrack`, `nssm stop spendtrack`,
`nssm remove spendtrack confirm`.

### macOS — launchd

```bash
curl -LsSf https://raw.githubusercontent.com/ExNihil14/spend-tracker/main/deploy/com.spendtrack.serve.plist \
  -o ~/Library/LaunchAgents/com.spendtrack.serve.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.spendtrack.serve.plist
```

Перезапуск — `launchctl kickstart -k gui/$(id -u)/com.spendtrack.serve`, убрать —
`launchctl bootout gui/$(id -u)/com.spendtrack.serve`. Логи: `/tmp/spendtrack.out.log` (временные; свой путь
задаётся в plist — `StandardOutPath`).

### Linux — systemd (пользовательская служба, без root)

```bash
mkdir -p ~/.config/systemd/user
curl -LsSf https://raw.githubusercontent.com/ExNihil14/spend-tracker/main/deploy/spendtrack.service \
  -o ~/.config/systemd/user/spendtrack.service
systemctl --user daemon-reload
systemctl --user enable --now spendtrack
loginctl enable-linger $USER    # запускать, даже когда вы не в системе (по желанию)
```

Статус и логи: `systemctl --user status spendtrack`, `journalctl --user -u spendtrack -f`.

**Ключи LLM для сервиса** (если включили BYO): переменные `SPENDTRACK_LLM_*` должны быть видны процессу —
допишите их в юнит (`systemctl --user edit spendtrack`), в `EnvironmentVariables` plist или в
`nssm set spendtrack AppEnvironmentExtra …`. Сами ключи в `deploy/` не хранятся.

<details>
<summary><strong>Бэкап по расписанию</strong></summary>
Приложение не держит собственный планировщик — расписание задаётся средствами ОС (Windows-пример):

```powershell
$exe = "$env:USERPROFILE\.local\bin\spendtrack.exe"
Register-ScheduledTask -TaskName spendtrack-backup -Force `
  -Action  (New-ScheduledTaskAction -Execute $exe -Argument "backup --copy-to E:\spendtrack-backup") `
  -Trigger (New-ScheduledTaskTrigger -Daily -At 21:00)
```

`spendtrack doctor` предупредит, если локальный бэкап старше 48 часов или внешняя копия старше 7 дней.
</details>

## Обновление и удаление

**Перед обновлением/удалением остановите автозапуск** — иначе старый процесс держит порт 8766 (новый
`serve` упадёт с «порт занят»), а на Windows установка поверх работающего exe может прерваться:
Планировщик — `Stop-ScheduledTask spendtrack`; NSSM — `nssm stop spendtrack`; systemd —
`systemctl --user stop spendtrack`; launchd — `launchctl bootout gui/$(id -u)/com.spendtrack.serve`.

**Обновление.** Для установки одной командой: `uv tool upgrade spendtrack`, затем перезапустите приложение
(`spendtrack serve --open` или ваша служба). Если ставили из git (или `upgrade` не подхватил новую версию):
`uv tool install --force git+https://github.com/ExNihil14/spend-tracker@vX.Y.Z` — тег возьмите из
[releases](https://github.com/ExNihil14/spend-tracker/tags). Настройки и данные обновление не затрагивает;
миграции схемы применяются автоматически при первом запуске, и **перед миграцией рядом с базой создаётся
снимок `backup/pre-migration-*`** — страховка и путь назад (ротация бэкапов его не удаляет).

**Восстановление из бэкапа** (если база повреждена или обновление «не открывается»):
1. Остановите приложение и автозапуск (команды выше).
2. `spendtrack paths` — путь к базе (обычно `%LOCALAPPDATA%\spendtrack\spend.db`).
3. Отложите файлы базы: `spend.db`, а также `spend.db-wal` и `spend.db-shm`, если есть — **не удаляйте**,
   переименуйте (например, в `spend.db.broken`): это ваша последняя копия данных.
4. Скопируйте снимок `backup\spend-YYYYMMDD-HHMMSS.db` (или `pre-migration-*`) на место `spend.db`.
5. Запустите приложение и проверьте `spendtrack doctor`.

**Удаление.** `uv tool uninstall spendtrack` — удаляет программу. Данные и настройки **остаются** на диске;
их пути (`spendtrack paths`): Windows — `%LOCALAPPDATA%\spendtrack` (база и бэкапы) и `%APPDATA%\spendtrack`
(настройки), macOS/Linux — `~/.local/share/spendtrack` и `~/.config/spendtrack`. Перед удалением сохраните
историю: `spendtrack export` или `spendtrack backup`.

**Из исходников.** Обновление — `git pull && uv sync` (затем перезапуск); удаление — просто удалите папку
репозитория, база лежит в `data/spend.db` (если не переопределён `SPENDTRACK_DB_PATH`).

## Команды

| Команда | Что делает |
|---|---|
| `spendtrack serve [--port N] [--open]` | запускает интерфейс |
| `spendtrack capture-serve [--port N] [--token-file FILE]` | отдельный capture-only listener для HTTPS-прокси (8767) |
| `spendtrack import file.csv --bank auto [--json]` | импорт выписки (отчёт «добавлено/пропущено/подозрительно») |
| `spendtrack add -23.45 "milk" [--date ГГГГ-ММ-ДД] [--category ...]` | добавить расход вручную |
| `spendtrack ask "топ-5 категорий" [--month ГГГГ-ММ]` | ответ по цифрам: итог, категория, бюджеты, тренд, топ (без ИИ) |
| `spendtrack report --month 2026-09` | отчёт за месяц |
| `spendtrack count` | сколько операций в базе (проверка) |
| `spendtrack confirm 42 groceries` | подтвердить операцию из очереди по id (как «Одобрить» в UI) |
| `spendtrack budget [--month ГГГГ-ММ]` | прогресс по бюджетам |
| `spendtrack goal list \| add \| allocate \| archive` | цели/копилки: список, создание, взнос/изъятие, архив |
| `spendtrack recurring` | найденные подписки |
| `spendtrack suggest-rules` | подсказки keyword-правил из ваших правок (read-only) |
| `spendtrack digest [--days N]` | дайджест недели и аномалии |
| `spendtrack export [--format csv\|xlsx] [--month ГГГГ-ММ] [--from/--to]` | выгрузка с фильтрами (по умолчанию CSV) |
| `spendtrack doctor [--share] [--details]` | проверка целостности (+ анонимная сводка вручную; `--details` — тексты в отчёте) |
| `spendtrack backup [--copy-to E:\backup] [--drill]` | бэкап базы + копия на другой диск (`--drill` — проверка восстановления) |
| `spendtrack anonymize выписка.csv\|xlsx [--rows N]` | обезличить выписку для образца в issue |
| `spendtrack paths` | где лежат база и настройки |
| `spendtrack llm-status` | какой режим ИИ сейчас (off/byo/ollama/free) |
| `spendtrack confidence` | калибровка порога авто-приёма |

![Дашборд](assets/screenshot-dashboard.png)

## Поддерживаемые браузеры

Интерфейс — современный веб (htmx 2 + prebuilt Tailwind v4). Явно поддерживаем и тестируем:

| Браузер | Минимум | Примечание |
|---|---|---|
| Chrome / Edge / Opera (Chromium) | 111+ | основной сценарий |
| Yandex Browser | последние ~2 года (Chromium 111+) | движок Blink, в тестах — как Chromium |
| Firefox | 128+ | |
| Safari (macOS) | 16.4+ | у `<input type=date>` нет всплывающего календаря — дата вводится текстом в формате ГГГГ-ММ-ДД |
| iOS Safari | 16.4+ | мобильный просмотр; до iOS 18.2 виджет даты может отличаться |

Ниже этих версий — best effort: страница, скорее всего, откроется, но стили и поведение не гарантируются
(Tailwind v4 рассчитан на современные движки).

**Тестирование:** полный e2e — в Chromium; Firefox и WebKit гоняют smoke-набор (рендер страниц, отсутствие
горизонтальной прокрутки на 320px, axe). WebKit — не настоящий Safari, но ловит регрессии вёрстки; реальный
Safari/iOS проверяется вручную, best effort.

## Разработка

Нужны Python 3.13+ и `uv`; все тесты офлайн, LLM подменяется стабом.

```bash
uv run pytest                              # unit-тесты
uv run pytest -m e2e                       # браузерные тесты (Playwright)
uv run ruff check .                        # как в CI
uv run pip-audit --skip-editable           # уязвимости зависимостей
uv lock --check                            # lock-файл актуален
uv run python scripts/build_css.py --check # CSS не разошёлся с классами
uv run python scripts/contract_delta.py check  # публичный контракт/схема/роуты
uv run python scripts/ratchet.py check         # метрики производительности
uv run python scripts/cc_ratchet.py check      # сложность C901
uv run python scripts/build_css.py             # пересборка CSS после правок классов
uv run python scripts/record_readme_screens.py # пересъёмка скриншотов README (demo-БД)
uv run python scripts/record_demo_gif.py       # пересборка лендинг-GIF «импорт → подтверждение → дайджест»
```

- Архитектура и решения: [spec/ARCHITECTURE.md](spec/ARCHITECTURE.md) · контур верификации:
  [spec/PIPELINE.md](spec/PIPELINE.md) · стек: [spec/stack.md](spec/stack.md) · словарь: [CONTEXT.md](CONTEXT.md).
- Изменения: [CHANGELOG.md](CHANGELOG.md).

## English

Local-first personal expense tracker (FastAPI + SQLite + htmx): import bank CSV (T-Bank/Tinkoff and
YooMoney/Yandex, plus Sber where CSV export is available — for individuals Sber sends CSV by e-mail, while the
in-app statement is PDF), deterministic rule-based categorization with an optional bring-your-own LLM fallback,
review queue, budgets, savings goals, subscription detection, a weekly anomaly digest, offline Q&A over
aggregates, and an in-app category/rule editor with light/dark theme — all on your machine, no cloud, no bank
APIs. Quick start: `uv sync && uv run spendtrack serve`; demo with synthetic data:
`uv run python scripts/demo_data.py seed`. Runs as a background service too (Windows Task Scheduler/NSSM,
macOS launchd, Linux systemd — templates in `deploy/`; see the «Работа в фоне» section). Backup and
anonymization are built in (`spendtrack backup`, `spendtrack anonymize`); update/uninstall notes are in the
«Обновление и удаление» section. A separate `capture-serve` mode exposes only the `/capture` page for phone
entry behind an HTTPS proxy; the main UI stays loopback-only. UI is Russian for now (English localization is
on the roadmap). Support the project once (Supporter: $25 / 1900 ₽ — your name in the README and release
CHANGELOG or anonymous, priority attention to your issues); the Boosty link will be enabled at launch.

## Лицензия и поддержка

**AGPLv3** — см. [LICENSE](LICENSE). Почему: продукт про приватность и локальные данные — сетевой копилефт
не даёт превратить код в закрытый облачный сервис, при этом self-host, форки и вклад остаются свободными.

Проект бесплатный. **Supporter** — разовая поддержка разработки (~$25 / 1900 ₽): имя в README и CHANGELOG
релиза (или анонимно), приоритет внимания к вашим issue и предложениям. Ядро не урезается — это тот же продукт.
Поддержать: Boosty — к запуску (кнопка появится здесь) ·
интерес — [issue Supporter](https://github.com/ExNihil14/spend-tracker/issues/new?template=supporter.yml).

Не финансовый и не налоговый совет; ПО поставляется «как есть».
