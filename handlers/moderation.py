# --- ОБРАБОТЧИКИ МОДЕРАЦИИ ---

import asyncio
import logging
import re
import pytz
from datetime import datetime, timedelta
from aiogram import types
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.exceptions import BadRequest, BotBlocked, Unauthorized
from database import db
from utils import parse_time_duration, extract_reason_from_command, get_moscow_time
from permissions import is_moderator_or_admin
from config import DEFAULT_MUTE_DURATION_HOURS, DEFAULT_BAN_DURATION_DAYS, DEFAULT_WARN_DURATION_DAYS, WARN_LIMIT
from handlers.logging_system import log_action

async def get_target_user(message: types.Message, bot) -> tuple[int | None, str | None]:
    """Извлекает ID и полное имя целевого пользователя."""
    if message.reply_to_message:
        target_user = message.reply_to_message.from_user
        return target_user.id, target_user.full_name

    user_id = None
    for entity in message.entities or []:
        if entity.type in ['text_mention', 'mention'] and entity.user:
            return entity.user.id, entity.user.full_name
            
    args_list = message.text.lower().strip().split()[1:]
    
    for arg in args_list:
        if parse_time_duration(arg):
            continue
        if re.match(r'^\d+$', arg):
            try:
                possible_id = int(arg)
                if possible_id > 10000: 
                    user_id = possible_id
                    break
            except ValueError:
                continue

    if user_id:
        try:
            member = await bot.get_chat_member(message.chat.id, user_id)
            user_name = member.user.full_name
            return user_id, user_name
        except BadRequest:
             return user_id, f"ID: {user_id} (Вне чата/Неизвестный)"
        except Exception:
            return user_id, f"ID: {user_id} (Неизвестный)"

    return None, None

