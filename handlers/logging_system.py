# --- СИСТЕМА ЛОГИРОВАНИЯ ---

import asyncio
import json
import logging
import csv
import io
import json
import asyncio
from datetime import datetime, timedelta
import pytz
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BadRequest, ChatNotFound
from database import db
from permissions import is_bot_admin, is_creator
from utils import generate_token, get_moscow_time
from config import REPORT_TOKEN_LIFETIME
from utils import generate_token
from config import REPORT_TOKEN_LIFETIME

async def auto_delete_message(message: types.Message, delay: int = 5):
    """Автоматически удалить сообщение через указанное время"""
    try:
        await asyncio.sleep(delay)
        await message.delete()
    except Exception as e:
        logging.debug(f"Не удалось удалить сообщение: {e}")

async def send_temp_message(chat_id: int, text: str, bot, delay: int = 5, **kwargs):
    """Отправить временное сообщение, которое удалится через delay секунд"""
    try:
        msg = await bot.send_message(chat_id, text, **kwargs)
        asyncio.create_task(auto_delete_message(msg, delay))
        return msg
    except Exception as e:
        logging.error(f"Ошибка отправки временного сообщения: {e}")
        return None

async def log_action(main_chat_id: int, log_type: str, action: str, moderator_id: int = None, 
                    target_user_id: int = None, target_message_id: int = None, 
                    old_content: str = None, new_content: str = None, reason: str = None, 
                    additional_data: dict = None):
    """Записать действие в детальные логи"""
    try:
        additional_json = json.dumps(additional_data) if additional_data else None
        
        db.execute(
            """INSERT INTO DetailedLogs 
               (main_chat_id, log_type, action, moderator_id, target_user_id, target_message_id, 
                old_content, new_content, reason, additional_data) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (main_chat_id, log_type, action, moderator_id, target_user_id, target_message_id,
             old_content, new_content, reason, additional_json)
        )
        
        await send_log_to_chat(main_chat_id, log_type, action, moderator_id, target_user_id, 
                              target_message_id, old_content, new_content, reason, additional_data)
    except Exception as e:
        logging.error(f"Ошибка при записи лога: {e}")

async def send_log_to_chat(main_chat_id: int, log_type: str, action: str, moderator_id: int = None,
                          target_user_id: int = None, target_message_id: int = None,
                          old_content: str = None, new_content: str = None, reason: str = None,
                          additional_data: dict = None):
    """Отправить лог в лог-чат"""
    try:
        log_settings = db.execute(
            "SELECT log_chat_id, log_chat_type, moderation_topic_id, message_topic_id, member_topic_id, chat_topic_id FROM LogSettings WHERE main_chat_id = ?",
            (main_chat_id,), fetchone=True
        )
        
        if not log_settings or not log_settings[0]:
            return
        
        log_chat_id, log_chat_type, mod_topic, msg_topic, member_topic, chat_topic = log_settings
        
        topic_id = None
        if log_chat_type == 'topics':
            topic_mapping = {
                'moderation': mod_topic,
                'message': msg_topic,
                'member': member_topic,
                'chat': chat_topic
            }
            topic_id = topic_mapping.get(log_type)
        
        log_message = await format_log_message(main_chat_id, log_type, action, moderator_id,
                                              target_user_id, target_message_id, old_content,
                                              new_content, reason, additional_data)
        
        from main import bot
        if topic_id:
            await bot.send_message(log_chat_id, log_message, parse_mode="Markdown", 
                                 message_thread_id=topic_id)
        else:
            await bot.send_message(log_chat_id, log_message, parse_mode="Markdown")
            
    except Exception as e:
        logging.error(f"Ошибка при отправке лога в чат: {e}")

async def format_log_message(main_chat_id: int, log_type: str, action: str, moderator_id: int = None,
                            target_user_id: int = None, target_message_id: int = None,
                            old_content: str = None, new_content: str = None, reason: str = None,
                            additional_data: dict = None) -> str:
    """Форматировать сообщение лога"""
    from main import bot
    
    # Эмодзи для разных типов действий
    action_emojis = {
        'ban': '🔨', 'unban': '🔓', 'mute': '🔇', 'unmute': '🔊', 'warn': '⚠️', 'unwarn': '✅',
        'kick': '👢', 'delete': '🗑️', 'edit': '✏️', 'join': '➡️', 'leave': '⬅️',
        'promote': '⬆️', 'demote': '⬇️', 'pin': '📌', 'unpin': '📌❌'
    }
    
    emoji = action_emojis.get(action, '📝')
    timestamp = get_moscow_time().strftime('%H:%M:%S')
    
    log_text = f"{emoji} **{action.upper()}** | {timestamp}\n\n"
    
    if moderator_id:
        try:
            moderator = await bot.get_chat_member(main_chat_id, moderator_id)
            mod_name = moderator.user.full_name
            log_text += f"👤 **Модератор:** [{mod_name}](tg://user?id={moderator_id})\n"
        except:
            log_text += f"👤 **Модератор:** ID: {moderator_id}\n"
    
    if target_user_id:
        try:
            target_user = await bot.get_chat_member(main_chat_id, target_user_id)
            user_name = target_user.user.full_name
            log_text += f"🎯 **Пользователь:** [{user_name}](tg://user?id={target_user_id})\n"
        except:
            log_text += f"🎯 **Пользователь:** ID: {target_user_id}\n"
    
    if reason:
        log_text += f"📝 **Причина:** {reason}\n"
    
    if old_content and action == 'edit':
        log_text += f"\n📄 **Было:**\n`{old_content[:200]}{'...' if len(old_content) > 200 else ''}`\n"
        log_text += f"\n📝 **Стало:**\n`{new_content[:200] if new_content else '[удалено]'}{'...' if new_content and len(new_content) > 200 else ''}`\n"
    elif old_content and action == 'delete':
        log_text += f"\n📄 **Удаленное сообщение:**\n`{old_content[:300]}{'...' if len(old_content) > 300 else ''}`\n"
    
    if target_message_id:
        log_text += f"\n🆔 **ID сообщения:** {target_message_id}\n"
    
    if additional_data:
        if 'duration' in additional_data:
            log_text += f"⏱️ **Длительность:** {additional_data['duration']}\n"
        if 'old_title' in additional_data:
            log_text += f"📝 **Старое название:** {additional_data['old_title']}\n"
        if 'new_title' in additional_data:
            log_text += f"📝 **Новое название:** {additional_data['new_title']}\n"
        
        # Информация об участнике (для входа/выхода)
        if action in ['join', 'leave']:
            if 'username' in additional_data and additional_data['username']:
                log_text += f"👤 **Username:** @{additional_data['username']}\n"
            if 'first_name' in additional_data:
                log_text += f"📛 **Имя:** {additional_data['first_name']}\n"
            if 'is_bot' in additional_data:
                user_type = "🤖 Бот" if additional_data['is_bot'] else "👨‍💼 Пользователь"
                log_text += f"🏷️ **Тип:** {user_type}\n"
    
    return log_text
async def start_log_chat_setup(message: types.Message, bot):
    """Начать настройку лог-чата"""
    logging.info(f"DEBUG: Команда настроить логирование от пользователя {message.from_user.id} в чате {message.chat.id}")
    
    if message.chat.type in ['group', 'supergroup']:
        asyncio.create_task(auto_delete_message(message, 2))
    
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("❌ Эту команду нужно использовать в групповом чате.")
        return

    main_chat_id = message.chat.id
    user_id = message.from_user.id

    logging.info(f"DEBUG: Проверяем права пользователя {user_id} в чате {main_chat_id}")
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await send_temp_message(
            main_chat_id, 
            "❌ Только Админ Бота может настроить систему логирования.",
            bot, 
            delay=5
        )
        return
    
    logging.info(f"DEBUG: Права проверены, продолжаем настройку")

    existing_log = db.execute(
        "SELECT log_chat_id FROM LogSettings WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if existing_log and existing_log[0]:
        try:
            log_chat_info = await bot.get_chat(existing_log[0])
            log_chat_name = log_chat_info.title
            await send_temp_message(
                main_chat_id,
                f"ℹ️ У этого чата уже настроен лог-чат: **{log_chat_name}**\n\n"
                f"Для изменения используйте команду `отвязать логчат`",
                bot,
                delay=10,
                parse_mode="Markdown"
            )
            return
        except:
            # Лог-чат недоступен, можно перенастроить
            pass

    keyboard = InlineKeyboardMarkup(row_width=1)
    keyboard.add(
        InlineKeyboardButton("📁 Отдельный чат", callback_data=f"logsetup_separate|{main_chat_id}"),
        InlineKeyboardButton("📂 Чат с темами", callback_data=f"logsetup_topics|{main_chat_id}"),
        InlineKeyboardButton("❌ Отмена", callback_data=f"logsetup_cancel|{main_chat_id}")
    )

    setup_text = (
        "🗂️ **НАСТРОЙКА СИСТЕМЫ ЛОГИРОВАНИЯ**\n\n"
        "Выберите тип лог-чата:\n\n"
        "📁 **Отдельный чат** - все логи в одном чате\n"
        "   └ Простая настройка\n"
        "   └ Все типы логов в одном месте\n\n"
        "📂 **Чат с темами** - логи разделены по темам\n"
        "   └ Отдельные темы для разных типов логов\n"
        "   └ Удобная организация\n"
        "   └ Требует создания нового чата с темами\n\n"
        "**Типы логов:**\n"
        "• 🛡️ Модерация (баны, муты, варны)\n"
        "• 💬 Сообщения (удаление, редактирование)\n"
        "• 👥 Участники (вход, выход)\n"
        "• ⚙️ Чат (изменения настроек)"
    )

    # Отправляем временное сообщение с кнопками (удалится через 30 секунд)
    setup_msg = await bot.send_message(
        main_chat_id, 
        setup_text, 
        reply_markup=keyboard, 
        parse_mode="Markdown"
    )
    
    # Удаляем сообщение с кнопками через 30 секунд, если пользователь не выберет
    asyncio.create_task(auto_delete_message(setup_msg, 30))

async def handle_log_setup_callback(callback_query: types.CallbackQuery, bot):
    """Обработка выбора типа лог-чата"""
    data_parts = callback_query.data.split('|')
    action = data_parts[0]
    main_chat_id = int(data_parts[1])
    
    if callback_query.from_user.id != callback_query.message.reply_to_message.from_user.id:
        await callback_query.answer("❌ Только инициатор может управлять настройкой.")
        return
    
    if action == "logsetup_cancel":
        await callback_query.message.edit_text("❌ Настройка логирования отменена.")
        await callback_query.answer()
        return
    
    log_type = action.split('_')[1]  # separate или topics
    
    # Генерируем токен для привязки
    token = generate_token()
    expiry_time = get_moscow_time() + timedelta(seconds=REPORT_TOKEN_LIFETIME)
    
    db.execute(
        "INSERT INTO TempTokens (token, initiator_id, main_chat_id, created_at) VALUES (?, ?, ?, ?)",
        (f"log_{log_type}_{token}", callback_query.from_user.id, main_chat_id, get_moscow_time().strftime('%Y-%m-%d %H:%M:%S'))
    )
    
    if log_type == "separate":
        instructions = (
            "🗂️ **НАСТРОЙКА ОТДЕЛЬНОГО ЛОГ-ЧАТА**\n\n"
            "**Шаги:**\n"
            "1️⃣ Создайте новый чат или используйте существующий\n"
            "2️⃣ Добавьте туда этого бота\n"
            "3️⃣ Выдайте боту права администратора\n"
            "4️⃣ В том чате отправьте команду:\n\n"
            f"`логчат {token}`\n\n"
            f"⏱️ Код действителен {REPORT_TOKEN_LIFETIME // 60} минут"
        )
    else:  # topics
        instructions = (
            "📂 **НАСТРОЙКА ЧАТА С ТЕМАМИ**\n\n"
            "**Шаги:**\n"
            "1️⃣ Создайте новый **супергруппу**\n"
            "2️⃣ Добавьте туда этого бота\n"
            "3️⃣ Выдайте боту права администратора\n"
            "4️⃣ **Включите темы** в настройках чата\n"
            "5️⃣ В том чате отправьте команду:\n\n"
            f"`логчат темы {token}`\n\n"
            f"⏱️ Код действителен {REPORT_TOKEN_LIFETIME // 60} минут\n\n"
            "**Важно:** Бот автоматически создаст темы:\n"
            "• 🛡️ Модерация\n"
            "• 💬 Сообщения\n"
            "• 👥 Участники\n"
            "• ⚙️ Настройки чата"
        )
    
    try:
        await bot.send_message(
            callback_query.from_user.id,
            instructions,
            parse_mode="Markdown"
        )
        
        await callback_query.message.edit_text(
            "✅ Инструкции по настройке отправлены в личные сообщения."
        )
    except:
        await callback_query.message.edit_text(
            f"❌ Не удалось отправить инструкции в ЛС.\n\n{instructions}",
            parse_mode="Markdown"
        )
    
    await callback_query.answer()

async def complete_log_chat_binding(message: types.Message, bot):
    """Завершение привязки лог-чата"""
    log_chat_id = message.chat.id
    user_id = message.from_user.id
    
    logging.info(f"DEBUG: Получена команда: '{message.text}'")
    parts = message.text.split()
    logging.info(f"DEBUG: Части команды: {parts}")
    
    if len(parts) < 2:
        logging.info(f"DEBUG: Недостаточно частей команды: {len(parts)}")
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "Используйте:\n"
            "• `логчат [токен]` - для отдельного чата\n"
            "• `логчат темы [токен]` - для чата с темами",
            parse_mode="Markdown"
        )
        return
    
    if parts[1] == "темы" and len(parts) >= 3:
        log_type = "topics"
        token = parts[2]
        token_key = f"log_{log_type}_{token}"
        logging.info(f"DEBUG: Тип темы, токен: {token}, ключ: {token_key}")
    else:
        log_type = "separate"
        token = parts[1]
        token_key = f"log_{log_type}_{token}"
        logging.info(f"DEBUG: Тип отдельный, токен: {token}, ключ: {token_key}")
    
    if len(token) != 6 or not token.isalnum():
        logging.info(f"DEBUG: Неверный формат токена: '{token}', длина: {len(token)}")
        await message.reply("❌ Неверный формат токена! Токен должен состоять из 6 буквенно-цифровых символов.")
        return

    logging.info(f"DEBUG: Ищем токен в базе: {token_key}")
    
    # Для отладки - покажем все токены в базе
    all_tokens = db.execute("SELECT token, initiator_id, main_chat_id, created_at FROM TempTokens", fetchall=True)
    logging.info(f"DEBUG: Все токены в базе: {all_tokens}")
    
    result = db.execute(
        "SELECT initiator_id, main_chat_id, created_at FROM TempTokens WHERE token = ?",
        (token_key,), fetchone=True
    )
    
    logging.info(f"DEBUG: Результат поиска токена: {result}")

    if not result:
        await message.reply("❌ Неверный или неактивный токен.")
        return

    initiator_id, main_chat_id, created_at_str = result
    created_at = datetime.strptime(created_at_str, '%Y-%m-%d %H:%M:%S')

    if user_id != initiator_id:
        await message.reply("❌ Этот токен может использовать только тот, кто его запросил.")
        return
    
    expiry_time = created_at + timedelta(seconds=REPORT_TOKEN_LIFETIME)
    if get_moscow_time().replace(tzinfo=None) > expiry_time:
        await message.reply("❌ Срок действия токена истек.")
        db.execute("DELETE FROM TempTokens WHERE token = ?", (token_key,))
        return

    try:
        me = await bot.get_chat_member(log_chat_id, bot.id)
        if me.status != 'administrator':
            await message.reply("❌ Я должен быть администратором в этом чате.")
            return
    except ChatNotFound:
        await message.reply("❌ Не удалось найти этот чат.")
        return

    topic_ids = {}
    if log_type == "topics":
        try:
            chat_info = await bot.get_chat(log_chat_id)
            if not hasattr(chat_info, 'is_forum') or not chat_info.is_forum:
                await message.reply("❌ В этом чате не включены темы! Включите темы в настройках чата.")
                return
            
            topics = [
                ("🛡️ Модерация", "Логи модерационных действий (баны, муты, варны)"),
                ("💬 Сообщения", "Логи сообщений (удаления автомодерацией)"),
                ("👥 Участники", "Логи участников (вход, выход из чата)"),
                ("⚙️ Настройки чата", "Логи изменений чата (название, фото, закрепления)")
            ]
            
            topic_names = ['moderation', 'message', 'member', 'chat']
            
            for i, (topic_title, topic_desc) in enumerate(topics):
                try:
                    import aiohttp
                    from config import TOKEN
                    
                    url = f"https://api.telegram.org/bot{TOKEN}/createForumTopic"
                    data = {
                        'chat_id': log_chat_id,
                        'name': topic_title,
                        'icon_color': [0x6FB9F0, 0xFFD67E, 0xCB86DB, 0x8EEE98][i]  # Разные цвета для тем
                    }
                    
                    async with aiohttp.ClientSession() as session:
                        async with session.post(url, data=data) as response:
                            if response.status == 200:
                                result = await response.json()
                                if result['ok']:
                                    topic_id = result['result']['message_thread_id']
                                    topic_ids[f'{topic_names[i]}_topic_id'] = topic_id
                                    
                                    await bot.send_message(
                                        log_chat_id,
                                        f"📋 **{topic_title}**\n\n{topic_desc}\n\n"
                                        f"Здесь будут отображаться соответствующие логи.\n"
                                        f"Тема создана автоматически ботом.",
                                        message_thread_id=topic_id,
                                        parse_mode="Markdown"
                                    )
                                    
                                    logging.info(f"Создана тема '{topic_title}' с ID {topic_id}")
                                else:
                                    logging.error(f"Ошибка API при создании темы {topic_title}: {result.get('description')}")
                            else:
                                logging.error(f"HTTP ошибка при создании темы {topic_title}: {response.status}")
                                
                except Exception as e:
                    logging.error(f"Ошибка создания темы {topic_title}: {e}")
                    # Продолжаем создание других тем даже если одна не удалась
            
            if not topic_ids:
                await message.reply(
                    "❌ Не удалось создать ни одной темы.\n\n"
                    "Возможные причины:\n"
                    "• Бот не имеет прав администратора\n"
                    "• Темы не включены в чате\n"
                    "• Ошибка API Telegram\n\n"
                    "Попробуйте:\n"
                    "1. Убедиться, что бот - администратор\n"
                    "2. Включить темы в настройках чата\n"
                    "3. Попробовать снова"
                )
                return
                    # Продолжаем создание других тем даже если одна не удалась
                    
        except Exception as e:
            await message.reply(f"❌ Ошибка при создании тем: {e}")
            return

    if log_type == "topics":
        db.execute(
            """INSERT OR REPLACE INTO LogSettings 
               (main_chat_id, log_chat_id, log_chat_type, moderation_topic_id, message_topic_id, member_topic_id, chat_topic_id) 
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (main_chat_id, log_chat_id, log_type, 
             topic_ids.get('moderation_topic_id'), topic_ids.get('message_topic_id'),
             topic_ids.get('member_topic_id'), topic_ids.get('chat_topic_id'))
        )
    else:
        db.execute(
            "INSERT OR REPLACE INTO LogSettings (main_chat_id, log_chat_id, log_chat_type) VALUES (?, ?, ?)",
            (main_chat_id, log_chat_id, log_type)
        )

    db.execute("DELETE FROM TempTokens WHERE token = ?", (token_key,))
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"

    success_text = f"✅ **ЛОГ-ЧАТ НАСТРОЕН**\n\n"
    success_text += f"📊 **Основной чат:** {main_chat_name}\n"
    success_text += f"🗂️ **Тип логирования:** {'Чат с темами' if log_type == 'topics' else 'Отдельный чат'}\n\n"
    
    if log_type == "topics":
        success_text += "📂 **Созданные темы:**\n"
        
        # Показываем только реально созданные темы
        topic_names_display = {
            'moderation_topic_id': '🛡️ Модерация',
            'message_topic_id': '💬 Сообщения', 
            'member_topic_id': '👥 Участники',
            'chat_topic_id': '⚙️ Настройки чата'
        }
        
        created_topics = []
        for key, name in topic_names_display.items():
            if topic_ids.get(key):
                created_topics.append(f"• {name} (ID: {topic_ids[key]})")
        
        if created_topics:
            success_text += "\n".join(created_topics) + "\n\n"
        else:
            success_text += "⚠️ Темы не были созданы\n\n"
    
    success_text += "🎉 **Логирование активировано!**\n"
    success_text += "Все действия в чате теперь будут записываться сюда."

    await message.reply(success_text, parse_mode="Markdown")
