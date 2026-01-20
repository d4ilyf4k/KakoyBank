# ValidateReferralsBot 🤖

**Telegram-бот для банков по управлению рефереральным трафиком и аналитикой.**

Платформа для агрегации рефереральных ссылок продуктов различных банков, отслеживания активности пользователей в воронке конверсии и предоставления детальной аналитики.

---

## 📋 Основные возможности

### Для пользователей
- ✅ **Просмотр каталога банков и продуктов** — интуитивный интерфейс выбора с описанием
- ✅ **Генерация персональных реферальных ссылок** — уникальные UTM-параметры для каждого пользователя
- ✅ **Обратная связь** — система рейтинга (1-5 звёзд), отзывы, рекомендация бота друзьям
- ✅ **Отслеживание финансовых данных** — история заявок, статусы, условия применения

### Для администраторов
- 📊 **Аналитический дашборд** — воронка конверсии, топ банков, топ продуктов, источники трафика
- 📈 **Метрики конверсии** — расчёт conversion rate по продуктам, скорость принятия решений, approval rate
- 💳 **Управление банками и продуктами** — CRUD операции, динамическое добавление/удаление
- 🎨 **Управление источниками трафика** — blogger management с поддержкой many-to-many отношений банков
- 📄 **Экспорт отчётов** — JSON и Markdown форматы, подготовка для конверсии в PDF
- 📅 **Гибкие периоды отчётов** — выбор за 1, 7, 30 дней или произвольный период
- ✉️ **Еженедельная рассылка** — автоматические JSON-отчёты по расписанию (воскресенье 3 AM МСК)

---

## 🏗️ Архитектура

```
ValidateReferralsBot-project/
├── main.py                     # Точка входа
├── config/                     # Конфигурация
│   ├── settings.py            # Загрузка переменных окружения
│   └── __init__.py
├── core/                       # Ядро бота
│   ├── bot_instance.py        # Инициализация Application и Dispatcher
│   ├── logger.py              # Конфигурация логирования
│   └── __init__.py
├── db/                         # Слой данных (SQLite3)
│   ├── base.py                # Управление подключениями
│   ├── users.py               # Таблица users
│   ├── applications.py        # Таблица applications (заявки)
│   ├── banks.py               # Таблица banks
│   ├── products.py            # Таблица products
│   ├── variants.py            # Таблица variants (варианты продуктов)
│   ├── funnel_events.py       # Таблица funnel_events (аналитика воронки)
│   ├── traffic_sources.py     # Таблица traffic_sources (bloggers, sources)
│   ├── conditions.py          # Таблица conditions (условия продуктов)
│   ├── finance.py             # Финансовые расчёты
│   ├── referrals.py           # Управление реферальными ссылками
│   └── __init__.py
├── handlers/                   # Обработчики команд и callback'ов
│   ├── start_handler.py       # /start, главное меню
│   ├── user_handlers.py       # Пользовательские команды
│   ├── bank_handler.py        # Выбор банков/продуктов, генерация ссылок
│   ├── profile_handler.py     # Профиль пользователя
│   ├── help_handler.py        # /help справка
│   ├── finance_handler.py     # Финансовые отчёты
│   ├── callback_handlers.py   # InlineKeyboardButton callback'и (дашборд админа)
│   ├── admin_handler.py       # Админ-команды
│   ├── admin_back.py          # Навигация в админ-меню
│   ├── admin_catalog_fsm.py   # FSM для управления каталогом
│   ├── admin_conditions_fsm.py # FSM для условий продуктов
│   ├── admin_product_fsm.py   # FSM для управления продуктами
│   ├── admin_users_handler.py # Управление пользователями (админ)
│   ├── admin_finance_handler.py # Финансовые функции (админ)
│   ├── admin_variant_handlers.py # Управление вариантами продуктов
│   ├── feedback_handler.py    # Рейтинги и отзывы пользователей
│   └── __init__.py
├── analytics/                  # Аналитика
│   ├── api/
│   │   ├── router.py          # API endpoints для отчётов
│   │   ├── summary.py         # Расчёт сводной статистики
│   │   └── __init__.py
│   └── __init__.py
├── services/                   # Бизнес-логика
│   ├── referrer_report_generator.py    # Генерация отчётов (JSON, Markdown, HTML)
│   ├── user_report_generator.py        # Персональные отчёты пользователей
│   └── __init__.py
├── jobs/                       # Фоновые задачи (APScheduler)
│   ├── weekly_aggregator.py   # Формирование weekly snapshot
│   ├── weekly_report_job.py   # Рассылка еженедельных отчётов
│   └── __init__.py
├── utils/                      # Утилиты
│   ├── keyboards.py           # Фабрика кнопок (InlineKeyboardMarkup, ReplyKeyboardMarkup)
│   ├── states.py              # FSM states для различных диалогов
│   ├── validation.py          # Валидация данных
│   ├── back_routes.py         # Навигационные обработчики
│   ├── traffic_sources.py     # Утилиты для источников трафика
│   └── __init__.py
├── data/                       # Данные
│   └── database.db            # SQLite база данных
├── requirements.txt            # Python зависимости
├── .env.example               # Шаблон переменных окружения
└── README.md
```

