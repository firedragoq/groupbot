# --- СИСТЕМА АПЕЛЛЯЦИЙ ---

import logging
from datetime import datetime
import pytz
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BadRequest, BotBlocked
from database import db
from permissions import is_moderator_or_admin
from utils import generate_chat_invite_link, get_moscow_time

async def handle_appeal_start(callback_query: types.CallbackQuery, bot):
    """Обработка начала подачи апелляции"""
    logging.info(f"DEBUG: Получен callback appeal_start от пользователя {callback_query.from_user.id}")
    logging.info(f"DEBUG: Callback data: {callback_query.data}")
    
    # data: appeal_start|chat_id|user_id|punishment_type
    data = callback_query.data.split('|')
    _, main_chat_id_str, user_id_str, punishment_type = data
    main_chat_id = int(main_chat_id_str)
    user_id = int(user_id_str)
    
    logging.info(f"DEBUG: Parsed data - chat_id: {main_chat_id}, user_id: {user_id}, punishment: {punishment_type}")
    
    if callback_query.from_user.id != user_id:
        logging.info(f"DEBUG: Пользователь {callback_query.from_user.id} пытается подать апелляцию за {user_id}")
        await callback_query.answer("❌ Эта апелляция предназначена для другого пользователя.")
        return
    
    # 1. Проверка: Апелляция уже подана?
    pending = db.execute(
        "SELECT 1 FROM Appeals WHERE user_id = ? AND main_chat_id = ? AND status = 'pending'",
        (user_id, main_chat_id), fetchone=True
    )
    if pending:
        logging.info(f"DEBUG: У пользователя {user_id} уже есть активная апелляция для чата {main_chat_id}")
        await callback_query.answer("❌ Ваша апелляция уже находится на рассмотрении.")
        return
        
    # 2. Перевод пользователя в состояние ожидания причины апелляции
    state = f'awaiting_appeal_{punishment_type}'
    db.execute(
        "INSERT OR REPLACE INTO Staff (user_id, chat_id, role) VALUES (?, ?, ?)",
        (user_id, main_chat_id, state)
    )
    
    logging.info(f"DEBUG: Пользователь {user_id} переведен в состояние {state}")

    await callback_query.message.edit_text(
        f"📝 **ПОДАЧА АПЕЛЛЯЦИИ**\n\n"
        f"**Наказание:** {punishment_type.upper()}\n\n"
        f"Пожалуйста, введите причину, по которой вы считаете наказание несправедливым или ошибочным.\n\n"
        f"Ваше следующее сообщение будет отправлено администраторам для рассмотрения.",
        parse_mode="Markdown",
        reply_markup=None 
    )
    await callback_query.answer("Введите причину апелляции...")
    logging.info(f"DEBUG: Отправлен запрос на ввод причины апелляции пользователю {user_id}")

