# --- ОСНОВНОЙ ФАЙЛ БОТА ---

import logging
import asyncio
from aiogram import Bot, Dispatcher, types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BotBlocked, Unauthorized, BadRequest

from config import TOKEN
from database import init_db, db
from permissions import is_creator, is_bot_admin, is_moderator_or_admin
from handlers.start import handle_start_command
from handlers.chat_binding import (
    start_report_chat_binding, complete_report_chat_binding,
    start_admin_chat_binding, complete_admin_chat_binding,
    unbind_admin_chat, unbind_report_chat
)
from handlers.staff_management import handle_staff_assignment, demote_staff, show_staff_list
from handlers.moderation import handle_text_moderation_commands, show_punishment_lists
from handlers.automod import (
    show_automod_settings, handle_automod_callback, process_message_automod,
    handle_new_member, send_captcha
)
from handlers.automod_management import (
    add_banned_word, remove_banned_word, list_banned_words,
    add_allowed_domain, remove_allowed_domain, list_allowed_domains,
    show_automod_logs
)
from handlers.help import handle_help_callback
from handlers.settings import (
    show_settings_menu, handle_settings_callback, process_settings_input
)
from handlers.logging_system import (
    start_log_chat_setup, complete_log_chat_binding, handle_log_setup_callback,
    search_logs, export_logs, show_log_settings, unbind_log_chat, sync_admin_log
)
from handlers.message_logger import handle_service_message
from handlers.appeals import (
    handle_appeal_start, process_appeal_callback, process_appeal_input
)
from handlers.auto_unban import start_auto_unban_task
from handlers.reports import handle_user_report, handle_report_callback

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher(bot)

# --- РЕГИСТРАЦИЯ ОБРАБОТЧИКОВ ---

@dp.message_handler(commands=['start'])
async def start_handler(message: types.Message):
    await handle_start_command(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'привязать репортчат')
async def bind_report_chat_handler(message: types.Message):
    await start_report_chat_binding(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith(('активировать ', 'activate ')) and 'админчат' not in m.text.lower())
async def complete_report_binding_handler(message: types.Message):
    await complete_report_chat_binding(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'привязать админчат')
async def bind_admin_chat_handler(message: types.Message):
    await start_admin_chat_binding(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('активировать админчат'))
async def complete_admin_binding_handler(message: types.Message):
    await complete_admin_chat_binding(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'отвязать админчат')
async def unbind_admin_handler(message: types.Message):
    await unbind_admin_chat(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'отвязать репортчат')
async def unbind_report_handler(message: types.Message):
    await unbind_report_chat(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith(('выдать модерку', 'выдать админку')))
async def staff_assignment_handler(message: types.Message):
    await handle_staff_assignment(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('снять модерку'))
async def demote_moderator_handler(message: types.Message):
    await demote_staff(message, 'moderator', bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('снять админку'))
async def demote_admin_handler(message: types.Message):
    await demote_staff(message, 'admin', bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'персонал')
async def staff_list_handler(message: types.Message):
    await show_staff_list(message, bot)

@dp.message_handler(lambda m: any(
    m.text.lower().strip() == cmd or m.text.lower().strip().startswith(f"{cmd} ")
    for cmd in ['мут', 'бан', 'варн', 'анмут', 'анбан', 'анварн', 'снять мут', 'снять бан', 'снять варн']
))
async def moderation_commands_handler(message: types.Message):
    await handle_text_moderation_commands(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'мутлист')
async def mute_list_handler(message: types.Message):
    await show_punishment_lists(message, 'mute', bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'банлист')
async def ban_list_handler(message: types.Message):
    await show_punishment_lists(message, 'ban', bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'варнлист')
async def warn_list_handler(message: types.Message):
    await show_punishment_lists(message, 'warn', bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'автомодерация')
async def automod_settings_handler(message: types.Message):
    await show_automod_settings(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() in ['настройки', 'settings'])
async def settings_handler(message: types.Message):
    await show_settings_menu(message, bot)

