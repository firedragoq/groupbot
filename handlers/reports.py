# --- СИСТЕМА РЕПОРТОВ ---

import logging
from datetime import datetime, timedelta
import pytz
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from database import db
from config import DEFAULT_MUTE_DURATION_HOURS, DEFAULT_BAN_DURATION_DAYS

MSK_TZ = pytz.timezone('Europe/Moscow')

def get_moscow_time():
    """Получить текущее время в московском часовом поясе"""
    return datetime.now(MSK_TZ)

async def handle_user_report(message: types.Message, bot):
    """Обработка репорта от пользователя"""
    main_chat_id = message.chat.id
    reported_message = message.reply_to_message
    reported_user = reported_message.from_user
    reporter_user = message.from_user

    settings = db.execute(
        "SELECT report_chat_id, mute_duration_hours, ban_duration_days FROM Chats WHERE main_chat_id = ?", 
        (main_chat_id,), fetchone=True
    )
    
    if not settings or not settings[0]:
        await message.reply("❌ Чат для репортов не привязан.")
        return
    
    report_chat_id = settings[0]
    mute_duration = settings[1] if settings[1] is not None else DEFAULT_MUTE_DURATION_HOURS
    ban_duration = settings[2] if settings[2] is not None else DEFAULT_BAN_DURATION_DAYS

    chat_url = f"https://t.me/c/{str(main_chat_id)[4:]}/{reported_message.message_id}"

    # Кнопки для быстрых действий модераторов
    keyboard = InlineKeyboardMarkup(row_width=3)
    keyboard.row(
        # Передаем время в минутах для универсальности
        InlineKeyboardButton(f"🔨 Бан {ban_duration}д", callback_data=f"mod_ban_{ban_duration*1440}|{main_chat_id}|{reported_user.id}"),
        InlineKeyboardButton(f"🔇 Мут {mute_duration}ч", callback_data=f"mod_mute_{mute_duration*60}|{main_chat_id}|{reported_user.id}"),
        InlineKeyboardButton("🛡️ Варн", callback_data=f"mod_warn|{main_chat_id}|{reported_user.id}")
    )
    keyboard.row(
        InlineKeyboardButton("❌ Удалить сообщение", callback_data=f"mod_delete|{main_chat_id}|{reported_message.message_id}"),
        InlineKeyboardButton("✅ Проверено", callback_data=f"mod_resolved|{main_chat_id}|{reported_user.id}")
    )

    report_parts = message.text.split(maxsplit=1)
    report_reason = report_parts[1] if len(report_parts) > 1 else "Не указана"

    try:
        chat_info = await bot.get_chat(main_chat_id)
        chat_name = chat_info.title
    except:
        chat_name = f"ID: {main_chat_id}"

    report_text = (
        f"🚨 **НОВЫЙ РЕПОРТ** 🚨\n\n"
        f"**Нарушитель:** [{reported_user.full_name}](tg://user?id={reported_user.id}) (`{reported_user.id}`)\n"
        f"**Заявитель:** [{reporter_user.full_name}](tg://user?id={reporter_user.id})\n"
        f"**Чат:** {chat_name}\n"
        f"**Причина:** {report_reason}\n"
        f"[➡️ Перейти к сообщению]({chat_url})\n\n"
        f"**Содержание сообщения:**\n"
        f"`{reported_message.text[:300] if reported_message.text else '[медиа/стикер/файл]'}{'...' if reported_message.text and len(reported_message.text) > 300 else ''}`"
    )
    
    try:
        # 1. Отправка подтверждения в основной чат
        confirmation_msg = await message.reply(
            f"🚨 **Жалоба принята!**\n\n"
            f"Ожидайте рассмотрения администраторами.\n"
            f"Вы пожаловались на пользователя [{reported_user.full_name}](tg://user?id={reported_user.id}).", 
            parse_mode="Markdown"
        )
        main_chat_bot_msg_id = confirmation_msg.message_id
        
        # 2. Отправка в репорт-чат
        report_msg = await bot.send_message(report_chat_id, report_text, reply_markup=keyboard, parse_mode="Markdown")
        report_chat_msg_id = report_msg.message_id
        
        # 3. Сохранение данных для последующего обновления
        db.execute(
            "INSERT INTO ReportedMessages (report_chat_msg_id, main_chat_id, main_chat_bot_msg_id, reported_user_id, reported_user_name) VALUES (?, ?, ?, ?, ?)",
            (report_chat_msg_id, main_chat_id, main_chat_bot_msg_id, reported_user.id, reported_user.full_name)
        )

        logging.info(f"Репорт от {reporter_user.id} на {reported_user.id} в чате {main_chat_id}")

    except Exception as e:
        await message.reply("❌ Произошла ошибка при отправке репорта.")
        logging.error(f"Ошибка при отправке репорта: {e}")

