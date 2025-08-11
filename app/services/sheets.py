import os
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

import gspread
from dotenv import load_dotenv

load_dotenv()

CREDS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")

import os
from datetime import datetime, date, time, timedelta
from zoneinfo import ZoneInfo

import gspread
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
import json

load_dotenv()

CREDS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE")           # как было
CREDS_JSON = os.getenv("GOOGLE_CREDENTIALS_JSON")           # новенькое
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")

_gc = None
_sh = None

def _get_client():
    global _gc, _sh
    if _gc is None or _sh is None:
        if CREDS_JSON:
            info = json.loads(CREDS_JSON)
            scopes = [
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive"
            ]
            creds = Credentials.from_service_account_info(info, scopes=scopes)
            _gc = gspread.authorize(creds)
        else:
            _gc = gspread.service_account(filename=CREDS_FILE)
        _sh = _gc.open_by_key(SPREADSHEET_ID)
    return _sh

def _get_sheet(name: str):
    return _get_client().worksheet(name)



# ================== СПРАВОЧНИКИ ==================

def get_locations():
    return _get_sheet("Locations").get_all_records()

def get_services(location_id: str | int = None, active_only: bool = True):
    rows = _get_sheet("Services").get_all_records()

    def is_true(val):
        return str(val).strip().lower() in {"true", "1", "yes", "y"}

    out = []
    for r in rows:
        if active_only and not is_true(r.get("is_active", True)):
            continue
        if location_id is not None and str(r.get("location_id")) != str(location_id):
            continue
        out.append(r)
    return out

def get_masters(location_id: str | int = None, service_id: str | int = None, active_only: bool = True):
    rows = _get_sheet("Masters").get_all_records()

    def is_true(val):
        return str(val).strip().lower() in {"true", "1", "yes", "y"}

    out = []
    for r in rows:
        if active_only and not is_true(r.get("is_active", True)):
            continue
        if location_id is not None and str(r.get("location_id")) != str(location_id):
            continue
        if service_id is not None:
            svc_ids = [s.strip() for s in str(r.get("services_ids", "")).split(",") if s.strip()]
            if str(service_id) not in svc_ids:
                continue
        out.append(r)
    return out

def get_location_name(location_id: str | int) -> str:
    for r in get_locations():
        if str(r.get("id")) == str(location_id):
            return r.get("name") or str(location_id)
    return str(location_id)

def get_service_name(service_id: str | int) -> str:
    for r in _get_sheet("Services").get_all_records():
        if str(r.get("id")) == str(service_id):
            return r.get("name") or str(service_id)
    return str(service_id)

def get_master_name(master_id: str | int) -> str:
    for r in _get_sheet("Masters").get_all_records():
        if str(r.get("id")) == str(master_id):
            return r.get("name") or str(master_id)
    return str(master_id)

# ================== РАСПИСАНИЕ/ИСКЛЮЧЕНИЯ ==================

def get_schedule_for_master(master_id: str | int):
    rows = _get_sheet("Schedule").get_all_records()
    out = []
    for r in rows:
        if str(r.get("master_id")) != str(master_id):
            continue
        out.append({
            "weekday": int(r.get("weekday")),
            "start": str(r.get("start")),
            "end": str(r.get("end")),
            "slot_step_min": int(r.get("slot_step_min")),
        })
    return out

def get_exceptions_for_master_on(master_id: str | int, d: date):
    rows = _get_sheet("Exceptions").get_all_records()
    out = []
    for r in rows:
        if str(r.get("master_id")) != str(master_id):
            continue
        if str(r.get("date")) != d.isoformat():
            continue
        out.append({"start": str(r.get("start")), "end": str(r.get("end"))})
    return out

def get_booked_starts_for_master(master_id: str | int):
    rows = _get_sheet("Bookings").get_all_records()
    taken = set()
    for r in rows:
        if str(r.get("master_id")) != str(master_id):
            continue
        if str(r.get("status")).lower() != "booked":
            continue
        start_dt = str(r.get("start_dt")).strip()
        if start_dt:
            taken.add(start_dt)
    return taken

def get_location_timezone(location_id: str | int, default_tz: str = "Europe/Moscow") -> str:
    for r in _get_sheet("Locations").get_all_records():
        if str(r.get("id")) == str(location_id):
            tz = str(r.get("timezone") or "").strip()
            return tz or default_tz
    return default_tz

def safe_zoneinfo(tz_name: str):
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo("UTC")

def _parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))