# Отладочная команда для проверки привязок
@dp.message_handler(lambda m: m.text.lower().strip() == 'дебаг привязки')
async def debug_bindings_handler(message: types.Message):
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    current_chat_id = message.chat.id
    
    as_main = db.execute(
        "SELECT report_chat_id, admin_chat_id FROM Chats WHERE main_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    as_report = db.execute(
        "SELECT main_chat_id FROM Chats WHERE report_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    as_admin = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    debug_text = f"🔍 **ОТЛАДКА ПРИВЯЗОК**\n\n"
    debug_text += f"**Текущий чат ID:** `{current_chat_id}`\n\n"
    
    if as_main:
        debug_text += f"**Как основной чат:**\n"
        debug_text += f"• Репорт-чат: `{as_main[0] or 'не привязан'}`\n"
        debug_text += f"• Админ-чат: `{as_main[1] or 'не привязан'}`\n\n"
    else:
        debug_text += f"**Как основной чат:** не найден\n\n"
    
    if as_report:
        debug_text += f"**Как репорт-чат для:** `{as_report[0]}`\n\n"
    else:
        debug_text += f"**Как репорт-чат:** не используется\n\n"
    
    if as_admin:
        debug_text += f"**Как админ-чат для:** `{as_admin[0]}`\n\n"
    else:
        debug_text += f"**Как админ-чат:** не используется\n\n"
    
    await message.reply(debug_text, parse_mode="Markdown")

@dp.message_handler(lambda m: m.text.lower().strip().startswith('добавить слово'))
async def add_word_handler(message: types.Message):
    await add_banned_word(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('удалить слово'))
async def remove_word_handler(message: types.Message):
    await remove_banned_word(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'список слов')
async def list_words_handler(message: types.Message):
    await list_banned_words(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('добавить домен'))
async def add_domain_handler(message: types.Message):
    await add_allowed_domain(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('удалить домен'))
async def remove_domain_handler(message: types.Message):
    await remove_allowed_domain(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'список доменов')
async def list_domains_handler(message: types.Message):
    await list_allowed_domains(message, bot)

@dp.message_handler(lambda message: message.reply_to_message and message.text.lower().strip().startswith('репорт'))
async def user_report_handler(message: types.Message):
    await handle_user_report(message, bot)

@dp.callback_query_handler(lambda c: c.data and c.data.startswith('mod_'))
async def report_callback_handler(callback_query: types.CallbackQuery):
    await handle_report_callback(callback_query, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'логи автомодерации')
async def automod_logs_handler(message: types.Message):
    await show_automod_logs(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'настроить логирование')
async def setup_logging_handler(message: types.Message):
    await start_log_chat_setup(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('логчат'))
async def complete_log_binding_handler(message: types.Message):
    await complete_log_chat_binding(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('найти логи'))
async def search_logs_handler(message: types.Message):
    await search_logs(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip().startswith('экспорт логов'))
async def export_logs_handler(message: types.Message):
    await export_logs(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'настройки логирования')
async def log_settings_handler(message: types.Message):
    await show_log_settings(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'отвязать логчат')
async def unbind_log_chat_handler(message: types.Message):
    await unbind_log_chat(message, bot)

@dp.message_handler(lambda m: m.text.lower().strip() == 'дебаг автомод')
async def debug_automod_handler(message: types.Message):
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    settings = await get_automod_settings(message.chat.id)
    debug_text = f"🔍 **ОТЛАДКА АВТОМОДЕРАЦИИ**\n\n"
    debug_text += f"**Чат ID:** {message.chat.id}\n"
    debug_text += f"**Настройки:**\n"
    for key, value in settings.items():
        debug_text += f"• {key}: {value}\n"
    
    await message.reply(debug_text, parse_mode="Markdown")

# Обработчик служебных сообщений (вход/выход участников, изменения чата)
@dp.message_handler(content_types=['new_chat_members', 'left_chat_member', 'new_chat_title', 
                                   'new_chat_photo', 'delete_chat_photo', 'pinned_message'])
async def service_message_handler(message: types.Message):
    await handle_service_message(message)
    # Также обрабатываем новых участников для автомодерации
    if message.new_chat_members:
        await handle_new_member(message, bot)

# Команды помощи (ВАЖНО: должны быть ДО обработчика всех сообщений!)
@dp.message_handler(commands=['help'])
async def help_command_handler(message: types.Message):
    await help_handler(message)

@dp.message_handler(lambda m: m.text and m.text.lower().strip() == 'помощь')
async def help_text_handler(message: types.Message):
    await help_handler(message)

@dp.message_handler(commands=['help_mod'])
async def help_mod_command_handler(message: types.Message):
    await moderator_help_handler(message)

@dp.message_handler(lambda m: m.text and m.text.lower().strip() == 'помощь модер')
async def help_mod_text_handler(message: types.Message):
    await moderator_help_handler(message)

async def help_handler(message: types.Message):
    user_id = message.from_user.id
    
    keyboard = InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        InlineKeyboardButton("📢 Команды для всех", callback_data="help_user"),
        InlineKeyboardButton("🛡️ Для модераторов", callback_data="help_moderator")
    )
    keyboard.add(
        InlineKeyboardButton("🤖 Автомодерация", callback_data="help_automod"),
        InlineKeyboardButton("📊 Система логирования", callback_data="help_logging")
    )
    keyboard.add(
        InlineKeyboardButton("💡 Система апелляций", callback_data="help_appeals"),
        InlineKeyboardButton("🚀 Начало работы", callback_data="help_start")
    )
    keyboard.add(
        InlineKeyboardButton("ℹ️ О боте", callback_data="help_about")
    )
    
    help_text = (
        "╔═══════════════════════════╗\n"
        "║   🤖 ПОМОЩЬ ПО БОТУ 🤖   ║\n"
        "╚═══════════════════════════╝\n\n"
        "👋 Привет! Я бот для модерации чата.\n"
        "Помогаю следить за порядком, обрабатываю жалобы и управляю наказаниями.\n\n"
        "Выберите раздел для получения подробной информации:"
    )
    
    try:
        await bot.send_message(user_id, help_text, reply_markup=keyboard, parse_mode="Markdown")
        if message.chat.type != types.ChatType.PRIVATE:
            try:
                await message.delete()
            except Exception:
                pass
    except (BotBlocked, Unauthorized):
        await message.reply("❌ Пожалуйста, откройте личные сообщения, чтобы я смог отправить вам помощь.")
    except Exception:
         await message.reply("❌ Не удалось отправить помощь в ЛС. Убедитесь, что бот может писать вам.")

