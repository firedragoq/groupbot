# --- АВТОМОДЕРАЦИЯ ---

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from collections import defaultdict
import pytz
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BadRequest
from database import db
from permissions import is_bot_admin
from handlers.logging_system import log_action, auto_delete_message, send_temp_message
from utils import get_moscow_time
from config import (
    AUTOMOD_SPAM_MESSAGES, AUTOMOD_SPAM_TIME, AUTOMOD_FLOOD_MESSAGES,
    AUTOMOD_RAID_USERS, AUTOMOD_RAID_TIME, AUTOMOD_QUARANTINE_TIME
)

# Временные хранилища для отслеживания активности
user_messages = defaultdict(list)  # {user_id: [(timestamp, message_text, message_id), ...]}
chat_joins = defaultdict(list)     # {chat_id: [timestamp, ...]}

async def get_automod_settings(chat_id: int) -> dict:
    """Получить настройки автомодерации для чата"""
    settings = db.execute(
        "SELECT antispam_enabled, antimat_enabled, antiraid_enabled, antilink_enabled, captcha_enabled, quarantine_enabled FROM AutomodSettings WHERE main_chat_id = ?",
        (chat_id,), fetchone=True
    )
    
    if not settings:
        db.execute(
            "INSERT INTO AutomodSettings (main_chat_id) VALUES (?)",
            (chat_id,)
        )
        return {
            'antispam_enabled': False,
            'antimat_enabled': False,
            'antiraid_enabled': False,
            'antilink_enabled': False,
            'captcha_enabled': False,
            'quarantine_enabled': False
        }
    
    return {
        'antispam_enabled': bool(settings[0]),
        'antimat_enabled': bool(settings[1]),
        'antiraid_enabled': bool(settings[2]),
        'antilink_enabled': bool(settings[3]),
        'captcha_enabled': bool(settings[4]),
        'quarantine_enabled': bool(settings[5])
    }

