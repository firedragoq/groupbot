# --- ДВУХЭТАПНАЯ ПРИВЯЗКА ЧАТА ---

import asyncio
import logging
from datetime import datetime, timedelta
from aiogram import types
from aiogram.utils.exceptions import ChatNotFound, BotBlocked
from database import db
from utils import generate_token
from permissions import is_creator
from config import REPORT_TOKEN_LIFETIME

async def start_report_chat_binding(message: types.Message, bot):
    """Начало привязки репорт-чата"""
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("❌ Команда неверна!\n\n"
                            "Эту команду нужно использовать в групповом чате, который вы хотите модерировать. "
                            "После ее отправки вам будет выдан код для активации репорт-чата.")
        return

    main_chat_id = message.chat.id
    user_id = message.from_user.id

    if not await is_creator(main_chat_id, user_id, bot):
        await message.reply("❌ Только создатель чата может инициировать привязку.")
        return

    # НОВАЯ ПРОВЕРКА: этот чат не должен быть репорт-чатом или админ-чатом для другого чата
    is_report_chat = db.execute(
        "SELECT main_chat_id FROM Chats WHERE report_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    is_admin_chat = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if is_report_chat:
        await message.reply("❌ Этот чат уже используется как репорт-чат для другого чата.\n\n"
                           "Репорт-чат не может быть основным чатом для привязки.")
        return
    
    if is_admin_chat:
        await message.reply("❌ Этот чат уже используется как админ-чат для другого чата.\n\n"
                           "Админ-чат не может быть основным чатом для привязки.")
        return

    existing_binding = db.execute(
        "SELECT report_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if existing_binding and existing_binding[0]:
        report_chat_id = existing_binding[0]
        try:
            report_chat_info = await bot.get_chat(report_chat_id)
            report_chat_name = report_chat_info.title
        except Exception:
            report_chat_name = f"ID: {report_chat_id}"
        
        try:
            await bot.send_message(
                user_id,
                f"ℹ️ **РЕПОРТ-ЧАТ УЖЕ ПРИВЯЗАН**\n\n"
                f"Чат: **{message.chat.title}**\n"
                f"Репорт-чат: **{report_chat_name}**\n\n"
                f"Если вы хотите изменить привязку, сначала отвяжите текущий репорт-чат.",
                parse_mode="Markdown"
            )
            
            notification = await bot.send_message(
                main_chat_id,
                "ℹ️ У этого чата уже привязан репорт-чат. Подробности отправлены в ЛС."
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
                
        except BotBlocked:
            await bot.send_message(main_chat_id, f"ℹ️ У этого чата уже привязан репорт-чат: **{report_chat_name}**", parse_mode="Markdown")
        except Exception as e:
            logging.error(f"Ошибка при отправке уведомления о существующей привязке: {e}")
            try:
                await bot.send_message(main_chat_id, f"ℹ️ У этого чата уже привязан репорт-чат: **{report_chat_name}**", parse_mode="Markdown")
            except:
                pass
        
        return

    token = generate_token()
    expiry_time = datetime.now() + timedelta(seconds=REPORT_TOKEN_LIFETIME) 
    
    db.execute(
        "INSERT INTO TempTokens (token, initiator_id, main_chat_id, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, main_chat_id, expiry_time.strftime('%Y-%m-%d %H:%M:%S'))
    )

    try:
        await bot.send_message(
            user_id,
            f"🔐 **КОД ДЛЯ ПРИВЯЗКИ РЕПОРТ-ЧАТА**\n\n"
            f"Чат: **{message.chat.title}**\n\n"
            f"Теперь отправьте этот код в тот чат, куда должны приходить репорты:\n\n"
            f"`активировать {token}`\n\n"
            f"⏱ Код действителен {REPORT_TOKEN_LIFETIME // 60} минут\n\n"
            f"**Важно**: Вы должны быть создателем/админом в обоих чатах, и бот должен быть админом в чате для репортов.",
            parse_mode="Markdown"
        )
        
        confirmation = await bot.send_message(
            main_chat_id,
            "✅ Код для привязки репорт-чата отправлен вам в личные сообщения."
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        await asyncio.sleep(5)
        try:
            await confirmation.delete()
        except Exception:
            pass
            
    except BotBlocked:
        await bot.send_message(main_chat_id, "❌ Не могу отправить код в ЛС. Пожалуйста, откройте личные сообщения с ботом и попробуйте снова.")
    except Exception as e:
        logging.error(f"Ошибка при отправке кода в ЛС: {e}")
        try:
            await bot.send_message(main_chat_id, "❌ Произошла ошибка при отправке кода. Убедитесь, что бот может писать вам в ЛС.")
        except:
            pass

async def complete_report_chat_binding(message: types.Message, bot):
    """Завершение привязки репорт-чата"""
    report_chat_id = message.chat.id
    user_id = message.from_user.id
    
    parts = message.text.split()
    if len(parts) != 2:
        await message.reply("❌ Неверный формат команды!\n"
                            "Используйте: `активировать [6-значный токен]`", parse_mode="Markdown")
        return
        
    token = parts[1]
    if len(token) != 6 or not token.isalnum():
        await message.reply("❌ Неверный формат токена! Токен должен состоять из 6 буквенно-цифровых символов.")
        return

    result = db.execute(
        "SELECT initiator_id, main_chat_id, created_at FROM TempTokens WHERE token = ?",
        (token,), fetchone=True
    )

    if not result:
        await message.reply("❌ Неверный или неактивный токен. Пожалуйста, получите новый токен в основном чате.")
        return

    initiator_id, main_chat_id, created_at_str = result
    created_at = datetime.strptime(created_at_str, '%Y-%m-%d %H:%M:%S')

    if user_id != initiator_id:
        await message.reply("❌ Этот токен может использовать только тот, кто его запросил.")
        return
    if datetime.now() > created_at:
        await message.reply("❌ Срок действия токена истек.")
        db.execute("DELETE FROM TempTokens WHERE token = ?", (token,))
        return
        
    if report_chat_id == main_chat_id:
        await message.reply("❌ Активацию нужно проводить в другом чате (репорт-чате), а не в том, где вы запросили токен.")
        return

    try:
        me = await bot.get_chat_member(report_chat_id, bot.id)
        
        can_post = getattr(me, 'can_post_messages', True) 
        
        if me.status != 'administrator' or can_post is False:
            await message.reply("❌ Я должен быть администратором в этом чате с правом публиковать сообщения (Send/Post messages), чтобы отправлять сюда репорты. Пожалуйста, проверьте права.")
            return
            
    except ChatNotFound:
        await message.reply("❌ Не удалось найти этот чат. Убедитесь, что я добавлен.")
        return

    db.execute(
        "INSERT OR REPLACE INTO Chats (main_chat_id, report_chat_id) VALUES (?, ?)",
        (main_chat_id, report_chat_id)
    )
    db.execute("DELETE FROM TempTokens WHERE token = ?", (token,)) 
    
    main_chat_info = await bot.get_chat(main_chat_id)
    
    await message.reply(
        f"✅ Чат привязан! Модерационные репорты из чата {main_chat_info.title} будут приходить сюда."
    )

async def start_admin_chat_binding(message: types.Message, bot):
    """Начало привязки админ-чата"""
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("❌ Команда неверна!\n\n"
                            "Эту команду нужно использовать в групповом чате, который вы хотите модерировать. "
                            "После ее отправки вам будет выдан код для активации админ-чата.")
        return

    main_chat_id = message.chat.id
    user_id = message.from_user.id

    if not await is_creator(main_chat_id, user_id, bot):
        await message.reply("❌ Только создатель чата может инициировать привязку.")
        return

    # НОВАЯ ПРОВЕРКА: этот чат не должен быть репорт-чатом или админ-чатом для другого чата
    is_report_chat = db.execute(
        "SELECT main_chat_id FROM Chats WHERE report_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    is_admin_chat = db.execute(
        "SELECT main_chat_id FROM Chats WHERE admin_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if is_report_chat:
        await message.reply("❌ Этот чат уже используется как репорт-чат для другого чата.\n\n"
                           "Репорт-чат не может быть основным чатом для привязки.")
        return
    
    if is_admin_chat:
        await message.reply("❌ Этот чат уже используется как админ-чат для другого чата.\n\n"
                           "Админ-чат не может быть основным чатом для привязки.")
        return

    existing_binding = db.execute(
        "SELECT admin_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if existing_binding and existing_binding[0]:
        admin_chat_id = existing_binding[0]
        try:
            admin_chat_info = await bot.get_chat(admin_chat_id)
            admin_chat_name = admin_chat_info.title
        except Exception:
            admin_chat_name = f"ID: {admin_chat_id}"
        
        try:
            await bot.send_message(
                user_id,
                f"ℹ️ **АДМИН-ЧАТ УЖЕ ПРИВЯЗАН**\n\n"
                f"Чат: **{message.chat.title}**\n"
                f"Админ-чат: **{admin_chat_name}**\n\n"
                f"Если вы хотите изменить привязку, сначала отвяжите текущий админ-чат.",
                parse_mode="Markdown"
            )
            
            notification = await bot.send_message(
                main_chat_id,
                "ℹ️ У этого чата уже привязан админ-чат. Подробности отправлены в ЛС."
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
                
        except BotBlocked:
            await bot.send_message(main_chat_id, f"ℹ️ У этого чата уже привязан админ-чат: **{admin_chat_name}**", parse_mode="Markdown")
        except Exception as e:
            logging.error(f"Ошибка при отправке уведомления о существующей привязке: {e}")
            try:
                await bot.send_message(main_chat_id, f"ℹ️ У этого чата уже привязан админ-чат: **{admin_chat_name}**", parse_mode="Markdown")
            except:
                pass
        
        return

    token = generate_token()
    expiry_time = datetime.now() + timedelta(seconds=REPORT_TOKEN_LIFETIME) 
    
    db.execute(
        "INSERT INTO TempTokens (token, initiator_id, main_chat_id, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, main_chat_id, expiry_time.strftime('%Y-%m-%d %H:%M:%S'))
    )

    try:
        await bot.send_message(
            user_id,
            f"🔐 **КОД ДЛЯ ПРИВЯЗКИ АДМИН-ЧАТА**\n\n"
            f"Чат: **{message.chat.title}**\n\n"
            f"Теперь отправьте этот код в тот чат, где будут настройки и админские команды:\n\n"
            f"`активировать админчат {token}`\n\n"
            f"⏱ Код действителен {REPORT_TOKEN_LIFETIME // 60} минут\n\n"
            f"**Важно**: Вы должны быть создателем/админом в обоих чатах, и бот должен быть админом в админ-чате.",
            parse_mode="Markdown"
        )
        
        confirmation = await bot.send_message(
            main_chat_id,
            "✅ Код для привязки админ-чата отправлен вам в личные сообщения."
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        await asyncio.sleep(5)
        try:
            await confirmation.delete()
        except Exception:
            pass
            
    except BotBlocked:
        await bot.send_message(main_chat_id, "❌ Не могу отправить код в ЛС. Пожалуйста, откройте личные сообщения с ботом и попробуйте снова.")
    except Exception as e:
        logging.error(f"Ошибка при отправке кода в ЛС: {e}")
        try:
            await bot.send_message(main_chat_id, "❌ Произошла ошибка при отправке кода. Убедитесь, что бот может писать вам в ЛС.")
        except:
            pass

async def complete_admin_chat_binding(message: types.Message, bot):
    """Завершение привязки админ-чата"""
    admin_chat_id = message.chat.id
    user_id = message.from_user.id
    
    parts = message.text.split()
    if len(parts) != 3:
        await message.reply("❌ Неверный формат команды!\n"
                            "Используйте: `активировать админчат [6-значный токен]`", parse_mode="Markdown")
        return
        
    token = parts[2]
    if len(token) != 6 or not token.isalnum():
        await message.reply("❌ Неверный формат токена! Токен должен состоять из 6 буквенно-цифровых символов.")
        return

    result = db.execute(
        "SELECT initiator_id, main_chat_id, created_at FROM TempTokens WHERE token = ?",
        (token,), fetchone=True
    )

    if not result:
        await message.reply("❌ Неверный или неактивный токен. Пожалуйста, получите новый токен в основном чате.")
        return

    initiator_id, main_chat_id, created_at_str = result
    created_at = datetime.strptime(created_at_str, '%Y-%m-%d %H:%M:%S')

    if user_id != initiator_id:
        await message.reply("❌ Этот токен может использовать только тот, кто его запросил.")
        return
    if datetime.now() > created_at:
        await message.reply("❌ Срок действия токена истек.")
        db.execute("DELETE FROM TempTokens WHERE token = ?", (token,))
        return
        
    if admin_chat_id == main_chat_id:
        await message.reply("❌ Активацию нужно проводить в другом чате (админ-чате), а не в том, где вы запросили токен.")
        return

    try:
        me = await bot.get_chat_member(admin_chat_id, bot.id)
        
        can_post = getattr(me, 'can_post_messages', True) 
        
        if me.status != 'administrator' or can_post is False:
            await message.reply("❌ Я должен быть администратором в этом чате с правом публиковать сообщения (Send/Post messages), чтобы отправлять сюда настройки. Пожалуйста, проверьте права.")
            return
            
    except ChatNotFound:
        await message.reply("❌ Не удалось найти этот чат. Убедитесь, что я добавлен.")
        return

    # Проверяем, есть ли уже запись для этого основного чата
    existing_record = db.execute(
        "SELECT main_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if existing_record:
        db.execute(
            "UPDATE Chats SET admin_chat_id = ? WHERE main_chat_id = ?",
            (admin_chat_id, main_chat_id)
        )
    else:
        db.execute(
            "INSERT INTO Chats (main_chat_id, admin_chat_id) VALUES (?, ?)",
            (main_chat_id, admin_chat_id)
        )
    db.execute("DELETE FROM TempTokens WHERE token = ?", (token,)) 
    
    main_chat_info = await bot.get_chat(main_chat_id)
    
    await message.reply(
        f"✅ Админ-чат привязан! Настройки и административные команды для чата {main_chat_info.title} будут доступны здесь."
    )

async def unbind_admin_chat(message: types.Message, bot):
    """Отвязка админчата от основного чата"""
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("❌ Эту команду нужно использовать в групповом чате.")
        return

    main_chat_id = message.chat.id
    user_id = message.from_user.id

    if not await is_creator(main_chat_id, user_id, bot):
        await message.reply("❌ Только создатель чата может отвязать админ-чат.")
        return

    existing_binding = db.execute(
        "SELECT admin_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not existing_binding or not existing_binding[0]:
        await message.reply("ℹ️ У этого чата нет привязанного админ-чата.")
        return
    
    admin_chat_id = existing_binding[0]
    
    try:
        admin_chat_info = await bot.get_chat(admin_chat_id)
        admin_chat_name = admin_chat_info.title
    except Exception:
        admin_chat_name = f"ID: {admin_chat_id}"
    
    db.execute(
        "UPDATE Chats SET admin_chat_id = NULL WHERE main_chat_id = ?",
        (main_chat_id,)
    )
    
    try:
        await bot.send_message(
            user_id,
            f"✅ **АДМИН-ЧАТ ОТВЯЗАН**\n\n"
            f"Чат: **{message.chat.title}**\n"
            f"Отвязан админ-чат: **{admin_chat_name}**\n\n"
            f"Теперь вы можете привязать новый админ-чат командой `привязать админчат`.",
            parse_mode="Markdown"
        )
        
        confirmation = await bot.send_message(
            main_chat_id,
            f"✅ Админ-чат **{admin_chat_name}** успешно отвязан.",
            parse_mode="Markdown"
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        await asyncio.sleep(5)
        try:
            await confirmation.delete()
        except Exception:
            pass
            
    except BotBlocked:
        await bot.send_message(main_chat_id, f"✅ Админ-чат **{admin_chat_name}** успешно отвязан.", parse_mode="Markdown")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления об отвязке: {e}")
        try:
            await bot.send_message(main_chat_id, f"✅ Админ-чат **{admin_chat_name}** успешно отвязан.", parse_mode="Markdown")
        except:
            pass

async def unbind_report_chat(message: types.Message, bot):
    """Отвязка репортчата от основного чата"""
    if message.chat.type not in ['group', 'supergroup']:
        await message.reply("❌ Эту команду нужно использовать в групповом чате.")
        return

    main_chat_id = message.chat.id
    user_id = message.from_user.id

    if not await is_creator(main_chat_id, user_id, bot):
        await message.reply("❌ Только создатель чата может отвязать репорт-чат.")
        return

    existing_binding = db.execute(
        "SELECT report_chat_id FROM Chats WHERE main_chat_id = ?",
        (main_chat_id,), fetchone=True
    )
    
    if not existing_binding or not existing_binding[0]:
        await message.reply("ℹ️ У этого чата нет привязанного репорт-чата.")
        return
    
    report_chat_id = existing_binding[0]
    
    try:
        report_chat_info = await bot.get_chat(report_chat_id)
        report_chat_name = report_chat_info.title
    except Exception:
        report_chat_name = f"ID: {report_chat_id}"
    
    db.execute(
        "UPDATE Chats SET report_chat_id = NULL WHERE main_chat_id = ?",
        (main_chat_id,)
    )
    
    try:
        await bot.send_message(
            user_id,
            f"✅ **РЕПОРТ-ЧАТ ОТВЯЗАН**\n\n"
            f"Чат: **{message.chat.title}**\n"
            f"Отвязан репорт-чат: **{report_chat_name}**\n\n"
            f"Теперь вы можете привязать новый репорт-чат командой `привязать репортчат`.",
            parse_mode="Markdown"
        )
        
        confirmation = await bot.send_message(
            main_chat_id,
            f"✅ Репорт-чат **{report_chat_name}** успешно отвязан.",
            parse_mode="Markdown"
        )
        
        try:
            await message.delete()
        except Exception:
            pass
        
        await asyncio.sleep(5)
        try:
            await confirmation.delete()
        except Exception:
            pass
            
    except BotBlocked:
        await bot.send_message(main_chat_id, f"✅ Репорт-чат **{report_chat_name}** успешно отвязан.", parse_mode="Markdown")
    except Exception as e:
        logging.error(f"Ошибка при отправке уведомления об отвязке: {e}")
        try:
            await bot.send_message(main_chat_id, f"✅ Репорт-чат **{report_chat_name}** успешно отвязан.", parse_mode="Markdown")
        except:
            pass