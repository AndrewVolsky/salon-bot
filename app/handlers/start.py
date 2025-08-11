from aiogram import Router, types, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.services.sheets import (
    get_locations, get_services, get_masters,
    generate_free_slots, add_booking, get_location_timezone,
    get_location_name, get_service_name, get_master_name,
    update_booking_status, get_bookings_for_date, update_booking_phone,
    get_future_bookings_for_user, get_booking_by_id, add_log
)
from app.services.admins import get_admin_ids
from app.services.reminders import schedule_reminders, schedule_test_ping

# Память: последний booking_id пользователя (для привязки телефона)
LAST_BOOKING_BY_USER: dict[int, str] = {}

# Клавиатура «Поделиться телефоном»
PHONE_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="📞 Отправить телефон", request_contact=True)]],
    resize_keyboard=True,
    one_time_keyboard=True
)

router = Router()

# ----------------- вспомогательные -----------------

def is_admin(user_id: int) -> bool:
    try:
        return user_id in set(get_admin_ids())
    except Exception:
        return False

def protect_user_booking(booking: dict, user_id: int) -> bool:
    """Проверяем, что запись принадлежит пользователю (или он админ)."""
    if not booking:
        return False
    owner = str(booking.get("tg_user_id", ""))
    return owner == str(user_id)

# ===================== БАЗОВЫЕ КОМАНДЫ =====================

@router.message(Command("testremind"))
async def testremind(message: types.Message):
    schedule_test_ping(message.bot, message.from_user.id, seconds=15)
    await message.answer("Ок! Пришлю тест-напоминание через ~15 секунд.")

@router.message(CommandStart())
async def cmd_start(message: types.Message):
    text = (
        "<b>Привет!</b> Я бот для записи в салон красоты.\n\n"
        "Команда /book — выбрать адрес → услугу → мастера → дату → время."
    )
    await message.answer(text)

@router.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.answer(
        "Команды:\n"
        "/book — начать запись\n"
        "/check — проверка таблицы\n"
        "/today — записи на сегодня (для админов)\n"
        "/tomorrow — записи на завтра (для админов)\n"
        "/mybookings — мои будущие записи\n"
        "/myid — узнать свой ID"
    )


@router.message(Command("tzcheck"))
async def cmd_tzcheck(message: types.Message):
    """Админам: проверка таймзон локаций и дат today/tomorrow."""
    if not is_admin(message.from_user.id):
        await message.answer("Команда доступна только администраторам.")
        return

    try:
        locs = get_locations()
        if not locs:
            await message.answer("Локации не найдены.")
            return

        parts = ["🧭 <b>Проверка таймзон</b>"]
        for loc in locs:
            loc_id = str(loc.get("id"))
            loc_name = loc.get("name") or loc_id
            tz_name = (loc.get("timezone") or "Europe/Moscow").strip()

            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")

            now_local = datetime.now(tz)
            today_iso = now_local.date().isoformat()
            tomorrow_iso = (now_local.date() + timedelta(days=1)).isoformat()

            parts.append(
                f"📍 <b>{loc_name}</b>\n"
                f"TZ: <code>{tz_name}</code>\n"
                f"Сейчас локально: {now_local.strftime('%Y-%m-%d %H:%M')}\n"
                f"Сегодня (для /today): <code>{today_iso}</code>\n"
                f"Завтра (для /tomorrow): <code>{tomorrow_iso}</code>"
            )

        await message.answer("\n\n".join(parts))
    except Exception as e:
        await message.answer(f"Ошибка: {e}")



@router.message(Command("myid"))
async def myid(message: types.Message):
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>")

@router.message(Command("check"))
async def cmd_check(message: types.Message):
    try:
        locs = get_locations()
        if not locs:
            await message.answer("В листе Locations пока пусто.")
            return
        names = [row.get("name", "(без названия)") for row in locs]
        await message.answer("Нашёл адреса:\n- " + "\n- ".join(names))
    except Exception as e:
        await message.answer(f"Ошибка доступа к таблице: {e}")

# ====== админ: сегодня/завтра (с фильтром прав) ======

