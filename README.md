# Инвентаризация (/inventory/)

Веб-приложение для инвентаризации оборудования: общая база (Flask + SQLite),
страница для телефона/браузера, экспорт в Excel.

- Приложение: https://samsemrod.ru/inventory/
- Экспорт: https://samsemrod.ru/inventory/api/export

## Структура

- `app.py` — сервер (Flask), API и экспорт в Excel
- `seed.py` — загрузка позиций из `items.json` в базу (повторный запуск безопасен; у существующих позиций обновляет только филиал, `serial` не трогает)
- `import_serials.py` — импорт заводских номеров из выгрузки инвентарного списка в `items.serial`
- `items.json` — исходные позиции с филиалом (`branch`); **в репозиторий не входит** (персональные данные), лежит только на сервере
- `cleanup_before_today.py` — одноразовая очистка старых отметок (`records`), запускать вручную с `--apply`
- `import_friday.py` — одноразовый импорт отметок за пятницу 18.12.2026 (список в скрипте), запускать вручную с `--apply`
- `static/inventarizaciya.html` — страница приложения
- `static/icon.svg`, `static/apple-touch-icon.png` — иконки раздела
- `inventory.service` — systemd-юнит (gunicorn на `127.0.0.1:8010`)
- `samsemrod-inventory.conf` — конфиг Apache: приложение по пути `/inventory/`

## Сервер

- `/opt/inventory` — git-репозиторий с кодом; рядом (не в git): `venv/`, `items.json`, `data/inventory.db`, `data/sources/`, `backups/`
- Сервис: `systemctl status inventory`
- Логи: `journalctl -u inventory`
- Apache: `/etc/apache2/sites-available/samsemrod-inventory.conf`
- Бэкап БД: cron `/etc/cron.d/inventory-backup`, копии в `/opt/inventory/backups/`

## Как обновить

1. Внести изменения в репозиторий и запушить в `main`.
2. На сервере:

```bash
ssh vps 'cd /opt/inventory && git pull --ff-only && systemctl restart inventory'
```

Если менялись зависимости (`requirements.txt`) или конфиги:

```bash
ssh vps 'cd /opt/inventory && ./venv/bin/pip install -r requirements.txt && systemctl restart inventory'
```

Если менялся `items.json` — скопировать его в `/opt/inventory/` и перезалить филиалы:

```bash
scp items.json vps:/opt/inventory/items.json
ssh vps 'chown www-data:www-data /opt/inventory/items.json && chmod 600 /opt/inventory/items.json && cd /opt/inventory && sudo -u www-data INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python seed.py && systemctl restart inventory'
```

Миграция схемы БД (колонки `branch`, `serial`) выполняется автоматически при запуске приложения, `seed.py` и `import_serials.py`; существующие отметки не затрагиваются.

## Заводские номера

Исходный файл: `/opt/inventory/data/sources/Остатки_ОС_по_Валынец_М_В_на_28_05_2025_1.xlsx`
(лист `Лист_1`, данные с 13-й строки: D — заводской номер, E — инвентарный номер). Файл в репозиторий не входит.

Порядок обновления:
1. Обновить код в `main` и перезапустить службу (миграция добавит колонку `serial`).
2. Запустить импорт:

```bash
ssh vps 'cd /opt/inventory && sudo -u www-data INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python import_serials.py "/opt/inventory/data/sources/Остатки_ОС_по_Валынец_М_В_на_28_05_2025_1.xlsx"'
```

Ожидаемая статистика при первом запуске: всего строк — 651, сопоставлено — 651, записано — 363, пропущено (прочерк/пусто) — 288, не найдено в базе — 0. Повторный запуск безопасен. `seed.py` при повторном запуске `serial` не перезаписывает.

## API

- `GET /api/items` — активные позиции (удалённые скрыты) с отметками и полем `serial` (строка, `''` если номера нет)
- `POST /api/items` — новая позиция; необязательное поле `serial`; пустая `date` заменяется сегодняшней (Europe/Moscow)
- `PATCH /api/items/<key>` — `{"branch": "..."}` из списка филиалов и/или `{"serial": "..."}`; изменения пишутся в `item_log`
- `DELETE /api/items/<key>` — мягкое удаление (`items.deleted_at`), отметка из `records` удаляется
- `PUT /api/records/<key>`, `DELETE /api/records/<key>` — отметка позиции
- `GET /api/export` — Excel без удалённых позиций, колонки «Заводской номер» (текстом, с ведущими нулями) и «Филиал»; `?scope=accounting` — чистая ведомость остатков ОС (только позиции из ведомости): «№ п/п», «Основное средство», «Инвентарный номер», «Заводской номер» (пусто, если нет), «Филиал» (`БМ`, `Ф1`–`Ф4`), «Дата принятия к учету», «Износ, %», «Балансовая стоимость», «Количество», «Где находится», «Списание», «Комментарий»

## Первичная установка (Ubuntu 20.04+)

```bash
apt install -y python3-venv apache2
cd /opt && git clone https://github.com/SamSemRod/inventory.git
# положить items.json в /opt/inventory/
cd /opt/inventory && python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
mkdir -p data backups
chown -R www-data:www-data /opt/inventory
sudo -u www-data INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python seed.py

cp inventory.service /etc/systemd/system/ && systemctl enable --now inventory
cp samsemrod-inventory.conf /etc/apache2/sites-available/ && a2ensite samsemrod-inventory && systemctl reload apache2
```

Домен проксируется Cloudflare в режиме Flexible, поэтому порт 80 в Apache тоже
отдаёт приложение (без редиректа на HTTPS — иначе получается петля). Подробнее
в комментарии в `samsemrod-inventory.conf`.