async def notify_user_and_offer_appeal(user_id: int, chat_id: int, punishment_type: str, punishment_text: str, reason: str, bot):
    """Отправляет пользователю уведомление о наказании с кнопкой апелляции."""
    chat_info = await bot.get_chat(chat_id)
    
    keyboard = InlineKeyboardMarkup().add(
        InlineKeyboardButton("✍️ Подать апелляцию", callback_data=f"appeal_start|{chat_id}|{user_id}|{punishment_type}")
    )
    
    reason_text = f"Причина: {reason}\n" if reason else ""
    
    try:
        await bot.send_message(
            user_id,
            f"🚫 **УВЕДОМЛЕНИЕ О НАКАЗАНИИ**\n\n"
            f"Вы получили наказание в чате **{chat_info.title}**:\n"
            f"Тип: **{punishment_type.upper()}**\n"
            f"Длительность/Статус: {punishment_text}\n"
            f"{reason_text}\n"
            f"Если вы считаете, что наказание было выдано ошибочно, вы можете подать апелляцию:",
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
    except (BotBlocked, Unauthorized):
        logging.info(f"Не удалось уведомить пользователя {user_id} - бот заблокирован или нет диалога. Отправляем в чат.")
        # Если бот заблокирован или нет диалога, отправляем уведомление в чат с кнопкой для начала диалога
        try:
            try:
                user_info = await bot.get_chat_member(chat_id, user_id)
                user_name = user_info.user.full_name
                user_mention = f"[{user_name}](tg://user?id={user_id})"
            except:
                user_mention = f"Пользователь (ID: {user_id})"
            
            bot_info = await bot.get_me()
            start_keyboard = InlineKeyboardMarkup().add(
                InlineKeyboardButton("💬 Начать диалог с ботом", url=f"https://t.me/{bot_info.username}?start=appeal_{chat_id}_{user_id}_{punishment_type}")
            )
            
            await bot.send_message(
                chat_id,
                f"🚫 **УВЕДОМЛЕНИЕ О НАКАЗАНИИ**\n\n"
                f"{user_mention}, вы получили наказание:\n"
                f"Тип: **{punishment_type.upper()}**\n"
                f"Длительность/Статус: {punishment_text}\n"
                f"{reason_text}\n"
                f"⚠️ Чтобы подать апелляцию, начните диалог с ботом, нажав на кнопку ниже:",
                reply_markup=start_keyboard,
                parse_mode="Markdown"
            )
        except Exception as e:
            logging.error(f"Не удалось отправить уведомление в чат: {e}")
    except Exception as e:
        logging.error(f"Ошибка при уведомлении о наказании {user_id}: {e}")

async def handle_text_moderation_commands(message: types.Message, bot):
    """Обработка текстовых команд модерации"""
    current_chat_id = message.chat.id
    mod_user_id = message.from_user.id
    mod_user_name = message.from_user.full_name
    
    # Сначала проверяем, является ли текущий чат репортчатом
    main_chat_data = db.execute(
        "SELECT main_chat_id FROM Chats WHERE report_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    
    if main_chat_data:
        # Команда из репортчата - применяем к основному чату
        main_chat_id = main_chat_data[0]
    else:
        # Команда из основного чата
        main_chat_id = current_chat_id
    
    if not await is_moderator_or_admin(main_chat_id, mod_user_id, bot):
        try:
            await message.delete()
        except Exception:
            pass 
        return
    
    full_text = message.text.lower().strip().split()
    mod_action = full_text[0]
    
    target_user_id, target_user_name = await get_target_user(message, bot)
    
    if not target_user_id:
        error_message = (
            f"❌ Неверный формат команды! (Чат: `{message.chat.title}`)\n\n"
            "Чтобы выполнить действие: Необходимо ответить на сообщение пользователя ИЛИ указать его ID/упоминание в команде, например:\n"
            "   `анбан 123456789`\n"
            "   `мут 5ч @username`"
        )
        try:
            await bot.send_message(mod_user_id, error_message, parse_mode="Markdown")
            await message.delete() 
        except Exception as e:
            logging.warning(f"Не удалось отправить ошибку модератору в ЛС: {e}")
            await message.reply("❌ Неверный формат команды! Проверьте ЛС для получения подробностей (возможно, ЛС закрыты).")
        return
    
    settings = db.execute(
        "SELECT mute_duration_hours, ban_duration_days, warn_duration_days FROM Chats WHERE main_chat_id = ?", 
        (main_chat_id,), fetchone=True
    )
    if not settings:
        db.execute( "INSERT OR REPLACE INTO Chats (main_chat_id) VALUES (?)", (main_chat_id,) )
        settings = (DEFAULT_MUTE_DURATION_HOURS, DEFAULT_BAN_DURATION_DAYS, DEFAULT_WARN_DURATION_DAYS)

    default_mute_hours = settings[0] if settings[0] is not None else DEFAULT_MUTE_DURATION_HOURS
    default_ban_days = settings[1] if settings[1] is not None else DEFAULT_BAN_DURATION_DAYS
    default_warn_days = settings[2] if settings[2] is not None else DEFAULT_WARN_DURATION_DAYS
    
    duration_data = parse_time_duration(message.text)
    reason = extract_reason_from_command(message.text, target_user_id)
    
    try:
        if mod_action == 'бан':
            until_date = None
            duration_text = "навсегда"
            ban_until_str = None

            if duration_data:
                duration_timedelta, duration_text = duration_data
                current_time = get_moscow_time()
                until_date = current_time + duration_timedelta
                ban_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
                
                logging.info(f"DEBUG BAN: Текущее время (МСК): {current_time}")
                logging.info(f"DEBUG BAN: Длительность: {duration_timedelta}")
                logging.info(f"DEBUG BAN: Время окончания (МСК): {until_date}")
                logging.info(f"DEBUG BAN: Строка для БД: {ban_until_str}")
                
            elif default_ban_days > 0:
                duration_timedelta = timedelta(days=default_ban_days)
                current_time = get_moscow_time()
                until_date = current_time + duration_timedelta
                duration_text = f"на {default_ban_days} дн."
                ban_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')
                
                logging.info(f"DEBUG BAN: Дефолтный бан - текущее время (МСК): {current_time}")
                logging.info(f"DEBUG BAN: Дефолтная длительность: {duration_timedelta}")
                logging.info(f"DEBUG BAN: Время окончания (МСК): {until_date}")
                logging.info(f"DEBUG BAN: Строка для БД: {ban_until_str}")
                
            else:
                ban_until_str = 'PERMANENT' 

            await bot.kick_chat_member(main_chat_id, target_user_id, until_date=until_date)
            action_text = f"🔨 забанен {duration_text}"
            if reason:
                action_text += f" (Причина: {reason})"
            
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, ban_until, ban_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, ban_until_str, reason)
            )
            
            logging.info(f"DEBUG BAN: Записали в БД - user_id: {target_user_id}, chat_id: {main_chat_id}, ban_until: {ban_until_str}, reason: {reason}")
            
            check_record = db.execute(
                "SELECT ban_until, ban_reason FROM Users WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id), fetchone=True
            )
            logging.info(f"DEBUG BAN: Проверка записи в БД: {check_record}")
            
            await log_action(
                main_chat_id, 'moderation', 'ban', mod_user_id, target_user_id,
                reason=reason, additional_data={'duration': duration_text}
            )
            
            # Уведомление пользователя о наказании и кнопка апелляции
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'ban', duration_text, reason, bot)
        
        elif mod_action == 'мут':
            until_date = None
            if duration_data:
                duration_timedelta, duration_text = duration_data
                until_date = get_moscow_time() + duration_timedelta
            else: 
                duration_timedelta = timedelta(hours=default_mute_hours)
                until_date = get_moscow_time() + duration_timedelta
                duration_text = f"на {default_mute_hours} ч."
                
            mute_until_str = until_date.strftime('%Y-%m-%d %H:%M:%S')

            await bot.restrict_chat_member(
                main_chat_id, 
                target_user_id, 
                permissions=types.ChatPermissions(can_send_messages=False), 
                until_date=until_date
            )
            action_text = f"🔇 замучен {duration_text}"
            if reason:
                action_text += f" (Причина: {reason})"
            
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, mute_until, mute_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, mute_until_str, reason)
            )
            
            await log_action(
                main_chat_id, 'moderation', 'mute', mod_user_id, target_user_id,
                reason=reason, additional_data={'duration': duration_text}
            )
            
            # Уведомление пользователя о наказании и кнопка апелляции
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'mute', duration_text, reason, bot)

        elif mod_action == 'варн':
            current_warns = db.execute(
                "SELECT warns FROM Users WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id), fetchone=True
            )
            new_warns = (current_warns[0] if current_warns else 0) + 1

            duration_text = f"({default_warn_days} дн. до снятия)"
            if duration_data:
                _, duration_text = duration_data 
                
            db.execute(
                "INSERT OR REPLACE INTO Users (user_id, chat_id, warns, warn_reason) VALUES (?, ?, ?, ?)",
                (target_user_id, main_chat_id, new_warns, reason)
            )
            action_text = f"🛡️ получил варн ({new_warns}/{WARN_LIMIT})"
            if reason:
                action_text += f" (Причина: {reason})"
            
            await log_action(
                main_chat_id, 'moderation', 'warn', mod_user_id, target_user_id,
                reason=reason, additional_data={'warns': f"{new_warns}/{WARN_LIMIT}"}
            )
            
            # Уведомление пользователя о наказании и кнопка апелляции
            await notify_user_and_offer_appeal(target_user_id, main_chat_id, 'warn', f"{new_warns}/{WARN_LIMIT}", reason, bot)

        elif mod_action == 'анмут' or (len(full_text) >= 2 and full_text[0] == 'снять' and full_text[1] == 'мут'):
            # Сброс ограничений (размут)
            await bot.restrict_chat_member(
                main_chat_id, target_user_id, 
                permissions=types.ChatPermissions(can_send_messages=True, can_send_media_messages=True, can_send_polls=True, 
                                                  can_send_stickers=True, can_send_other_messages=True, can_add_web_page_previews=True)
            )
            action_text = "🔊 размучен"
            db.execute(
                "UPDATE Users SET mute_until = NULL WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id)
            )
            
            await log_action(main_chat_id, 'moderation', 'unmute', mod_user_id, target_user_id)
            
            await notify_user_unmute(target_user_id, main_chat_id, mod_user_name, bot)

        elif mod_action == 'анбан' or (len(full_text) >= 2 and full_text[0] == 'снять' and full_text[1] == 'бан'):
            # Разбан (удаление из черного списка)
            await bot.unban_chat_member(main_chat_id, target_user_id)
            action_text = "🔓 разбанен"
            db.execute(
                "UPDATE Users SET ban_until = NULL WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id)
            )
            
            await log_action(main_chat_id, 'moderation', 'unban', mod_user_id, target_user_id)
            
            await notify_user_unban(target_user_id, main_chat_id, mod_user_name, bot)
            
        elif mod_action == 'анварн' or (len(full_text) >= 2 and full_text[0] == 'снять' and full_text[1] == 'варн'):
            db.execute(
                "UPDATE Users SET warns = MAX(0, warns - 1) WHERE user_id = ? AND chat_id = ?",
                (target_user_id, main_chat_id)
            )
            action_text = "✅ снят варн"
            
            await log_action(main_chat_id, 'moderation', 'unwarn', mod_user_id, target_user_id)
            
            # Уведомляем пользователя о снятии варна
            await notify_user_unwarn(target_user_id, main_chat_id, mod_user_name, bot)
        
        else:
            return 
            
        confirmation_msg = await message.reply(
            f"Пользователь [{target_user_name}](tg://user?id={target_user_id}) был {action_text} модератором.",
            parse_mode="Markdown"
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        # Если это основной чат, удаляем подтверждение через 5 секунд
        if current_chat_id == main_chat_id:
            await asyncio.sleep(5)
            try:
                await confirmation_msg.delete()
            except Exception:
                pass
        
    except BadRequest as e:
        error_msg = str(e)
        logging.error(f"Telegram API Error: {error_msg}")

        if 'not enough rights' in error_msg.lower() or 'not an administrator' in error_msg.lower():
            await message.reply("❌ У меня нет необходимых прав администратора для выполнения этого действия.")
        elif 'can\'t restrict self' in error_msg.lower():
             await message.reply("❌ Нельзя применить действие к самому себе.")
        elif 'user is an administrator' in error_msg.lower() or 'can\'t remove chat creator' in error_msg.lower():
             await message.reply("❌ Невозможно наказать другого администратора или создателя чата.")
        else:
            await message.reply(f"❌ Произошла ошибка при выполнении: `{error_msg}`")
    except Exception as e:
        await message.reply(f"❌ Произошла критическая ошибка: {e}")

async def show_punishment_lists(message: types.Message, list_type: str, bot):
    """Показать списки наказаний"""
    current_chat_id = message.chat.id
    
    main_chat_id = current_chat_id
    
    report_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE report_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if report_chat_check:
        main_chat_id = report_chat_check[0]
    
    admin_chat_check = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (current_chat_id,), fetchone=True
    )
    if admin_chat_check:
        main_chat_id = admin_chat_check[0]
    
    if not await is_moderator_or_admin(main_chat_id, message.from_user.id, bot):
        await message.reply("❌ У вас нет прав для просмотра списков наказаний.")
        return
    
    try:
        try:
            main_chat_info = await bot.get_chat(main_chat_id)
            main_chat_name = main_chat_info.title
        except:
            main_chat_name = f"ID: {main_chat_id}"
        
        if list_type == 'mute':
            title = "🔇 СПИСОК ЗАМУЧЕННЫХ"
            users = db.execute(
                "SELECT user_id, mute_until, mute_reason FROM Users WHERE chat_id = ? AND mute_until IS NOT NULL",
                (main_chat_id,), fetchall=True
            )
        elif list_type == 'ban':
            title = "🔨 СПИСОК ЗАБАНЕННЫХ"
            users = db.execute(
                "SELECT user_id, ban_until, ban_reason FROM Users WHERE chat_id = ? AND ban_until IS NOT NULL",
                (main_chat_id,), fetchall=True
            )
        elif list_type == 'warn':
            title = "⚠️ СПИСОК С ВАРНАМИ"
            users = db.execute(
                "SELECT user_id, warns, warn_reason FROM Users WHERE chat_id = ? AND warns > 0",
                (main_chat_id,), fetchall=True
            )
        else:
            return
        
        list_text = f"{title}\n"
        if current_chat_id != main_chat_id:
            list_text += f"Основной чат: {main_chat_name}\n"
        list_text += "\n"
        
        if not users:
            list_text += "ℹ️ Список пуст.\n"
        else:
            for i, user_data in enumerate(users, 1):
                user_id = user_data[0]
                
                try:
                    member = await bot.get_chat_member(main_chat_id, user_id)
                    user_name = member.user.full_name
                    user_link = f"[{user_name}](tg://user?id={user_id})"
                except:
                    user_link = f"[ID: {user_id}](tg://user?id={user_id})"
                
                if list_type in ['mute', 'ban']:
                    until_date = user_data[1]
                    reason = user_data[2] if user_data[2] else "Не указана"
                    
                    if until_date == 'PERMANENT':
                        duration_text = "навсегда"
                    else:
                        try:
                            until_dt = datetime.strptime(until_date, '%Y-%m-%d %H:%M:%S')
                            current_moscow_time = get_moscow_time().replace(tzinfo=None)
                            if current_moscow_time > until_dt:
                                duration_text = "истек"
                            else:
                                duration_text = f"до {until_dt.strftime('%d.%m.%Y %H:%M')}"
                        except:
                            duration_text = "неизвестно"
                    
                    list_text += f"{i}. {user_link}\n   └ {duration_text} | {reason}\n\n"
                
                elif list_type == 'warn':
                    warns_count = user_data[1]
                    reason = user_data[2] if user_data[2] else "Не указана"
                    list_text += f"{i}. {user_link}\n   └ Варнов: {warns_count}/{WARN_LIMIT} | {reason}\n\n"
        
        await message.reply(list_text, parse_mode="Markdown")
        
    except Exception as e:
        logging.error(f"Ошибка при получении списка наказаний: {e}")
        await message.reply("❌ Произошла ошибка при получении списка наказаний.")

