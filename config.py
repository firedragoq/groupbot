import os

from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is not set")

DB_NAME = os.getenv("DB_NAME", "moderator_bot.db")

WARN_LIMIT = 3
DEFAULT_MUTE_DURATION_HOURS = 1 
DEFAULT_BAN_DURATION_DAYS = 7 
DEFAULT_WARN_DURATION_DAYS = 10 

REPORT_TOKEN_LIFETIME = 300  # 5 минут

AUTOMOD_SPAM_MESSAGES = 5  # Количество сообщений для определения спама
AUTOMOD_SPAM_TIME = 10  # Время в секундах для проверки спама
AUTOMOD_FLOOD_MESSAGES = 3
AUTOMOD_RAID_USERS = 5  # Количество пользователей для определения рейда
AUTOMOD_RAID_TIME = 60  # Время в секундах для проверки рейда
AUTOMOD_QUARANTINE_TIME = 300  # Время карантина в секундах (5 минут)