---

## 🗄️ Структура базы данных

### Основные таблицы

**`users`** — Пользователи системы
```sql
user_id (INTEGER PRIMARY KEY)
traffic_source (TEXT) — источник трафика (blogger key или 'unknown')
full_name (TEXT) — ФИО пользователя
created_at (DATETIME)
```

**`banks`** — Банки-партнёры
```sql
bank_key (TEXT PRIMARY KEY) — уникальный идентификатор
name (TEXT) — название банка
logo_url (TEXT) — URL логотипа
is_active (INTEGER) — статус активности
created_at (DATETIME)
```

**`products`** — Финансовые продукты (кредиты, карты и т.д.)
```sql
product_key (TEXT PRIMARY KEY)
bank_key (FOREIGN KEY) — ссылка на банк
name (TEXT) — название продукта
description (TEXT) — описание
icon (TEXT) — emoji иконка
is_active (INTEGER)
created_at (DATETIME)
```

**`variants`** — Варианты продуктов (например, Black Classic, Black Premium)
```sql
variant_key (TEXT PRIMARY KEY)
product_key (FOREIGN KEY) — ссылка на продукт
name (TEXT)
description (TEXT)
is_active (INTEGER)
```

**`applications`** — Заявки пользователей
```sql
id (INTEGER PRIMARY KEY)
user_id (FOREIGN KEY)
bank_key (FOREIGN KEY)
product_key (FOREIGN KEY)
variant_key (FOREIGN KEY)
status (TEXT) — 'pending', 'approved', 'rejected'
created_at (DATETIME)
```

**`funnel_events`** — События для аналитики воронки конверсии
```sql
id (INTEGER PRIMARY KEY)
user_id (FOREIGN KEY)
event_type (TEXT) — 'catalog_view', 'bank_selected', 'product_selected', 'application_created'
created_at (DATETIME)
```

**`traffic_sources`** — Источники трафика (bloggers, influencers и т.д.)
```sql
key (TEXT PRIMARY KEY) — уникальный идентификатор
label (TEXT) — отображаемое название
intro_text (TEXT) — приветственный текст для новых пользователей
is_active (INTEGER)
created_at (DATETIME)
```

**`blogger_bank_relationships`** — Many-to-Many: blogger ↔ banks
```sql
id (INTEGER PRIMARY KEY)
blogger_key (FOREIGN KEY)
bank_key (FOREIGN KEY)
partner_code (TEXT) — код партнёра для этого blogger
is_active (INTEGER)
agreement_date (DATE)
created_at (DATETIME)
```

---

## ⚙️ Установка и запуск

### Требования
- Python 3.9+
- pip

### Шаги

1. **Клонируйте репозиторий**
   ```bash
   git clone https://github.com/yourusername/ValidateReferralsBot.git
   cd ValidateReferralsBot
   ```

2. **Создайте виртуальное окружение**
   ```bash
   python -m venv venv
   source venv/bin/activate  # Linux/Mac
   venv\Scripts\activate      # Windows
   ```

3. **Установите зависимости**
   ```bash
   pip install -r requirements.txt
   ```

4. **Создайте `.env` файл**
   ```bash
   cp .env.example .env
   ```