async def check_antispam(message: types.Message, bot) -> bool:
    """Проверка на спам/флуд"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    current_time = time.time()
    message_text = message.text or message.caption or ""
    message_id = message.message_id
    
    user_messages[user_id].append((current_time, message_text, message_id))
    
    # Удаляем старые сообщения (старше AUTOMOD_SPAM_TIME секунд)
    user_messages[user_id] = [
        (timestamp, text, msg_id) for timestamp, text, msg_id in user_messages[user_id]
        if current_time - timestamp <= AUTOMOD_SPAM_TIME
    ]
    
    # Проверка на флуд (много сообщений подряд)
    if len(user_messages[user_id]) >= AUTOMOD_SPAM_MESSAGES:
        await log_action(
            chat_id, 'moderation', 'mute',
            moderator_id=None,
            target_user_id=user_id,
            reason="Автомодерация: флуд",
            additional_data={'duration': '10 минут'}
        )
        try:
            await bot.restrict_chat_member(
                chat_id, user_id,
                permissions=types.ChatPermissions(can_send_messages=False),
                until_date=get_moscow_time() + timedelta(minutes=10)
            )
            
            messages_to_delete = [msg_id for _, _, msg_id in user_messages[user_id]]
            for msg_id in messages_to_delete:
                try:
                    await bot.delete_message(chat_id, msg_id)
                    await log_action(
                        chat_id, 'message', 'delete',
                        moderator_id=None,
                        target_user_id=user_id,
                        target_message_id=msg_id,
                        reason="Автомодерация: флуд"
                    )
                except BadRequest:
                    pass  # Сообщение уже удалено или недоступно
            
            # Очищаем историю сообщений пользователя
            user_messages[user_id].clear()
            
            warning_msg = await bot.send_message(
                chat_id,
                f"🤖 Пользователь [{message.from_user.full_name}](tg://user?id={user_id}) замучен на 10 минут за флуд. Удалено {len(messages_to_delete)} сообщений.",
                parse_mode="Markdown"
            )
            
            await asyncio.sleep(5)
            try:
                await warning_msg.delete()
            except:
                pass
                
            return True
        except BadRequest:
            pass
    
    recent_messages = [(text, msg_id) for _, text, msg_id in user_messages[user_id]]
    if len(recent_messages) >= AUTOMOD_FLOOD_MESSAGES:
        # Ищем все сообщения с таким же текстом
        duplicate_messages = [msg_id for text, msg_id in recent_messages if text == message_text]
        
        if len(duplicate_messages) >= AUTOMOD_FLOOD_MESSAGES:
            await log_action(
                chat_id, 'moderation', 'warn',
                moderator_id=None,
                target_user_id=user_id,
                reason="Автомодерация: повторяющиеся сообщения",
                additional_data={'automod_type': 'antispam_repeat', 'duplicates_count': len(duplicate_messages)}
            )
            
            try:
                deleted_count = 0
                for msg_id in duplicate_messages:
                    try:
                        await bot.delete_message(chat_id, msg_id)
                        deleted_count += 1
                        
                        await log_action(
                            chat_id, 'message', 'delete',
                            moderator_id=None,
                            target_user_id=user_id,
                            target_message_id=msg_id,
                            old_content=message_text,
                            reason="Автомодерация: повторяющиеся сообщения"
                        )
                    except BadRequest:
                        pass  # Сообщение уже удалено или недоступно
                
                user_messages[user_id] = [
                    (timestamp, text, msg_id) for timestamp, text, msg_id in user_messages[user_id]
                    if msg_id not in duplicate_messages
                ]
                
                warning_msg = await bot.send_message(
                    chat_id,
                    f"🤖 [{message.from_user.full_name}](tg://user?id={user_id}), не повторяйте одинаковые сообщения! Удалено {deleted_count} дубликатов.",
                    parse_mode="Markdown"
                )
                
                await asyncio.sleep(5)
                try:
                    await warning_msg.delete()
                except:
                    pass
                    
                return True
            except BadRequest:
                pass
    
    return False

async def check_antimat(message: types.Message, bot) -> bool:
    """Проверка на мат"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    message_text = (message.text or message.caption or "").lower()
    
    if not message_text:
        return False
    
    banned_words = db.execute(
        "SELECT word, action FROM BannedWords WHERE main_chat_id = ?",
        (chat_id,), fetchall=True
    )
    
    for word_data in banned_words:
        banned_word, action = word_data
        if banned_word.lower() in message_text:
            await log_action(
                chat_id, 'moderation', action,
                moderator_id=None,
                target_user_id=user_id,
                reason=f"Автомодерация: нецензурная лексика ({banned_word})",
                additional_data={'automod_type': 'antimat', 'banned_word': banned_word}
            )
            
            try:
                await message.delete()
                
                await log_action(
                    chat_id, 'message', 'delete',
                    moderator_id=None,
                    target_user_id=user_id,
                    target_message_id=message.message_id,
                    old_content=message_text,
                    reason=f"Автомодерация: нецензурная лексика ({banned_word})"
                )
                
                if action == 'warn':
                    warning_msg = await bot.send_message(
                        chat_id,
                        f"🤖 [{message.from_user.full_name}](tg://user?id={user_id}), следите за языком!",
                        parse_mode="Markdown"
                    )
                elif action == 'mute':
                    await bot.restrict_chat_member(
                        chat_id, user_id,
                        permissions=types.ChatPermissions(can_send_messages=False),
                        until_date=get_moscow_time() + timedelta(hours=1)
                    )
                    warning_msg = await bot.send_message(
                        chat_id,
                        f"🤖 Пользователь [{message.from_user.full_name}](tg://user?id={user_id}) замучен на 1 час за нецензурную лексику.",
                        parse_mode="Markdown"
                    )
                elif action == 'ban':
                    await bot.kick_chat_member(
                        chat_id, user_id,
                        until_date=get_moscow_time() + timedelta(days=1)
                    )
                    warning_msg = await bot.send_message(
                        chat_id,
                        f"🤖 Пользователь [{message.from_user.full_name}](tg://user?id={user_id}) забанен на 1 день за нецензурную лексику.",
                        parse_mode="Markdown"
                    )
                
                await asyncio.sleep(5)
                try:
                    await warning_msg.delete()
                except:
                    pass
                    
                return True
            except BadRequest:
                pass
    
    return False