async def process_appeal_input(message: types.Message, bot):
    """Обработка ввода причины апелляции"""
    user_id = message.from_user.id
    
    state_info = db.execute(
        "SELECT chat_id, role FROM Staff WHERE user_id = ? AND role LIKE 'awaiting_appeal_%'",
        (user_id,), fetchone=True
    )
    
    if not state_info:
        return False
    
    main_chat_id, state = state_info
    punishment_type = state.split('_')[-1]
    appeal_reason = message.text.strip()
    
    if not appeal_reason:
        await message.reply("❌ Пожалуйста, введите текст апелляции.")
        return True
        
    settings = db.execute("SELECT report_chat_id FROM Chats WHERE main_chat_id = ?", (main_chat_id,), fetchone=True)
    if not settings or not settings[0]:
        await message.reply("❌ Не удалось найти привязанный репорт-чат. Обратитесь к создателю чата.")
        db.execute("DELETE FROM Staff WHERE user_id = ? AND role LIKE 'awaiting_appeal_%'", (user_id,))
        return True
        
    report_chat_id = settings[0]
    
    punishment_reason = None
    if punishment_type == 'mute':
        reason_data = db.execute("SELECT mute_reason FROM Users WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id), fetchone=True)
        punishment_reason = reason_data[0] if reason_data else None
    elif punishment_type == 'ban':
        reason_data = db.execute("SELECT ban_reason FROM Users WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id), fetchone=True)
        punishment_reason = reason_data[0] if reason_data else None
    elif punishment_type == 'warn':
        reason_data = db.execute("SELECT warn_reason FROM Users WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id), fetchone=True)
        punishment_reason = reason_data[0] if reason_data else None
    
    keyboard = InlineKeyboardMarkup(row_width=2)
    keyboard.row(
        InlineKeyboardButton("✅ Размут", callback_data=f"appeal_action|{main_chat_id}|{user_id}|unmute|{punishment_type}"),
        InlineKeyboardButton("✅ Разбан", callback_data=f"appeal_action|{main_chat_id}|{user_id}|unban|{punishment_type}")
    )
    keyboard.row(
        InlineKeyboardButton("✅ Разварн", callback_data=f"appeal_action|{main_chat_id}|{user_id}|unwarn|{punishment_type}"),
        InlineKeyboardButton("❌ Отказать", callback_data=f"appeal_action|{main_chat_id}|{user_id}|reject|{punishment_type}")
    )
    
    try:
        chat_info = await bot.get_chat(main_chat_id)
        chat_name = chat_info.title
    except:
        chat_name = f"ID: {main_chat_id}"
    
    punishment_reason_text = f"**Причина наказания:** {punishment_reason}\n" if punishment_reason else ""
    
    appeal_text = (
        f"📬 **НОВАЯ АПЕЛЛЯЦИЯ**\n\n"
        f"**Пользователь:** [{message.from_user.full_name}](tg://user?id={user_id})\n"
        f"**Чат:** {chat_name}\n"
        f"**Наказание:** {punishment_type.upper()}\n"
        f"{punishment_reason_text}\n"
        f"**Причина апелляции:**\n"
        f"```\n{appeal_reason}\n```"
    )

    try:
        report_msg = await bot.send_message(report_chat_id, appeal_text, reply_markup=keyboard, parse_mode="Markdown")
        report_chat_msg_id = report_msg.message_id
        
        db.execute(
            "INSERT INTO Appeals (main_chat_id, report_chat_msg_id, user_id, punishment_type, appeal_reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (main_chat_id, report_chat_msg_id, user_id, punishment_type, appeal_reason, get_moscow_time().strftime('%Y-%m-%d %H:%M:%S'))
        )
        
        db.execute("DELETE FROM Staff WHERE user_id = ? AND role LIKE 'awaiting_appeal_%'", (user_id,))
        
        await message.reply("✅ Ваша апелляция отправлена администраторам на рассмотрение.")
        return True

    except Exception as e:
        await message.reply(f"❌ Произошла ошибка при отправке апелляции: {e}")
        logging.error(f"Ошибка при отправке апелляции: {e}")
        return True

async def process_appeal_callback(callback_query: types.CallbackQuery, bot):
    """Обработка решения модератора по апелляции"""
    # data: appeal_action|main_chat_id|user_id|action_type|original_punishment_type
    data = callback_query.data.split('|')
    _, main_chat_id_str, user_id_str, action_type, original_punishment_type = data
    main_chat_id = int(main_chat_id_str)
    user_id = int(user_id_str)
    mod_user = callback_query.from_user
    appeal_message = callback_query.message
    
    # 1. Проверка прав
    if not await is_moderator_or_admin(main_chat_id, mod_user.id, bot):
        await callback_query.answer("❌ У вас нет прав модератора для обработки апелляций в этом чате.")
        return
        
    # 2. Проверка статуса
    appeal_data = db.execute(
        "SELECT punishment_type, status FROM Appeals WHERE report_chat_msg_id = ?", 
        (appeal_message.message_id,), fetchone=True
    )
    
    if not appeal_data or appeal_data[1] != 'pending':
        await callback_query.answer("❌ Эта апелляция уже обработана.")
        try: 
            await appeal_message.edit_reply_markup(reply_markup=None)
        except: 
            pass
        return
        
    # 3. Проверка на соответствие (чтобы не разбанить того, кто получил мут)
    if action_type == 'unmute' and original_punishment_type != 'mute':
        await callback_query.answer(f"❌ Нельзя использовать 'Размут' для наказания типа '{original_punishment_type}'.")
        return
    if action_type == 'unban' and original_punishment_type != 'ban':
        await callback_query.answer(f"❌ Нельзя использовать 'Разбан' для наказания типа '{original_punishment_type}'.")
        return
    if action_type == 'unwarn' and original_punishment_type != 'warn':
        await callback_query.answer(f"❌ Нельзя использовать 'Разварн' для наказания типа '{original_punishment_type}'.")
        return

    try:
        if action_type == 'reject':
            db.execute(
                "UPDATE Appeals SET status = 'rejected' WHERE report_chat_msg_id = ?", 
                (appeal_message.message_id,)
            )
            final_text = f"❌ **АПЕЛЛЯЦИЯ ОТКЛОНЕНА** модератором [{mod_user.full_name}](tg://user?id={mod_user.id})."
            await notify_user_appeal_result(user_id, main_chat_id, original_punishment_type, 'rejected', mod_user.full_name, bot)
            
        else:
            # СНЯТЬ НАКАЗАНИЕ (Размут/Разбан/Разварн)
            if action_type == 'unmute':
                await bot.restrict_chat_member(
                    main_chat_id, user_id, 
                    permissions=types.ChatPermissions(
                        can_send_messages=True, 
                        can_send_media_messages=True, 
                        can_send_polls=True, 
                        can_send_stickers=True, 
                        can_send_other_messages=True, 
                        can_add_web_page_previews=True
                    )
                )
                db.execute("UPDATE Users SET mute_until = NULL WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id))
            
            elif action_type == 'unban':
                await bot.unban_chat_member(main_chat_id, user_id)
                db.execute("UPDATE Users SET ban_until = NULL WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id))
                
            elif action_type == 'unwarn':
                db.execute("UPDATE Users SET warns = 0 WHERE user_id = ? AND chat_id = ?", (user_id, main_chat_id))
            
            db.execute(
                "UPDATE Appeals SET status = 'resolved' WHERE report_chat_msg_id = ?", 
                (appeal_message.message_id,)
            )
            final_text = f"✅ **АПЕЛЛЯЦИЯ ОДОБРЕНА** модератором [{mod_user.full_name}](tg://user?id={mod_user.id}).\nНаказание {original_punishment_type.upper()} было снято."
            await notify_user_appeal_result(user_id, main_chat_id, original_punishment_type, 'resolved', mod_user.full_name, bot)

        # 4. Редактируем сообщение в репорт-чате
        try:
            user_info = await bot.get_chat_member(main_chat_id, user_id)
            user_name = user_info.user.full_name
        except:
            user_name = f"ID: {user_id}"
        
        review_date = get_moscow_time().strftime('%d.%m.%Y %H:%M')
        
        original_text_parts = appeal_message.text.split('**Причина апелляции:**')
        header_part = original_text_parts[0].strip()
        appeal_reason_part = original_text_parts[1].strip() if len(original_text_parts) > 1 else "Не указана"
        
        new_text = (
            f"{header_part}\n"
            f"**Причина апелляции:**\n"
            f"{appeal_reason_part}\n\n"
            f"{'═' * 50}\n"
            f"📋 **АПЕЛЛЯЦИЯ РАССМОТРЕНА**\n\n"
            f"{final_text}\n"
            f"**Рассмотрел:** [{mod_user.full_name}](tg://user?id={mod_user.id})\n"
            f"**Дата:** {review_date}\n"
            f"**Пользователь:** [{user_name}](tg://user?id={user_id})"
        )
        
        await appeal_message.edit_text(
            new_text,
            parse_mode="Markdown",
            reply_markup=None 
        )
        
        await callback_query.answer("✅ Апелляция обработана и сообщение обновлено.")

    except BadRequest as e:
        error_msg = str(e)
        if 'not an administrator' in error_msg.lower() or 'not enough rights' in error_msg.lower():
            await callback_query.answer("❌ У меня нет прав администратора для снятия этого наказания.")
        elif 'user is not restricted' in error_msg.lower() or 'user is not banned' in error_msg.lower():
            # Наказание уже снято, завершаем апелляцию как "resolved"
            db.execute(
                "UPDATE Appeals SET status = 'resolved' WHERE report_chat_msg_id = ?", 
                (appeal_message.message_id,)
            )
            await notify_user_appeal_result(user_id, main_chat_id, original_punishment_type, 'resolved', mod_user.full_name, bot)
            
            try:
                user_info = await bot.get_chat_member(main_chat_id, user_id)
                user_name = user_info.user.full_name
            except:
                user_name = f"ID: {user_id}"
            
            review_date = get_moscow_time().strftime('%d.%m.%Y %H:%M')
            
            original_text_parts = appeal_message.text.split('**Причина апелляции:**')
            header_part = original_text_parts[0].strip()
            appeal_reason_part = original_text_parts[1].strip() if len(original_text_parts) > 1 else "Не указана"
            
            new_text = (
                f"{header_part}\n"
                f"**Причина апелляции:**\n"
                f"{appeal_reason_part}\n\n"
                f"{'═' * 50}\n"
                f"📋 **АПЕЛЛЯЦИЯ РАССМОТРЕНА**\n\n"
                f"✅ **АПЕЛЛЯЦИЯ ОДОБРЕНА** модератором [{mod_user.full_name}](tg://user?id={mod_user.id}).\n"
                f"Наказание {original_punishment_type.upper()} уже было снято ранее.\n"
                f"**Рассмотрел:** [{mod_user.full_name}](tg://user?id={mod_user.id})\n"
                f"**Дата:** {review_date}\n"
                f"**Пользователь:** [{user_name}](tg://user?id={user_id})"
            )
            
            await appeal_message.edit_text(
                new_text,
                parse_mode="Markdown",
                reply_markup=None 
            )
            
            await callback_query.answer("✅ Апелляция одобрена (наказание уже было снято).")
        else:
            await callback_query.answer(f"❌ Ошибка: {error_msg}")
            logging.error(f"Ошибка при обработке апелляции: {e}")
    except Exception as e:
        await callback_query.answer(f"❌ Произошла ошибка при обработке апелляции.")
        logging.error(f"Ошибка при обработке апелляции: {e}")

async def notify_user_appeal_result(user_id: int, chat_id: int, punishment_type: str, status: str, mod_name: str, bot):
    """Уведомляет пользователя о результате рассмотрения апелляции"""
    try:
        chat_info = await bot.get_chat(chat_id)
        
        # Экранируем специальные символы для Markdown
        def escape_markdown(text):
            """Экранирует специальные символы Markdown"""
            special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
            for char in special_chars:
                text = text.replace(char, f'\\{char}')
            return text
        
        safe_chat_title = escape_markdown(chat_info.title)
        safe_mod_name = escape_markdown(mod_name)
        
        if status == 'resolved':
            if punishment_type == 'ban':
                # Генерируем одноразовую ссылку для конкретного пользователя
                link = await generate_chat_invite_link(chat_id, user_id, bot)
                link_text = f"\n\n🔗 **Одноразовая ссылка для вступления:**\n{link}\n\n⚠️ Эта ссылка:\n• Действительна только для вас\n• Работает только 1 раз\n• Истекает через 24 часа" if link else "\n\n❌ Ошибка: Не удалось получить ссылку для вступления в чат\\."
                
                message_text = (
                    f"✅ **РЕШЕНИЕ ПО АПЕЛЛЯЦИИ**\n\n"
                    f"Ваше наказание \\({punishment_type.upper()}\\) в чате **{safe_chat_title}** было СНЯТО администратором {safe_mod_name}\\.\n"
                    f"Вы были разбанены и можете вернуться в чат\\.{link_text}"
                )
            else:
                message_text = (
                    f"✅ **РЕШЕНИЕ ПО АПЕЛЛЯЦИИ**\n\n"
                    f"Ваше наказание \\({punishment_type.upper()}\\) в чате **{safe_chat_title}** было СНЯТО администратором {safe_mod_name}\\."
                )
        else:
            message_text = (
                f"❌ **РЕШЕНИЕ ПО АПЕЛЛЯЦИИ**\n\n"
                f"Ваша апелляция по наказанию \\({punishment_type.upper()}\\) в чате **{safe_chat_title}** была ОТКЛОНЕНА администратором {safe_mod_name}\\.\n"
                f"Наказание остается в силе\\."
            )
            
        await bot.send_message(user_id, message_text, parse_mode="MarkdownV2")
    except BotBlocked:
        logging.info(f"Не удалось уведомить пользователя {user_id} о результате апелляции - бот заблокирован.")
    except Exception as e:
        logging.error(f"Ошибка при уведомлении о результате апелляции {user_id}: {e}")
        # Если MarkdownV2 не работает, попробуем без форматирования
        try:
            chat_info = await bot.get_chat(chat_id)
            if status == 'resolved':
                if punishment_type == 'ban':
                    link = await generate_chat_invite_link(chat_id, user_id, bot)
                    link_text = f"\n\n🔗 Одноразовая ссылка для вступления:\n{link}\n\n⚠️ Эта ссылка:\n• Действительна только для вас\n• Работает только 1 раз\n• Истекает через 24 часа" if link else "\n\n❌ Ошибка: Не удалось получить ссылку для вступления в чат."
                    
                    message_text = (
                        f"✅ РЕШЕНИЕ ПО АПЕЛЛЯЦИИ\n\n"
                        f"Ваше наказание ({punishment_type.upper()}) в чате \"{chat_info.title}\" было СНЯТО администратором {mod_name}.\n"
                        f"Вы были разбанены и можете вернуться в чат.{link_text}"
                    )
                else:
                    message_text = (
                        f"✅ РЕШЕНИЕ ПО АПЕЛЛЯЦИИ\n\n"
                        f"Ваше наказание ({punishment_type.upper()}) в чате \"{chat_info.title}\" было СНЯТО администратором {mod_name}."
                    )
            else:
                message_text = (
                    f"❌ РЕШЕНИЕ ПО АПЕЛЛЯЦИИ\n\n"
                    f"Ваша апелляция по наказанию ({punishment_type.upper()}) в чате \"{chat_info.title}\" была ОТКЛОНЕНА администратором {mod_name}.\n"
                    f"Наказание остается в силе."
                )
            
            await bot.send_message(user_id, message_text)
        except Exception as e2:
            logging.error(f"Критическая ошибка при отправке уведомления пользователю {user_id}: {e2}")