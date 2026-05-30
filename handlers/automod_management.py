# --- УПРАВЛЕНИЕ АВТОМОДЕРАЦИЕЙ ---

import asyncio
import logging
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from database import db
from permissions import is_bot_admin

async def add_banned_word(message: types.Message, bot):
    """Добавить запрещенное слово"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может управлять списком запрещенных слов.")
        return
    
    parts = message.text.split(maxsplit=2)
    if len(parts) < 2:
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "Используйте: `добавить слово [слово] [действие]`\n"
            "Действия: warn, mute, ban\n\n"
            "Пример: `добавить слово спам warn`",
            parse_mode="Markdown"
        )
        return
    
    word = parts[1].lower()
    action = parts[2].lower() if len(parts) > 2 else 'warn'
    
    if action not in ['warn', 'mute', 'ban']:
        await message.reply("❌ Действие должно быть: warn, mute или ban")
        return
    
    existing = db.execute(
        "SELECT id FROM BannedWords WHERE main_chat_id = ? AND word = ?",
        (main_chat_id, word), fetchone=True
    )
    
    if existing:
        db.execute(
            "UPDATE BannedWords SET action = ? WHERE main_chat_id = ? AND word = ?",
            (action, main_chat_id, word)
        )
        await message.reply(f"✅ Слово '{word}' обновлено. Действие: {action}")
    else:
        db.execute(
            "INSERT INTO BannedWords (main_chat_id, word, action) VALUES (?, ?, ?)",
            (main_chat_id, word, action)
        )
        await message.reply(f"✅ Слово '{word}' добавлено в список запрещенных. Действие: {action}")

async def remove_banned_word(message: types.Message, bot):
    """Удалить запрещенное слово"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может управлять списком запрещенных слов.")
        return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "Используйте: `удалить слово [слово]`\n\n"
            "Пример: `удалить слово спам`",
            parse_mode="Markdown"
        )
        return
    
    word = parts[1].lower()
    
    result = db.execute(
        "DELETE FROM BannedWords WHERE main_chat_id = ? AND word = ?",
        (main_chat_id, word)
    )
    
    await message.reply(f"✅ Слово '{word}' удалено из списка запрещенных.")

async def list_banned_words(message: types.Message, bot):
    """Показать список запрещенных слов"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может просматривать список запрещенных слов.")
        return
    
    words = db.execute(
        "SELECT word, action FROM BannedWords WHERE main_chat_id = ? ORDER BY word",
        (main_chat_id,), fetchall=True
    )
    
    if not words:
        await message.reply("ℹ️ Список запрещенных слов пуст.")
        return
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    text = f"🚫 **ЗАПРЕЩЕННЫЕ СЛОВА**\n"
    if current_chat_id != main_chat_id:
        text += f"Чат: {main_chat_name}\n"
    text += "\n"
    
    for i, (word, action) in enumerate(words, 1):
        action_emoji = {"warn": "⚠️", "mute": "🔇", "ban": "🔨"}
        text += f"{i}. `{word}` - {action_emoji.get(action, '❓')} {action}\n"
    
    text += f"\n**Всего слов:** {len(words)}"
    
    await message.reply(text, parse_mode="Markdown")

async def add_allowed_domain(message: types.Message, bot):
    """Добавить разрешенный домен"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может управлять списком разрешенных доменов.")
        return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "Используйте: `добавить домен [домен]`\n\n"
            "Примеры:\n"
            "• `добавить домен youtube.com`\n"
            "• `добавить домен github.com`",
            parse_mode="Markdown"
        )
        return
    
    domain = parts[1].lower().strip()
    
    # Убираем протокол если есть
    domain = domain.replace('http://', '').replace('https://', '').replace('www.', '')
    
    existing = db.execute(
        "SELECT id FROM AllowedDomains WHERE main_chat_id = ? AND domain = ?",
        (main_chat_id, domain), fetchone=True
    )
    
    if existing:
        await message.reply(f"ℹ️ Домен '{domain}' уже в списке разрешенных.")
        return
    
    db.execute(
        "INSERT INTO AllowedDomains (main_chat_id, domain) VALUES (?, ?)",
        (main_chat_id, domain)
    )
    
    await message.reply(f"✅ Домен '{domain}' добавлен в список разрешенных.")