@router.message(Command("today"))
async def cmd_today(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("Команда доступна только администраторам.")
        return
    try:
        locs = get_locations()
        if not locs:
            await message.answer("Локации не найдены.")
            return

        parts, total = [], 0
        for loc in locs:
            loc_id = str(loc.get("id"))
            loc_name = loc.get("name") or loc_id
            tz_name = loc.get("timezone") or "Europe/Moscow"
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")

            day_iso = datetime.now(tz).date().isoformat()
            bookings = get_bookings_for_date(day_iso, location_id=loc_id, status="booked")

            if not bookings:
                parts.append(f"📍 <b>{loc_name}</b>\n— нет записей на сегодня")
                continue

            lines = []
            for b in bookings:
                svc = get_service_name(b["service_id"])
                mst = get_master_name(b["master_id"])
                client = b.get("client_name") or "(клиент)"
                phone = b.get("client_phone") or ""
                try:
                    t = datetime.fromisoformat(b["start_dt"]).strftime("%H:%M")
                except Exception:
                    t = b["start_dt"]
                lines.append(f"{t} — {svc} • {mst} — {client} {f'({phone})' if phone else ''}")

            total += len(bookings)
            parts.append(f"📍 <b>{loc_name}</b>\n" + "\n".join(lines))

        header = f"📅 <b>Записи на сегодня</b> (всего: {total})"
        await message.answer(header + ("\n\n" + "\n\n".join(parts) if parts else ""))

    except Exception as e:
        await message.answer(f"Ошибка при получении записей: {e}")

@router.message(Command("tomorrow"))
async def cmd_tomorrow(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("Команда доступна только администраторам.")
        return
    try:
        locs = get_locations()
        if not locs:
            await message.answer("Локации не найдены.")
            return

        parts, total = [], 0
        for loc in locs:
            loc_id = str(loc.get("id"))
            loc_name = loc.get("name") or loc_id
            tz_name = loc.get("timezone") or "Europe/Moscow"
            try:
                tz = ZoneInfo(tz_name)
            except Exception:
                tz = ZoneInfo("UTC")

            day_iso = (datetime.now(tz).date() + timedelta(days=1)).isoformat()
            bookings = get_bookings_for_date(day_iso, location_id=loc_id, status="booked")

            if not bookings:
                parts.append(f"📍 <b>{loc_name}</b>\n— нет записей на завтра")
                continue

            lines = []
            for b in bookings:
                svc = get_service_name(b["service_id"])
                mst = get_master_name(b["master_id"])
                client = b.get("client_name") or "(клиент)"
                phone = b.get("client_phone") or ""
                try:
                    t = datetime.fromisoformat(b["start_dt"]).strftime("%H:%M")
                except Exception:
                    t = b["start_dt"]
                lines.append(f"{t} — {svc} • {mst} — {client} {f'({phone})' if phone else ''}")

            total += len(bookings)
            parts.append(f"📍 <b>{loc_name}</b>\n" + "\n".join(lines))

        header = f"📅 <b>Записи на завтра</b> (всего: {total})"
        await message.answer(header + ("\n\n" + "\n\n".join(parts) if parts else ""))

    except Exception as e:
        await message.answer(f"Ошибка при получении записей: {e}")

# ===================== ШАГ 1: АДРЕС =====================

@router.message(Command("book"))
async def cmd_book(message: types.Message):
    await show_locations(message)

async def show_locations(message_or_cb):
    locs = get_locations()
    if not locs:
        if isinstance(message_or_cb, types.CallbackQuery):
            await message_or_cb.message.edit_text("Пока нет доступных адресов.")
            await message_or_cb.answer()
        else:
            await message_or_cb.answer("Пока нет доступных адресов.")
        return

    kb = InlineKeyboardBuilder()
    for row in locs:
        loc_id = str(row.get("id"))
        name = row.get("name", "Без названия")
        kb.button(text=name, callback_data=f"loc:{loc_id}")
    kb.adjust(1)

    text = "Выберите адрес:"
    if isinstance(message_or_cb, types.CallbackQuery):
        await message_or_cb.message.edit_text(text, reply_markup=kb.as_markup())
        await message_or_cb.answer()
    else:
        await message_or_cb.answer(text, reply_markup=kb.as_markup())

@router.callback_query(F.data == "back:locations")
async def back_to_locations(callback: types.CallbackQuery):
    await show_locations(callback)

@router.callback_query(F.data.startswith("loc:"))
async def on_pick_location(callback: types.CallbackQuery):
    loc_id = callback.data.split(":", 1)[1]
    await show_services(callback, loc_id)

# ===================== ШАГ 2: УСЛУГА =====================

async def show_services(callback: types.CallbackQuery, loc_id: str):
    services = get_services(location_id=loc_id)
    kb = InlineKeyboardBuilder()

    if not services:
        kb.button(text="← Назад", callback_data="back:locations")
        await callback.message.edit_text("Для этой точки пока нет активных услуг.",
                                         reply_markup=kb.as_markup())
        await callback.answer()
        return

    for s in services:
        svc_id = str(s.get("id"))
        name = s.get("name", "Услуга")
        kb.button(text=name, callback_data=f"svc:{loc_id}:{svc_id}")
    kb.button(text="← Назад", callback_data="back:locations")
    kb.adjust(1)

    await callback.message.edit_text("Выберите услугу:", reply_markup=kb.as_markup())
    await callback.answer()

@router.callback_query(F.data.startswith("back:services:"))
async def back_to_services(callback: types.CallbackQuery):
    _, _, loc_id = callback.data.split(":")
    await show_services(callback, loc_id)

@router.callback_query(F.data.startswith("svc:"))
async def on_pick_service(callback: types.CallbackQuery):
    _, loc_id, svc_id = callback.data.split(":")
    await show_masters(callback, loc_id, svc_id)

# ===================== ШАГ 3: МАСТЕР =====================

async def show_masters(callback: types.CallbackQuery, loc_id: str, svc_id: str):
    masters = get_masters(location_id=loc_id, service_id=svc_id)
    kb = InlineKeyboardBuilder()

    if not masters:
        kb.button(text="← Назад", callback_data=f"back:services:{loc_id}")
        await callback.message.edit_text("Для этой услуги пока нет мастеров.",
                                         reply_markup=kb.as_markup())
        await callback.answer()
        return

    for m in masters:
        m_id = str(m.get("id"))
        name = m.get("name", "Мастер")
        kb.button(text=name, callback_data=f"mst:{loc_id}:{svc_id}:{m_id}")
    kb.button(text="← Назад", callback_data=f"back:services:{loc_id}")
    kb.adjust(1)

    await callback.message.edit_text("Выберите мастера:", reply_markup=kb.as_markup())
    await callback.answer()

@router.callback_query(F.data.startswith("mst:"))
async def on_pick_master(callback: types.CallbackQuery):
    _, loc_id, svc_id, m_id = callback.data.split(":")
    await show_days(callback, loc_id, svc_id, m_id)

@router.callback_query(F.data.startswith("back:masters:"))
async def back_to_masters(callback: types.CallbackQuery):
    _, _, loc_id, svc_id = callback.data.split(":")
    await show_masters(callback, loc_id, svc_id)

# ===================== ШАГ 4: ДАТА → ВРЕМЯ =====================

def _weekday_ru(d: int) -> str:
    return ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"][d % 7]

async def show_days(callback: types.CallbackQuery, loc_id: str, svc_id: str, m_id: str):
    services = get_services(location_id=loc_id)
    svc = next((s for s in services if str(s.get("id")) == str(svc_id)), None)
    duration = int(svc.get("duration_min", 60)) if svc else 60

    try:
        slots = generate_free_slots(loc_id, m_id, duration_min=duration, days_ahead=7)
    except Exception as e:
        await callback.message.edit_text(f"⚠ Ошибка при расчёте слотов:\n\n{e}")
        await callback.answer()
        return

    from collections import OrderedDict
    by_day: "OrderedDict[str, list[tuple[str,str]]]" = OrderedDict()
    for iso, label in slots:
        day = iso.split("T", 1)[0]
        by_day.setdefault(day, []).append((iso, label))

    kb = InlineKeyboardBuilder()
    if not by_day:
        kb.button(text="← Назад", callback_data=f"back:masters:{loc_id}:{svc_id}")
        await callback.message.edit_text("❌ Нет доступных дат на ближайшую неделю.",
                                         reply_markup=kb.as_markup())
        await callback.answer()
        return

    shown = 0
    for day_iso in by_day.keys():
        try:
            d = datetime.fromisoformat(day_iso)
            label = f"{d.strftime('%d.%m')} ({_weekday_ru(d.weekday())})"
        except Exception:
            label = day_iso
        kb.button(text=label, callback_data=f"day:{loc_id}:{svc_id}:{m_id}:{day_iso}")
        shown += 1
        if shown >= 7:
            break

    kb.button(text="← Назад", callback_data=f"back:masters:{loc_id}:{svc_id}")
    kb.adjust(2)
    await callback.message.edit_text("Выберите дату:", reply_markup=kb.as_markup())
    await callback.answer()

@router.callback_query(F.data.startswith("day:"))
async def on_pick_day(callback: types.CallbackQuery):
    _, loc_id, svc_id, m_id, day_iso = callback.data.split(":")
    await show_times_for_day(callback, loc_id, svc_id, m_id, day_iso)

@router.callback_query(F.data.startswith("back:days:"))
async def back_to_days(callback: types.CallbackQuery):
    _, _, loc_id, svc_id, m_id = callback.data.split(":")
    await show_days(callback, loc_id, svc_id, m_id)

async def show_times_for_day(callback: types.CallbackQuery, loc_id: str, svc_id: str, m_id: str, day_iso: str):
    services = get_services(location_id=loc_id)
    svc = next((s for s in services if str(s.get("id")) == str(svc_id)), None)
    duration = int(svc.get("duration_min", 60)) if svc else 60

    try:
        slots = generate_free_slots(loc_id, m_id, duration_min=duration, days_ahead=7)
    except Exception as e:
        await callback.message.edit_text(f"⚠ Ошибка при расчёте слотов:\n\n{e}")
        await callback.answer()
        return

    same_day = [(iso, label) for (iso, label) in slots if iso.startswith(day_iso)]

    kb = InlineKeyboardBuilder()
    if not same_day:
        kb.button(text="← Назад к датам", callback_data=f"back:days:{loc_id}:{svc_id}:{m_id}")
        await callback.message.edit_text("На выбранную дату свободных времён нет.",
                                         reply_markup=kb.as_markup())
        await callback.answer()
        return

    for iso, label in same_day[:20]:
        time_part = label.split(" ", 1)[1] if " " in label else label
        kb.button(text=time_part, callback_data=f"slot:{loc_id}:{svc_id}:{m_id}:{iso}")
    kb.button(text="← Назад", callback_data=f"back:days:{loc_id}:{svc_id}:{m_id}")
    kb.adjust(3)

    await callback.message.edit_text("Выберите время:", reply_markup=kb.as_markup())
    await callback.answer()

# ===================== ШАГ 5: ПОДТВЕРЖДЕНИЕ И ЗАПИСЬ =====================

@router.callback_query(F.data.startswith("slot:"))
async def on_pick_slot(callback: types.CallbackQuery):
    _, loc_id, svc_id, m_id, start_iso = callback.data.split(":", 4)

    tz = ZoneInfo(get_location_timezone(loc_id))
    start_dt = datetime.fromisoformat(start_iso).astimezone(tz)

    services = get_services(location_id=loc_id)
    svc = next((s for s in services if str(s.get("id")) == str(svc_id)), None)
    duration = int(svc.get("duration_min", 60)) if svc else 60
    end_dt = start_dt + timedelta(minutes=duration)

    loc_name = get_location_name(loc_id)
    svc_name = get_service_name(svc_id)
    mst_name = get_master_name(m_id)

    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Подтвердить", callback_data=f"ok:{loc_id}:{svc_id}:{m_id}:{start_iso}")
    kb.button(text="← Назад", callback_data=f"back:days:{loc_id}:{svc_id}:{m_id}")
    kb.adjust(1)

    text = (
        f"<b>Проверьте данные:</b>\n"
        f"Адрес: {loc_name}\n"
        f"Услуга: {svc_name}\n"
        f"Мастер: {mst_name}\n"
        f"Время: {start_dt.strftime('%d.%m %H:%M')} — {end_dt.strftime('%H:%M')}\n\n"
        f"Если всё верно — подтвердите запись."
    )
    await callback.message.edit_text(text, reply_markup=kb.as_markup())
    await callback.answer()

@router.callback_query(F.data.startswith("ok:"))
async def on_confirm(callback: types.CallbackQuery):
    _, loc_id, svc_id, m_id, start_iso = callback.data.split(":", 4)

    tz = ZoneInfo(get_location_timezone(loc_id))
    start_dt = datetime.fromisoformat(start_iso).astimezone(tz)
    services = get_services(location_id=loc_id)
    svc = next((s for s in services if str(s.get("id")) == str(svc_id)), None)
    duration = int(svc.get("duration_min", 60)) if svc else 60
    end_dt = start_dt + timedelta(minutes=duration)

    user = callback.from_user
    booking = {
        "id": f"{int(datetime.now(tz).timestamp())}",
        "client_name": f"{user.full_name}",
        "client_phone": "",
        "tg_username": f"@{user.username}" if user.username else "",
        "location_id": loc_id,
        "service_id": svc_id,
        "master_id": m_id,
        "start_dt": start_dt.isoformat(timespec="minutes"),
        "end_dt": end_dt.isoformat(timespec="minutes"),
        "status": "booked",
        "created_at": datetime.now(tz).isoformat(timespec="minutes"),
        "tg_user_id": str(user.id),
    }

    # 1) Сохраняем
    try:
        add_booking(booking)
        add_log("booked", booking["id"], user.id, note=f"{user.full_name} {booking['tg_username']}")
    except Exception as e:
        await callback.message.edit_text(f"Не удалось сохранить запись: {e}")
        await callback.answer()
        return

    # 2) Уведомляем админов
    loc_name = get_location_name(loc_id)
    svc_name = get_service_name(svc_id)
    mst_name = get_master_name(m_id)

    admins = get_admin_ids()
    notif = (
        "🔔 <b>Новая запись</b>\n"
        f"Клиент: {booking['client_name']} {booking['tg_username']}\n"
        f"Локация: {loc_name}\n"
        f"Услуга: {svc_name}\n"
        f"Мастер: {mst_name}\n"
        f"Время: {start_dt.strftime('%d.%m %H:%M')}"
    )
    for admin_id in admins:
        try:
            await callback.bot.send_message(admin_id, notif)
        except Exception:
            pass

    # 3) Планируем напоминания
    schedule_reminders(
        bot=callback.bot,
        user_id=callback.from_user.id,
        start_iso=start_dt.isoformat(timespec="minutes"),
        tz_name=get_location_timezone(loc_id)
    )

    # 4) Просим телефон
    LAST_BOOKING_BY_USER[callback.from_user.id] = booking["id"]
    await callback.message.answer(
        "🎉 <b>Вы записаны!</b>\n"
        f"{loc_name} • {svc_name} • {mst_name}\n"
        f"{start_dt.strftime('%d.%m в %H:%M')}\n\n"
        "Чтобы администратор мог подтвердить запись и связаться при необходимости, отправьте, пожалуйста, номер телефона:",
        reply_markup=PHONE_KB
    )

    # 5) Кнопка отмены
    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отменить запись", callback_data=f"cancel:{booking['id']}")
    await callback.message.answer(
        "Если планы изменятся — вы можете отменить запись кнопкой ниже.",
        reply_markup=kb.as_markup()
    )

    await callback.answer()

# ======= отмена (защита: только владелец или админ) =======

@router.callback_query(F.data.startswith("cancel:"))
async def on_cancel_booking(callback: types.CallbackQuery):
    booking_id = callback.data.split(":", 1)[1]
    booking = get_booking_by_id(booking_id)

    if not booking:
        await callback.answer("Запись не найдена.", show_alert=True)
        return

    if not (protect_user_booking(booking, callback.from_user.id) or is_admin(callback.from_user.id)):
        await callback.answer("Эту запись может отменить только владелец или админ.", show_alert=True)
        return

    try:
        ok = update_booking_status(booking_id, "canceled")
        if ok:
            add_log("canceled", booking_id, callback.from_user.id, note="by user or admin")
    except Exception as e:
        await callback.message.edit_text(f"Не удалось отменить запись: {e}")
        await callback.answer()
        return

    if not ok:
        await callback.message.edit_text("Запись не найдена. Возможно, она уже отменена.")
        await callback.answer()
        return

    await callback.message.edit_text("⛔️ Запись отменена. Будем рады видеть вас в другой день!")
    await callback.answer()

    # уведомим админов
    try:
        for admin_id in get_admin_ids():
            try:
                await callback.bot.send_message(
                    admin_id,
                    f"⚠️ Запись #{booking_id} отменена пользователем {callback.from_user.full_name} ({callback.from_user.id})."
                )
            except Exception:
                pass
    except Exception:
        pass

# ===================== МОИ ЗАПИСИ (с авто-обновлением) =====================

@router.message(Command("mybookings"))
async def my_bookings(message: types.Message):
    try:
        bookings = get_future_bookings_for_user(message.from_user.id)
    except Exception as e:
        await message.answer(f"Не удалось получить записи: {e}")
        return

    if not bookings:
        await message.answer("У вас пока нет будущих записей.")
        return

    try:
        bookings.sort(key=lambda b: datetime.fromisoformat(b["start_dt"]))
    except Exception:
        bookings.sort(key=lambda b: b.get("start_dt", ""))

    kb = InlineKeyboardBuilder()
    lines = ["<b>Ваши будущие записи:</b>"]
    for b in bookings:
        try:
            start_dt = datetime.fromisoformat(b["start_dt"]).strftime("%d.%m %H:%M")
        except Exception:
            start_dt = b.get("start_dt", "")
        svc_name = get_service_name(b["service_id"])
        mst_name = get_master_name(b["master_id"])
        loc_name = get_location_name(b["location_id"])
        lines.append(f"• {start_dt} — {svc_name} ({mst_name}, {loc_name})")
        kb.button(text=f"❌ Отменить {start_dt}", callback_data=f"cancelmy:{b['id']}")

    kb.adjust(1)
    await message.answer("\n".join(lines), reply_markup=kb.as_markup())

@router.callback_query(F.data.startswith("cancelmy:"))
async def on_cancel_booking_from_my(callback: types.CallbackQuery):
    booking_id = callback.data.split(":", 1)[1]
    booking = get_booking_by_id(booking_id)

    if not booking:
        await callback.answer("Запись не найдена.", show_alert=True)
        return
    if not protect_user_booking(booking, callback.from_user.id):
        await callback.answer("Это не ваша запись.", show_alert=True)
        return

    try:
        ok = update_booking_status(booking_id, "canceled")
        if ok:
            add_log("canceled", booking_id, callback.from_user.id, note="from /mybookings")
    except Exception as e:
        await callback.answer(f"Не удалось отменить: {e}", show_alert=True)
        return

    if not ok:
        await callback.answer("Запись не найдена или уже отменена.", show_alert=True)
        return

    # пересобираем список
    bookings = get_future_bookings_for_user(callback.from_user.id)
    if not bookings:
        try:
            await callback.message.edit_text("Все будущие записи отменены. У вас пока нет записей.")
        except Exception:
            await callback.message.answer("Все будущие записи отменены. У вас пока нет записей.")
        await callback.answer("Запись отменена.")
        return

    try:
        bookings.sort(key=lambda b: datetime.fromisoformat(b["start_dt"]))
    except Exception:
        bookings.sort(key=lambda b: b.get("start_dt", ""))

    kb = InlineKeyboardBuilder()
    lines = ["<b>Ваши будущие записи:</b>"]
    for b in bookings:
        try:
            start_dt = datetime.fromisoformat(b["start_dt"]).strftime("%d.%m %H:%M")
        except Exception:
            start_dt = b.get("start_dt", "")
        svc_name = get_service_name(b["service_id"])
        mst_name = get_master_name(b["master_id"])
        loc_name = get_location_name(b["location_id"])
        lines.append(f"• {start_dt} — {svc_name} ({mst_name}, {loc_name})")
        kb.button(text=f"❌ Отменить {start_dt}", callback_data=f"cancelmy:{b['id']}")

    kb.adjust(1)
    try:
        await callback.message.edit_text("\n".join(lines), reply_markup=kb.as_markup())
    except Exception:
        await callback.message.answer("\n".join(lines), reply_markup=kb.as_markup())

    # уведомим админов
    try:
        for admin_id in get_admin_ids():
            try:
                await callback.bot.send_message(
                    admin_id,
                    f"⚠️ Запись #{booking_id} отменена пользователем {callback.from_user.full_name} ({callback.from_user.id})."
                )
            except Exception:
                pass
    except Exception:
        pass

    await callback.answer("Запись отменена.")

# ===================== Телефон клиента =====================

@router.message(F.contact)
async def on_contact(message: types.Message):
    user_id = message.from_user.id
    contact = message.contact
    phone = contact.phone_number.strip()

    booking_id = LAST_BOOKING_BY_USER.get(user_id)
    if not booking_id:
        await message.answer(
            "Спасибо! Телефон получили. (Не нашли активную запись — возможно, она уже сохранена.)",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    try:
        ok = update_booking_phone(booking_id, phone)
        if ok:
            add_log("phone_added", booking_id, user_id, note=phone)
    except Exception as e:
        await message.answer(f"Не удалось сохранить телефон: {e}", reply_markup=ReplyKeyboardRemove())
        return

    if not ok:
        await message.answer("Не нашли вашу запись, но телефон получили. Спасибо!",
                             reply_markup=ReplyKeyboardRemove())
        return

    await message.answer("Спасибо! Номер сохранён. До встречи 👋", reply_markup=ReplyKeyboardRemove())

    # уведомим админов
    try:
        for admin_id in get_admin_ids():
            try:
                await message.bot.send_message(admin_id, f"ℹ️ Клиент добавил телефон к записи #{booking_id}: {phone}")
            except Exception:
                pass
    except Exception:
        pass

    try:
        del LAST_BOOKING_BY_USER[user_id]
    except KeyError:
        pass

def register_start(dp: Dispatcher):
    dp.include_router(router)






