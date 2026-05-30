# --- ОБРАБОТЧИК КОМАНДЫ /START ---

from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BotBlocked, Unauthorized
from database import db
import logging

async def handle_start_command(message: types.Message, bot):
    """Обработчик команды /start в личных сообщениях"""
    if message.chat.type != types.ChatType.PRIVATE:
        return
    
    args = message.get_args()
    if args and args.startswith('appeal_'):
        # Формат: appeal_chat_id_user_id_punishment_type
        try:
            parts = args.split('_')
            if len(parts) >= 4:
                chat_id = int(parts[1])
                user_id = int(parts[2])
                punishment_type = parts[3]
                
                if user_id != message.from_user.id:
                    await message.reply("❌ Эта апелляция предназначена для другого пользователя.")
                    return
                
                pending = db.execute(
                    "SELECT 1 FROM Appeals WHERE user_id = ? AND main_chat_id = ? AND status = 'pending'",
                    (user_id, chat_id), fetchone=True
                )
                if pending:
                    await message.reply("❌ Ваша апелляция уже находится на рассмотрении.")
                    return
                
                try:
                    chat_info = await bot.get_chat(chat_id)
                    chat_name = chat_info.title
                except:
                    chat_name = f"ID: {chat_id}"
                
                punishment_reason = None
                if punishment_type == 'mute':
                    reason_data = db.execute(
                        "SELECT mute_reason FROM Users WHERE user_id = ? AND chat_id = ?",
                        (user_id, chat_id), fetchone=True
                    )
                    if reason_data:
                        punishment_reason = reason_data[0]
                elif punishment_type == 'ban':
                    reason_data = db.execute(
                        "SELECT ban_reason FROM Users WHERE user_id = ? AND chat_id = ?",
                        (user_id, chat_id), fetchone=True
                    )
                    if reason_data:
                        punishment_reason = reason_data[0]
                elif punishment_type == 'warn':
                    reason_data = db.execute(
                        "SELECT warn_reason FROM Users WHERE user_id = ? AND chat_id = ?",
                        (user_id, chat_id), fetchone=True
                    )
                    if reason_data:
                        punishment_reason = reason_data[0]
                
                keyboard = InlineKeyboardMarkup().add(
                    InlineKeyboardButton("✍️ Подать апелляцию", callback_data=f"appeal_start|{chat_id}|{user_id}|{punishment_type}")
                )
                
                reason_text = f"Причина наказания: {punishment_reason}\n" if punishment_reason else ""
                
                await message.reply(
                    f"🚫 **УВЕДОМЛЕНИЕ О НАКАЗАНИИ**\n\n"
                    f"Вы получили наказание в чате **{chat_name}**:\n"
                    f"Тип: **{punishment_type.upper()}**\n"
                    f"{reason_text}\n"
                    f"Если вы считаете, что наказание было выдано ошибочно, нажмите кнопку ниже для подачи апелляции:",
                    reply_markup=keyboard,
                    parse_mode="Markdown"
                )
                return
        except Exception as e:
            logging.error(f"Ошибка при обработке параметров апелляции: {e}")
    
    user_name = message.from_user.first_name
    
    start_text = (
        f"👋 **Привет, {user_name}!**\n\n"
        "Я — **Модераторский Бот** для управления Telegram-чатами.\n"
        "Помогаю поддерживать порядок, обрабатывать жалобы и управлять наказаниями.\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🤖 **О БОТЕ**\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "**Возможности:**\n"
        "• 🛡️ Система наказаний (мут, бан, варн)\n"
        "• 📨 Обработка репортов от пользователей\n"
        "• ⚖️ Система апелляций\n"
        "• 👥 Управление персоналом\n"
        "• ⚙️ Гибкие настройки модерации\n"
        "• 🔗 Автоматические одноразовые ссылки\n"
        "• 📊 Списки наказаний\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "👨‍💻 **СОЗДАТЕЛЬ**\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "Разработчик: @firedragoq\n"
        "Версия: 2.0\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📚 **КОМАНДЫ**\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "🔹 `помощь` или `/help`\n"
        "   └ Общая справка для всех пользователей\n\n"
        "🔹 `помощь модер` или `/help_mod`\n"
        "   └ Справка для модераторов и админов\n\n"
        "🔹 `репорт [причина]`\n"
        "   └ Пожаловаться на сообщение\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🚀 **НАЧАЛО РАБОТЫ**\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "1️⃣ Добавьте меня в свой чат\n"
        "2️⃣ Выдайте мне права администратора\n"
        "3️⃣ Используйте `привязать репортчат` для настройки\n"
        "4️⃣ Используйте `привязать админчат` для админ-панели\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "💡 **Совет:** Используйте команду `помощь` в чате, чтобы увидеть доступные команды!\n\n"
        "✨ Удачной модерации!"
    )
    
    await message.reply(start_text, parse_mode="Markdown")