async def remove_allowed_domain(message: types.Message, bot):
    """Удалить разрешенный домен"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может управлять списком разрешенных доменов.")
        return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "Используйте: `удалить домен [домен]`\n\n"
            "Пример: `удалить домен youtube.com`",
            parse_mode="Markdown"
        )
        return
    
    domain = parts[1].lower().strip()
    domain = domain.replace('http://', '').replace('https://', '').replace('www.', '')
    
    db.execute(
        "DELETE FROM AllowedDomains WHERE main_chat_id = ? AND domain = ?",
        (main_chat_id, domain)
    )
    
    await message.reply(f"✅ Домен '{domain}' удален из списка разрешенных.")

async def list_allowed_domains(message: types.Message, bot):
    """Показать список разрешенных доменов"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может просматривать список разрешенных доменов.")
        return
    
    domains = db.execute(
        "SELECT domain FROM AllowedDomains WHERE main_chat_id = ? ORDER BY domain",
        (main_chat_id,), fetchall=True
    )
    
    if not domains:
        await message.reply("ℹ️ Список разрешенных доменов пуст.\n\n"
                           "⚠️ **Внимание:** Если список пуст, фильтр ссылок будет блокировать ВСЕ ссылки!")
        return
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    text = f"✅ **РАЗРЕШЕННЫЕ ДОМЕНЫ**\n"
    if current_chat_id != main_chat_id:
        text += f"Чат: {main_chat_name}\n"
    text += "\n"
    
    for i, (domain,) in enumerate(domains, 1):
        text += f"{i}. `{domain}`\n"
    
    text += f"\n**Всего доменов:** {len(domains)}"
    
    await message.reply(text, parse_mode="Markdown")

async def show_automod_logs(message: types.Message, bot):
    """Показать логи автомодерации"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    main_chat_id = current_chat_id
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await message.reply("❌ Только Админ Бота может просматривать логи автомодерации.")
        return
    
    logs = db.execute(
        "SELECT user_id, action_type, action_taken, created_at FROM AutomodLogs WHERE main_chat_id = ? ORDER BY created_at DESC LIMIT 20",
        (main_chat_id,), fetchall=True
    )
    
    if not logs:
        await message.reply("ℹ️ Логи автомодерации пусты.")
        return
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    text = f"📊 **ЛОГИ АВТОМОДЕРАЦИИ**\n"
    if current_chat_id != main_chat_id:
        text += f"Чат: {main_chat_name}\n"
    text += "\n"
    
    action_emojis = {
        'antispam_flood': '🌊',
        'antispam_repeat': '🔄',
        'antimat': '🤬',
        'antiraid': '🛡️',
        'antilink': '🔗'
    }
    
    action_emojis_taken = {
        'warn': '⚠️',
        'mute': '🔇',
        'ban': '🔨',
        'delete': '🗑️',
        'lockdown': '🔒'
    }
    
    for user_id_log, action_type, action_taken, created_at in logs:
        try:
            # Пытаемся получить информацию о пользователе
            member = await bot.get_chat_member(main_chat_id, user_id_log)
            user_name = member.user.first_name
        except:
            user_name = f"ID:{user_id_log}"
        
        action_emoji = action_emojis.get(action_type, '❓')
        taken_emoji = action_emojis_taken.get(action_taken, '❓')
        
        try:
            from datetime import datetime
            dt = datetime.strptime(created_at, '%Y-%m-%d %H:%M:%S')
            time_str = dt.strftime('%d.%m %H:%M')
        except:
            time_str = created_at
        
        text += f"{action_emoji} {taken_emoji} `{user_name}` - {time_str}\n"
    
    text += f"\n**Показано последних записей:** {len(logs)}"
    
    await message.reply(text, parse_mode="Markdown")