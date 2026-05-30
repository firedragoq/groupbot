# --- УПРАВЛЕНИЕ ПЕРСОНАЛОМ ---

import asyncio
import logging
from datetime import datetime, timedelta
from aiogram import types
from aiogram.utils.exceptions import BotBlocked
from database import db
from permissions import is_creator, get_bot_staff_role

async def generate_chat_invite_link(chat_id: int, user_id: int, bot) -> str | None:
    """Генерирует одноразовую пригласительную ссылку для конкретного пользователя."""
    try:
        # Генерируем ссылку с лимитом на 1 использование и сроком действия 24 часа
        expire_date = datetime.now() + timedelta(hours=24)
        invite_link = await bot.create_chat_invite_link(
            chat_id,
            member_limit=1,  # Только 1 человек может использовать
            expire_date=expire_date,
            name=f"User_{user_id}" if user_id else "Invite"
        )
        return invite_link.invite_link
    except Exception as e:
        logging.error(f"Не удалось сгенерировать ссылку для чата {chat_id}: {e}")
        return None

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
        if arg.isdigit():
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
        except Exception:
            return user_id, f"ID: {user_id} (Неизвестный)"

    return None, None

async def handle_staff_assignment(message: types.Message, bot):
    """Обработка назначения модераторов и админов"""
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
    
    if not await is_creator(main_chat_id, message.from_user.id, bot):
        await message.reply("❌ Только создатель основного чата может назначать модераторов или админов бота.")
        return

    role = 'moderator' if 'модерку' in message.text.lower() else 'admin'
    role_text = 'Модератором' if role == 'moderator' else 'Админом'
    
    target_user_id = None
    target_user_name = None
    
    # Способ 1: Ответ на сообщение
    if message.reply_to_message:
        target_user = message.reply_to_message.from_user
        target_user_id = target_user.id
        target_user_name = target_user.full_name
    else:
        # Способ 2: ID или username в тексте команды
        text_parts = message.text.split()
        if len(text_parts) >= 3:
            identifier = text_parts[2]
            
            if identifier.isdigit():
                target_user_id = int(identifier)
                try:
                    member = await bot.get_chat_member(main_chat_id, target_user_id)
                    target_user_name = member.user.full_name
                except:
                    target_user_name = f"ID: {target_user_id}"
            
            elif identifier.startswith('@'):
                await message.reply(f"❌ Не удалось найти пользователя по username.\n\n"
                                   f"Пожалуйста, используйте один из способов:\n"
                                   f"• Ответьте на сообщение пользователя\n"
                                   f"• Укажите ID пользователя: `выдать {role_text.lower()} 123456789`")
                return
    
    if not target_user_id:
        await message.reply("❌ Неверный формат команды!\n\n"
                            "Используйте один из способов:\n"
                            "• Ответьте на сообщение пользователя\n"
                            "• Укажите ID: `выдать модерку 123456789`\n"
                            "• Укажите ID: `выдать админку 987654321`")
        return

    db.execute(
        "INSERT OR REPLACE INTO Staff (user_id, chat_id, role) VALUES (?, ?, ?)",
        (target_user_id, main_chat_id, role)
    )

    try:
        main_chat_info = await bot.get_chat(main_chat_id)
        main_chat_name = main_chat_info.title
    except:
        main_chat_name = f"ID: {main_chat_id}"
    
    chat_info = f" (основной чат: {main_chat_name})" if current_chat_id != main_chat_id else ""
    
    confirmation_msg = await message.reply(
        f"✅ Пользователь [{target_user_name}](tg://user?id={target_user_id}) назначен {role_text} бота.{chat_info}",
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
    
    try:
        chat_link_text = ""
        
        if role == 'moderator':
            # Для модераторов - генерируем ссылку на репорт-чат
            report_chat_data = db.execute(
                "SELECT report_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            if report_chat_data and report_chat_data[0]:
                report_chat_id = report_chat_data[0]
                chat_link = await generate_chat_invite_link(report_chat_id, target_user_id, bot)
                if chat_link:
                    chat_link_text = f"\n\n🔗 **Одноразовая ссылка на репорт-чат:**\n{chat_link}\n\n⚠️ Эта ссылка:\n• Действительна только для вас\n• Работает только 1 раз\n• Истекает через 24 часа\n\nВ этом чате вы будете получать репорты от пользователей и сможете применять наказания."
        else:
            # Для админов - генерируем ссылку на админ-чат
            admin_chat_data = db.execute(
                "SELECT admin_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            if admin_chat_data and admin_chat_data[0]:
                admin_chat_id = admin_chat_data[0]
                chat_link = await generate_chat_invite_link(admin_chat_id, target_user_id, bot)
                if chat_link:
                    chat_link_text = f"\n\n🔗 **Одноразовая ссылка на админ-чат:**\n{chat_link}\n\n⚠️ Эта ссылка:\n• Действительна только для вас\n• Работает только 1 раз\n• Истекает через 24 часа\n\nВ этом чате вы сможете управлять настройками бота и выполнять административные команды."
        
        dm_message = (
            f"🎉 **ПОЗДРАВЛЯЕМ!** 🎉\n\n"
            f"Вы были назначены **{role_text}** бота в чате:\n"
            f"**{main_chat_name}**\n\n"
            f"{'🛡️ Ваши возможности как модератора:' if role == 'moderator' else '⚡ Ваши возможности как админа:'}\n"
        )
        
        if role == 'moderator':
            dm_message += (
                "• Выдача наказаний (мут, бан, варн)\n"
                "• Снятие наказаний\n"
                "• Просмотр списков наказаний\n"
                "• Обработка репортов\n"
                "• Рассмотрение апелляций"
            )
        else:
            dm_message += (
                "• Все возможности модератора\n"
                "• Настройка параметров бота\n"
                "• Управление персоналом\n"
                "• Доступ к расширенным функциям"
            )
        
        dm_message += chat_link_text
        dm_message += "\n\n💡 Используйте команду `помощь модер` для получения полного списка команд."
        
        await bot.send_message(
            target_user_id,
            dm_message,
            parse_mode="Markdown"
        )
        
    except BotBlocked:
        logging.info(f"Не удалось отправить уведомление пользователю {target_user_id} - бот заблокирован.")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления о назначении роли: {e}")

async def demote_staff(message: types.Message, role_to_remove: str, bot):
    """Общая логика для снятия роли Админа/Модератора Бота."""
    current_chat_id = message.chat.id
    role_text = 'Админа' if role_to_remove == 'admin' else 'Модератора'
    
    # 1. Определяем основной чат (может быть вызвано из основного, репорт или админ чата)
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
    
    # 2. Проверка прав: Только Создатель основного чата может снимать роли
    if not await is_creator(main_chat_id, message.from_user.id, bot):
        await message.reply(f"❌ Только создатель основного чата может снимать роль {role_text} Бота.")
        return

    # 3. Идентификация цели (теперь поддерживает ID и теги из текста команды)
    target_user_id, target_user_name = await get_target_user(message, bot)
    
    # Если не нашли через get_target_user, пробуем извлечь из текста команды
    if not target_user_id:
        # Пробуем найти ID или username в тексте
        # Команда: "снять админку 123456789" или "снять модерку 123456789"
        text_parts = message.text.split()
        if len(text_parts) >= 3:  # ИСПРАВЛЕНО: >= 3 вместо >= 2
            identifier = text_parts[2]  # ИСПРАВЛЕНО: [2] вместо [1]
            
            if identifier.isdigit():
                target_user_id = int(identifier)
                try:
                    member = await bot.get_chat_member(main_chat_id, target_user_id)
                    target_user_name = member.user.full_name
                except:
                    target_user_name = f"ID: {target_user_id}"
            
            elif identifier.startswith('@'):
                username = identifier[1:]
                # К сожалению, Telegram API не позволяет получить user_id по username напрямую
                # Поэтому просим ответить на сообщение или использовать ID
                await message.reply(f"❌ Не удалось найти пользователя по username.\n\n"
                                   f"Пожалуйста, используйте один из способов:\n"
                                   f"• Ответьте на сообщение пользователя\n"
                                   f"• Укажите ID пользователя: `снять {role_text.lower()} 123456789`")
                return

    if not target_user_id:
        await message.reply(f"❌ Неверный формат.\n\n"
                           f"Используйте один из способов:\n"
                           f"• Ответьте на сообщение пользователя\n"
                           f"• Укажите ID: `снять {role_text.lower()} 123456789`\n"
                           f"• Упомяните пользователя в команде")
        return

    # 4. Проверка цели
    if target_user_id == message.from_user.id:
        await message.reply("❌ Вы не можете снять статус с самого себя.")
        return
        
    # 5. Получаем текущую роль бота для пользователя в основном чате
    current_bot_role = await get_bot_staff_role(main_chat_id, target_user_id)
    
    if current_bot_role == role_to_remove:
        # 5. Удаляем роль из Staff
        db.execute(
            "DELETE FROM Staff WHERE user_id = ? AND chat_id = ?",
            (target_user_id, main_chat_id)
        )
        
        # 6. НОВОЕ: Автоматический кик из соответствующих чатов
        kicked_from = []
        
        if role_to_remove == 'moderator':
            report_chat_data = db.execute(
                "SELECT report_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            if report_chat_data and report_chat_data[0]:
                try:
                    # ИСПРАВЛЕНО: используем revoke_invite_link или просто ban с немедленным unban
                    # Важно: ban_chat_member работает только для конкретного чата
                    await bot.ban_chat_member(
                        chat_id=report_chat_data[0],
                        user_id=target_user_id,
                        revoke_messages=False
                    )
                    # Немедленно разбаниваем, чтобы пользователь мог вернуться по новой ссылке
                    await bot.unban_chat_member(
                        chat_id=report_chat_data[0],
                        user_id=target_user_id,
                        only_if_banned=True  # Разбанить только если забанен
                    )
                    kicked_from.append("репорт-чата")
                except Exception as e:
                    logging.error(f"Не удалось кикнуть из репорт-чата: {e}")
        
        elif role_to_remove == 'admin':
            admin_chat_data = db.execute(
                "SELECT admin_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            if admin_chat_data and admin_chat_data[0]:
                try:
                    await bot.ban_chat_member(
                        chat_id=admin_chat_data[0],
                        user_id=target_user_id,
                        revoke_messages=False
                    )
                    await bot.unban_chat_member(
                        chat_id=admin_chat_data[0],
                        user_id=target_user_id,
                        only_if_banned=True
                    )
                    kicked_from.append("админ-чата")
                except Exception as e:
                    logging.error(f"Не удалось кикнуть из админ-чата: {e}")
            
            # Также кикаем из репорт-чата (админ имеет доступ к обоим)
            report_chat_data = db.execute(
                "SELECT report_chat_id FROM Chats WHERE main_chat_id = ?",
                (main_chat_id,), fetchone=True
            )
            if report_chat_data and report_chat_data[0]:
                try:
                    await bot.ban_chat_member(
                        chat_id=report_chat_data[0],
                        user_id=target_user_id,
                        revoke_messages=False
                    )
                    await bot.unban_chat_member(
                        chat_id=report_chat_data[0],
                        user_id=target_user_id,
                        only_if_banned=True
                    )
                    kicked_from.append("репорт-чата")
                except Exception as e:
                    logging.error(f"Не удалось кикнуть из репорт-чата: {e}")
        
        try:
            main_chat_info = await bot.get_chat(main_chat_id)
            main_chat_name = main_chat_info.title
        except:
            main_chat_name = f"ID: {main_chat_id}"
        
        kick_info = f" и удален из {', '.join(kicked_from)}" if kicked_from else ""
        chat_info = f" (основной чат: {main_chat_name})" if current_chat_id != main_chat_id else ""
        confirmation_msg = await message.reply(f"✅ Роль {role_text} Бота успешно снята с {target_user_name}{kick_info}.{chat_info}")
        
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
        
        try:
            kick_text = f"\n\nВы были автоматически удалены из: {', '.join(kicked_from)}." if kicked_from else ""
            await bot.send_message(
                target_user_id,
                f"ℹ️ **УВЕДОМЛЕНИЕ О СНЯТИИ РОЛИ**\n\n"
                f"С вас была снята роль **{role_text} Бота** в чате:\n"
                f"**{main_chat_name}**\n\n"
                f"Снял: [{message.from_user.full_name}](tg://user?id={message.from_user.id}){kick_text}",
                parse_mode="Markdown"
            )
        except BotBlocked:
            logging.info(f"Не удалось уведомить пользователя {target_user_id} о снятии роли - бот заблокирован.")
        except Exception as e:
            logging.error(f"Ошибка при уведомлении о снятии роли: {e}")
    
    elif current_bot_role is None:
        await message.reply(f"ℹ️ Пользователь {target_user_name} не имеет роли {role_text} Бота.")
    else:
        await message.reply(f"ℹ️ Пользователь {target_user_name} имеет роль {current_bot_role.title()}, а не {role_text}.")

async def show_staff_list(message: types.Message, bot):
    """Показать список персонала чата"""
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
    
    try:
        try:
            main_chat_info = await bot.get_chat(main_chat_id)
            main_chat_name = main_chat_info.title
        except:
            main_chat_name = f"ID: {main_chat_id}"
        
        staff_text = f"👥 **ПЕРСОНАЛ ЧАТА**\n"
        if current_chat_id != main_chat_id:
            staff_text += f"Основной чат: {main_chat_name}\n"
        staff_text += "\n"
        
        # 1. Получаем создателя чата
        try:
            chat_admins = await bot.get_chat_administrators(main_chat_id)
            creator = next((admin for admin in chat_admins if admin.status == 'creator'), None)
            if creator:
                staff_text += f"👑 **Владелец чата:**\n"
                staff_text += f"• [{creator.user.full_name}](tg://user?id={creator.user.id})\n\n"
        except Exception as e:
            logging.error(f"Ошибка при получении создателя чата: {e}")
        
        # 2. Получаем Telegram-админов (исключая создателя)
        telegram_admins = []
        try:
            for admin in chat_admins:
                if admin.status == 'administrator':
                    telegram_admins.append(f"[{admin.user.full_name}](tg://user?id={admin.user.id})")
        except Exception as e:
            logging.error(f"Ошибка при получении Telegram-админов: {e}")
        
        # 3. Получаем админов бота
        bot_admins_data = db.execute(
            "SELECT user_id FROM Staff WHERE chat_id = ? AND role = 'admin'",
            (main_chat_id,), fetchall=True
        )
        bot_admins = []
        for admin_data in bot_admins_data:
            user_id = admin_data[0]
            try:
                member = await bot.get_chat_member(main_chat_id, user_id)
                bot_admins.append(f"[{member.user.full_name}](tg://user?id={user_id})")
            except:
                bot_admins.append(f"[ID: {user_id}](tg://user?id={user_id}) (Неизвестный)")
        
        # 4. Получаем модераторов бота
        bot_moderators_data = db.execute(
            "SELECT user_id FROM Staff WHERE chat_id = ? AND role = 'moderator'",
            (main_chat_id,), fetchall=True
        )
        bot_moderators = []
        for mod_data in bot_moderators_data:
            user_id = mod_data[0]
            try:
                member = await bot.get_chat_member(main_chat_id, user_id)
                bot_moderators.append(f"[{member.user.full_name}](tg://user?id={user_id})")
            except:
                bot_moderators.append(f"[ID: {user_id}](tg://user?id={user_id}) (Неизвестный)")
        
        if telegram_admins:
            staff_text += f"⚡ **Telegram-админы:** ({len(telegram_admins)})\n"
            for admin_link in telegram_admins:
                staff_text += f"• {admin_link}\n"
            staff_text += "\n"
        
        if bot_admins:
            staff_text += f"🔰 **Админы Бота:** ({len(bot_admins)})\n"
            for admin_link in bot_admins:
                staff_text += f"• {admin_link}\n"
            staff_text += "\n"
        
        if bot_moderators:
            staff_text += f"🔰 **Модераторы Бота:** ({len(bot_moderators)})\n"
            for mod_link in bot_moderators:
                staff_text += f"• {mod_link}\n"
            staff_text += "\n"
        
        if not telegram_admins and not bot_admins and not bot_moderators:
            staff_text += "ℹ️ Кроме владельца, персонал не назначен.\n"
        
        await message.reply(staff_text, parse_mode="Markdown")
        
    except Exception as e:
        logging.error(f"Ошибка при получении списка персонала: {e}")
        await message.reply("❌ Произошла ошибка при получении списка персонала.")