async def moderator_help_handler(message: types.Message):
    user_id = message.from_user.id
    main_chat_id = message.chat.id
    
    is_mod = False
    if message.chat.type != types.ChatType.PRIVATE:
        is_mod = await is_moderator_or_admin(main_chat_id, user_id, bot)
    else:
        is_mod = True
    
    mod_text = ""
    if is_mod:
        mod_text = (
            "╔═══════════════════════════════╗\n"
            "║   🛡️ ПАНЕЛЬ МОДЕРАТОРА 🛡️   ║\n"
            "╚═══════════════════════════════╝\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚖️ КОМАНДЫ НАКАЗАНИЙ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "🔇 `мут [время] [причина]`\n"
            "   ├ Примеры: `мут 3ч`, `мут 30м спам`\n"
            "   └ Без времени = перманентный мут\n\n"
            "🔨 `бан [время] [причина]`\n"
            "   ├ Примеры: `бан 7д`, `бан реклама`\n"
            "   └ Без времени = перманентный бан\n\n"
            "⚠️ `варн [причина]`\n"
            "   ├ Выдает предупреждение\n"
            "   └ Пример: `варн флуд`\n\n"
            "💡 Способы применения:\n"
            "   • В ответ на сообщение нарушителя\n"
            "   • С упоминанием: `мут 1ч @username`\n"
            "   • С ID: `бан 7д 123456789`\n"
            "   • Из репорт-чата в основной чат\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "✅ СНЯТИЕ НАКАЗАНИЙ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "🔓 `анмут` — Снять мут\n"
            "🔓 `анбан` — Снять бан\n"
            "🔓 `анварн` — Снять варн\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "📋 СПИСКИ НАКАЗАНИЙ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "📜 `мутлист` — Список замученных\n"
            "📜 `банлист` — Список забаненных\n"
            "📜 `варнлист` — Список с варнами\n"
            "👥 `персонал` — Список админов и модеров\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "👥 УПРАВЛЕНИЕ ПЕРСОНАЛОМ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "*(Только для создателя чата)*\n\n"
            "⬆️ `выдать модерку` — Назначить модератора\n"
            "⬆️ `выдать админку` — Назначить админа\n"
            "⬇️ `снять модерку` — Снять модератора\n"
            "⬇️ `снять админку` — Снять админа\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "⚙️ НАСТРОЙКИ БОТА\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "*(Только для админов бота и создателя)*\n\n"
            "🔧 `настройки`\n"
            "   └ Изменить лимит варнов и время наказаний\n"
            "   └ Доступно только в админ-чате\n\n"
            "🔗 `привязать репортчат`\n"
            "   └ Настроить чат для репортов (для модераторов)\n"
            "   └ Код отправляется в ЛС\n\n"
            "🔓 `отвязать репортчат`\n"
            "   └ Отвязать текущий репорт-чат\n"
            "   └ Позволяет привязать новый\n\n"
            "🔗 `привязать админчат`\n"
            "   └ Настроить чат для админов и настроек\n"
            "   └ Код отправляется в ЛС\n\n"
            "🔓 `отвязать админчат`\n"
            "   └ Отвязать текущий админ-чат\n"
            "   └ Позволяет привязать новый\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "🤖 АВТОМОДЕРАЦИЯ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "*(Только для админов бота и создателя)*\n\n"
            "🎛️ `автомодерация`\n"
            "   └ Панель управления автомодерацией\n"
            "   └ Включение/выключение функций кнопками\n\n"
            "**Управление запрещенными словами:**\n"
            "📝 `добавить слово [слово] [действие]`\n"
            "   └ Действия: warn, mute, ban\n"
            "   └ Пример: `добавить слово спам warn`\n\n"
            "🗑️ `удалить слово [слово]`\n"
            "   └ Удалить слово из списка\n\n"
            "📋 `список слов`\n"
            "   └ Показать все запрещенные слова\n\n"
            "**Управление разрешенными доменами:**\n"
            "🔗 `добавить домен [домен]`\n"
            "   └ Пример: `добавить домен youtube.com`\n\n"
            "🗑️ `удалить домен [домен]`\n"
            "   └ Удалить домен из разрешенных\n\n"
            "📋 `список доменов`\n"
            "   └ Показать разрешенные домены\n\n"
            "📊 `логи автомодерации`\n"
            "   └ Показать последние действия автомодерации\n\n"
            "**Функции автомодерации:**\n"
            "🚫 **Антиспам** - защита от флуда и повторов\n"
            "🤬 **Фильтр матов** - блокировка нецензурной лексики\n"
            "🛡️ **Антирейд** - защита от массового входа\n"
            "🔗 **Фильтр ссылок** - блокировка ссылок по белому списку\n"
            "🤖 **Капча** - проверка новых пользователей\n"
            "⏳ **Карантин** - ограничения для новичков\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "📊 СИСТЕМА ЛОГИРОВАНИЯ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "*(Только для админов бота и создателя)*\n\n"
            "🗂️ `настроить логирование`\n"
            "   └ Настройка лог-чата\n"
            "   └ Выбор типа: отдельный чат или с темами\n\n"
            "🔍 `найти логи [запрос]`\n"
            "   └ Поиск по различным критериям\n"
            "   └ Пример: `найти логи пользователя 123456789`\n\n"
            "📤 `экспорт логов [формат] [период]`\n"
            "   └ Выгрузка в CSV или JSON\n"
            "   └ Пример: `экспорт логов csv сегодня`\n\n"
            "⚙️ `настройки логирования`\n"
            "   └ Просмотр текущих настроек\n"
            "   └ Статистика логов\n\n"
            "🗑️ `отвязать логчат`\n"
            "   └ Отключить логирование и удалить привязку\n\n"
            "🔄 `статистика логов`\n"
            "   └ Показать статистику логирования\n"
            "   └ Очистка старых записей и последние действия\n\n"
            "**Категории логирования:**\n"
            "🛡️ **Модерация** - все наказания и их отмены\n"
            "💬 **Сообщения** - удаления и редактирования\n"
            "👥 **Участники** - входы, выходы, кики\n"
            "⚙️ **Настройки** - изменения параметров чата\n\n"
            "**Примеры поиска:**\n"
            "• `найти логи пользователя 123456789`\n"
            "• `найти логи действие ban`\n"
            "• `найти логи за сегодня`\n"
            "• `найти логи тип moderation`\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "📨 СИСТЕМА АПЕЛЛЯЦИЙ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "При наказании пользователь получает уведомление в ЛС с кнопкой апелляции.\n"
            "Апелляции приходят в репорт-чат с кнопками:\n"
            "   • Размут / Разбан / Разварн\n"
            "   • Отказать\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "📋 СТРУКТУРА ЧАТОВ\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "🔹 **Репорт-чат** — для модераторов\n"
            "   └ Репорты от пользователей\n"
            "   └ Применение наказаний\n"
            "   └ Апелляции\n\n"
            "🔹 **Админ-чат** — для админов и создателя\n"
            "   └ Настройки бота\n"
            "   └ Управление персоналом\n"
            "   └ Административные команды\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "✨ Удачной модерации!"
        )
    else:
         mod_text = (
            "╔═══════════════════════════╗\n"
            "║   ❌ ДОСТУП ЗАПРЕЩЕН ❌   ║\n"
            "╚═══════════════════════════╝\n\n"
            "У вас нет прав модератора или администратора.\n\n"
            "Используйте команду `помощь` для получения общего списка команд."
        )

    try:
        await bot.send_message(user_id, mod_text, parse_mode="Markdown")
        
        # Удаляем команду из чата, если она была отправлена в группе
        if message.chat.type != types.ChatType.PRIVATE:
            try:
                await message.delete()
            except Exception:
                pass
            
    except BotBlocked:
        await message.reply("❌ Пожалуйста, откройте личные сообщения, чтобы я смог отправить вам помощь.")
    except Exception:
         await message.reply("❌ Не удалось отправить помощь в ЛС. Убедитесь, что бот может писать вам.")

