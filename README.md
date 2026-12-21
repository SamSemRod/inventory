# Инвентаризация (/inventory/)

Веб-приложение для инвентаризации оборудования: общая база (Flask + SQLite),
страница для телефона/браузера, экспорт в Excel.

- Приложение: https://samsemrod.ru/inventory/
- Экспорт: https://samsemrod.ru/inventory/api/export

## Структура

- `app.py` — сервер (Flask), API и экспорт в Excel
- `seed.py` — загрузка позиций из `items.json` в базу (повторный запуск безопасен; у существующих позиций обновляет филиал)
- `items.json` — исходные позиции с филиалом (`branch`); **в репозиторий не входит** (персональные данные), лежит только на сервере
- `cleanup_before_today.py` — одноразовая очистка старых отметок (`records`), запускать вручную с `--apply`
- `import_friday.py` — одноразовый импорт отметок за пятницу 18.12.2026 (список в скрипте), запускать вручную с `--apply`
- `static/inventarizaciya.html` — страница приложения
- `static/icon.svg`, `static/apple-touch-icon.png` — иконки раздела
- `inventory.service` — systemd-юнит (gunicorn на `127.0.0.1:8010`)
- `samsemrod-inventory.conf` — конфиг Apache: приложение по пути `/inventory/`

## Сервер

- `/opt/inventory` — git-репозиторий с кодом; рядом (не в git): `venv/`, `items.json`, `data/inventory.db`, `backups/`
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

Миграция схемы БД (колонка `branch`) выполняется автоматически при запуске приложения и `seed.py`; существующие отметки не затрагиваются.

## API

- `GET /api/items` — активные позиции (удалённые скрыты) с отметками
- `POST /api/items` — новая позиция; пустая `date` заменяется сегодняшней (Europe/Moscow)
- `PATCH /api/items/<key>` — `{"branch": "..."}` из списка филиалов, изменение пишется в `item_log`
- `DELETE /api/items/<key>` — мягкое удаление (`items.deleted_at`), отметка из `records` удаляется
- `PUT /api/records/<key>`, `DELETE /api/records/<key>` — отметка позиции
- `GET /api/export` — Excel без удалённых позиций, колонка «Филиал»; `?scope=accounting` — только позиции из ведомости (без старых списков и добавленных вручную)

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