async def check_antilink(message: types.Message, bot) -> bool:
    """Проверка на подозрительные ссылки"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    message_text = message.text or message.caption or ""
    
    url_pattern = r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+'
    urls = re.findall(url_pattern, message_text)
    
    if not urls:
        return False
    
    allowed_domains = db.execute(
        "SELECT domain FROM AllowedDomains WHERE main_chat_id = ?",
        (chat_id,), fetchall=True
    )
    allowed_domains = [domain[0] for domain in allowed_domains]
    
    for url in urls:
        # Извлекаем домен из URL
        domain_match = re.search(r'://([^/]+)', url)
        if domain_match:
            domain = domain_match.group(1).lower()
            
            if not any(allowed_domain in domain for allowed_domain in allowed_domains):
                await log_action(
                    chat_id, 'message', 'delete',
                    moderator_id=None,
                    target_user_id=user_id,
                    target_message_id=message.message_id,
                    old_content=message_text,
                    reason="Автомодерация: запрещенная ссылка"
                )
                
                try:
                    await message.delete()
                    
                    warning_msg = await bot.send_message(
                        chat_id,
                        f"🤖 [{message.from_user.full_name}](tg://user?id={user_id}), ссылки запрещены!",
                        parse_mode="Markdown"
                    )
                    
                    await asyncio.sleep(5)
                    try:
                        await warning_msg.delete()
                    except:
                        pass
                        
                    return True
                except BadRequest:
                    pass
    
    return False
async def check_antiraid(chat_id: int, bot) -> bool:
    """Проверка на рейд"""
    current_time = time.time()
    
    chat_joins[chat_id] = [
        timestamp for timestamp in chat_joins[chat_id]
        if current_time - timestamp <= AUTOMOD_RAID_TIME
    ]
    
    if len(chat_joins[chat_id]) >= AUTOMOD_RAID_USERS:
        await log_action(
            chat_id, 'moderation', 'lockdown',
            moderator_id=None,
            reason="Автомодерация: обнаружен рейд",
            additional_data={'automod_type': 'antiraid', 'joins_count': len(chat_joins[chat_id])}
        )
        
        try:
            # Включаем ограничения для новых участников
            await bot.set_chat_permissions(
                chat_id,
                permissions=types.ChatPermissions(
                    can_send_messages=False,
                    can_send_media_messages=False,
                    can_send_other_messages=False,
                    can_add_web_page_previews=False
                )
            )
            
            warning_msg = await bot.send_message(
                chat_id,
                "🚨 **АНТИРЕЙД АКТИВИРОВАН**\n\nОбнаружен массовый вход пользователей. Чат временно заблокирован.\nАдминистраторы могут отключить блокировку командой `разблокировать чат`.",
                parse_mode="Markdown"
            )
            
            return True
        except BadRequest:
            pass
    
    return False

async def handle_new_member(message: types.Message, bot):
    """Обработка нового участника"""
    chat_id = message.chat.id
    settings = await get_automod_settings(chat_id)
    
    # Записываем время входа для антирейд системы
    if settings['antiraid_enabled']:
        chat_joins[chat_id].append(time.time())
        await check_antiraid(chat_id, bot)
    
    # Карантин для новых пользователей
    if settings['quarantine_enabled']:
        for new_member in message.new_chat_members:
            if not new_member.is_bot:
                try:
                    # Ограничиваем права нового пользователя
                    await bot.restrict_chat_member(
                        chat_id, new_member.id,
                        permissions=types.ChatPermissions(can_send_messages=False),
                        until_date=get_moscow_time() + timedelta(seconds=AUTOMOD_QUARANTINE_TIME)
                    )
                    
                    quarantine_until = (get_moscow_time() + timedelta(seconds=AUTOMOD_QUARANTINE_TIME)).strftime('%Y-%m-%d %H:%M:%S')
                    db.execute(
                        "INSERT OR REPLACE INTO Quarantine (user_id, chat_id, quarantine_until) VALUES (?, ?, ?)",
                        (new_member.id, chat_id, quarantine_until)
                    )
                    
                    welcome_msg = await bot.send_message(
                        chat_id,
                        f"👋 Добро пожаловать, [{new_member.full_name}](tg://user?id={new_member.id})!\n\n"
                        f"🔒 Вы находитесь на карантине {AUTOMOD_QUARANTINE_TIME // 60} минут. После этого сможете писать сообщения.",
                        parse_mode="Markdown"
                    )
                    
                    await asyncio.sleep(30)
                    try:
                        await welcome_msg.delete()
                    except:
                        pass
                        
                except BadRequest:
                    pass
    
    # Капча для новых пользователей
    if settings['captcha_enabled']:
        for new_member in message.new_chat_members:
            if not new_member.is_bot:
                await send_captcha(chat_id, new_member.id, bot)

async def send_captcha(chat_id: int, user_id: int, bot):
    """Отправка капчи новому пользователю"""
    import random
    
    # Генерируем простую математическую капчу
    num1 = random.randint(1, 10)
    num2 = random.randint(1, 10)
    correct_answer = num1 + num2
    
    keyboard = InlineKeyboardMarkup(row_width=3)
    
    # Создаем варианты ответов (правильный + 2 неправильных)
    answers = [correct_answer]
    while len(answers) < 3:
        wrong_answer = random.randint(2, 20)
        if wrong_answer not in answers:
            answers.append(wrong_answer)
    
    random.shuffle(answers)
    
    buttons = []
    for answer in answers:
        buttons.append(InlineKeyboardButton(
            str(answer), 
            callback_data=f"captcha|{user_id}|{answer}|{correct_answer}"
        ))
    
    keyboard.add(*buttons)
    
    try:
        # Ограничиваем пользователя до прохождения капчи
        await bot.restrict_chat_member(
            chat_id, user_id,
            permissions=types.ChatPermissions(can_send_messages=False)
        )
        
        captcha_msg = await bot.send_message(
            chat_id,
            f"🤖 **ПРОВЕРКА НА БОТА**\n\n"
            f"[Пользователь](tg://user?id={user_id}), решите пример:\n"
            f"**{num1} + {num2} = ?**\n\n"
            f"У вас есть 2 минуты на ответ.",
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
        
        await asyncio.sleep(120)
        try:
            await captcha_msg.delete()
            # Кикаем пользователя, если не прошел капчу
            await bot.kick_chat_member(chat_id, user_id)
            await bot.unban_chat_member(chat_id, user_id)
        except:
            pass
            
    except BadRequest:
        pass

async def process_message_automod(message: types.Message, bot):
    """Основная функция обработки сообщений автомодерацией"""
    chat_id = message.chat.id
    user_id = message.from_user.id
    
    logging.info(f"DEBUG: Автомодерация для сообщения от {user_id} в чате {chat_id}")
    
    settings = await get_automod_settings(chat_id)
    logging.info(f"DEBUG: Настройки автомодерации: {settings}")
    
    from permissions import is_moderator_or_admin
    is_mod = await is_moderator_or_admin(chat_id, user_id, bot)
    logging.info(f"DEBUG: Пользователь {user_id} является модератором: {is_mod}")
    
    if is_mod:
        logging.info(f"DEBUG: Пропускаем модератора {user_id}")
        return
    
    if settings['quarantine_enabled']:
        quarantine_data = db.execute(
            "SELECT quarantine_until FROM Quarantine WHERE user_id = ? AND chat_id = ?",
            (message.from_user.id, chat_id), fetchone=True
        )
        
        if quarantine_data:
            quarantine_until = datetime.strptime(quarantine_data[0], '%Y-%m-%d %H:%M:%S')
            if get_moscow_time().replace(tzinfo=None) < quarantine_until:
                try:
                    await message.delete()
                    return
                except BadRequest:
                    pass
            else:
                # Карантин истек, удаляем запись
                db.execute(
                    "DELETE FROM Quarantine WHERE user_id = ? AND chat_id = ?",
                    (message.from_user.id, chat_id)
                )
    
    logging.info(f"DEBUG: Начинаем проверки автомодерации")
    
    if settings['antispam_enabled']:
        logging.info(f"DEBUG: Проверяем антиспам")
        if await check_antispam(message, bot):
            logging.info(f"DEBUG: Антиспам сработал")
            return
    
    if settings['antimat_enabled']:
        logging.info(f"DEBUG: Проверяем антимат")
        if await check_antimat(message, bot):
            logging.info(f"DEBUG: Антимат сработал")
            return
    
    if settings['antilink_enabled']:
        logging.info(f"DEBUG: Проверяем антилинк")
        if await check_antilink(message, bot):
            logging.info(f"DEBUG: Антилинк сработал")
            return
    
    logging.info(f"DEBUG: Автомодерация завершена, никаких действий не предпринято")

async def show_automod_settings(message: types.Message, bot):
    """Показать настройки автомодерации"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    if message.chat.type in ['group', 'supergroup']:
        asyncio.create_task(auto_delete_message(message, 2))
    
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    if not admin_chat_check:
        await send_temp_message(
            current_chat_id,
            "❌ Команда `автомодерация` работает только в админ-чате.\n\n"
            "Сначала привяжите админ-чат командой `привязать админчат`.",
            bot,
            delay=8,
            parse_mode="Markdown"
        )
        return
    
    main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await send_temp_message(
            current_chat_id,
            "❌ Только Админ Бота может управлять автомодерацией.",
            bot
        )
        return
    
    await show_automod_panel(current_chat_id, main_chat_id, None, bot)