async def search_logs(message: types.Message, bot):
    """Поиск по логам"""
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
        await message.reply("❌ Только Админ Бота может искать по логам.")
        return
    
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply(
            "❌ Неверный формат команды!\n\n"
            "**Примеры поиска:**\n"
            "• `найти логи пользователя 123456789`\n"
            "• `найти логи модератора 987654321`\n"
            "• `найти логи действие ban`\n"
            "• `найти логи тип moderation`\n"
            "• `найти логи за сегодня`\n"
            "• `найти логи за неделю`",
            parse_mode="Markdown"
        )
        return
    
    search_query = parts[1].lower()
    
    where_conditions = ["main_chat_id = ?"]
    params = [main_chat_id]
    
    if "пользователя" in search_query:
        user_id_match = None
        for part in search_query.split():
            if part.isdigit():
                user_id_match = int(part)
                break
        
        if user_id_match:
            where_conditions.append("target_user_id = ?")
            params.append(user_id_match)
        else:
            await message.reply("❌ Не найден ID пользователя в запросе.")
            return
    
    elif "модератора" in search_query:
        mod_id_match = None
        for part in search_query.split():
            if part.isdigit():
                mod_id_match = int(part)
                break
        
        if mod_id_match:
            where_conditions.append("moderator_id = ?")
            params.append(mod_id_match)
        else:
            await message.reply("❌ Не найден ID модератора в запросе.")
            return
    
    elif "действие" in search_query:
        action_match = None
        actions = ['ban', 'unban', 'mute', 'unmute', 'warn', 'unwarn', 'kick', 'delete', 'edit']
        for action in actions:
            if action in search_query:
                action_match = action
                break
        
        if action_match:
            where_conditions.append("action = ?")
            params.append(action_match)
        else:
            await message.reply("❌ Не найдено действие в запросе.")
            return
    
    elif "тип" in search_query:
        # Поиск по типу лога
        type_match = None
        types = ['moderation', 'message', 'member', 'chat']
        for log_type in types:
            if log_type in search_query:
                type_match = log_type
                break
        
        if type_match:
            where_conditions.append("log_type = ?")
            params.append(type_match)
        else:
            await message.reply("❌ Не найден тип лога в запросе.")
            return
    
    elif "сегодня" in search_query:
        today = get_moscow_time().strftime('%Y-%m-%d')
        where_conditions.append("DATE(created_at) = ?")
        params.append(today)
    
    elif "неделю" in search_query:
        week_ago = (get_moscow_time() - timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
        where_conditions.append("created_at >= ?")
        params.append(week_ago)
    
    else:
        await message.reply("❌ Не удалось определить тип поиска.")
        return
    
    query = f"""
        SELECT log_type, action, moderator_id, target_user_id, reason, created_at 
        FROM DetailedLogs 
        WHERE {' AND '.join(where_conditions)} 
        ORDER BY created_at DESC 
        LIMIT 20
    """
    
    results = db.execute(query, params, fetchall=True)
    
    if not results:
        await message.reply("🔍 По вашему запросу ничего не найдено.")
        return
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    result_text = f"🔍 **РЕЗУЛЬТАТЫ ПОИСКА**\n"
    if current_chat_id != main_chat_id:
        result_text += f"Чат: {main_chat_name}\n"
    result_text += f"Запрос: `{search_query}`\n\n"
    
    for log_type, action, moderator_id, target_user_id, reason, created_at in results:
        try:
            dt = datetime.strptime(created_at, '%Y-%m-%d %H:%M:%S')
            time_str = dt.strftime('%d.%m %H:%M')
        except:
            time_str = created_at
        
        mod_name = "Система"
        if moderator_id:
            try:
                mod_member = await bot.get_chat_member(main_chat_id, moderator_id)
                mod_name = mod_member.user.first_name
            except:
                mod_name = f"ID:{moderator_id}"
        
        target_name = "—"
        if target_user_id:
            try:
                target_member = await bot.get_chat_member(main_chat_id, target_user_id)
                target_name = target_member.user.first_name
            except:
                target_name = f"ID:{target_user_id}"
        
        action_emojis = {
            'ban': '🔨', 'unban': '🔓', 'mute': '🔇', 'unmute': '🔊', 
            'warn': '⚠️', 'unwarn': '✅', 'kick': '👢', 'delete': '🗑️', 
            'edit': '✏️', 'join': '➡️', 'leave': '⬅️'
        }
        emoji = action_emojis.get(action, '📝')
        
        result_text += f"{emoji} `{action}` | {time_str}\n"
        result_text += f"   👤 {mod_name} → 🎯 {target_name}\n"
        if reason:
            result_text += f"   📝 {reason[:50]}{'...' if len(reason) > 50 else ''}\n"
        result_text += "\n"
    
    result_text += f"**Показано:** {len(results)} записей"
    if len(results) == 20:
        result_text += " (максимум)"
    
    await message.reply(result_text, parse_mode="Markdown")

async def export_logs(message: types.Message, bot):
    """Экспорт логов в CSV/JSON"""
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
        await message.reply("❌ Только Админ Бота может экспортировать логи.")
        return
    
    parts = message.text.lower().split()
    
    # Определяем формат (по умолчанию CSV)
    export_format = 'csv'
    if 'json' in parts:
        export_format = 'json'
    
    where_condition = "main_chat_id = ?"
    params = [main_chat_id]
    period_text = "все время"
    
    if 'сегодня' in parts:
        today = get_moscow_time().strftime('%Y-%m-%d')
        where_condition += " AND DATE(created_at) = ?"
        params.append(today)
        period_text = "сегодня"
    elif 'неделю' in parts:
        week_ago = (get_moscow_time() - timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
        where_condition += " AND created_at >= ?"
        params.append(week_ago)
        period_text = "последняя неделя"
    elif 'месяц' in parts:
        month_ago = (get_moscow_time() - timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')
        where_condition += " AND created_at >= ?"
        params.append(month_ago)
        period_text = "последний месяц"
    
    logs = db.execute(
        f"""SELECT * FROM DetailedLogs 
           WHERE {where_condition} 
           ORDER BY created_at DESC""",
        params, fetchall=True
    )
    
    if not logs:
        await message.reply("📄 Нет логов для экспорта.")
        return
    
    try:
        if export_format == 'csv':
            output = io.StringIO()
            writer = csv.writer(output)
            
            headers = ['ID', 'Тип лога', 'Действие', 'ID модератора', 'ID пользователя', 
                      'ID сообщения', 'Старое содержимое', 'Новое содержимое', 
                      'Причина', 'Доп. данные', 'Дата создания']
            writer.writerow(headers)
            
            for log in logs:
                writer.writerow(log)
            
            file_content = output.getvalue().encode('utf-8')
            filename = f"logs_{main_chat_id}_{period_text.replace(' ', '_')}_{get_moscow_time().strftime('%Y%m%d_%H%M')}.csv"
            
        else:
            logs_dict = []
            columns = ['id', 'main_chat_id', 'log_type', 'action', 'moderator_id', 
                      'target_user_id', 'target_message_id', 'old_content', 
                      'new_content', 'reason', 'additional_data', 'created_at']
            
            for log in logs:
                log_dict = dict(zip(columns, log))
                if log_dict['additional_data']:
                    try:
                        log_dict['additional_data'] = json.loads(log_dict['additional_data'])
                    except:
                        pass
                logs_dict.append(log_dict)
            
            export_data = {
                'export_info': {
                    'chat_id': main_chat_id,
                    'period': period_text,
                    'export_date': get_moscow_time().isoformat(),
                    'total_records': len(logs)
                },
                'logs': logs_dict
            }
            
            file_content = json.dumps(export_data, ensure_ascii=False, indent=2).encode('utf-8')
            filename = f"logs_{main_chat_id}_{period_text.replace(' ', '_')}_{get_moscow_time().strftime('%Y%m%d_%H%M')}.json"
        
        file_obj = io.BytesIO(file_content)
        file_obj.name = filename
        
        caption = (
            f"📊 **ЭКСПОРТ ЛОГОВ**\n\n"
            f"📁 **Формат:** {export_format.upper()}\n"
            f"📅 **Период:** {period_text}\n"
            f"📈 **Записей:** {len(logs)}\n"
            f"🕐 **Создан:** {get_moscow_time().strftime('%d.%m.%Y %H:%M')}"
        )
        
        await bot.send_document(
            current_chat_id,
            document=file_obj,
            caption=caption,
            parse_mode="Markdown"
        )
        
    except Exception as e:
        logging.error(f"Ошибка при экспорте логов: {e}")
        await message.reply(f"❌ Ошибка при создании файла экспорта: {e}")

async def show_log_settings(message: types.Message, bot):
    """Показать настройки логирования"""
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
        await message.reply("❌ Только Админ Бота может просматривать настройки логирования.")
        return
    
    log_settings = db.execute(
        "SELECT log_chat_id, log_chat_type, export_enabled, retention_days FROM LogSettings WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not log_settings or not log_settings[0]:
        await message.reply(
            "ℹ️ Система логирования не настроена.\n\n"
            "Используйте команду `настроить логирование` для настройки.",
            parse_mode="Markdown"
        )
        return
    
    log_chat_id, log_chat_type, export_enabled, retention_days = log_settings
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    try:
        log_chat_info = await bot.get_chat(log_chat_id)
        log_chat_name = log_chat_info.title
    except:
        log_chat_name = f"ID: {log_chat_id}"
    
    total_logs = db.execute(
        "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )[0]
    
    today_logs = db.execute(
        "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND DATE(created_at) = DATE('now')",
        (main_chat_id,), fetchone=True
    )[0]
    
    settings_text = (
        f"🗂️ **НАСТРОЙКИ ЛОГИРОВАНИЯ**\n\n"
        f"📊 **Основной чат:** {main_chat_name}\n"
        f"📁 **Лог-чат:** {log_chat_name}\n"
        f"📂 **Тип:** {'Чат с темами' if log_chat_type == 'topics' else 'Отдельный чат'}\n"
        f"📤 **Экспорт:** {'Включен' if export_enabled else 'Выключен'}\n"
        f"🗓️ **Хранение:** {retention_days} дней\n\n"
        f"📈 **Статистика:**\n"
        f"• Всего логов: {total_logs}\n"
        f"• За сегодня: {today_logs}\n\n"
        f"**Доступные команды:**\n"
        f"• `найти логи [запрос]` - поиск по логам\n"
        f"• `экспорт логов [формат] [период]` - экспорт данных\n"
        f"• `отвязать логчат` - отключить логирование"
    )
    
    await message.reply(settings_text, parse_mode="Markdown")

async def unbind_log_chat(message: types.Message, bot):
    """Отвязка лог-чата"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    if message.chat.type in ['group', 'supergroup']:
        asyncio.create_task(auto_delete_message(message, 2))
    
    main_chat_id = current_chat_id
    
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await send_temp_message(main_chat_id, "❌ Только Админ Бота может отвязывать лог-чат.", bot)
        return
    
    log_settings = db.execute(
        "SELECT log_chat_id, log_chat_type FROM LogSettings WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not log_settings:
        await message.reply("ℹ️ У этого чата нет настроенного лог-чата.")
        return
    
    log_chat_id, log_chat_type = log_settings
    
    try:
        log_chat_info = await bot.get_chat(log_chat_id)
        log_chat_name = log_chat_info.title
    except:
        log_chat_name = f"ID: {log_chat_id}"
    
    db.execute("DELETE FROM LogSettings WHERE main_chat_id = ?", (main_chat_id,))
    
    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    success_text = (
        f"✅ **ЛОГ-ЧАТ ОТВЯЗАН**\n\n"
        f"📊 **Основной чат:** {main_chat_name}\n"
        f"📁 **Отвязанный лог-чат:** {log_chat_name}\n"
        f"🗂️ **Тип:** {'Чат с темами' if log_chat_type == 'topics' else 'Отдельный чат'}\n\n"
        f"ℹ️ Логирование отключено. Для настройки нового лог-чата используйте команду `настроить логирование`."
    )
    
    await send_temp_message(current_chat_id, success_text, bot, delay=10, parse_mode="Markdown")
    
    # Уведомляем в лог-чате об отключении
    try:
        await bot.send_message(
            log_chat_id,
            f"📋 **ЛОГИРОВАНИЕ ОТКЛЮЧЕНО**\n\n"
            f"Лог-чат отвязан от основного чата: **{main_chat_name}**\n\n"
            f"Этот чат больше не будет получать логи.",
            parse_mode="Markdown"
        )
    except:
        pass  # Если не удалось отправить уведомление, не критично

async def sync_admin_log(message: types.Message, bot):
    """Управление логами и статистика"""
    current_chat_id = message.chat.id
    user_id = message.from_user.id
    
    if message.chat.type in ['group', 'supergroup']:
        asyncio.create_task(auto_delete_message(message, 2))
    
    main_chat_id = current_chat_id
    
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_bot_admin(main_chat_id, user_id, bot):
        await send_temp_message(current_chat_id, "❌ Только Админ Бота может управлять логами.", bot)
        return
    
    log_settings = db.execute(
        "SELECT log_chat_id FROM LogSettings WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not log_settings or not log_settings[0]:
        await message.reply("❌ Система логирования не настроена. Используйте команду `настроить логирование`.")
        return
    
    try:
        total_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ?",
            (main_chat_id,), fetchone=True
        )[0]
        
        today_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND DATE(created_at) = DATE('now')",
            (main_chat_id,), fetchone=True
        )[0]
        
        week_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND created_at >= datetime('now', '-7 days')",
            (main_chat_id,), fetchone=True
        )[0]
        
        moderation_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND log_type = 'moderation'",
            (main_chat_id,), fetchone=True
        )[0]
        
        message_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND log_type = 'message'",
            (main_chat_id,), fetchone=True
        )[0]
        
        member_logs = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND log_type = 'member'",
            (main_chat_id,), fetchone=True
        )[0]
        
        # Очищаем старые логи (старше 30 дней)
        # Сначала считаем сколько записей будет удалено
        old_logs_count = db.execute(
            "SELECT COUNT(*) FROM DetailedLogs WHERE main_chat_id = ? AND created_at < datetime('now', '-30 days')",
            (main_chat_id,), fetchone=True
        )[0]
        
        if old_logs_count > 0:
            db.execute(
                "DELETE FROM DetailedLogs WHERE main_chat_id = ? AND created_at < datetime('now', '-30 days')",
                (main_chat_id,)
            )
        
        deleted_count = old_logs_count
        
        recent_logs = db.execute(
            """SELECT log_type, action, moderator_id, target_user_id, reason, created_at 
               FROM DetailedLogs 
               WHERE main_chat_id = ? 
               ORDER BY created_at DESC 
               LIMIT 5""",
            (main_chat_id,), fetchall=True
        )
        
        stats_text = (
            f"📊 **СТАТИСТИКА ЛОГОВ**\n\n"
            f"📈 **Общая статистика:**\n"
            f"• Всего логов: {total_logs}\n"
            f"• За сегодня: {today_logs}\n"
            f"• За неделю: {week_logs}\n\n"
            f"📋 **По категориям:**\n"
            f"• 🛡️ Модерация: {moderation_logs}\n"
            f"• 💬 Сообщения: {message_logs}\n"
            f"• 👥 Участники: {member_logs}\n\n"
        )
        
        if deleted_count > 0:
            stats_text += f"🗑️ **Очистка:** удалено {deleted_count} старых записей\n\n"
        
        if recent_logs:
            stats_text += "🕐 **Последние действия:**\n"
            for log in recent_logs:
                log_type, action, mod_id, target_id, reason, created_at = log
                time_str = datetime.strptime(created_at, '%Y-%m-%d %H:%M:%S').strftime('%H:%M')
                
                type_emoji = {
                    'moderation': '🛡️',
                    'message': '💬', 
                    'member': '👥',
                    'chat': '⚙️'
                }.get(log_type, '📝')
                
                stats_text += f"• {type_emoji} {action} | {time_str}\n"
        
        stats_text += (
            f"\n💡 **Информация:**\n"
            f"• Логи хранятся 30 дней\n"
            f"• Автоматическая очистка старых записей\n"
            f"• Логирование действий через бота работает\n"
            f"• Для просмотра используйте `найти логи`"
        )
        
        await send_temp_message(current_chat_id, stats_text, bot, delay=15, parse_mode="Markdown")
        
    except Exception as e:
        logging.error(f"Ошибка получения статистики логов: {e}")
        await message.reply(f"❌ Ошибка при получении статистики: {str(e)}")

async def auto_sync_admin_log(main_chat_id: int, bot):
    """Автоматическая синхронизация Admin Log (для периодического вызова)"""
    try:
        log_settings = db.execute(
            "SELECT log_chat_id FROM LogSettings WHERE main_chat_id = ?",
            (main_chat_id,), fetchone=True
        )
        
        if not log_settings or not log_settings[0]:
            return
        
        last_sync = db.execute(
            "SELECT last_sync FROM LogSettings WHERE main_chat_id = ?",
            (main_chat_id,), fetchone=True
        )
        
        from_date = get_moscow_time() - timedelta(hours=1)  # По умолчанию за последний час
        
        if last_sync and last_sync[0]:
            from_date = datetime.strptime(last_sync[0], '%Y-%m-%d %H:%M:%S')
        
        admin_log = await bot.get_chat_administrators_log(
            chat_id=main_chat_id,
            limit=50
        )
        
        for event in admin_log:
            event_time = datetime.fromtimestamp(event.date)
            
            if event_time < from_date:
                continue
            
            # Обрабатываем события (аналогично функции выше)
            # ... (код обработки событий)
        
        db.execute(
            "UPDATE LogSettings SET last_sync = ? WHERE main_chat_id = ?",
            (get_moscow_time().strftime('%Y-%m-%d %H:%M:%S'), main_chat_id)
        )
        
    except Exception as e:
        logging.error(f"Ошибка автосинхронизации Admin Log для чата {main_chat_id}: {e}")