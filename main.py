import asyncio
import logging
import os

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeDefault, BotCommandScopeChat

from app.services.reminders import start_scheduler
from app.services.admins import get_admin_ids


load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

logging.basicConfig(level=logging.INFO)


async def set_commands(bot: Bot):
    """Устанавливаем команды: клиентам — базовые, админам — расширенные."""
    # базовые команды для всех пользователей
    user_commands = [
        BotCommand(command="book", description="Начать запись"),
        BotCommand(command="mybookings", description="Мои будущие записи"),
        BotCommand(command="help", description="Помощь"),
    ]
    # админские (добавятся поверх базовых)
    admin_extra = [
        BotCommand(command="today", description="Записи на сегодня"),
        BotCommand(command="tomorrow", description="Записи на завтра"),
        BotCommand(command="tzcheck", description="Проверка таймзон"),
    ]

    # по умолчанию (для всех) — клиентские
    await bot.set_my_commands(user_commands, scope=BotCommandScopeDefault())

    # для каждого админа — клиентские + админские
    try:
        admin_ids = get_admin_ids()
    except Exception:
        admin_ids = []

    admin_commands = user_commands + admin_extra
    for admin_id in admin_ids:
        try:
            await bot.set_my_commands(admin_commands, scope=BotCommandScopeChat(chat_id=admin_id))
        except Exception:
            # если кто-то из админов ещё не писал боту — Telegram может не дать установить команды
            pass


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN не найден в .env")

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Роутеры
    from app.handlers.start import router as start_router
    dp.include_router(start_router)

    logging.info("Bot started. Press Ctrl+C to stop.")

    # Планировщик напоминаний
    start_scheduler()

    # Команды для меню
    await set_commands(bot)

    # Запуск бота
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

