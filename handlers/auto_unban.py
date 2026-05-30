# --- АВТОМАТИЧЕСКОЕ СНЯТИЕ БАНОВ ---

import asyncio
import logging
from datetime import datetime
from aiogram.utils.exceptions import BotBlocked, ChatNotFound, BadRequest
from database import db
from utils import generate_chat_invite_link, get_moscow_time

async def check_expired_bans(bot):
    """Проверяет истекшие баны и уведомляет пользователей"""
    try:
        logging.info("Проверяем истекшие баны...")
        
        current_time = get_moscow_time()
        current_time_str = current_time.strftime('%Y-%m-%d %H:%M:%S')
        logging.info(f"DEBUG: Текущее время Python (МСК): {current_time_str}")
        
        # Проверяем что возвращает SQLite datetime('now')
        sqlite_now = db.execute("SELECT datetime('now')", fetchone=True)
        logging.info(f"DEBUG: Текущее время SQLite: {sqlite_now[0] if sqlite_now else 'None'}")
        
        specific_ban_check = db.execute(
            """SELECT user_id, ban_until, datetime(ban_until), datetime('now'), 
                      datetime(ban_until) <= datetime('now') as is_expired
               FROM Users 
               WHERE ban_until IS NOT NULL 
               AND user_id = 7515623181""",
            fetchone=True
        )
        if specific_ban_check:
            logging.info(f"DEBUG: Конкретный бан - user: {specific_ban_check[0]}, ban_until: {specific_ban_check[1]}, parsed: {specific_ban_check[2]}, now: {specific_ban_check[3]}, expired: {specific_ban_check[4]}")
        
        # Сначала получаем ВСЕ баны для отладки
        all_bans = db.execute(
            """SELECT user_id, chat_id, ban_until, ban_reason 
               FROM Users 
               WHERE ban_until IS NOT NULL""",
            fetchall=True
        )
        
        logging.info(f"DEBUG: Всего активных банов в БД: {len(all_bans)}")
        for user_id, chat_id, ban_until, ban_reason in all_bans:
            logging.info(f"DEBUG: Бан {user_id} в чате {chat_id}, до {ban_until}")
        
        # Используем более простое сравнение строк вместо datetime()
        current_time_str = get_moscow_time().strftime('%Y-%m-%d %H:%M:%S')
        
        expired_bans = db.execute(
            """SELECT user_id, chat_id, ban_until, ban_reason 
               FROM Users 
               WHERE ban_until IS NOT NULL 
               AND ban_until != 'PERMANENT'
               AND ban_until <= ?""",
            (current_time_str,), fetchall=True
        )
        
        logging.info(f"Найдено {len(expired_bans)} истекших банов")
        
        # Дополнительная проверка - сравним время вручную
        for user_id, chat_id, ban_until, ban_reason in all_bans:
            try:
                ban_end_time = datetime.strptime(ban_until, '%Y-%m-%d %H:%M:%S')
                # Сравниваем с московским временем (без timezone info для совместимости)
                current_time_naive = current_time.replace(tzinfo=None)
                is_expired = ban_end_time <= current_time_naive
                logging.info(f"DEBUG: Бан {user_id} - окончание {ban_until}, истек: {is_expired}")
            except Exception as e:
                logging.error(f"DEBUG: Ошибка парсинга времени {ban_until}: {e}")
        
        for user_id, chat_id, ban_until, ban_reason in expired_bans:
            logging.info(f"Обрабатываем истекший бан: пользователь {user_id}, чат {chat_id}, истек {ban_until}")
            
            try:
                await bot.unban_chat_member(chat_id, user_id)
                
                try:
                    chat_info = await bot.get_chat(chat_id)
                    chat_name = chat_info.title
                except:
                    chat_name = f"ID: {chat_id}"
                
                # Генерируем ссылку для возврата в чат
                invite_link = await generate_chat_invite_link(chat_id, user_id, bot)
                
                if invite_link:
                    message_text = (
                        f"✅ **СНЯТИЕ НАКАЗАНИЯ**\n\n"
                        f"Ваш бан в чате **{chat_name}** истек и был автоматически снят.\n\n"
                        f"**Дата окончания:** {ban_until}\n"
                    )
                    if ban_reason:
                        message_text += f"**Причина бана:** {ban_reason}\n\n"
                    
                    message_text += (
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
                        f"Ваш бан в чате **{chat_name}** истек и был автоматически снят.\n\n"
                        f"**Дата окончания:** {ban_until}\n"
                    )
                    if ban_reason:
                        message_text += f"**Причина бана:** {ban_reason}\n\n"
                    
                    message_text += (
                        f"❌ Не удалось создать ссылку для возврата.\n"
                        f"Обратитесь к администраторам чата для получения приглашения.\n\n"
                        f"💡 Пожалуйста, соблюдайте правила чата."
                    )
                
                try:
                    await bot.send_message(user_id, message_text, parse_mode="Markdown")
                    logging.info(f"Уведомление о снятии бана отправлено пользователю {user_id} для чата {chat_id}")
                except BotBlocked:
                    logging.info(f"Не удалось уведомить пользователя {user_id} о снятии бана - бот заблокирован")
                except Exception as e:
                    logging.error(f"Ошибка при отправке уведомления о снятии бана пользователю {user_id}: {e}")
                
                db.execute(
                    "UPDATE Users SET ban_until = NULL, ban_reason = NULL WHERE user_id = ? AND chat_id = ?",
                    (user_id, chat_id)
                )
                
                logging.info(f"Автоматически снят бан с пользователя {user_id} в чате {chat_id}")
                
            except BadRequest as e:
                error_msg = str(e).lower()
                if 'user is not banned' in error_msg or 'user not found' in error_msg:
                    # Пользователь уже не забанен или не найден, просто обновляем БД
                    db.execute(
                        "UPDATE Users SET ban_until = NULL, ban_reason = NULL WHERE user_id = ? AND chat_id = ?",
                        (user_id, chat_id)
                    )
                    logging.info(f"Пользователь {user_id} уже не забанен в чате {chat_id}, обновлена БД")
                else:
                    logging.error(f"Ошибка при снятии бана с пользователя {user_id} в чате {chat_id}: {e}")
            except ChatNotFound:
                # Чат не найден, удаляем запись из БД
                db.execute(
                    "DELETE FROM Users WHERE user_id = ? AND chat_id = ?",
                    (user_id, chat_id)
                )
                logging.info(f"Чат {chat_id} не найден, удалена запись для пользователя {user_id}")
            except Exception as e:
                logging.error(f"Неожиданная ошибка при обработке истекшего бана {user_id} в чате {chat_id}: {e}")
        
        if expired_bans:
            logging.info(f"Обработано {len(expired_bans)} истекших банов")
            
    except Exception as e:
        logging.error(f"Ошибка при проверке истекших банов: {e}")