5. **Заполните переменные окружения**
   ```env
   BOT_TOKEN=your_bot_token_from_telegram
   ADMIN_IDS=123456789,987654321  # comma-separated
   DATABASE_URL=sqlite:///data/database.db
   FEEDBACK_CHANNEL_ID=-1001234567890  # Telegram channel for user feedback
   ```

6. **Запустите бота**
   ```bash
   python main.py
   ```

---

## 🎯 Основные команды

### Для пользователей
- `/start` — главное меню, выбор банка/продукта
- `/help` — справка и контакты
- `/profile` — мой профиль
- `/history` — история заявок

### Для администраторов
- `/admin` — админ-панель (дашборд)
- `/report` — аналитический отчёт (гибкий выбор периода)
- `/manage_banks` — управление банками и продуктами
- `/manage_bloggers` — управление источниками трафика
- `/manage_conditions` — условия выдачи продуктов

---

## 📊 Аналитика и отчёты

### Дашборд администратора

**Метрики воронки конверсии:**
- 📱 Просмотры каталога (catalog_view)
- 🏦 Выбор банка (bank_selected)
- 💳 Выбор продукта (product_selected)
- ✅ Созданные заявки (application_created)

**Расчетные показатели:**
- Conversion Rate (CR%) = заявки / просмотры * 100
- Approval Rate = одобренные / все заявки * 100
- Hotness Score = комплексная оценка (40% CR, 30% approval, 20% speed, 10% bonus)
- CAC (Customer Acquisition Cost) = затраты / новые клиенты
- ROMI = (выручда - затраты) / затраты * 100

**Топы:**
- Top Banks by Applications
- **Top Products by Conversion Rate** (conversion % для каждого продукта)
- Top Traffic Sources by Users
- Speed Analysis (% пользователей, принявших решение за 1мин/1час/24часа)

### Форматы экспорта

**JSON** — структурированный формат для интеграций
```json
{
  "meta": {
    "period_start": "2026-01-10",
    "period_days": 7,
    "generated_at": "2026-01-17T15:30:00"
  },
  "summary": {
    "applications": 42,
    "users": 35
  },
  "funnel": [...],
  "banks": [...],
  "products": [
    {
      "bank_key": "tbank",
      "product_key": "credit",
      "variant_key": "gold",
      "applications": 5,
      "views": 8,
      "conversion_rate": 62.5
    }
  ],
  "traffic": [...]
}
```

**Markdown** — человекочитаемый формат для PDF конверсии
```markdown
# 📊 Аналитический отчёт
**Период:** Последние 7 дней

## 📈 Ключевые метрики
| Метрика | Значение |
|---------|----------|
| Всего заявок | 42 |
| Всего пользователей | 35 |

## 💳 Продукты
| Банк | Продукт | Заявок | Конверсия | Просмотров |
|------|---------|--------|-----------|------------|
| T-Bank | Credit / Gold | 5 | 62.50% | 8 |
```

---

## 🔄 Воронка конверсии и аналитика

### Отслеживаемые события

1. **catalog_view** — пользователь открыл каталог
2. **bank_selected** — выбрал банк
3. **product_selected** — выбрал продукт
4. **application_created** — создал заявку (получил ссылку)

Каждое событие логируется с `user_id`, `created_at` и другими параметрами.

### Расчёт метрик

```python
# Конверсия продукта
conversion_rate = (applications / product_views) * 100

# Hotness Score — комплексная оценка качества
hotness_score = (
    0.4 * (conversion_rate / max_conversion * 100) +  # CR importance
    0.3 * approval_rate +                              # Quality
    0.2 * fast_percent +                               # Speed
    0.1 * bonus_normalized                             # Bonus pool
)
```

---

## 🎨 Управление каталогом (Админ)

### Банки
- ✅ Создание, редактирование, удаление
- ✅ Активация/деактивация
- ✅ Управление логотипами

### Продукты
- ✅ Привязка к банкам
- ✅ Множество вариантов (variants)
- ✅ Условия выдачи (requirements)
- ✅ Иконки и описания

### Источники трафика (Bloggers)
- ✅ 3-шаговое добавление (key → label → intro)
- ✅ Many-to-Many отношения с банками
- ✅ Управление partner codes
- ✅ Активация/деактивация отношений

---

## 📤 Обратная связь пользователей