async def handle_report_callback(callback_query: types.CallbackQuery, bot):
    """Обработка кнопок в репорт-чате"""
    data_parts = callback_query.data.split('|')
    action_data = data_parts[0]
    main_chat_id = int(data_parts[1])
    
    from permissions import is_moderator_or_admin
    if not await is_moderator_or_admin(main_chat_id, callback_query.from_user.id, bot):
        await callback_query.answer("❌ У вас нет прав модератора для этого действия.")
        return
    
    try:
        if action_data.startswith('mod_ban_'):
            # Бан на определенное время
            duration_minutes = int(action_data.split('_')[2])
            target_user_id = int(data_parts[2])
            
            from datetime import timedelta
            until_date = get_moscow_time() + timedelta(minutes=duration_minutes)
            
            await bot.kick_chat_member(main_chat_id, target_user_id, until_date=until_date)
            
            # Записываем в БД (в московском времени)
            ban_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, ban_until, ban_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, ban_until_str, "Репорт")
            )
            
            from handlers.logging_system import log_action
            await log_action(main_chat_id, 'moderation', 'ban', callback_query.from_user.id, target_user_id, reason="Репорт")
            
            # Уведомляем пользователя о наказании с кнопкой апелляции
            from handlers.moderation import notify_user_and_offer_appeal
            duration_text = f"{duration_minutes // 1440} дн." if duration_minutes >= 1440 else f"{duration_minutes // 60} ч"
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'ban', duration_text, "Репорт", bot)
            
            duration_text = f"{duration_minutes // 1440}д" if duration_minutes >= 1440 else f"{duration_minutes // 60}ч"
            await callback_query.answer(f"✅ Пользователь забанен на {duration_text}")
            
        elif action_data.startswith('mod_mute_'):
            # Мут на определенное время
            duration_minutes = int(action_data.split('_')[2])
            target_user_id = int(data_parts[2])
            
            from datetime import timedelta
            until_date = get_moscow_time() + timedelta(minutes=duration_minutes)
            
            await bot.restrict_chat_member(
                main_chat_id, target_user_id,
                permissions=types.ChatPermissions(can_send_messages=False),
                until_date=until_date
            )
            
            # Записываем в БД (в московском времени)
            mute_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, mute_until, mute_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, mute_until_str, "Репорт")
            )
            
            from handlers.logging_system import log_action
            await log_action(main_chat_id, 'moderation', 'mute', callback_query.from_user.id, target_user_id, reason="Репорт")
            
            # Уведомляем пользователя о наказании с кнопкой апелляции
            from handlers.moderation import notify_user_and_offer_appeal
            duration_text = f"{duration_minutes // 60} ч" if duration_minutes >= 60 else f"{duration_minutes} мин"
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'mute', duration_text, "Репорт", bot)
            
            duration_text = f"{duration_minutes // 60}ч" if duration_minutes >= 60 else f"{duration_minutes}м"
            await callback_query.answer(f"✅ Пользователь замучен на {duration_text}")
            
        elif action_data == 'mod_warn':
            target_user_id = int(data_parts[2])
            
            current_warns = db.execute(
                "SELECT warns FROM Users WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id), fetchone=True
            )
            warns = (current_warns[0] if current_warns else 0) + 1
            
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, warns, warn_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, warns, "Репорт")
            )
            
            from handlers.logging_system import log_action
            await log_action(main_chat_id, 'moderation', 'warn', callback_query.from_user.id, target_user_id, reason="Репорт")
            
            # Уведомляем пользователя о наказании с кнопкой апелляции
            from handlers.moderation import notify_user_and_offer_appeal
            from config import WARN_LIMIT
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'warn', f"{warns}/{WARN_LIMIT}", "Репорт", bot)
            
            await callback_query.answer(f"✅ Выдан варн ({warns})")
            
        elif action_data == 'mod_delete':
            message_id = int(data_parts[2])
            
            try:
                await bot.delete_message(main_chat_id, message_id)
                
                from handlers.logging_system import log_action
                await log_action(main_chat_id, 'message', 'delete', callback_query.from_user.id, target_message_id=message_id, reason="Репорт")
                
                await callback_query.answer("✅ Сообщение удалено")
            except Exception as e:
                await callback_query.answer(f"❌ Не удалось удалить сообщение: {e}")
                
        elif action_data == 'mod_resolved':
            # Репорт рассмотрен без действий
            await callback_query.answer("✅ Репорт отмечен как рассмотренный")
        
        try:
            try:
                user_info = await bot.get_chat_member(main_chat_id, target_user_id if 'target_user_id' in locals() else int(data_parts[2]))
                user_name = user_info.user.full_name
                user_id_display = target_user_id if 'target_user_id' in locals() else int(data_parts[2])
            except:
                user_name = "Неизвестный пользователь"
                user_id_display = target_user_id if 'target_user_id' in locals() else int(data_parts[2])
            
            action_text = ""
            main_chat_action_text = ""
            if action_data.startswith('mod_ban_'):
                duration_minutes = int(action_data.split('_')[2])
                duration_text = f"{duration_minutes // 1440} дн." if duration_minutes >= 1440 else f"{duration_minutes // 60} ч"
                action_text = f"🔨 **ЗАБАНЕН** на {duration_text}"
                main_chat_action_text = f"🔨 **забанен** на {duration_text}"
            elif action_data.startswith('mod_mute_'):
                duration_minutes = int(action_data.split('_')[2])
                duration_text = f"{duration_minutes // 60} ч" if duration_minutes >= 60 else f"{duration_minutes} мин"
                action_text = f"🔇 **ЗАМУЧЕН** на {duration_text}"
                main_chat_action_text = f"🔇 **замучен** на {duration_text}"
            elif action_data == 'mod_warn':
                action_text = f"⚠️ **ПОЛУЧИЛ ВАРН**"
                main_chat_action_text = f"⚠️ **получил варн**"
            elif action_data == 'mod_delete':
                action_text = f"🗑️ **СООБЩЕНИЕ УДАЛЕНО**"
                main_chat_action_text = f"🗑️ **сообщение удалено**"
            elif action_data == 'mod_resolved':
                action_text = f"✅ **РЕПОРТ РАССМОТРЕН** (без наказания)"
                main_chat_action_text = f"✅ **репорт рассмотрен** (нарушения не найдено)"
            
            try:
                report_data = db.execute(
                    "SELECT main_chat_id, main_chat_bot_msg_id FROM ReportedMessages WHERE report_chat_msg_id = ?",
                    (callback_query.message.message_id,), fetchone=True
                )
                
                if report_data:
                    main_chat_id_from_db, main_chat_bot_msg_id = report_data
                    
                    # Формируем обновленный текст для основного чата
                    updated_main_text = (
                        f"✅ **ЖАЛОБА РАССМОТРЕНА**\n\n"
                        f"👤 **Нарушитель:** [{user_name}](tg://user?id={user_id_display})\n"
                        f"🎯 **Результат:** {main_chat_action_text}\n"
                        f"👨‍💼 **Модератор:** {callback_query.from_user.full_name}\n"
                        f"📅 **Время:** {get_moscow_time().strftime('%d.%m.%Y %H:%M')}"
                    )
                    
                    await bot.edit_message_text(
                        chat_id=main_chat_id_from_db,
                        message_id=main_chat_bot_msg_id,
                        text=updated_main_text,
                        parse_mode="Markdown"
                    )
                    
                    logging.info(f"Обновлено сообщение о репорте в основном чате {main_chat_id_from_db}")
                    
            except Exception as e:
                logging.error(f"Ошибка при обновлении сообщения в основном чате: {e}")
            
            # Формируем обновленный текст для репорт-чата
            original_text = callback_query.message.text
            updated_text = (
                f"{original_text}\n\n"
                f"{'═' * 50}\n"
                f"📋 **РЕПОРТ ОБРАБОТАН**\n\n"
                f"👤 **Нарушитель:** [{user_name}](tg://user?id={user_id_display})\n"
                f"🎯 **Действие:** {action_text}\n"
                f"👨‍💼 **Модератор:** [{callback_query.from_user.full_name}](tg://user?id={callback_query.from_user.id})\n"
                f"📅 **Время:** {get_moscow_time().strftime('%d.%m.%Y %H:%M')}"
            )
            
            await callback_query.message.edit_text(updated_text, parse_mode="Markdown", reply_markup=None)
            
        except Exception as e:
            logging.error(f"Ошибка при обновлении сообщения репорта: {e}")
            # Если не удалось обновить, просто убираем кнопки
            try:
                await callback_query.message.edit_reply_markup(reply_markup=None)
            except:
                pass
        
    except Exception as e:
        await callback_query.answer(f"❌ Ошибка: {e}")
        logging.error(f"Ошибка при обработке репорта: {e}")