# Обработчик колбэков настроек (ВАЖНО: должен быть ПЕРЕД automod_callback_handler!)
@dp.callback_query_handler(lambda c: c.data and c.data.startswith(('settings_', 'set_', 'automod_settings_', 'automod_set_punishment')))
async def settings_callback_handler(callback_query: types.CallbackQuery):
    logging.info(f"DEBUG MAIN: Перехвачен колбэк настроек: {callback_query.data}")
    await handle_settings_callback(callback_query, bot)

# Обработчик колбэков автомодерации (старая система)
@dp.callback_query_handler(lambda c: c.data and (c.data.startswith('captcha|') or (c.data.startswith('automod_') and not c.data.startswith('automod_settings_') and not c.data.startswith('automod_set_punishment'))))
async def automod_callback_handler(callback_query: types.CallbackQuery):
    logging.info(f"DEBUG AUTOMOD: Перехвачен колбэк автомодерации: {callback_query.data}")
    
    if callback_query.data.startswith('captcha|'):
        data_parts = callback_query.data.split('|')
        user_id = int(data_parts[1])
        selected_answer = int(data_parts[2])
        correct_answer = int(data_parts[3])
        
        if callback_query.from_user.id != user_id:
            await callback_query.answer("❌ Эта капча не для вас!")
            return
        
        if selected_answer == correct_answer:
            # Правильный ответ - снимаем ограничения
            try:
                await bot.restrict_chat_member(
                    callback_query.message.chat.id, user_id,
                    permissions=types.ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True
                    )
                )
                await callback_query.message.delete()
                
                welcome_msg = await bot.send_message(
                    callback_query.message.chat.id,
                    f"✅ [{callback_query.from_user.full_name}](tg://user?id={user_id}) успешно прошел проверку!",
                    parse_mode="Markdown"
                )
                
                await asyncio.sleep(5)
                try:
                    await welcome_msg.delete()
                except:
                    pass
                    
            except BadRequest:
                pass
        else:
            try:
                await bot.kick_chat_member(callback_query.message.chat.id, user_id)
                await bot.unban_chat_member(callback_query.message.chat.id, user_id)
                await callback_query.message.delete()
                
                kick_msg = await bot.send_message(
                    callback_query.message.chat.id,
                    f"❌ [{callback_query.from_user.full_name}](tg://user?id={user_id}) не прошел проверку и был исключен.",
                    parse_mode="Markdown"
                )
                
                await asyncio.sleep(5)
                try:
                    await kick_msg.delete()
                except:
                    pass
                    
            except BadRequest:
                pass
    else:
        await handle_automod_callback(callback_query, bot)