def generate_free_slots(location_id: str | int, master_id: str | int, duration_min: int, days_ahead: int = 7):
    tz = safe_zoneinfo(get_location_timezone(location_id))
    today = datetime.now(tz).date()
    schedule = get_schedule_for_master(master_id)
    taken = get_booked_starts_for_master(master_id)

    result = []
    for day_offset in range(days_ahead):
        d = today + timedelta(days=day_offset)
        weekday = d.weekday()
        day_windows = [w for w in schedule if w["weekday"] == weekday]
        if not day_windows:
            continue

        exceptions = get_exceptions_for_master_on(master_id, d)
        exc_ranges = []
        for ex in exceptions:
            s = _parse_hhmm(ex["start"])
            e = _parse_hhmm(ex["end"])
            exc_ranges.append((s, e))

        for w in day_windows:
            step = timedelta(minutes=w["slot_step_min"])
            dur = timedelta(minutes=duration_min)
            start_t = _parse_hhmm(w["start"])
            end_t = _parse_hhmm(w["end"])

            cur = datetime.combine(d, start_t, tzinfo=tz)
            end = datetime.combine(d, end_t, tzinfo=tz)
            while cur + dur <= end:
                cur_t = cur.timetz().replace(tzinfo=None)
                blocked = any(s_t <= cur_t <= e_t for s_t, e_t in exc_ranges)
                if not blocked:
                    iso = cur.isoformat(timespec="minutes")
                    if iso not in taken and cur > datetime.now(tz) + timedelta(minutes=5):
                        result.append((iso, cur.strftime("%d.%m %H:%M")))
                cur += step
    return result[:60]

# ================== БРОНИРОВАНИЕ ==================

def add_booking(booking: dict):
    """
    Ожидаемые колонки листа Bookings:
    id, client_name, client_phone, tg_username, location_id, service_id, master_id,
    start_dt, end_dt, status, created_at, tg_user_id
    """
    ws = _get_sheet("Bookings")
    row = [
        booking.get("id"),
        booking.get("client_name"),
        booking.get("client_phone"),
        booking.get("tg_username"),
        booking.get("location_id"),
        booking.get("service_id"),
        booking.get("master_id"),
        booking.get("start_dt"),
        booking.get("end_dt"),
        booking.get("status"),
        booking.get("created_at"),
        booking.get("tg_user_id", ""),
    ]
    ws.append_row(row, value_input_option="USER_ENTERED")

def update_booking_status(booking_id: str | int, new_status: str) -> bool:
    ws = _get_sheet("Bookings")
    values = ws.get_all_values()
    if not values:
        return False
    header = values[0]
    id_idx = header.index("id") if "id" in header else None
    status_idx = header.index("status") if "status" in header else None
    if id_idx is None or status_idx is None:
        return False

    for i in range(1, len(values)):
        if str(values[i][id_idx]) == str(booking_id):
            cell = gspread.utils.rowcol_to_a1(i + 1, status_idx + 1)
            ws.update_acell(cell, new_status)
            return True
    return False

def update_booking_phone(booking_id: str | int, phone: str) -> bool:
    ws = _get_sheet("Bookings")
    values = ws.get_all_values()
    if not values:
        return False
    header = values[0]
    id_idx = header.index("id") if "id" in header else None
    phone_idx = header.index("client_phone") if "client_phone" in header else None
    if id_idx is None or phone_idx is None:
        return False

    for i in range(1, len(values)):
        if str(values[i][id_idx]) == str(booking_id):
            cell = gspread.utils.rowcol_to_a1(i + 1, phone_idx + 1)
            ws.update_acell(cell, phone)
            return True
    return False

def get_bookings_for_date(day_iso: str, location_id: str | int, status: str = "booked"):
    rows = _get_sheet("Bookings").get_all_records()
    out = []
    for r in rows:
        if str(r.get("location_id")) != str(location_id):
            continue
        if str(r.get("status", "")).lower() != str(status).lower():
            continue
        start_dt = str(r.get("start_dt", ""))
        if not start_dt.startswith(day_iso):
            continue
        out.append(r)
    out.sort(key=lambda x: x.get("start_dt", ""))
    return out

def get_future_bookings_for_user(tg_user_id: int | str):
    ws = _get_sheet("Bookings")
    rows = ws.get_all_records()

    out = []
    now_utc = datetime.now(ZoneInfo("UTC"))

    for r in rows:
        if str(r.get("status", "")).lower() != "booked":
            continue
        if str(r.get("tg_user_id", "")) != str(tg_user_id):
            continue
        start_dt_raw = str(r.get("start_dt", "")).strip()
        if not start_dt_raw:
            continue
        try:
            start_dt = datetime.fromisoformat(start_dt_raw)
        except Exception:
            continue
        try:
            start_utc = start_dt.astimezone(ZoneInfo("UTC"))
        except Exception:
            start_utc = start_dt
        if start_utc >= now_utc:
            out.append(r)

    out.sort(key=lambda x: x.get("start_dt", ""))
    return out

def get_booking_by_id(booking_id: str | int):
    rows = _get_sheet("Bookings").get_all_records()
    for r in rows:
        if str(r.get("id")) == str(booking_id):
            return r
    return None

# ================== ЛОГИ ==================

def add_log(event: str, booking_id: str | int, user_id: str | int, note: str = ""):
    """
    Лист Logs с колонками: ts, event, booking_id, user_id, note
    """
    try:
        ws = _get_sheet("Logs")
    except Exception:
        # если листа нет — создадим
        ws = _sh.add_worksheet(title="Logs", rows=1000, cols=5)
        ws.append_row(["ts", "event", "booking_id", "user_id", "note"])

    ts = datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")
    ws.append_row([ts, event, str(booking_id), str(user_id), note], value_input_option="USER_ENTERED")


