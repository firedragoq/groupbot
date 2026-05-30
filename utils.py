# --- УТИЛИТЫ ---

import re
import random
import string
from datetime import timedelta, datetime
import pytz

MSK_TZ = pytz.timezone('Europe/Moscow')

def get_moscow_time():
    """Получить текущее время в московском часовом поясе"""
    utc_now = datetime.utcnow()
    moscow_tz = pytz.timezone('Europe/Moscow')
    utc_aware = pytz.utc.localize(utc_now)
    moscow_time = utc_aware.astimezone(moscow_tz)
    # Корректировка на 2 часа назад, так как система опережает
    corrected_time = moscow_time - timedelta(hours=2)
    return corrected_time

def parse_time_duration(text: str) -> tuple[timedelta, str] | None:
    """
    Парсит строку и извлекает продолжительность и единицу времени.
    Примеры: '10м', '5ч', '3д'
    Возвращает: (timedelta, строка_времени) или None
    """
    match = re.search(r'(\d+)\s*([мчдh])', text, re.IGNORECASE)
    if not match:
        return None

    value = int(match.group(1))
    unit = match.group(2).lower()
    
    if unit == 'м':
        duration = timedelta(minutes=value)
        time_str = f"{value} мин"
    elif unit == 'ч' or unit == 'h':
        duration = timedelta(hours=value)
        time_str = f"{value} ч"
    elif unit == 'д' or unit == 'd':
        duration = timedelta(days=value)
        time_str = f"{value} дн."
    else:
        return None
    
    return duration, time_str

def extract_reason_from_command(text: str, target_user_id: int = None) -> str | None:
    """
    Извлекает причину наказания из команды.
    Примеры: 
    - 'мут 3ч спам' -> 'спам'
    - 'бан 7д @user оскорбления' -> 'оскорбления'
    - 'варн флуд в чате' -> 'флуд в чате'
    """
    # Удаляем команду (первое слово)
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        return None
    
    remaining = parts[1]
    
    # Удаляем время (если есть)
    remaining = re.sub(r'\d+\s*[мчдh]\s*', '', remaining, flags=re.IGNORECASE)
    
    remaining = re.sub(r'@\w+', '', remaining)
    remaining = re.sub(r'\b\d{5,}\b', '', remaining)
    
    # Очищаем от лишних пробелов
    reason = remaining.strip()
    
    return reason if reason else None

def generate_token(length=6):
    """Генерирует случайный токен."""
    characters = string.ascii_uppercase + string.digits
    return ''.join(random.choice(characters) for _ in range(length))

async def generate_chat_invite_link(chat_id: int, user_id: int, bot):
    """
    Генерирует одноразовую ссылку-приглашение для конкретного пользователя
    """
    try:
        invite_link = await bot.create_chat_invite_link(
            chat_id=chat_id,
            member_limit=1,  # Только для одного пользователя
            expire_date=None  # Без срока действия (будет удалена после использования)
        )
        return invite_link.invite_link
    except Exception as e:
        import logging
        logging.error(f"Ошибка создания ссылки-приглашения: {e}")
        return None