# Обработчик колбэков настройки логирования
@dp.callback_query_handler(lambda c: c.data and c.data.startswith('logsetup_'))
async def log_setup_callback_handler(callback_query: types.CallbackQuery):
    await handle_log_setup_callback(callback_query, bot)

@dp.callback_query_handler(lambda c: c.data and c.data.startswith('appeal_start'))
async def appeal_start_callback_handler(callback_query: types.CallbackQuery):
    logging.info(f"DEBUG: Получен appeal_start callback от {callback_query.from_user.id}: {callback_query.data}")
    await handle_appeal_start(callback_query, bot)

@dp.callback_query_handler(lambda c: c.data and c.data.startswith('appeal_action'))
async def appeal_action_callback_handler(callback_query: types.CallbackQuery):
    logging.info(f"DEBUG: Получен appeal_action callback от {callback_query.from_user.id}: {callback_query.data}")
    await process_appeal_callback(callback_query, bot)

@dp.callback_query_handler(lambda c: c.data and c.data.startswith('help_'))
async def help_callback_handler(callback_query: types.CallbackQuery):
    await handle_help_callback(callback_query)

# Общий обработчик всех callback'ов для отладки (должен быть последним!)
@dp.callback_query_handler()
async def debug_callback_handler(callback_query: types.CallbackQuery):
    logging.info(f"DEBUG GENERAL: Неизвестный колбэк от {callback_query.from_user.id}: {callback_query.data}")
    await callback_query.answer("❌ Неизвестная команда кнопки.")