- ⭐ **Рейтинг** — 1-5 звёзд после получения ссылки
- ✍️ **Отзыв** — перенаправление в Telegram канал обратной связи
- 📤 **Рекомендация** — встроенная кнопка Telegram "Поделиться ботом"

---

## 🕐 Фоновые задачи (APScheduler)

### Еженедельный отчёт
- **День/Время:** Воскресенье, 3:00 AM МСК
- **Что отправляется:** JSON snapshot с аналитикой за последнюю неделю (пн-вс)
- **Кому:** Всем администраторам (из `ADMIN_IDS`)
- **Формат:** Структурированный JSON + caption с топом банков

---

## 🛠️ Технический стек

| Компонент | Версия | Назначение |
|-----------|--------|-----------|
| Python | 3.9+ | Язык программирования |
| aiogram | 3.x | Telegram Bot API framework |
| aiosqlite | 3.x | Асинхронная работа с SQLite |
| APScheduler | 3.10+ | Планирование фоновых задач |
| python-dotenv | — | Управление переменными окружения |

---

## 🔐 Безопасность

- ✅ Переменные окружения в `.env` (не коммитятся)
- ✅ Параметризованные SQL-запросы (защита от SQL инъекций)
- ✅ Access control по `ADMIN_IDS`
- ✅ Логирование важных действий

---

## 📝 Примеры использования

### Создание банка через админ-интерфейс
1. Нажать `/admin` → "Управление банками"
2. "Добавить банк"
3. Ввести название, логотип и описание

### Добавление источника трафика (blogger)
1. `/admin` → "Управление источниками трафика"
2. "Добавить новый источник"
3. Шаг 1: Ввести ключ (`blogger_name`)
4. Шаг 2: Ввести отображаемый текст (`Блогер Иван`)
5. Шаг 3: Ввести приветствие для пользователей (поддерживает многострочный текст)
6. Выбрать банки, с которыми работает blogger
7. Для каждого банка указать partner code

### Просмотр аналитики за произвольный период
1. `/report` или через админ-панель "Отчёты"
2. Выбрать:
   - 📊 Сегодня (1 день)
   - 📆 7 дней
   - 📅 30 дней
   - ⚙️ Другое (вводится кол-во дней вручную)
3. Просмотреть HTML отчет в чате
4. (Опционально) Скачать JSON для дальнейшей обработки

### Экспорт в PDF (Markdown → Pandoc)
1. Скачать Markdown отчет
2. Локально выполнить: `pandoc report.md -o report.pdf`
3. Получить красивый PDF для презентации

---

## 🚀 Развёртывание

### VPS / Dedicated Server
```bash
# Установить systemd service
sudo cp deploy/referralbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable referralbot
sudo systemctl start referralbot
```

### Docker (опционально)
```bash
docker build -t referralbot .
docker run -d --env-file .env referralbot
```

---

## 📞 Контакты и поддержка

**Разработчик:** @your_telegram  
**Проблемы/Предложения:** [GitHub Issues](https://github.com/yourusername/ValidateReferralsBot/issues)

---

## � Intellectual Property Notice

**ValidateReferralsBot** содержит запатентованную технологию, в частности **Hotness Score™** — алгоритм расчёта "температуры трафика".

### Hotness Score™ — Traffic Temperature Algorithm
Оригинальная методология расчёта качества трафика на основе:
- 📊 Conversion Rate (40% веса)
- ✅ Approval Rate (30% веса)
- ⚡ Скорость принятия решений (20% веса)
- 💰 Бонусный пул (10% веса)

**Этот алгоритм НЕ лицензируется для:**
- ❌ Извлечения и переиспользования в других проектах
- ❌ Коммерческого распространения без разрешения
- ❌ Реверс-инжиниринга или переиспользования
- ❌ Интеграции в конкурирующие платформы

**© 2025-2026 Arthur Galyas (d4ilyf4k). Все права защищены.**

Для лицензионных предложений, пожалуйста, свяжитесь с правообладателем.

---

## 📄 Лицензия

MIT License с дополнительными ограничениями на использование — смотрите [LICENSE](LICENSE) файл для полных деталей.

**ВАЖНО:** Код содержит защищённый авторским правом алгоритм. Неавторизованное копирование или переиспользование запрещено.

---

**Последнее обновление:** 17 января 2026 г.
**Статус:** Защищено авторским правом © 2025-2026 Arthur Galyas