async def notify_user_unban(user_id: int, chat_id: int, mod_name: str, bot):
    """Уведомляет пользователя о разбане"""
    try:
        chat_info = await bot.get_chat(chat_id)
        
        # Генерируем одноразовую ссылку для возврата в чат
        from utils import generate_chat_invite_link
        invite_link = await generate_chat_invite_link(chat_id, user_id, bot)
        
        if invite_link:
            message_text = (
                f"✅ **СНЯТИЕ НАКАЗАНИЯ**\n\n"
                f"Ваш бан в чате \"{chat_info.title}\" был снят модератором {mod_name}.\n\n"
                f"🔗 **Ссылка для возврата в чат:**\n{invite_link}\n\n"
                f"⚠️ Эта ссылка:\n"
                f"• Действительна только для вас\n"
                f"• Работает только 1 раз\n"
                f"• Истекает через 24 часа\n\n"
                f"💡 Пожалуйста, соблюдайте правила чата."
            )
        else:
            message_text = (
                f"✅ **СНЯТИЕ НАКАЗАНИЯ**\n\n"
                f"Ваш бан в чате \"{chat_info.title}\" был снят модератором {mod_name}.\n\n"
                f"❌ Не удалось создать ссылку для возврата.\n"
                f"Обратитесь к администраторам чата для получения приглашения.\n\n"
                f"💡 Пожалуйста, соблюдайте правила чата."
            )
        
        await bot.send_message(user_id, message_text)
        logging.info(f"Уведомление о разбане отправлено пользователю {user_id}")
        
    except BotBlocked:
        logging.info(f"Не удалось уведомить пользователя {user_id} о разбане - бот заблокирован")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления о разбане пользователю {user_id}: {e}")

