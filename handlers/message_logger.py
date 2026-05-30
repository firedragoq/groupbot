# --- ЛОГИРОВАНИЕ СООБЩЕНИЙ И СОБЫТИЙ ---

import logging
from aiogram import types
from handlers.logging_system import log_action

async def log_message_delete(message: types.Message):
    """Логирование удаления сообщения"""
    try:
        chat_id = message.chat.id
        message_text = message.text or message.caption or "[медиа]"
        
        await log_action(
            chat_id, 'message', 'delete', 
            target_user_id=message.from_user.id,
            target_message_id=message.message_id,
            old_content=message_text
        )
    except Exception as e:
        logging.error(f"Ошибка логирования удаления сообщения: {e}")

async def log_message_edit(old_message: types.Message, new_message: types.Message):
    """Логирование редактирования сообщения"""
    try:
        chat_id = new_message.chat.id
        old_text = old_message.text or old_message.caption or "[медиа]"
        new_text = new_message.text or new_message.caption or "[медиа]"
        
        if old_text != new_text:
            await log_action(
                chat_id, 'message', 'edit',
                target_user_id=new_message.from_user.id,
                target_message_id=new_message.message_id,
                old_content=old_text,
                new_content=new_text
            )
    except Exception as e:
        logging.error(f"Ошибка логирования редактирования сообщения: {e}")

async def log_member_join(message: types.Message):
    """Логирование входа участника"""
    try:
        chat_id = message.chat.id
        
        for new_member in message.new_chat_members:
            await log_action(
                chat_id, 'member', 'join',
                target_user_id=new_member.id,
                additional_data={
                    'username': new_member.username,
                    'first_name': new_member.first_name,
                    'is_bot': new_member.is_bot
                }
            )
    except Exception as e:
        logging.error(f"Ошибка логирования входа участника: {e}")

async def log_member_leave(message: types.Message):
    """Логирование выхода участника"""
    try:
        chat_id = message.chat.id
        left_member = message.left_chat_member
        
        await log_action(
            chat_id, 'member', 'leave',
            target_user_id=left_member.id,
            additional_data={
                'username': left_member.username,
                'first_name': left_member.first_name,
                'is_bot': left_member.is_bot
            }
        )
    except Exception as e:
        logging.error(f"Ошибка логирования выхода участника: {e}")

async def log_chat_title_change(message: types.Message):
    """Логирование изменения названия чата"""
    try:
        chat_id = message.chat.id
        new_title = message.new_chat_title
        
        await log_action(
            chat_id, 'chat', 'title_change',
            moderator_id=message.from_user.id,
            new_content=new_title,
            additional_data={'new_title': new_title}
        )
    except Exception as e:
        logging.error(f"Ошибка логирования изменения названия чата: {e}")

async def log_chat_photo_change(message: types.Message):
    """Логирование изменения фото чата"""
    try:
        chat_id = message.chat.id
        
        if message.new_chat_photo:
            action = 'photo_set'
        elif message.delete_chat_photo:
            action = 'photo_delete'
        else:
            return
        
        await log_action(
            chat_id, 'chat', action,
            moderator_id=message.from_user.id
        )
    except Exception as e:
        logging.error(f"Ошибка логирования изменения фото чата: {e}")

async def log_pinned_message(message: types.Message):
    """Логирование закрепления сообщения"""
    try:
        chat_id = message.chat.id
        pinned_message = message.pinned_message
        
        if pinned_message:
            pinned_text = pinned_message.text or pinned_message.caption or "[медиа]"
            
            await log_action(
                chat_id, 'chat', 'pin',
                moderator_id=message.from_user.id,
                target_message_id=pinned_message.message_id,
                old_content=pinned_text[:200]
            )
    except Exception as e:
        logging.error(f"Ошибка логирования закрепления сообщения: {e}")

async def handle_service_message(message: types.Message):
    """Обработка служебных сообщений"""
    if message.new_chat_members:
        await log_member_join(message)
    
    if message.left_chat_member:
        await log_member_leave(message)
    
    if message.new_chat_title:
        await log_chat_title_change(message)
    
    if message.new_chat_photo or message.delete_chat_photo:
        await log_chat_photo_change(message)
    
    if message.pinned_message:
        await log_pinned_message(message)