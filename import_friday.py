"""Одноразовый импорт отметок за пятницу 18.12.2026 из списков ведомости.

Красные строки — списание (wo=1, found=0), зелёные — проверено (found=1, wo=0).
Позиции ищутся по инв. номеру без ведущих нулей. Сегодняшние отметки не перезаписываются.
Запускать вручную после cleanup_before_today.py:
  INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python import_friday.py          # пробный запуск
  INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python import_friday.py --apply
"""
import datetime, os, sqlite3, sys

from app import DB, init_db
init_db()

RED = """210134000004 410134000008 410134000004 1101040418 410134000268 410134000265 410134000264
БП1101040503 БП1101040335 БП1101040337 БП4101340079 410134000027 410100000001 4000000262 0001360133
4000000222 410134000103 410134000106 410134000095 410134000010 410134000023 410134000021 410134000020
410134000018 1101040318 1101040415 1101040416 БП1101040419 410134000121 410134000120 ВА1101040580
ВА1101040579 410134000002 410134000118 410134000119 410134000417"""
GREEN = """БП1101040515 БП0001380001 БП1101040528 410134000148 410134000263 410134000314 410134000227
410134000282 410134000077 1101040480 410134000088 410134000038 410134000150 410134000096 410134000014
410134000557 410134000571 410134000125 410134000040 410134000124 410134000301 4000000257 410134000383
410134000326 410134000358 410134000353 410134000354 410134000355 410134000547 410134000591 410134000588
410134000590 410134000311 410134000501 410134000498 410134000489 410134000432 1101040551 410134000430
410134000396"""

TS = '2026-12-18T12:00:00'
BY = 'ведомость (пятница)'
MSK = datetime.timezone(datetime.timedelta(hours=3))
start_msk = datetime.datetime.now(MSK).replace(hour=0, minute=0, second=0, microsecond=0)
today_cutoff = start_msk.astimezone().replace(tzinfo=None).isoformat(timespec='seconds')


def norm(s):
    return str(s or '').strip().lstrip('0').lower()


c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
cols = [r[1] for r in c.execute('PRAGMA table_info(items)')]
deleted_filter = ' AND deleted_at IS NULL' if 'deleted_at' in cols else ''
by_inv = {}
for it in c.execute(f'SELECT key, inv, name FROM items WHERE 1=1{deleted_filter}'):
    by_inv.setdefault(norm(it['inv']), []).append(it)

red = RED.split()
green = GREEN.split()
print(f'в списках: красных {len(red)}, зелёных {len(green)} | сегодняшние ts >= {today_cutoff}')

added = {'wo': 0, 'found': 0}
skipped_today, not_found, ambiguous = [], [], []
plan = []
for nums, kind in ((red, 'wo'), (green, 'found')):
    for num in nums:
        matches = by_inv.get(norm(num), [])
        if not matches:
            not_found.append(num)
            continue
        if len(matches) > 1:
            ambiguous.append((num, [m['key'] for m in matches]))
            continue
        it = matches[0]
        rec = c.execute('SELECT ts FROM records WHERE key=?', (it['key'],)).fetchone()
        if rec and rec['ts'] and rec['ts'] >= today_cutoff:
            skipped_today.append((num, it['name'], rec['ts']))
            continue
        plan.append((it['key'], num, it['name'], kind))

for key, num, name, kind in plan:
    found, wo = (0, 1) if kind == 'wo' else (1, 0)
    c.execute("""INSERT INTO records(key,found,wo,loc,comment,by_name,ts) VALUES(?,?,?,'','',?,?)
                 ON CONFLICT(key) DO UPDATE SET found=excluded.found, wo=excluded.wo, loc='', comment='',
                 by_name=excluded.by_name, ts=excluded.ts""", (key, found, wo, BY, TS))
    added[kind] += 1

print('к добавлению: списание', added['wo'], '| проверено', added['found'])
for key, num, name, kind in plan[:5]:
    print('  пример:', kind, num, name)
print('пропущено (уже есть отметка за сегодня):', len(skipped_today), skipped_today)
print('не найдено в items:', len(not_found), not_found)
if ambiguous:
    print('неоднозначные номера (не импортированы):', ambiguous)

if '--apply' not in sys.argv:
    c.rollback()
    print('пробный запуск; для записи добавьте --apply')
    sys.exit(0)
c.commit()
total = c.execute('SELECT COUNT(*) FROM records').fetchone()[0]
print('записано; всего записей в records:', total)
c.close()
