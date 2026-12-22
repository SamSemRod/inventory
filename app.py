import os, sqlite3, io, datetime
from flask import Flask, request, jsonify, send_from_directory, Response, g
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('INV_DB', os.path.join(BASE, 'inventory.db'))
STATIC = os.path.join(BASE, 'static')
app = Flask(__name__, static_folder=None)

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  key TEXT PRIMARY KEY, inv TEXT, name TEXT NOT NULL, date TEXT, cost REAL,
  prev_loc TEXT, wo INTEGER DEFAULT 0, src TEXT, added INTEGER DEFAULT 0,
  branch TEXT DEFAULT 'не указано', deleted_at TEXT, serial TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS records (
  key TEXT PRIMARY KEY REFERENCES items(key) ON DELETE CASCADE,
  found INTEGER DEFAULT 0, wo INTEGER DEFAULT 0, loc TEXT, comment TEXT,
  by_name TEXT, ts TEXT
);
CREATE TABLE IF NOT EXISTS item_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT, field TEXT, old TEXT, new TEXT, by_name TEXT, ts TEXT
);
"""

BRANCHES = ['Филиал 1', 'Филиал 2', 'Филиал 3', 'Филиал 4', 'БМ', 'не указано']
BRANCH_SHORT = {'Филиал 1': 'Ф1', 'Филиал 2': 'Ф2', 'Филиал 3': 'Ф3', 'Филиал 4': 'Ф4'}
MSK = datetime.timezone(datetime.timedelta(hours=3))

def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop('db', None)
    if d: d.close()

def init_db():
    c = sqlite3.connect(DB); c.executescript(SCHEMA)
    cols = [r[1] for r in c.execute('PRAGMA table_info(items)')]
    if 'branch' not in cols:  # миграция существующей базы
        c.execute("ALTER TABLE items ADD COLUMN branch TEXT DEFAULT 'не указано'")
    if 'deleted_at' not in cols:  # мягкое удаление позиций
        c.execute("ALTER TABLE items ADD COLUMN deleted_at TEXT")
    if 'serial' not in cols:  # заводской номер
        c.execute("ALTER TABLE items ADD COLUMN serial TEXT DEFAULT ''")
    c.commit(); c.close()

def now():
    return datetime.datetime.now().isoformat(timespec='seconds')

def today_msk():
    return datetime.datetime.now(MSK).strftime('%d.%m.%Y')

def item_row(r):
    rec = None
    if r['found'] is not None:
        rec = {'found': bool(r['found']), 'wo': bool(r['rwo']), 'loc': r['loc'] or '',
               'comment': r['comment'] or '', 'by': r['by_name'] or '', 'ts': r['ts']}
    return {'key': r['key'], 'inv': r['inv'], 'serial': str(r['serial']) if r['serial'] is not None else '',
            'name': r['name'], 'date': r['date'] or '', 'cost': r['cost'], 'prevLoc': r['prev_loc'] or '',
            'wo': bool(r['wo']), 'src': r['src'] or '', 'added': bool(r['added']),
            'branch': r['branch'] or 'не указано', 'rec': rec}

SELECT_ITEMS = """
SELECT i.*, r.found, r.wo AS rwo, r.loc, r.comment, r.by_name, r.ts
FROM items i LEFT JOIN records r ON r.key = i.key
WHERE i.deleted_at IS NULL
ORDER BY i.added, i.rowid
"""

@app.get('/api/items')
def list_items():
    rows = db().execute(SELECT_ITEMS).fetchall()
    return jsonify({'items': [item_row(r) for r in rows], 'server_time': now()})

@app.post('/api/items')
def add_item():
    d = request.get_json(force=True)
    name = (d.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name required'}), 400
    key = 'new-' + datetime.datetime.now().strftime('%Y%m%d%H%M%S%f')
    date = (d.get('date') or '').strip() or today_msk()
    serial = str(d.get('serial') or '').strip()
    con = db()
    con.execute("INSERT INTO items(key,inv,serial,name,date,cost,prev_loc,wo,src,added,branch) VALUES(?,?,?,?,?,?,?,?,?,1,?)",
                (key, (d.get('inv') or '').strip(), serial, name, date, None, '', 0, 'добавлено вручную',
                 'не указано'))
    con.execute("INSERT INTO records(key,found,wo,loc,comment,by_name,ts) VALUES(?,1,0,?,?,?,?)",
                (key, (d.get('loc') or '').strip(), (d.get('comment') or '').strip(), (d.get('by') or '').strip(), now()))
    con.commit()
    return jsonify({'key': key}), 201

@app.patch('/api/items/<path:key>')
def patch_item(key):
    d = request.get_json(force=True)
    con = db()
    row = con.execute('SELECT branch, serial FROM items WHERE key=? AND deleted_at IS NULL', (key,)).fetchone()
    if not row:
        return jsonify({'error': 'unknown item'}), 404
    if 'branch' not in d and 'serial' not in d:
        return jsonify({'error': 'nothing to update'}), 400
    by = (d.get('by') or '').strip()
    branch = row['branch'] or 'не указано'
    serial = row['serial'] or ''
    if 'branch' in d:
        branch = (d.get('branch') or '').strip()
        if branch not in BRANCHES:
            return jsonify({'error': 'unknown branch'}), 400
        con.execute('UPDATE items SET branch=? WHERE key=?', (branch, key))
        if (row['branch'] or 'не указано') != branch:
            con.execute('INSERT INTO item_log(key,field,old,new,by_name,ts) VALUES(?,?,?,?,?,?)',
                        (key, 'branch', row['branch'] or 'не указано', branch, by, now()))
    if 'serial' in d:
        serial = str(d.get('serial') or '').strip()
        con.execute('UPDATE items SET serial=? WHERE key=?', (serial, key))
        if (row['serial'] or '') != serial:
            con.execute('INSERT INTO item_log(key,field,old,new,by_name,ts) VALUES(?,?,?,?,?,?)',
                        (key, 'serial', row['serial'] or '', serial, by, now()))
    con.commit()
    return jsonify({'ok': True, 'branch': branch, 'serial': serial})

@app.delete('/api/items/<path:key>')
def delete_item(key):
    con = db()
    row = con.execute('SELECT 1 FROM items WHERE key=? AND deleted_at IS NULL', (key,)).fetchone()
    if not row:
        return jsonify({'error': 'unknown item'}), 404
    con.execute('UPDATE items SET deleted_at=? WHERE key=?', (now(), key))
    con.execute('DELETE FROM records WHERE key=?', (key,))
    con.commit()
    return jsonify({'ok': True})

@app.put('/api/records/<path:key>')
def put_record(key):
    d = request.get_json(force=True)
    con = db()
    if not con.execute('SELECT 1 FROM items WHERE key=?', (key,)).fetchone():
        return jsonify({'error': 'unknown item'}), 404
    con.execute("""INSERT INTO records(key,found,wo,loc,comment,by_name,ts) VALUES(?,?,?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET found=excluded.found, wo=excluded.wo, loc=excluded.loc,
                   comment=excluded.comment, by_name=excluded.by_name, ts=excluded.ts""",
                (key, int(bool(d.get('found'))), int(bool(d.get('wo'))), (d.get('loc') or '').strip(),
                 (d.get('comment') or '').strip(), (d.get('by') or '').strip(), now()))
    con.commit()
    return jsonify({'ok': True, 'ts': now()})

@app.delete('/api/records/<path:key>')
def delete_record(key):
    con = db()
    con.execute('DELETE FROM records WHERE key=?', (key,))
    con.commit()
    return jsonify({'ok': True})

EXPORT_HEAD = ['№', 'Оборудование', 'Инвентарный номер', 'Заводской номер', 'Филиал',
               'Дата принятия к учету', 'Стоимость', 'Найден', 'Списание (+)', 'Где находится (факт)',
               'Комментарий', 'Дата проверки', 'Кто проверил', 'Источник отметки',
               'Списание (прошлый год)', 'Где находилось (прошлый год)', 'Источник']

ACCOUNTING_HEAD = ['№ п/п', 'Основное средство', 'Инвентарный номер', 'Заводской номер',
                   'Филиал', 'Дата принятия к учету', 'Износ, %', 'Балансовая стоимость',
                   'Количество', 'Где находится', 'Списание', 'Комментарий']

def build_accounting_workbook(rows):
    wb = Workbook(); ws = wb.active; ws.title = 'Ведомость остатков ОС'
    ws.append(ACCOUNTING_HEAD)
    thin = Side(style='thin', color='000000')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for c in ws[1]:
        c.font = Font(name='Arial', size=10, bold=True)
        c.alignment = Alignment(wrap_text=True, vertical='center')
        c.border = border
    for n, r in enumerate(rows, 1):
        it = item_row(r); rec = it['rec']
        own = rec is not None
        wo = rec['wo'] if own else it['wo']
        loc = (rec['loc'] if own and rec['loc'] else it['prevLoc']) or ''
        comment = rec['comment'] if own else ''
        ws.append([n, it['name'], it['inv'] or None, it['serial'] or None,
                   BRANCH_SHORT.get(it['branch'], it['branch']), it['date'] or None, None,
                   it['cost'], 1, loc or None, '+' if wo else None, comment or None])
        for c in ws[n+1]:
            c.font = Font(name='Arial', size=8)
            c.border = border
            c.alignment = Alignment(wrap_text=True, vertical='top')
        ws.cell(n+1, 1).alignment = Alignment(horizontal='center', vertical='top')
        ws.cell(n+1, 4).number_format = '@'
        ws.cell(n+1, 7).number_format = '0.00'
        ws.cell(n+1, 8).number_format = '#,##0.00'
        ws.cell(n+1, 9).number_format = '0'
    widths = [8, 50, 18, 20, 10, 16, 10, 16, 10, 30, 12, 32]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = 'A2'
    return wb

@app.get('/api/export')
def export():
    rows = db().execute(SELECT_ITEMS).fetchall()
    accounting = request.args.get('scope') == 'accounting'
    if accounting:  # для бухгалтерии — только позиции из ведомости
        rows = [r for r in rows if (r['src'] or '') == 'ведомость']
        wb = build_accounting_workbook(rows)
    else:
        wb = Workbook(); ws = wb.active; ws.title = 'Инвентаризация'
        ws.append(EXPORT_HEAD)
        for c in ws[1]:
            c.font = Font(bold=True); c.alignment = Alignment(wrap_text=True, vertical='center')
        red = PatternFill('solid', fgColor='FFFFC7CE'); green = PatternFill('solid', fgColor='FFC6EFCE')
        for n, r in enumerate(rows, 1):
            it = item_row(r); rec = it['rec']
            own = rec is not None
            found = rec['found'] if own else (bool(it['prevLoc']) and not it['wo'])
            wo = rec['wo'] if own else it['wo']
            ws.append([n, it['name'], it['inv'], it['serial'], it['branch'], it['date'], it['cost'],
                       'Да' if found else ('Нет' if own else ''),
                       '+' if wo else '',
                       rec['loc'] if own else '', rec['comment'] if own else '',
                       rec['ts'] if own else '', rec['by'] if own else '',
                       'сейчас' if own else ('прошлый год' if (found or wo) else ''),
                       '+' if it['wo'] else '', it['prevLoc'], it['src']])
            if it['wo'] and not own:
                for c in range(1, len(EXPORT_HEAD)+1): ws.cell(n+1, c).fill = red
        widths = [6, 50, 18, 20, 14, 16, 12, 10, 12, 30, 40, 18, 18, 16, 16, 30, 20]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        ws.freeze_panes = 'A2'; ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO(); wb.save(buf)
    fname = ("inventarizaciya_dlya_buhgalterii_" if accounting else "inventarizaciya_") + f"{datetime.date.today().isoformat()}.xlsx"
    return Response(buf.getvalue(), mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': f"attachment; filename*=UTF-8''{fname}"})

@app.get('/static/<path:name>')
def static_file(name):
    return send_from_directory(STATIC, name)

@app.get('/')
def index():
    resp = send_from_directory(STATIC, 'inventarizaciya.html')
    resp.headers['Cache-Control'] = 'no-cache'
    return resp

init_db()  # создаёт таблицы при старте (в т.ч. под gunicorn)

if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8000, debug=False)
