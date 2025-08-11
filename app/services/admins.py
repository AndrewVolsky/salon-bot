from .sheets import _get_sheet

def get_admin_ids():
    """
    Читает лист 'Admins' и возвращает список int ID админов.
    Ожидаемые колонки: tg_user_id | role | note
    """
    ws = _get_sheet("Admins")
    rows = ws.get_all_records(expected_headers=["tg_user_id", "role", "note"])
    ids = []
    for r in rows:
        v = str(r.get("tg_user_id", "")).strip()
        # допускаем и целые id, и строки
        if v.isdigit():
            ids.append(int(v))
    return ids