async def notify_user_unmute(user_id: int, chat_id: int, mod_name: str, bot):
    """Уведомляет пользователя о размуте"""
    try:
        chat_info = await bot.get_chat(chat_id)
        
        message_text = (
            f"✅ **СНЯТИЕ НАКАЗАНИЯ**\n\n"
            f"Ваш мут в чате \"{chat_info.title}\" был снят модератором {mod_name}.\n\n"
            f"Теперь вы можете снова отправлять сообщения в чат.\n\n"
            f"💡 Пожалуйста, соблюдайте правила чата."
        )
        
        await bot.send_message(user_id, message_text)
        logging.info(f"Уведомление о размуте отправлено пользователю {user_id}")
        
    except BotBlocked:
        logging.info(f"Не удалось уведомить пользователя {user_id} о размуте - бот заблокирован")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления о размуте пользователю {user_id}: {e}")
async def notify_user_unwarn(user_id: int, chat_id: int, mod_name: str, bot):
    """Уведомляет пользователя о снятии варна"""
    try:
        chat_info = await bot.get_chat(chat_id)
        
        warns_data = db.execute(
            "SELECT warns FROM Users WHERE user_id = ? AND chat_id = ?",
            (user_id, chat_id), fetchone=True
        )
        current_warns = warns_data[0] if warns_data else 0
        
        message_text = (
            f"✅ **СНЯТИЕ НАКАЗАНИЯ**\n\n"
            f"С вас был снят варн в чате \"{chat_info.title}\" модератором {mod_name}.\n\n"
            f"📊 **Текущее количество варнов:** {current_warns}\n\n"
            f"💡 Пожалуйста, соблюдайте правила чата."
        )
        
        await bot.send_message(user_id, message_text)
        logging.info(f"Уведомление о снятии варна отправлено пользователю {user_id}")
        
    except BotBlocked:
        logging.info(f"Не удалось уведомить пользователя {user_id} о снятии варна - бот заблокирован")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления о снятии варна пользователю {user_id}: {e}")