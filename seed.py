"""Загрузка позиций из items.json в базу.
Безопасно запускать повторно: новые позиции добавляются, у существующих обновляется филиал."""
import json, os, sqlite3
from app import DB, SCHEMA, init_db
init_db()
c = sqlite3.connect(DB); c.executescript(SCHEMA)
items = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'items.json'), encoding='utf-8'))
added = updated = 0
for it in items:
    key = 'inv-' + it['inv']
    branch = it.get('branch') or 'не указано'
    cur = c.execute("INSERT OR IGNORE INTO items(key,inv,name,date,cost,prev_loc,wo,src,added,branch) VALUES(?,?,?,?,?,?,?,?,0,?)",
                    (key, it['inv'], it['name'], it.get('date') or '', it.get('cost'), it.get('prevLoc') or '',
                     1 if it.get('wo') else 0, it.get('src') or '', branch))
    if cur.rowcount:
        added += 1
    else:
        updated += c.execute("UPDATE items SET branch=? WHERE key=? AND branch IS NOT ?", (branch, key, branch)).rowcount
c.commit(); c.close()
print(f'добавлено: {added}, филиал обновлён у: {updated}, всего в файле: {len(items)}')