@dp.message_handler(lambda m: m.text.lower().strip() == 'дебаг автомод')
async def debug_automod_handler(message: types.Message):
    from handlers.automod import get_automod_settings
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    settings = await get_automod_settings(message.chat.id)
    debug_text = f"🔍 **ОТЛАДКА АВТОМОДЕРАЦИИ**\n\n"
    debug_text += f"**Чат ID:** {message.chat.id}\n"
    debug_text += f"**Настройки:**\n"
    for key, value in settings.items():
        debug_text += f"• {key}: {value}\n"
    
    await message.reply(debug_text, parse_mode="Markdown")

# Быстрая настройка автомодерации в основном чате
@dp.message_handler(lambda m: m.text.lower().strip() == 'включить антиспам')
async def enable_antispam_handler(message: types.Message):
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    db.execute(
        "INSERT OR REPLACE INTO AutomodSettings (main_chat_id, antispam_enabled) VALUES (?, ?)",
        (message.chat.id, 1)
    )
    await message.reply("✅ Антиспам включен!")

@dp.message_handler(lambda m: m.text.lower().strip() == 'включить антилинк')
async def enable_antilink_handler(message: types.Message):
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    db.execute(
        "INSERT OR REPLACE INTO AutomodSettings (main_chat_id, antilink_enabled) VALUES (?, ?)",
        (message.chat.id, 1)
    )
    await message.reply("✅ Антилинк включен!")

@dp.message_handler(lambda m: m.text.lower().strip() == 'выключить автомод')
async def disable_automod_handler(message: types.Message):
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    db.execute(
        "DELETE FROM AutomodSettings WHERE main_chat_id = ?",
        (message.chat.id,)
    )
    await message.reply("❌ Автомодерация выключена!")

@dp.message_handler(lambda m: m.text.lower().strip() == 'проверить бд')
async def check_database_handler(message: types.Message):
    """Команда для проверки всех записей в таблице Users"""
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    all_users = db.execute(
        """SELECT user_id, chat_id, warns, mute_until, ban_until, mute_reason, ban_reason, warn_reason 
           FROM Users""",
        fetchall=True
    )
    
    if not all_users:
        await message.reply("📋 Таблица Users пуста.")
        return
    
    result_text = f"📋 **ВСЕ ЗАПИСИ В ТАБЛИЦЕ USERS ({len(all_users)}):**\n\n"
    
    for user_id, chat_id, warns, mute_until, ban_until, mute_reason, ban_reason, warn_reason in all_users:
        result_text += f"👤 **User:** {user_id} | **Chat:** {chat_id}\n"
        result_text += f"⚠️ **Warns:** {warns}\n"
        result_text += f"🔇 **Mute until:** {mute_until}\n"
        result_text += f"🔨 **Ban until:** {ban_until}\n"
        if mute_reason:
            result_text += f"📝 **Mute reason:** {mute_reason}\n"
        if ban_reason:
            result_text += f"📝 **Ban reason:** {ban_reason}\n"
        if warn_reason:
            result_text += f"📝 **Warn reason:** {warn_reason}\n"
        result_text += "\n"
    
    # Разбиваем на части если слишком длинное
    if len(result_text) > 4000:
        parts = [result_text[i:i+4000] for i in range(0, len(result_text), 4000)]
        for part in parts:
            await message.reply(part, parse_mode="Markdown")
    else:
        await message.reply(result_text, parse_mode="Markdown")

