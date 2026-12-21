"""Одноразовая очистка: удалить отметки (records), поставленные раньше начала сегодняшнего дня по Москве.

Запускать только вручную (при старте приложения не вызывается):
  INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python cleanup_before_today.py          # показать, что будет удалено
  INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python cleanup_before_today.py --apply  # удалить
Прошлогодние данные (items.prev_loc, items.wo) не затрагиваются — они не в records.
"""
import datetime, os, sqlite3, sys

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('INV_DB', os.path.join(BASE, 'inventory.db'))
MSK = datetime.timezone(datetime.timedelta(hours=3))

now_msk = datetime.datetime.now(MSK)
start_msk = now_msk.replace(hour=0, minute=0, second=0, microsecond=0)
# app.now() пишет локальное время сервера (naive), поэтому границу переводим в него же
cutoff = start_msk.astimezone().replace(tzinfo=None).isoformat(timespec='seconds')
print('сегодня по Москве:', now_msk.date().isoformat(), '| удаляем ts <', cutoff)

c = sqlite3.connect(DB)
old = c.execute("""SELECT r.key, r.found, COALESCE(i.branch, ''), r.ts, COALESCE(r.by_name, '')
                   FROM records r LEFT JOIN items i ON i.key = r.key
                   WHERE r.ts IS NULL OR r.ts < ? ORDER BY r.ts""", (cutoff,)).fetchall()
print('к удалению записей:', len(old))
for row in old[:10]:
    print('  пример:', row)

if '--apply' not in sys.argv:
    print('пробный запуск; для удаления добавьте --apply')
    sys.exit(0)

cur = c.execute("DELETE FROM records WHERE ts IS NULL OR ts < ?", (cutoff,))
c.commit()
left = c.execute('SELECT COUNT(*) FROM records').fetchone()[0]
today = c.execute('SELECT COUNT(*) FROM records WHERE ts >= ?', (cutoff,)).fetchone()[0]
print('удалено:', len(old), '| осталось:', left, '| из них сегодняшних:', today)
c.close()