async def show_automod_panel(chat_id: int, main_chat_id: int, user_mention: str, bot, message_to_edit=None):
    """Отправить панель управления автомодерацией"""
    settings = await get_automod_settings(main_chat_id)
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    keyboard = InlineKeyboardMarkup(row_width=1)
    
    # Кнопки включения/выключения функций
    antispam_text = "✅ Антиспам" if settings['antispam_enabled'] else "❌ Антиспам"
    antimat_text = "✅ Фильтр матов" if settings['antimat_enabled'] else "❌ Фильтр матов"
    antiraid_text = "✅ Антирейд" if settings['antiraid_enabled'] else "❌ Антирейд"
    antilink_text = "✅ Фильтр ссылок" if settings['antilink_enabled'] else "❌ Фильтр ссылок"
    captcha_text = "✅ Капча" if settings['captcha_enabled'] else "❌ Капча"
    quarantine_text = "✅ Карантин" if settings['quarantine_enabled'] else "❌ Карантин"
    
    keyboard.add(
        InlineKeyboardButton(antispam_text, callback_data=f"automod_toggle|{main_chat_id}|antispam"),
        InlineKeyboardButton(antimat_text, callback_data=f"automod_toggle|{main_chat_id}|antimat"),
        InlineKeyboardButton(antiraid_text, callback_data=f"automod_toggle|{main_chat_id}|antiraid"),
        InlineKeyboardButton(antilink_text, callback_data=f"automod_toggle|{main_chat_id}|antilink"),
        InlineKeyboardButton(captcha_text, callback_data=f"automod_toggle|{main_chat_id}|captcha"),
        InlineKeyboardButton(quarantine_text, callback_data=f"automod_toggle|{main_chat_id}|quarantine")
    )
    
    keyboard.add(
        InlineKeyboardButton("⚙️ Настроить слова", callback_data=f"automod_words|{main_chat_id}"),
        InlineKeyboardButton("🔗 Настроить домены", callback_data=f"automod_domains|{main_chat_id}")
    )
    keyboard.add(
        InlineKeyboardButton("📊 Статистика", callback_data=f"automod_stats|{main_chat_id}"),
        InlineKeyboardButton("🔄 Обновить", callback_data=f"automod_refresh|{main_chat_id}")
    )
    
    panel_text = f"🤖 **ПАНЕЛЬ АВТОМОДЕРАЦИИ**\n"
    if user_mention:
        panel_text += f"Запрошено: {user_mention}\n"
    panel_text += f"Чат: **{main_chat_name}**\n\n"
    
    panel_text += "**Текущие настройки:**\n"
    panel_text += f"• Антиспам: {'🟢 Включен' if settings['antispam_enabled'] else '🔴 Выключен'}\n"
    panel_text += f"• Фильтр матов: {'🟢 Включен' if settings['antimat_enabled'] else '🔴 Выключен'}\n"
    panel_text += f"• Антирейд: {'🟢 Включен' if settings['antiraid_enabled'] else '🔴 Выключен'}\n"
    panel_text += f"• Фильтр ссылок: {'🟢 Включен' if settings['antilink_enabled'] else '🔴 Выключен'}\n"
    panel_text += f"• Капча: {'🟢 Включена' if settings['captcha_enabled'] else '🔴 Выключена'}\n"
    panel_text += f"• Карантин: {'🟢 Включен' if settings['quarantine_enabled'] else '🔴 Выключен'}\n\n"
    
    panel_text += "**Описание функций:**\n"
    panel_text += "🚫 **Антиспам** - защита от флуда и повторяющихся сообщений\n"
    panel_text += "🤬 **Фильтр матов** - автоматическое удаление нецензурной лексики\n"
    panel_text += "🛡️ **Антирейд** - защита от массового входа пользователей\n"
    panel_text += "🔗 **Фильтр ссылок** - блокировка ссылок по белому списку\n"
    panel_text += "🤖 **Капча** - проверка новых пользователей на ботов\n"
    panel_text += "⏳ **Карантин** - ограничение прав для новых пользователей\n\n"
    
    panel_text += "Нажмите на кнопки для управления функциями."
    
    if message_to_edit:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_to_edit.message_id,
                text=panel_text,
                reply_markup=keyboard,
                parse_mode="Markdown"
            )
        except Exception as e:
            # Если сообщение не изменилось или другая ошибка - игнорируем
            logging.debug(f"Не удалось отредактировать сообщение: {e}")
    else:
        await bot.send_message(
            chat_id,
            panel_text,
            reply_markup=keyboard,
            parse_mode="Markdown"
        )

