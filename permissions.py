# --- ПРОВЕРКИ ПРАВ ---

import logging
from aiogram import Bot
from database import db

async def is_creator(chat_id, user_id, bot: Bot):
    """Проверяет, является ли пользователь создателем чата (Владелец Telegram-группы)."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status == 'creator'
    except Exception as e:
        logging.error(f"Ошибка проверки прав создателя: {e}")
        return False

async def get_bot_staff_role(chat_id, user_id):
    """Возвращает роль пользователя: 'admin', 'moderator', или None."""
    role = db.execute(
        "SELECT role FROM Staff WHERE chat_id = ? AND user_id = ? AND role NOT LIKE 'awaiting_temp'",
        (chat_id, user_id), fetchone=True
    )
    if role:
        return role[0]
    return None

async def is_bot_admin(chat_id, user_id, bot: Bot):
    """Проверяет, является ли пользователь Админом Бота (может настраивать)."""
    if await is_creator(chat_id, user_id, bot): 
        return True
    return await get_bot_staff_role(chat_id, user_id) == 'admin'

async def is_moderator_or_admin(chat_id, user_id, bot: Bot):
    """Проверяет, является ли пользователь Модератором/Админом Бота или админом Telegram."""
    if await is_creator(chat_id, user_id, bot): 
        return True
    if await get_bot_staff_role(chat_id, user_id) in ['admin', 'moderator']: 
        return True
    
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in ['administrator']
    except Exception:
        return False