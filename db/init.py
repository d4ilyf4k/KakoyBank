import asyncio
import os
from .base import DB_PATH, get_db_connection

async def initialize_database():
    async with get_db_connection() as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute("PRAGMA synchronous=NORMAL;")
        await db.execute("PRAGMA busy_timeout=5000;")
        await db.execute("PRAGMA foreign_keys=ON;")
        await db.execute("PRAGMA temp_store=MEMORY;")
        await db.execute("PRAGMA optimize;")
        # ===== СОЗДАНИЕ ТАБЛИЦ =====
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT NULL,
            has_consent INTEGER DEFAULT 0,
            traffic_source TEXT DEFAULT 'organic',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)
        
        await db.execute("""
        CREATE TABLE IF NOT EXISTS catalog_views (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            bank_key TEXT,
            viewed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS funnel_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            bank_key TEXT,
            product_key TEXT,
            variant_key TEXT,
            traffic_source TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)
        
        await db.execute("""
        CREATE TABLE IF NOT EXISTS referral_progress (
            user_id INTEGER PRIMARY KEY,
            card_received INTEGER DEFAULT 0,
            card_activated INTEGER DEFAULT 0,
            card_received_date DATETIME,
            card_activated_date DATETIME,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS conditions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            type TEXT NOT NULL,
            related_key INTEGER NOT NULL,
            active INTEGER DEFAULT 0
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS referral_links (
            bank_key TEXT NOT NULL,
            product_key TEXT NOT NULL,
            variant_key TEXT NULL,
            base_url TEXT NOT NULL,
            utm_source TEXT,
            utm_medium TEXT,
            utm_campaign TEXT,
            is_active INTEGER DEFAULT 1,
            updated_at DATETIME,
            PRIMARY KEY (bank_key, product_key, variant_key)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_key TEXT NOT NULL,
            product_key TEXT NOT NULL,
            product_name TEXT NOT NULL,
            description TEXT,
            is_active INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (bank_key, product_key)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_key TEXT NOT NULL,
            product_key TEXT NOT NULL,
            variant_key TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            is_active INTEGER DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (bank_key, product_key, variant_key)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS traffic_sources (
            source_key TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            intro TEXT,
            platform TEXT,
            contact_info TEXT,
            is_blogger INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS banks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bank_key TEXT NOT NULL UNIQUE,
            bank_name TEXT NOT NULL,
            bank_title TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """)
        
        await db.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            bank_key TEXT NOT NULL,
            product_key TEXT NOT NULL,
            variant_key TEXT,
            traffic_source TEXT NOT NULL,
            ref_code TEXT,
            is_approved INTEGER DEFAULT 0,
            approved_at DATETIME,
            estimated_ltv REAL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, bank_key, product_key, variant_key),
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        # Новые таблицы
        await db.execute("""
        CREATE TABLE IF NOT EXISTS ref_codes (
            code TEXT PRIMARY KEY,
            blogger_key TEXT REFERENCES traffic_sources(source_key),
            bank_key TEXT REFERENCES banks(bank_key),
            partner_code TEXT,
            is_active INTEGER DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME,
            max_uses INTEGER DEFAULT NULL,
            use_count INTEGER DEFAULT 0
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS blogger_bank_relationships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            blogger_key TEXT NOT NULL REFERENCES traffic_sources(source_key),
            bank_key TEXT NOT NULL REFERENCES banks(bank_key),
            partner_code TEXT UNIQUE,
            is_active INTEGER DEFAULT 1,
            agreement_date DATE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(blogger_key, bank_key)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS marketing_spend (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            blogger_key TEXT REFERENCES traffic_sources(source_key),
            bank_key TEXT REFERENCES banks(bank_key),
            amount REAL NOT NULL,
            currency TEXT DEFAULT 'RUB',
            spend_date DATE NOT NULL,
            description TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS user_sessions (
            session_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(user_id),
            ref_code TEXT,
            blogger_key TEXT,
            bank_key TEXT,
            started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            ended_at DATETIME,
            duration_seconds INTEGER
        )
        """)

        # ===== ФУНКЦИЯ ДЛЯ ПРОВЕРКИ И ДОБАВЛЕНИЯ КОЛОНОК =====
        async def add_missing_columns(table_name, columns):
            """Добавляет недостающие колонки в таблицу"""
            try:
                cursor = await db.execute(f"PRAGMA table_info({table_name})")
                existing_columns = [row[1].lower() for row in await cursor.fetchall()]
                
                columns_added = 0
                for column_name, column_type in columns:
                    if column_name.lower() not in existing_columns:
                        try:
                            await db.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
                            print(f"✅ Добавлено поле {column_name} в таблицу {table_name}")
                            columns_added += 1
                        except Exception as e:
                            print(f"❌ Ошибка при добавлении поля {column_name} в {table_name}: {e}")
                
                if columns_added == 0:
                    print(f"✓ Все поля проверены в таблице {table_name}")
                    
            except Exception as e:
                print(f"⚠️ Ошибка при проверке таблицы {table_name}: {e}")

        # ===== ПРОВЕРКА И ДОБАВЛЕНИЕ ПОЛЕЙ ДЛЯ ВСЕХ ТАБЛИЦ =====
        print("\n🔍 Проверка структуры таблиц...")
        
        # Поля для каждой таблицы (колонка, тип)
        table_migrations = {
            'users': [
                ('full_name', 'TEXT'),
                ('has_consent', 'INTEGER DEFAULT 0'),
                ('traffic_source', 'TEXT DEFAULT "organic"'),
            ],
            'catalog_views': [
                ('user_id', 'INTEGER NOT NULL'),
                ('bank_key', 'TEXT'),
                ('viewed_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'funnel_events': [
                ('user_id', 'INTEGER NOT NULL'),
                ('event_type', 'TEXT NOT NULL'),
                ('bank_key', 'TEXT'),
                ('product_key', 'TEXT'),
                ('variant_key', 'TEXT'),
                ('traffic_source', 'TEXT'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'referral_progress': [
                ('card_received', 'INTEGER DEFAULT 0'),
                ('card_activated', 'INTEGER DEFAULT 0'),
                ('card_received_date', 'DATETIME'),
                ('card_activated_date', 'DATETIME'),
            ],
            'conditions': [
                ('text', 'TEXT NOT NULL'),
                ('type', 'TEXT NOT NULL'),
                ('related_key', 'INTEGER NOT NULL'),
                ('active', 'INTEGER DEFAULT 0'),
            ],
            'referral_links': [
                ('bank_key', 'TEXT NOT NULL'),
                ('product_key', 'TEXT NOT NULL'),
                ('variant_key', 'TEXT'),
                ('base_url', 'TEXT NOT NULL'),
                ('utm_source', 'TEXT'),
                ('utm_medium', 'TEXT'),
                ('utm_campaign', 'TEXT'),
                ('is_active', 'INTEGER DEFAULT 1'),
                ('updated_at', 'DATETIME'),
            ],
            'products': [
                ('bank_key', 'TEXT NOT NULL'),
                ('product_key', 'TEXT NOT NULL'),
                ('product_name', 'TEXT NOT NULL'),
                ('description', 'TEXT'),
                ('is_active', 'INTEGER DEFAULT 0'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'variants': [
                ('bank_key', 'TEXT NOT NULL'),
                ('product_key', 'TEXT NOT NULL'),
                ('variant_key', 'TEXT NOT NULL'),
                ('title', 'TEXT NOT NULL'),
                ('description', 'TEXT'),
                ('is_active', 'INTEGER DEFAULT 1'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'traffic_sources': [
                ('source_key', 'TEXT PRIMARY KEY'),
                ('label', 'TEXT NOT NULL'),
                ('intro', 'TEXT'),
                ('platform', 'TEXT'),
                ('contact_info', 'TEXT'),
                ('is_blogger', 'INTEGER DEFAULT 0'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'banks': [
                ('bank_key', 'TEXT NOT NULL UNIQUE'),
                ('bank_name', 'TEXT NOT NULL'),
                ('bank_title', 'TEXT NOT NULL'),
                ('is_active', 'INTEGER NOT NULL DEFAULT 1'),
            ],
            'applications': [
                ('user_id', 'INTEGER NOT NULL'),
                ('bank_key', 'TEXT NOT NULL'),
                ('product_key', 'TEXT NOT NULL'),
                ('variant_key', 'TEXT'),
                ('traffic_source', 'TEXT NOT NULL'),
                ('ref_code', 'TEXT'),
                ('is_approved', 'INTEGER DEFAULT 0'),
                ('approved_at', 'DATETIME'),
                ('estimated_ltv', 'REAL'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
                ('updated_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'ref_codes': [
                ('code', 'TEXT PRIMARY KEY'),
                ('blogger_key', 'TEXT'),
                ('bank_key', 'TEXT'),
                ('partner_code', 'TEXT'),
                ('is_active', 'INTEGER DEFAULT 1'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
                ('expires_at', 'DATETIME'),
                ('max_uses', 'INTEGER DEFAULT NULL'),
                ('use_count', 'INTEGER DEFAULT 0'),
            ],
            'blogger_bank_relationships': [
                ('blogger_key', 'TEXT NOT NULL'),
                ('bank_key', 'TEXT NOT NULL'),
                ('partner_code', 'TEXT UNIQUE'),
                ('is_active', 'INTEGER DEFAULT 1'),
                ('agreement_date', 'DATE'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'marketing_spend': [
                ('blogger_key', 'TEXT'),
                ('bank_key', 'TEXT'),
                ('amount', 'REAL NOT NULL'),
                ('currency', 'TEXT DEFAULT "RUB"'),
                ('spend_date', 'DATE NOT NULL'),
                ('description', 'TEXT'),
                ('created_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
            ],
            'user_sessions': [
                ('session_id', 'TEXT PRIMARY KEY'),
                ('user_id', 'INTEGER NOT NULL'),
                ('ref_code', 'TEXT'),
                ('blogger_key', 'TEXT'),
                ('bank_key', 'TEXT'),
                ('started_at', 'DATETIME DEFAULT CURRENT_TIMESTAMP'),
                ('ended_at', 'DATETIME'),
                ('duration_seconds', 'INTEGER'),
            ],
        }
        
        # Проверяем и добавляем поля для всех таблиц
        for table_name, columns in table_migrations.items():
            await add_missing_columns(table_name, columns)
        
        # ===== ЗАПОЛНЕНИЕ ДАННЫХ ПО УМОЛЧАНИЮ =====
        try:
            from utils.traffic_sources import TRAFFIC_SOURCES
            for k, v in TRAFFIC_SOURCES.items():
                await db.execute(
                    "INSERT OR IGNORE INTO traffic_sources (source_key, label, intro) VALUES (?, ?, ?)",
                    (k, v.get('label'), v.get('intro'))
                )
            print("✅ Данные источников трафика добавлены")
        except Exception as e:
            print(f"⚠️ Не удалось загрузить источники трафика: {e}")

        # ===== СОЗДАНИЕ ИНДЕКСОВ =====
        print("\n📊 Создание индексов...")
        
        indexes = [
            # Пользователи
            ("idx_users_created_at", "users(created_at)"),
            
            # Заявки
            ("idx_applications_created", "applications(created_at)"),
            ("idx_applications_user_id", "applications(user_id)"),
            ("idx_applications_source", "applications(traffic_source)"),
            ("idx_applications_approved", "applications(is_approved, created_at)"),
            ("idx_applications_composite", "applications(user_id, bank_key, created_at)"),
            
            # Воронка
            ("idx_funnel_user", "funnel_events(user_id)"),
            ("idx_funnel_type", "funnel_events(event_type)"),
            ("idx_funnel_created", "funnel_events(created_at)"),
            ("idx_funnel_composite", "funnel_events(user_id, event_type, created_at)"),
            
            # Реферальные ссылки
            ("idx_reflinks_lookup", "referral_links(bank_key, product_key, variant_key)"),
            
            # Реф коды
            ("idx_ref_codes_blogger", "ref_codes(blogger_key)"),
            ("idx_ref_codes_bank", "ref_codes(bank_key)"),
            ("idx_ref_codes_active", "ref_codes(is_active, expires_at)"),
            
            # Сессии
            ("idx_sessions_user", "user_sessions(user_id, started_at)"),
            ("idx_sessions_ref", "user_sessions(ref_code)"),
            
            # Маркетинговые расходы
            ("idx_marketing_blogger", "marketing_spend(blogger_key, spend_date)"),
            ("idx_marketing_bank", "marketing_spend(bank_key, spend_date)"),
            
            # Дополнительные индексы
            ("idx_conditions_active", "conditions(active, type)"),
            ("idx_products_active", "products(is_active, bank_key)"),
            ("idx_variants_active", "variants(is_active, bank_key, product_key)"),
            ("idx_traffic_sources_blogger", "traffic_sources(is_blogger)"),
            ("idx_blogger_relationships", "blogger_bank_relationships(blogger_key, bank_key, is_active)"),
        ]
        
        for index_name, index_on in indexes:
            try:
                await db.execute(f"CREATE INDEX IF NOT EXISTS {index_name} ON {index_on}")
                print(f"✓ Индекс {index_name} создан/проверен")
            except Exception as e:
                print(f"❌ Ошибка создания индекса {index_name}: {e}")

        await db.execute("PRAGMA optimize;")

        await db.commit()
        wal_path = f"{DB_PATH}-wal"
        shm_path = f"{DB_PATH}-shm"
        
        print("\nПроверка состояния WAL перед закрытием:")
        if os.path.exists(wal_path):
            size = os.path.getsize(wal_path)
            print(f"✅ WAL файл активен: {wal_path} ({size} байт)")
        else:
            print("❌ WAL файл не найден (возможно, не было новых записей)")
            
        if os.path.exists(shm_path):
            print(f"✅ SHM файл (shared memory) активен: {shm_path}")
     
        print("\n🎉 База данных полностью инициализирована и проверена")
        await asyncio.sleep(10)