async def handle_automod_callback(callback_query: types.CallbackQuery, bot):
    """Обработка нажатий кнопок автомодерации"""
    data_parts = callback_query.data.split('|')
    action = data_parts[0]
    main_chat_id = int(data_parts[1])
    
    if not await is_bot_admin(main_chat_id, callback_query.from_user.id, bot):
        await callback_query.answer("❌ У вас нет прав для управления автомодерацией.")
        return
    
    if action == "automod_toggle":
        setting_name = data_parts[2]
        
        logging.info(f"DEBUG: Переключаем {setting_name} для основного чата {main_chat_id}")
        
        settings = await get_automod_settings(main_chat_id)
        logging.info(f"DEBUG: Текущие настройки: {settings}")
        
        new_value = not settings[f'{setting_name}_enabled']
        logging.info(f"DEBUG: Новое значение {setting_name}: {new_value}")
        
        db.execute(
            f"UPDATE AutomodSettings SET {setting_name}_enabled = ? WHERE main_chat_id = ?",
            (int(new_value), main_chat_id)
        )
        
        logging.info(f"DEBUG: Обновили настройку в базе для чата {main_chat_id}")
        
        status = "включен" if new_value else "выключен"
        setting_names = {
            'antispam': 'Антиспам',
            'antimat': 'Фильтр матов',
            'antiraid': 'Антирейд',
            'antilink': 'Фильтр ссылок',
            'captcha': 'Капча',
            'quarantine': 'Карантин'
        }
        
        await callback_query.answer(f"{setting_names[setting_name]} {status}")
        
        # Обновляем панель (редактируем текущее сообщение)
        await show_automod_panel(callback_query.message.chat.id, main_chat_id, None, bot, callback_query.message)
    
    elif action == "automod_stats":
        stats = db.execute(
            "SELECT COUNT(*) FROM AutomodLogs WHERE main_chat_id = ?",
            (main_chat_id,), fetchone=True
        )[0]
        
        today_stats = db.execute(
            "SELECT COUNT(*) FROM AutomodLogs WHERE main_chat_id = ? AND DATE(created_at) = DATE('now')",
            (main_chat_id,), fetchone=True
        )[0]
        
        await callback_query.answer(f"📊 Всего действий: {stats} | Сегодня: {today_stats}", show_alert=True)
    
    elif action == "automod_refresh":
        # Обновляем панель (редактируем текущее сообщение)
        await show_automod_panel(callback_query.message.chat.id, main_chat_id, None, bot, callback_query.message)
        await callback_query.answer("🔄 Панель обновлена")
    
    elif action == "automod_words":
        # Показываем управление запрещенными словами
        await show_banned_words_panel(callback_query.message.chat.id, main_chat_id, bot, callback_query.message)
        await callback_query.answer()
    
    elif action == "automod_domains":
        # Показываем управление разрешенными доменами
        await show_allowed_domains_panel(callback_query.message.chat.id, main_chat_id, bot, callback_query.message)
        await callback_query.answer()