async def check_expired_mutes(bot):
    """Проверяет истекшие муты и снимает их"""
    try:
        logging.info("Проверяем истекшие муты...")
        
        # Используем более простое сравнение строк вместо datetime()
        current_time_str = get_moscow_time().strftime('%Y-%m-%d %H:%M:%S')
        
        expired_mutes = db.execute(
            """SELECT user_id, chat_id, mute_until, mute_reason 
               FROM Users 
               WHERE mute_until IS NOT NULL 
               AND mute_until <= ?""",
            (current_time_str,), fetchall=True
        )
        
        for user_id, chat_id, mute_until, mute_reason in expired_mutes:
            try:
                from aiogram import types
                await bot.restrict_chat_member(
                    chat_id, user_id,
                    permissions=types.ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_polls=True,
                        can_send_stickers=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True
                    )
                )
                
                db.execute(
                    "UPDATE Users SET mute_until = NULL, mute_reason = NULL WHERE user_id = ? AND chat_id = ?",
                    (user_id, chat_id)
                )
                
                logging.info(f"Автоматически снят мут с пользователя {user_id} в чате {chat_id}")
                
            except BadRequest as e:
                error_msg = str(e).lower()
                if 'user is not restricted' in error_msg or 'user not found' in error_msg:
                    # Пользователь уже не замучен, просто обновляем БД
                    db.execute(
                        "UPDATE Users SET mute_until = NULL, mute_reason = NULL WHERE user_id = ? AND chat_id = ?",
                        (user_id, chat_id)
                    )
                    logging.info(f"Пользователь {user_id} уже не замучен в чате {chat_id}, обновлена БД")
                else:
                    logging.error(f"Ошибка при снятии мута с пользователя {user_id} в чате {chat_id}: {e}")
            except ChatNotFound:
                # Чат не найден, удаляем запись из БД
                db.execute(
                    "DELETE FROM Users WHERE user_id = ? AND chat_id = ?",
                    (user_id, chat_id)
                )
                logging.info(f"Чат {chat_id} не найден, удалена запись для пользователя {user_id}")
            except Exception as e:
                logging.error(f"Неожиданная ошибка при обработке истекшего мута {user_id} в чате {chat_id}: {e}")
        
        if expired_mutes:
            logging.info(f"Обработано {len(expired_mutes)} истекших мутов")
            
    except Exception as e:
        logging.error(f"Ошибка при проверке истекших мутов: {e}")

async def auto_unban_task(bot):
    """Фоновая задача для автоматического снятия наказаний"""
    logging.info("Фоновая задача автоматического снятия наказаний запущена")
    
    while True:
        try:
            logging.info("Проверяем истекшие наказания...")
            
            await check_expired_bans(bot)
            await check_expired_mutes(bot)
            
            # Ждем 30 секунд до следующей проверки (для быстрого тестирования)
            await asyncio.sleep(30)  # 30 секунд
            
        except Exception as e:
            logging.error(f"Ошибка в фоновой задаче auto_unban_task: {e}")
            # Ждем 1 минуту перед повторной попыткой при ошибке
            await asyncio.sleep(60)

def start_auto_unban_task(bot):
    """Запускает фоновую задачу автоматического снятия наказаний"""
    asyncio.create_task(auto_unban_task(bot))
    logging.info("Запущена фоновая задача автоматического снятия наказаний")