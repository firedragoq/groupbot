# --- БАЗА ДАННЫХ ---

import sqlite3
import logging
from config import DB_NAME, WARN_LIMIT, DEFAULT_MUTE_DURATION_HOURS, DEFAULT_BAN_DURATION_DAYS, DEFAULT_WARN_DURATION_DAYS

def init_db():
    """Инициализация базы данных и создание таблиц."""
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        
        # 1. Таблица для настроек чатов и наказаний
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS Chats (
                main_chat_id INTEGER PRIMARY KEY,
                report_chat_id INTEGER,
                admin_chat_id INTEGER,
                warn_limit INTEGER DEFAULT {WARN_LIMIT}, 
                mute_duration_hours INTEGER DEFAULT {DEFAULT_MUTE_DURATION_HOURS},
                ban_duration_days INTEGER DEFAULT {DEFAULT_BAN_DURATION_DAYS},
                warn_duration_days INTEGER DEFAULT {DEFAULT_WARN_DURATION_DAYS},
                UNIQUE(report_chat_id)
            )
        """)
        
        try:
            cursor.execute("SELECT admin_chat_id FROM Chats LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute("ALTER TABLE Chats ADD COLUMN admin_chat_id INTEGER NULL")
            

        # 2. Таблица для временных токенов привязки
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS TempTokens (
                token TEXT PRIMARY KEY,
                initiator_id INTEGER,
                main_chat_id INTEGER,
                created_at TIMESTAMP
            )
        """)
        
        # 3. Таблица для варнов, мутов и банов
        try:
            cursor.execute("SELECT ban_until FROM Users LIMIT 1")
        except sqlite3.OperationalError:
            try:
                cursor.execute("ALTER TABLE Users ADD COLUMN ban_until TIMESTAMP NULL")
            except sqlite3.OperationalError:
                pass

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Users (
                user_id INTEGER,
                chat_id INTEGER,
                warns INTEGER DEFAULT 0,
                mute_until TIMESTAMP NULL,
                ban_until TIMESTAMP NULL,
                mute_reason TEXT NULL,
                ban_reason TEXT NULL,
                warn_reason TEXT NULL,
                PRIMARY KEY (user_id, chat_id)
            )
        """)
        
        try:
            cursor.execute("SELECT mute_reason FROM Users LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute("ALTER TABLE Users ADD COLUMN mute_reason TEXT NULL")
        
        try:
            cursor.execute("SELECT ban_reason FROM Users LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute("ALTER TABLE Users ADD COLUMN ban_reason TEXT NULL")
            
        try:
            cursor.execute("SELECT warn_reason FROM Users LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute("ALTER TABLE Users ADD COLUMN warn_reason TEXT NULL")
        
        # 4. Таблица для админов и модераторов бота
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Staff (
                user_id INTEGER,
                chat_id INTEGER INTEGER,
                role TEXT, -- 'admin', 'moderator' или 'awaiting_...' (для настроек/апелляций)
                PRIMARY KEY (user_id, chat_id)
            )
        """)
        
        # 5. Таблица для отслеживания сообщений о репортах
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ReportedMessages (
                report_chat_msg_id INTEGER PRIMARY KEY, 
                main_chat_id INTEGER,
                main_chat_bot_msg_id INTEGER,           
                reported_user_id INTEGER,
                reported_user_name TEXT
            )
        """)
        
        # 6. НОВАЯ ТАБЛИЦА: для отслеживания апелляций
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Appeals (
                appeal_id INTEGER PRIMARY KEY AUTOINCREMENT,
                main_chat_id INTEGER,
                report_chat_msg_id INTEGER, -- ID сообщения с апелляцией в репорт-чате
                user_id INTEGER,
                punishment_type TEXT,      -- 'mute', 'ban', 'warn'
                appeal_reason TEXT,
                status TEXT DEFAULT 'pending', -- 'pending', 'rejected', 'resolved'
                created_at TIMESTAMP
            )
        """)
        
        # 7. НОВАЯ ТАБЛИЦА: настройки автомодерации
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS AutomodSettings (
                main_chat_id INTEGER PRIMARY KEY,
                antispam_punishment TEXT DEFAULT 'mute',
                antispam_duration INTEGER DEFAULT 10,
                profanity_punishment TEXT DEFAULT 'mute', 
                profanity_duration INTEGER DEFAULT 60,
                raid_punishment TEXT DEFAULT 'ban',
                raid_duration INTEGER DEFAULT 1440,
                links_punishment TEXT DEFAULT 'mute',
                links_duration INTEGER DEFAULT 60,
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        # 7. НОВАЯ ТАБЛИЦА: настройки автомодерации
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS AutomodSettings (
                main_chat_id INTEGER PRIMARY KEY,
                antispam_enabled INTEGER DEFAULT 0,
                antimat_enabled INTEGER DEFAULT 0,
                antiraid_enabled INTEGER DEFAULT 0,
                antilink_enabled INTEGER DEFAULT 0,
                captcha_enabled INTEGER DEFAULT 0,
                quarantine_enabled INTEGER DEFAULT 0,
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        # 8. НОВАЯ ТАБЛИЦА: запрещенные слова
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS BannedWords (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                main_chat_id INTEGER,
                word TEXT,
                action TEXT DEFAULT 'warn', -- 'warn', 'mute', 'ban'
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        # 9. НОВАЯ ТАБЛИЦА: разрешенные домены
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS AllowedDomains (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                main_chat_id INTEGER,
                domain TEXT,
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        # 10. НОВАЯ ТАБЛИЦА: пользователи на карантине
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS Quarantine (
                user_id INTEGER,
                chat_id INTEGER,
                quarantine_until TIMESTAMP,
                PRIMARY KEY (user_id, chat_id)
            )
        """)

        # 11. НОВАЯ ТАБЛИЦА: логи автомодерации
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS AutomodLogs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                main_chat_id INTEGER,
                user_id INTEGER,
                action_type TEXT, -- 'antispam', 'antimat', 'antiraid', 'antilink'
                message_text TEXT,
                action_taken TEXT, -- 'warn', 'mute', 'ban', 'delete'
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 12. НОВАЯ ТАБЛИЦА: детальные логи всех действий
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS DetailedLogs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                main_chat_id INTEGER,
                log_type TEXT, -- 'moderation', 'message', 'member', 'chat'
                action TEXT, -- 'ban', 'mute', 'delete', 'edit', 'join', 'leave', etc.
                moderator_id INTEGER, -- ID модератора (если применимо)
                target_user_id INTEGER, -- ID цели действия
                target_message_id INTEGER, -- ID сообщения (если применимо)
                old_content TEXT, -- Старое содержимое (для редактирования)
                new_content TEXT, -- Новое содержимое
                reason TEXT, -- Причина действия
                additional_data TEXT, -- Дополнительные данные в JSON
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        # 13. НОВАЯ ТАБЛИЦА: настройки лог-чата
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS LogSettings (
                main_chat_id INTEGER PRIMARY KEY,
                log_chat_id INTEGER,
                log_chat_type TEXT DEFAULT 'separate', -- 'separate' или 'topics'
                moderation_topic_id INTEGER, -- ID темы для модерации (если topics)
                message_topic_id INTEGER, -- ID темы для сообщений
                member_topic_id INTEGER, -- ID темы для участников
                chat_topic_id INTEGER, -- ID темы для изменений чата
                export_enabled INTEGER DEFAULT 1,
                retention_days INTEGER DEFAULT 30, -- Сколько дней хранить логи
                last_sync TEXT, -- Время последней синхронизации с Admin Log
                FOREIGN KEY (main_chat_id) REFERENCES Chats(main_chat_id)
            )
        """)

        conn.commit()

class DB:
    def __init__(self, db_name):
        self.db_name = db_name

    def execute(self, query, params=(), fetchone=False, fetchall=False):
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            conn.commit()
            if fetchone:
                return cursor.fetchone()
            if fetchall:
                return cursor.fetchall()

db = DB(DB_NAME)