async def show_banned_words_panel(chat_id: int, main_chat_id: int, bot, message_to_edit=None):
    """Показать панель управления запрещенными словами"""
    banned_words = db.execute(
        "SELECT word, action FROM BannedWords WHERE main_chat_id = ? ORDER BY word",
        (main_chat_id,), fetchall=True
    )
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton("🔙 Назад к автомодерации", callback_data=f"automod_refresh|{main_chat_id}")
    )
    
    panel_text = f"⚙️ **УПРАВЛЕНИЕ ЗАПРЕЩЕННЫМИ СЛОВАМИ**\n\n"
    panel_text += f"📊 **Чат:** {main_chat_name}\n\n"
    
    if banned_words:
        panel_text += f"📋 **Запрещенные слова ({len(banned_words)}):**\n\n"
        for word, action in banned_words:
            action_emoji = {'warn': '⚠️', 'mute': '🔇', 'ban': '🔨'}.get(action, '❓')
            panel_text += f"• `{word}` → {action_emoji} {action}\n"
        
        panel_text += f"\n**Для управления используйте команды:**\n"
    else:
        panel_text += "📝 **Запрещенных слов пока нет.**\n\n"
    
    panel_text += (
        "**Команды управления:**\n"
        "• `добавить слово [слово] [действие]`\n"
        "  └ Действия: warn, mute, ban\n"
        "  └ Пример: `добавить слово спам warn`\n\n"
        "• `удалить слово [слово]`\n"
        "  └ Пример: `удалить слово спам`\n\n"
        "• `список слов` - показать все слова\n\n"
        "**Описание действий:**\n"
        "⚠️ **warn** - предупреждение\n"
        "🔇 **mute** - мут на 1 час\n"
        "🔨 **ban** - бан на 1 день"
    )
    
    if message_to_edit:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_to_edit.message_id,
                text=panel_text,
                reply_markup=keyboard,
                parse_mode="Markdown"
            )
        except Exception as e:
            logging.debug(f"Не удалось отредактировать сообщение: {e}")
    else:
        await bot.send_message(
            chat_id,
            panel_text,
            reply_markup=keyboard,
            parse_mode="Markdown"
        )

