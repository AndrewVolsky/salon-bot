from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

scheduler = AsyncIOScheduler()

def start_scheduler():
    if not scheduler.running:
        scheduler.start()

async def _send(bot, user_id: int, text: str):
    await bot.send_message(user_id, text)

def schedule_reminders(bot, user_id: int, start_iso: str, tz_name: str):
    tz = ZoneInfo(tz_name)
    start_dt = datetime.fromisoformat(start_iso).astimezone(tz)
    now = datetime.now(tz)

    reminders = [
        ("🕒 Напоминание: завтра в {t}", start_dt - timedelta(days=1)),
        ("🕒 Напоминание: через 2 часа (сегодня в {t})", start_dt - timedelta(hours=2)),
    ]
    for template, when in reminders:
        if when > now:
            text = template.format(t=start_dt.strftime("%H:%M"))
            scheduler.add_job(_send, "date", run_date=when, args=[bot, user_id, text])


from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

scheduler = AsyncIOScheduler()

def start_scheduler():
    if not scheduler.running:
        scheduler.start()

async def _send(bot, user_id: int, text: str):
    await bot.send_message(user_id, text)

def schedule_reminders(bot, user_id: int, start_iso: str, tz_name: str):
    tz = ZoneInfo(tz_name)
    start_dt = datetime.fromisoformat(start_iso).astimezone(tz)
    now = datetime.now(tz)
    reminders = [
        ("🕒 Напоминание: завтра в {t}", start_dt - timedelta(days=1)),
        ("🕒 Напоминание: через 2 часа (сегодня в {t})", start_dt - timedelta(hours=2)),
    ]
    for template, when in reminders:
        if when > now:
            text = template.format(t=start_dt.strftime("%H:%M"))
            scheduler.add_job(_send, "date", run_date=when, args=[bot, user_id, text])

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

scheduler = AsyncIOScheduler()

def start_scheduler():
    if not scheduler.running:
        scheduler.start()

async def _send(bot, user_id: int, text: str):
    await bot.send_message(user_id, text)

def schedule_reminders(bot, user_id: int, start_iso: str, tz_name: str):
    tz = ZoneInfo(tz_name)
    start_dt = datetime.fromisoformat(start_iso).astimezone(tz)
    now = datetime.now(tz)
    reminders = [
        ("🕒 Напоминание: завтра в {t}", start_dt - timedelta(days=1)),
        ("🕒 Напоминание: через 2 часа (сегодня в {t})", start_dt - timedelta(hours=2)),
    ]
    for template, when in reminders:
        if when > now:
            text = template.format(t=start_dt.strftime("%H:%M"))
            scheduler.add_job(_send, "date", run_date=when, args=[bot, user_id, text])

# >>> тестовый пинг через N секунд
def schedule_test_ping(bot, user_id: int, seconds: int = 20):
    run_date = datetime.now() + timedelta(seconds=20 if seconds is None else seconds)
    scheduler.add_job(_send, "date", run_date=run_date, args=[bot, user_id, "✅ Тест напоминания сработал"])

