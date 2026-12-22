"""Импорт заводских номеров из выгрузки инвентарного списка в items.serial.

Запуск:
  INV_DB=/opt/inventory/data/inventory.db ./venv/bin/python import_serials.py путь/к/файлу.xlsx

Повторный запуск безопасен: новые позиции не создаются, значения записываются теми же строками.
"""
import os, sqlite3, sys
import openpyxl
from app import DB, init_db

SOURCE_SHEET = 'Лист_1'
FIRST_ROW = 13
COL_SERIAL = 4  # D
COL_INV = 5     # E


def norm_inv(value):
    s = str(value if value is not None else '').strip()
    if s.endswith('.0'):
        s = s[:-2]
    return s.lstrip('0')


def main():
    if len(sys.argv) != 2:
        print('использование: python import_serials.py <файл.xlsx>')
        return 1
    path = sys.argv[1]
    if not os.path.exists(path):
        print(f'файл не найден: {path}')
        return 1
    init_db()
    wb = openpyxl.load_workbook(path, data_only=True)
    if SOURCE_SHEET not in wb.sheetnames:
        print(f'нет листа {SOURCE_SHEET}: {wb.sheetnames}')
        return 1
    ws = wb[SOURCE_SHEET]
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    by_inv = {}
    # первая позиция в списке — активная из ведомости, а не ручной дубль
    rows = con.execute("SELECT key, inv FROM items ORDER BY (deleted_at IS NOT NULL), added, key").fetchall()
    for r in rows:
        by_inv.setdefault(norm_inv(r['inv']), []).append(r['key'])

    total = matched = written = dash = empty = 0
    not_found, ambiguous = [], []
    for row in range(FIRST_ROW, ws.max_row + 1):
        inv = ws.cell(row, COL_INV).value
        if inv is None or not str(inv).strip():
            continue
        total += 1
        keys = by_inv.get(norm_inv(inv))
        if not keys:
            not_found.append(str(inv).strip())
            continue
        matched += 1
        raw = ws.cell(row, COL_SERIAL).value
        if raw is None or not str(raw).strip():
            empty += 1
            continue
        if str(raw).strip() == '-':
            dash += 1
            continue
        if len(keys) > 1:
            ambiguous.append((str(inv).strip(), keys))
        con.execute("UPDATE items SET serial=? WHERE key=?", (str(raw), keys[0]))
        written += 1
    con.commit()
    con.close()

    print(f'всего строк: {total}')
    print(f'сопоставлено: {matched}')
    print(f'записано: {written}')
    print(f'пропущено (прочерк/пусто): {dash + empty} (прочерк: {dash}, пусто: {empty})')
    print(f'не найдено в базе: {len(not_found)}')
    if not_found:
        print('не найдены в базе:', ', '.join(not_found))
    if ambiguous:
        print('неоднозначные (записано в первую позицию):',
              '; '.join(f'{inv} -> {keys[0]}' for inv, keys in ambiguous))
    return 0


if __name__ == '__main__':
    sys.exit(main())