async def show_allowed_domains_panel(chat_id: int, main_chat_id: int, bot, message_to_edit=None):
    """Показать панель управления разрешенными доменами"""
    allowed_domains = db.execute(
        "SELECT domain FROM AllowedDomains WHERE main_chat_id = ? ORDER BY domain",
        (main_chat_id,), fetchall=True
    )
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton("🔙 Назад к автомодерации", callback_data=f"automod_refresh|{main_chat_id}")
    )
    
    panel_text = f"🔗 **УПРАВЛЕНИЕ РАЗРЕШЕННЫМИ ДОМЕНАМИ**\n\n"
    panel_text += f"📊 **Чат:** {main_chat_name}\n\n"
    
    if allowed_domains:
        panel_text += f"📋 **Разрешенные домены ({len(allowed_domains)}):**\n\n"
        for (domain,) in allowed_domains:
            panel_text += f"• `{domain}`\n"
        
        panel_text += f"\n**Для управления используйте команды:**\n"
    else:
        panel_text += "🔗 **Разрешенных доменов пока нет.**\n"
        panel_text += "⚠️ **Все ссылки будут блокироваться!**\n\n"
    
    panel_text += (
        "**Команды управления:**\n"
        "• `добавить домен [домен]`\n"
        "  └ Пример: `добавить домен youtube.com`\n"
        "  └ Пример: `добавить домен t.me`\n\n"
        "• `удалить домен [домен]`\n"
        "  └ Пример: `удалить домен youtube.com`\n\n"
        "• `список доменов` - показать все домены\n\n"
        "**Как работает фильтр ссылок:**\n"
        "🔗 Работает по принципу **белого списка**\n"
        "✅ Разрешены только домены из списка\n"
        "❌ Все остальные ссылки блокируются\n"
        "🔍 Проверяется вхождение домена в URL\n\n"
        "**Рекомендуемые домены:**\n"
        "• `youtube.com` - YouTube\n"
        "• `t.me` - Telegram\n"
        "• `github.com` - GitHub\n"
        "• `google.com` - Google"
    )
    
    if message_to_edit:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_to_edit.message_id,
                text=panel_text,
                reply_markup=keyboard,
                parse_mode="Markdown"
            )
        except Exception as e:
            logging.debug(f"Не удалось отредактировать сообщение: {e}")
    else:
        await bot.send_message(
            chat_id,
            panel_text,
            reply_markup=keyboard,
            parse_mode="Markdown"
        )

