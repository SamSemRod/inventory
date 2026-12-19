"""Загрузка позиций из items.json в базу. Безопасно запускать повторно: существующие записи не трогает."""
import json, os, sqlite3, sys
from app import DB, SCHEMA
c = sqlite3.connect(DB); c.executescript(SCHEMA)
items = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'items.json'), encoding='utf-8'))
n = 0
for i, it in enumerate(items):
    key = 'inv-' + it['inv']
    cur = c.execute("INSERT OR IGNORE INTO items(key,inv,name,date,cost,prev_loc,wo,src,added) VALUES(?,?,?,?,?,?,?,?,0)",
                    (key, it['inv'], it['name'], it.get('date') or '', it.get('cost'), it.get('prevLoc') or '',
                     1 if it.get('wo') else 0, it.get('src') or ''))
    n += cur.rowcount
c.commit(); c.close()
print('добавлено позиций:', n, 'из', len(items))
