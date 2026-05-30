# --- СИСТЕМА НАСТРОЕК ---

import logging
import asyncio
from datetime import datetime
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BotBlocked
from database import db
from permissions import is_bot_admin, is_creator
from utils import get_moscow_time
from config import (
    WARN_LIMIT, DEFAULT_MUTE_DURATION_HOURS, DEFAULT_BAN_DURATION_DAYS, 
    DEFAULT_WARN_DURATION_DAYS, REPORT_TOKEN_LIFETIME
)

async def show_settings_menu(message: types.Message, bot):
    """Показать главное меню настроек"""
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("Эту команду можно использовать только в группах.")
        return

    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    admin_chat_data = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    if admin_chat_data:
        # Команда из админчата - показываем настройки здесь
        main_chat_id = admin_chat_data[0]
        
        # ПРОВЕРКА ПРАВ: только админ бота или создатель могут вызывать настройки
        if not await is_bot_admin(main_chat_id, user_id, bot):
            error_msg = await message.reply("❌ Только Админ Бота или Создатель чата может изменять настройки.")
            await asyncio.sleep(5)
            try:
                await error_msg.delete()
                await message.delete()
            except:
                pass
            return
        
        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            InlineKeyboardButton("⚙️ Основные настройки", callback_data=f"settings_main|{main_chat_id}"),
            InlineKeyboardButton("🤖 Настройки автомодерации", callback_data=f"settings_automod|{main_chat_id}"),
            InlineKeyboardButton("📊 Статистика и информация", callback_data=f"settings_info|{main_chat_id}")
        )
        
        await message.reply(
            f"⚙️ **ПАНЕЛЬ НАСТРОЕК**\n\n"
            f"Выберите категорию настроек:",
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
        return
    
    # Команда из основного чата - перенаправляем в админ-чат
    main_chat_id = current_chat_id
    
    # ПРОВЕРКА ПРАВ: только админ бота или создатель могут вызывать настройки
    if not await is_bot_admin(main_chat_id, user_id, bot):
        error_msg = await message.reply("❌ Только Админ Бота или Создатель чата может изменять настройки.")
        await asyncio.sleep(5)
        try:
            await error_msg.delete()
            await message.delete()
        except:
            pass
        return
    
    # Ищем админ-чат для этого основного чата
    admin_data = db.execute(
        "SELECT admin_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not admin_data or not admin_data[0]:
        error_msg = await message.reply("❌ У этого чата нет привязанного админ-чата.\n\nСначала привяжите админ-чат командой `привязать админчат`.", parse_mode="Markdown")
        await asyncio.sleep(5)
        try:
            await error_msg.delete()
            await message.delete()
        except:
            pass
        return
    
    admin_chat_id = admin_data[0]
    
    try:
        user = message.from_user
        user_mention = f"[{user.full_name}](tg://user?id={user.id})"
        
        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            InlineKeyboardButton("⚙️ Основные настройки", callback_data=f"settings_main|{main_chat_id}"),
            InlineKeyboardButton("🤖 Настройки автомодерации", callback_data=f"settings_automod|{main_chat_id}"),
            InlineKeyboardButton("📊 Статистика и информация", callback_data=f"settings_info|{main_chat_id}")
        )
        
        await bot.send_message(
            admin_chat_id,
            f"⚙️ **ПАНЕЛЬ НАСТРОЕК**\n"
            f"Запрошено пользователем: {user_mention}\n\n"
            f"Выберите категорию настроек:",
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
        
        notification = await bot.send_message(
            main_chat_id,
            "✅ Панель настроек отправлена в админ-чат."
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        await asyncio.sleep(5)
        try:
            await notification.delete()
        except Exception:
            pass
        
    except Exception as e:
        logging.error(f"Ошибка при отправке настроек в админчат: {e}")
        try:
            notification = await bot.send_message(
                main_chat_id,
                "❌ Не удалось отправить настройки в админ-чат. Возможно, бот не является участником админ-чата."
            )
            await asyncio.sleep(5)
            try:
                await notification.delete()
            except Exception:
                pass
        except:
            pass

async def show_main_settings(callback_query: types.CallbackQuery, main_chat_id: int, bot):
    """Показать основные настройки"""
    settings = db.execute(
        "SELECT warn_limit, mute_duration_hours, ban_duration_days, warn_duration_days FROM Chats WHERE main_chat_id = ?", 
        (main_chat_id,), fetchone=True
    )
    
    if not settings:
        db.execute("INSERT OR REPLACE INTO Chats (main_chat_id) VALUES (?)", (main_chat_id,))
        current_warn_limit = WARN_LIMIT
        current_mute_duration = DEFAULT_MUTE_DURATION_HOURS
        current_ban_duration = DEFAULT_BAN_DURATION_DAYS
        current_warn_duration = DEFAULT_WARN_DURATION_DAYS
    else:
        current_warn_limit = settings[0] if settings[0] is not None else WARN_LIMIT
        current_mute_duration = settings[1] if settings[1] is not None else DEFAULT_MUTE_DURATION_HOURS
        current_ban_duration = settings[2] if settings[2] is not None else DEFAULT_BAN_DURATION_DAYS
        current_warn_duration = settings[3] if settings[3] is not None else DEFAULT_WARN_DURATION_DAYS
    
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton(f"Лимит варнов (сейчас: {current_warn_limit})", callback_data=f"set_limit|{main_chat_id}"),
        InlineKeyboardButton(f"Мут по умолчанию (сейчас: {current_mute_duration} ч)", callback_data=f"set_mute_duration|{main_chat_id}"),
        InlineKeyboardButton(f"Бан по умолчанию (сейчас: {current_ban_duration} д)", callback_data=f"set_ban_duration|{main_chat_id}"),
        InlineKeyboardButton(f"Варн по умолчанию (сейчас: {current_warn_duration} д)", callback_data=f"set_warn_duration|{main_chat_id}")
    )
    keyboard.add(InlineKeyboardButton("◀️ Назад в меню", callback_data=f"settings_menu|{main_chat_id}"))
    
    text = (
        f"⚙️ **ОСНОВНЫЕ НАСТРОЙКИ**\n\n"
        f"**Лимит варнов:** {current_warn_limit} (после чего следует бан)\n"
        f"**Длительность мута по умолчанию:** {current_mute_duration} часов\n"
        f"**Длительность бана по умолчанию:** {current_ban_duration} дней\n"
        f"**Длительность варна по умолчанию:** {current_warn_duration} дней\n\n"
        f"Выберите, что вы хотите изменить:"
    )
    
    await callback_query.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")

async def show_automod_settings(callback_query: types.CallbackQuery, main_chat_id: int, bot):
    """Показать настройки автомодерации"""
    automod_settings = db.execute(
        "SELECT antispam_punishment, antispam_duration, profanity_punishment, profanity_duration, "
        "raid_punishment, raid_duration, links_punishment, links_duration FROM AutomodSettings WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not automod_settings:
        db.execute(
            "INSERT OR REPLACE INTO AutomodSettings (main_chat_id, antispam_punishment, antispam_duration, "
            "profanity_punishment, profanity_duration, raid_punishment, raid_duration, "
            "links_punishment, links_duration) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (main_chat_id, 'mute', 10, 'mute', 60, 'ban', 1440, 'mute', 60)
        )
        antispam_punishment, antispam_duration = 'mute', 10
        profanity_punishment, profanity_duration = 'mute', 60
        raid_punishment, raid_duration = 'ban', 1440
        links_punishment, links_duration = 'mute', 60
    else:
        (antispam_punishment, antispam_duration, profanity_punishment, profanity_duration,
         raid_punishment, raid_duration, links_punishment, links_duration) = automod_settings
    
    # Функция для форматирования времени
    def format_duration(punishment_type, duration):
        if punishment_type == 'ban':
            if duration >= 1440:
                return f"{duration // 1440} дн."
            else:
                return f"{duration // 60} ч."
        else:  # mute
            if duration >= 60:
                return f"{duration // 60} ч."
            else:
                return f"{duration} мин."
    
    # Кнопки для настройки автомодерации
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton(
            f"Антиспам: {antispam_punishment} {format_duration(antispam_punishment, antispam_duration)}", 
            callback_data=f"automod_settings_antispam|{main_chat_id}"
        ),
        InlineKeyboardButton(
            f"Мат-фильтр: {profanity_punishment} {format_duration(profanity_punishment, profanity_duration)}", 
            callback_data=f"automod_settings_profanity|{main_chat_id}"
        ),
        InlineKeyboardButton(
            f"Антирейд: {raid_punishment} {format_duration(raid_punishment, raid_duration)}", 
            callback_data=f"automod_settings_raid|{main_chat_id}"
        ),
        InlineKeyboardButton(
            f"Ссылки: {links_punishment} {format_duration(links_punishment, links_duration)}", 
            callback_data=f"automod_settings_links|{main_chat_id}"
        )
    )
    keyboard.add(InlineKeyboardButton("◀️ Назад в меню", callback_data=f"settings_menu|{main_chat_id}"))
    
    text = (
        f"🤖 **НАСТРОЙКИ АВТОМОДЕРАЦИИ**\n\n"
        f"Настройте наказания для различных нарушений:\n\n"
        f"🚫 **Антиспам:** {antispam_punishment} на {format_duration(antispam_punishment, antispam_duration)}\n"
        f"🤬 **Мат-фильтр:** {profanity_punishment} на {format_duration(profanity_punishment, profanity_duration)}\n"
        f"⚡ **Антирейд:** {raid_punishment} на {format_duration(raid_punishment, raid_duration)}\n"
        f"🔗 **Ссылки:** {links_punishment} на {format_duration(links_punishment, links_duration)}\n\n"
        f"Выберите, что хотите настроить:"
    )
    
    await callback_query.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")

async def show_automod_punishment_menu(callback_query: types.CallbackQuery, main_chat_id: int, automod_type: str, bot):
    """Показать меню выбора наказания для автомодерации"""
    type_names = {
        'antispam': 'Антиспам',
        'profanity': 'Мат-фильтр', 
        'raid': 'Антирейд',
        'links': 'Ссылки'
    }
    
    keyboard = InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        InlineKeyboardButton("🔇 Мут", callback_data=f"automod_set_punishment|{main_chat_id}|{automod_type}|mute"),
        InlineKeyboardButton("🔨 Бан", callback_data=f"automod_set_punishment|{main_chat_id}|{automod_type}|ban")
    )
    keyboard.add(InlineKeyboardButton("◀️ Назад", callback_data=f"settings_automod|{main_chat_id}"))
    
    text = (
        f"🤖 **НАСТРОЙКА: {type_names.get(automod_type, automod_type.upper())}**\n\n"
        f"Выберите тип наказания:"
    )
    
    await callback_query.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")

async def show_info_settings(callback_query: types.CallbackQuery, main_chat_id: int, bot):
    """Показать информацию и статистику"""
    try:
        chat_info = await bot.get_chat(main_chat_id)
        chat_name = chat_info.title
        chat_members_count = await bot.get_chat_members_count(main_chat_id)
    except:
        chat_name = f"ID: {main_chat_id}"
        chat_members_count = "Неизвестно"
    
    stats = db.execute(
        "SELECT COUNT(*) FROM Users WHERE chat_id = ? AND warns > 0",
        (main_chat_id,), fetchone=True
    )
    warns_count = stats[0] if stats else 0
    
    stats = db.execute(
        "SELECT COUNT(*) FROM Users WHERE chat_id = ? AND mute_until IS NOT NULL",
        (main_chat_id,), fetchone=True
    )
    mutes_count = stats[0] if stats else 0
    
    stats = db.execute(
        "SELECT COUNT(*) FROM Users WHERE chat_id = ? AND ban_until IS NOT NULL",
        (main_chat_id,), fetchone=True
    )
    bans_count = stats[0] if stats else 0
    
    chat_settings = db.execute(
        "SELECT report_chat_id, admin_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    report_chat_name = "Не привязан"
    admin_chat_name = "Не привязан"
    
    if chat_settings:
        if chat_settings[0]:
            try:
                report_chat_info = await bot.get_chat(chat_settings[0])
                report_chat_name = report_chat_info.title
            except:
                report_chat_name = f"ID: {chat_settings[0]}"
        
        if chat_settings[1]:
            try:
                admin_chat_info = await bot.get_chat(chat_settings[1])
                admin_chat_name = admin_chat_info.title
            except:
                admin_chat_name = f"ID: {chat_settings[1]}"
    
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(InlineKeyboardButton("◀️ Назад в меню", callback_data=f"settings_menu|{main_chat_id}"))
    
    text = (
        f"📊 **ИНФОРМАЦИЯ И СТАТИСТИКА**\n\n"
        f"**Основной чат:** {chat_name}\n"
        f"**Участников:** {chat_members_count}\n\n"
        f"**Привязанные чаты:**\n"
        f"• Репорт-чат: {report_chat_name}\n"
        f"• Админ-чат: {admin_chat_name}\n\n"
        f"**Статистика наказаний:**\n"
        f"• Активных варнов: {warns_count}\n"
        f"• Активных мутов: {mutes_count}\n"
        f"• Активных банов: {bans_count}\n\n"
        f"**Время:** {get_moscow_time().strftime('%d.%m.%Y %H:%M')} (МСК)"
    )
    
    await callback_query.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")

async def handle_settings_callback(callback_query: types.CallbackQuery, bot):
    """Обработчик колбэков настроек"""
    logging.info(f"DEBUG SETTINGS: Получен колбэк: {callback_query.data}")
    
    data_parts = callback_query.data.split('|')
    action = data_parts[0]
    main_chat_id = int(data_parts[1])
    
    logging.info(f"DEBUG SETTINGS: action={action}, main_chat_id={main_chat_id}")
    
    if not await is_bot_admin(main_chat_id, callback_query.from_user.id, bot):
        await callback_query.answer("❌ У вас нет прав Админа Бота для изменения настроек.")
        return
    
    if action == "settings_menu":
        keyboard = InlineKeyboardMarkup(row_width=1)
        keyboard.add(
            InlineKeyboardButton("⚙️ Основные настройки", callback_data=f"settings_main|{main_chat_id}"),
            InlineKeyboardButton("🤖 Настройки автомодерации", callback_data=f"settings_automod|{main_chat_id}"),
            InlineKeyboardButton("📊 Статистика и информация", callback_data=f"settings_info|{main_chat_id}")
        )
        
        await callback_query.message.edit_text(
            f"⚙️ **ПАНЕЛЬ НАСТРОЕК**\n\n"
            f"Выберите категорию настроек:",
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
    
    elif action == "settings_main":
        await show_main_settings(callback_query, main_chat_id, bot)
    
    elif action == "settings_automod":
        await show_automod_settings(callback_query, main_chat_id, bot)
    
    elif action == "settings_info":
        await show_info_settings(callback_query, main_chat_id, bot)
    
    elif action.startswith("automod_settings_"):
        automod_type = action.split('_')[2]  # antispam, profanity, raid, links
        await show_automod_punishment_menu(callback_query, main_chat_id, automod_type, bot)
    
    elif action == "automod_set_punishment":
        # automod_set_punishment|main_chat_id|automod_type|punishment_type
        automod_type = data_parts[2]
        punishment_type = data_parts[3]
        
        db.execute(
            "INSERT OR REPLACE INTO Staff (user_id, chat_id, role) VALUES (?, ?, ?)",
            (callback_query.from_user.id, main_chat_id, f'awaiting_automod_{automod_type}_{punishment_type}')
        )
        
        type_names = {
            'antispam': 'Антиспам',
            'profanity': 'Мат-фильтр',
            'raid': 'Антирейд', 
            'links': 'Ссылки'
        }
        
        punishment_names = {
            'mute': 'мут',
            'ban': 'бан'
        }
        
        time_format = "минут" if punishment_type == 'mute' else "минут (для банов: 1440 = 1 день)"
        
        await bot.send_message(
            callback_query.from_user.id,
            f"⏳ **Настройка автомодерации**\n\n"
            f"**Функция:** {type_names.get(automod_type, automod_type)}\n"
            f"**Наказание:** {punishment_names.get(punishment_type, punishment_type)}\n\n"
            f"Введите длительность в {time_format}:\n"
            f"Примеры: 10, 60, 1440\n\n"
            f"Ответьте на это сообщение с числом.",
            reply_markup=types.ForceReply(selective=True),
            parse_mode="Markdown"
        )
        
        await callback_query.answer("Настройка отправлена в ЛС...")
    
    elif action.startswith(('set_limit', 'set_mute_duration', 'set_ban_duration', 'set_warn_duration')):
        # Обработка основных настроек (из старого кода)
        await callback_query.answer("Перехожу к настройке в ЛС...")

        if action == 'set_limit':
            setting_key = 'limit'
        elif action == 'set_mute_duration':
            setting_key = 'mute'
        elif action == 'set_ban_duration':
            setting_key = 'ban'
        elif action == 'set_warn_duration':
            setting_key = 'warn'
        else:
            return
            
        db.execute(
            "INSERT OR REPLACE INTO Staff (user_id, chat_id, role) VALUES (?, ?, ?)",
            (callback_query.from_user.id, main_chat_id, f'awaiting_{setting_key}')
        )
        
        if setting_key == 'limit':
            prompt = "Введите новое числовое значение для лимита варнов."
        elif setting_key == 'mute':
            prompt = "Введите новое числовое значение (в часах) для стандартной длительности мута."
        elif setting_key == 'ban':
            prompt = "Введите новое числовое значение (в днях) для стандартной длительности бана."
        elif setting_key == 'warn':
            prompt = "Введите новое числовое значение (в днях) для стандартной длительности варна."
        else:
            return
            
        await bot.send_message(
            callback_query.from_user.id,
            f"⏳ Настройка чата: `{main_chat_id}`\n\n{prompt}\n\nВажно: Отправьте число и ответьте на это сообщение.",
            reply_markup=types.ForceReply(selective=True),
            parse_mode="Markdown"
        )
    
    await callback_query.answer()

async def process_settings_input(message: types.Message, bot):
    """Обработка ввода настроек в ЛС"""
    user_id = message.from_user.id
    
    role_data = db.execute(
        "SELECT chat_id, role FROM Staff WHERE user_id = ? AND (role LIKE 'awaiting_%' OR role LIKE 'awaiting_automod_%')",
        (user_id,), fetchone=True
    )
    
    if not role_data:
        return False
    
    main_chat_id, role = role_data
    
    try:
        if role.startswith('awaiting_automod_'):
            parts = role.split('_')
            automod_type = parts[2]  # antispam, profanity, raid, links
            punishment_type = parts[3]  # mute, ban
            
            duration = int(message.text.strip())
            
            if duration < 1:
                await message.reply("❌ Длительность должна быть больше 0.")
                return True
            
            column_punishment = f"{automod_type}_punishment"
            column_duration = f"{automod_type}_duration"
            
            db.execute(
                "INSERT OR IGNORE INTO AutomodSettings (main_chat_id) VALUES (?)",
                (main_chat_id,)
            )
            
            db.execute(
                f"UPDATE AutomodSettings SET {column_punishment} = ?, {column_duration} = ? WHERE main_chat_id = ?",
                (punishment_type, duration, main_chat_id)
            )
            
            db.execute("DELETE FROM Staff WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id))
            
            type_names = {
                'antispam': 'Антиспам',
                'profanity': 'Мат-фильтр',
                'raid': 'Антирейд',
                'links': 'Ссылки'
            }
            
            punishment_names = {
                'mute': 'мут',
                'ban': 'бан'
            }
            
            await message.reply(
                f"✅ **Настройка автомодерации сохранена!**\n\n"
                f"**Функция:** {type_names.get(automod_type, automod_type)}\n"
                f"**Наказание:** {punishment_names.get(punishment_type, punishment_type)} на {duration} мин.\n\n"
                f"Настройка применится к новым нарушениям.",
                parse_mode="Markdown"
            )
            
        else:
            setting_key = role.split('_')[1]  # limit, mute, ban, warn
            
            new_value = int(message.text.strip())
            
            if new_value < 0:
                await message.reply("❌ Значение не может быть отрицательным.")
                return True
            
            if setting_key == 'limit' and new_value < 1:
                await message.reply("❌ Лимит варнов должен быть не менее 1.")
                return True

            column_map = {
                'limit': 'warn_limit',
                'mute': 'mute_duration_hours',
                'ban': 'ban_duration_days',
                'warn': 'warn_duration_days',
            }
            column_name = column_map.get(setting_key)
            if not column_name:
                return True
            
            existing_record = db.execute(
                "SELECT main_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            
            if existing_record:
                db.execute(
                    f"UPDATE Chats SET {column_name} = ? WHERE main_chat_id = ?",
                    (new_value, main_chat_id)
                )
            else:
                db.execute(
                    f"INSERT INTO Chats (main_chat_id, {column_name}) VALUES (?, ?)",
                    (main_chat_id, new_value)
                )
            
            db.execute("DELETE FROM Staff WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id))
            
            await message.reply(
                f"✅ **Настройка сохранена!**\n\n"
                f"{column_name.replace('_', ' ').title()} в чате `{main_chat_id}` установлено на {new_value}.",
                parse_mode="Markdown"
            )
        
        return True
        
    except ValueError:
        await message.reply("❌ Введено не число. Пожалуйста, отправьте целое число.")
        return True
    except Exception as e:
        logging.error(f"Ошибка при сохранении настройки: {e}")
        await message.reply("❌ Произошла ошибка при сохранении настройки.")
        return True