@dp.message_handler(lambda m: m.text.lower().strip() == 'проверить баны')
async def check_bans_handler(message: types.Message):
    """Команда для проверки текущих банов в базе данных"""
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    active_bans = db.execute(
        """SELECT user_id, chat_id, ban_until, ban_reason 
           FROM Users 
           WHERE ban_until IS NOT NULL""",
        fetchall=True
    )
    
    if not active_bans:
        await message.reply("📋 Активных банов не найдено.")
        return
    
    result_text = f"📋 **АКТИВНЫЕ БАНЫ ({len(active_bans)}):**\n\n"
    
    from utils import get_moscow_time
    current_time = get_moscow_time().replace(tzinfo=None)
    
    for user_id, chat_id, ban_until, ban_reason in active_bans:
        try:
            ban_end_time = datetime.strptime(ban_until, '%Y-%m-%d %H:%M:%S')
            time_left = ban_end_time - current_time
            
            if time_left.total_seconds() > 0:
                status = f"⏰ Осталось: {time_left}"
            else:
                status = "🔴 ИСТЕК!"
            
            result_text += f"👤 **Пользователь:** {user_id}\n"
            result_text += f"💬 **Чат:** {chat_id}\n"
            result_text += f"📅 **До:** {ban_until}\n"
            result_text += f"📊 **Статус:** {status}\n"
            if ban_reason:
                result_text += f"📝 **Причина:** {ban_reason}\n"
            result_text += "\n"
            
        except Exception as e:
            result_text += f"❌ Ошибка обработки бана {user_id}: {e}\n\n"
    
    await message.reply(result_text, parse_mode="Markdown")

@dp.message_handler(lambda m: m.text.lower().strip() == 'тест автобан')
async def test_auto_unban_handler(message: types.Message):
    """Тестовая команда для проверки автоматического снятия банов"""
    from permissions import is_bot_admin
    
    if not await is_bot_admin(message.chat.id, message.from_user.id, bot):
        return
    
    from handlers.auto_unban import check_expired_bans, check_expired_mutes
    
    await message.reply("🔍 Запускаю проверку истекших наказаний...")
    
    try:
        await check_expired_bans(bot)
        await check_expired_mutes(bot)
        await message.reply("✅ Проверка завершена. Смотрите логи для деталей.")
    except Exception as e:
        await message.reply(f"❌ Ошибка при проверке: {e}")

@dp.message_handler(lambda m: m.text.lower().strip() == 'тест апелляция')
async def test_appeal_handler(message: types.Message):
    """Тестовая команда для проверки апелляций"""
    user_id = message.from_user.id
    chat_id = message.chat.id
    
    keyboard = InlineKeyboardMarkup().add(
        InlineKeyboardButton("✍️ Подать апелляцию", callback_data=f"appeal_start|{chat_id}|{user_id}|ban")
    )
    
    await message.reply(
        f"🧪 **ТЕСТ АПЕЛЛЯЦИИ**\n\n"
        f"Это тестовое сообщение с кнопкой апелляции.\n"
        f"Callback data: `appeal_start|{chat_id}|{user_id}|ban`\n\n"
        f"Нажмите кнопку для проверки:",
        reply_markup=keyboard,
        parse_mode="Markdown"
    )

# Обработчик всех сообщений для автомодерации (ВАЖНО: должен быть ПОСЛЕДНИМ!)
@dp.message_handler(content_types=['text'])
async def all_messages_handler(message: types.Message):
    # Сначала проверяем, не настройки ли это в ЛС
    if message.chat.type == types.ChatType.PRIVATE:
        if await process_settings_input(message, bot):
            return  # Если это настройки, не обрабатываем дальше
    
    # Затем проверяем, не апелляция ли это
    if await process_appeal_input(message, bot):
        return  # Если это апелляция, не обрабатываем автомодерацией
    
    await process_message_automod(message, bot)

async def main():
    """Основная функция запуска бота"""
    start_auto_unban_task(bot)
    logging.info("Фоновая задача автоматического снятия наказаний запущена")
    
    await dp.start_polling()

# --- ЗАПУСК БОТА ---
if __name__ == '__main__':
    try:
        init_db()
        logging.info("База данных инициализирована.")
    except Exception as e:
        logging.error(f"Критическая ошибка при инициализации базы данных: {e}")
        exit()

    try:
        logging.info("Бот запускается...")
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Бот остановлен вручную (KeyboardInterrupt).")
    except Exception as e:
        logging.critical(f"Критическая ошибка при запуске поллинга: {e}", exc_info=True)