async def apply_automod_punishment(chat_id: int, user_id: int, violation_type: str, bot):
    """Применяет наказание согласно настройкам автомодерации"""
    try:
        settings = db.execute(
            f"SELECT {violation_type}_punishment, {violation_type}_duration FROM AutomodSettings WHERE main_chat_id = ?",
            (chat_id,), fetchone=True
        )
        
        if not settings:
            # Если настроек нет, используем значения по умолчанию
            default_settings = {
                'antispam': ('mute', 10),
                'profanity': ('mute', 60), 
                'raid': ('ban', 1440),
                'links': ('mute', 60)
            }
            punishment_type, duration = default_settings.get(violation_type, ('mute', 10))
        else:
            punishment_type, duration = settings
        
        if punishment_type == 'mute':
            until_date = get_moscow_time() + timedelta(minutes=duration)
            await bot.restrict_chat_member(
                chat_id, user_id,
                permissions=types.ChatPermissions(can_send_messages=False),
                until_date=until_date
            )
            
            mute_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, mute_until, mute_reason) VALUES (?, ?, ?, ?)",
                (user_id, chat_id, mute_until_str, f"Автомодерация: {violation_type}")
            )
            
            duration_text = f"{duration} мин" if duration < 60 else f"{duration // 60} ч"
            action_text = f"замучен на {duration_text}"
            
        elif punishment_type == 'ban':
            until_date = get_moscow_time() + timedelta(minutes=duration)
            await bot.kick_chat_member(chat_id, user_id, until_date=until_date)
            
            ban_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, ban_until, ban_reason) VALUES (?, ?, ?, ?)",
                (user_id, chat_id, ban_until_str, f"Автомодерация: {violation_type}")
            )
            
            duration_text = f"{duration // 1440} дн" if duration >= 1440 else f"{duration // 60} ч"
            action_text = f"забанен на {duration_text}"
        
        await log_action(
            chat_id, 'moderation', punishment_type, 0, user_id,  # 0 = система
            reason=f"Автомодерация: {violation_type}",
            additional_data={'duration': duration_text if 'duration_text' in locals() else str(duration)}
        )
        
        return action_text
        
    except Exception as e:
        logging.error(f"Ошибка при применении наказания автомодерации: {e}")
        return None

async def get_automod_settings(chat_id: int, violation_type: str):
    """Получает настройки автомодерации для определенного типа нарушения"""
    settings = db.execute(
        f"SELECT {violation_type}_punishment, {violation_type}_duration FROM AutomodSettings WHERE main_chat_id = ?",
        (chat_id,), fetchone=True
    )
    
    if not settings:
        default_settings = {
            'antispam': ('mute', 10),
            'profanity': ('mute', 60), 
            'raid': ('ban', 1440),
            'links': ('mute', 60)
        }
        return default_settings.get(violation_type, ('mute', 10))
    
    return settings