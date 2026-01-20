import logging
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from datetime import datetime

from db.traffic_sources import (
    get_all_sources, add_source, delete_source, get_source, update_source,
    get_blogger_banks, add_blogger_bank_relationship, remove_blogger_bank_relationship
)
from db.banks import get_active_banks
from config import settings
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router()
logger = logging.getLogger(__name__)

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger.setLevel(logging.INFO)

class TrafficSourceFSM(StatesGroup):
    awaiting_source_key = State()
    awaiting_label = State()
    awaiting_intro = State()
    awaiting_search_query = State()
    awaiting_edit_label = State()
    awaiting_edit_intro = State()

def is_admin(user_id: int) -> bool:
    return user_id in settings.ADMIN_IDS


async def check_source_exists(key: str) -> bool:
    """Проверяет существование источника"""
    try:
        existing = await get_source(key)
        return existing is not None
    except Exception as e:
        logger.error(f"Error checking source: {e}")
        return False

# ==========================
# ГЛАВНОЕ МЕНЮ
# ==========================
@router.callback_query(F.data == "admin:traffic_sources")
async def admin_traffic_sources_root(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    await state.clear()
    
    rows = await get_all_sources()
    
    text = "📡 <b>Управление источниками трафика</b>\n\n"
    text += f"📊 <b>Статистика:</b>\n"
    text += f"• Всего источников: <b>{len(rows)}</b>\n"
    
    try:
        sources_with_banks = 0
        for row in rows:
            banks = await get_blogger_banks(row['source_key'])
            if banks:
                sources_with_banks += 1
        text += f"• С привязанными банками: <b>{sources_with_banks}</b>\n"
    except:
        pass
    
    text += "\n<b>🆕 Последние источники:</b>\n"
    
    if not rows:
        text += "— пока нет источников\n"
    else:
        recent_sources = rows[-3:] if len(rows) >= 3 else rows
        for i, source in enumerate(recent_sources, 1):
            banks = await get_blogger_banks(source['source_key'])
            bank_count = len(banks) if banks else 0
            bank_text = f"🏦 {bank_count}" if bank_count > 0 else "—"
            text += f"{i}. <b>{source['source_key'][:15]}</b> - {bank_text}\n"
    
    builder = InlineKeyboardBuilder()
    builder.row(
        types.InlineKeyboardButton(text="➕ Добавить новый", callback_data="traffic:create:start")
    )
    builder.row(
        types.InlineKeyboardButton(text="🔍 Поиск", callback_data="traffic:search"),
        types.InlineKeyboardButton(text="📋 Все источники", callback_data="traffic:list:page:0")
    )
    builder.row(
        types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_panel")
    )

    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await cb.answer()

# ==========================
# СОЗДАНИЕ ИСТОЧНИКА
# ==========================
@router.callback_query(F.data == "traffic:create:start")
async def start_create_source(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    await state.clear()
    await state.set_state(TrafficSourceFSM.awaiting_source_key)
    
    logger.info(f"🆕 Starting create source for user {cb.from_user.id}")
    
    await cb.message.answer(
        "📝 <b>Создание нового источника</b>\n\n"
        "<b>Шаг 1 из 3: Технический ключ</b>\n\n"
        "Введите уникальный технический ключ:\n"
        "• Только буквы, цифры, подчёркивание\n"
        "• Пример: <code>blogger_42</code>\n\n"
        "Введите ключ:",
        parse_mode="HTML"
    )
    await cb.answer()

@router.message(TrafficSourceFSM.awaiting_source_key)
async def input_source_key(message: types.Message, state: FSMContext):
    logger.info(f"🔑 Processing key input for user {message.from_user.id}")
    
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    key = message.text.strip()
    logger.info(f"🔑 Key received: '{key}'")
    
    if not key or len(key) > 50:
        await message.answer("❌ Ключ должен быть от 1 до 50 символов.")
        return
    
    if not all(c.isalnum() or c == '_' for c in key):
        await message.answer("❌ Ключ может содержать только буквы, цифры и подчёркивание.")
        return
    
    try:
        existing = await get_source(key)
        if existing:
            await message.answer(f"❌ Ключ '{key}' уже существует.")
            return
    except Exception as e:
        logger.error(f"Error checking key: {e}")
        await message.answer("❌ Ошибка проверки ключа.")
        await state.clear()
        return
    
    await state.update_data(source_key=key)
    await state.set_state(TrafficSourceFSM.awaiting_label)
    logger.info(f"✅ Key saved, moving to step 2")
    
    await message.answer(
        f"✅ Ключ сохранён: <code>{key}</code>\n\n"
        "<b>Шаг 2 из 3: Название</b>\n\n"
        "Введите читаемое название источника:\n"
        "• Минимум 3 символа\n"
        "• Максимум 100 символов\n\n"
        "Введите название:",
        parse_mode="HTML"
    )

@router.message(TrafficSourceFSM.awaiting_label)
async def input_label(message: types.Message, state: FSMContext):
    logger.info(f"🏷️ Processing label input for user {message.from_user.id}")
    
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    label = message.text.strip()
    logger.info(f"🏷️ Label received: '{label}'")
    
    if not label or len(label) < 3:
        await message.answer("❌ Название должно быть не менее 3 символов.")
        return
    
    if len(label) > 100:
        await message.answer("❌ Название должно быть не более 100 символов.")
        return
    
    await state.update_data(label=label)
    await state.set_state(TrafficSourceFSM.awaiting_intro)
    logger.info(f"✅ Label saved, moving to step 3")
    
    await message.answer(
        f"✅ Название сохранено: {label}\n\n"
        "<b>Шаг 3 из 3: Приветственное сообщение</b>\n\n"
        "Введите сообщение для пользователей:\n"
        "• Может быть многострочным\n"
        "• Поддерживает HTML-разметку\n\n"
        "Введите сообщение:",
        parse_mode="HTML"
    )

@router.message(TrafficSourceFSM.awaiting_intro)
async def input_intro(message: types.Message, state: FSMContext):
    logger.info(f"💬 Processing intro input for user {message.from_user.id}")
    
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    intro = message.text.strip()
    logger.info(f"💬 Intro received, length: {len(intro)}")
    
    if not intro:
        await message.answer("❌ Сообщение не может быть пустым.")
        return
    
    data = await state.get_data()
    key = data.get('source_key')
    label = data.get('label')
    
    logger.info(f"📦 Data from state: key={key}, label={label}")
    
    if not key or not label:
        await message.answer("❌ Ошибка данных. Начните заново.")
        await state.clear()
        return
    
    try:
        await add_source(key, label, intro)
        logger.info(f"✅ Source created: {key} - {label}")
        
        await state.clear()
        
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(text="⚙️ Управлять", callback_data=f"traffic:manage:{key}"),
            types.InlineKeyboardButton(text="🏦 Привязать банки", callback_data=f"traffic:banks:{key}")
        )
        builder.row(
            types.InlineKeyboardButton(text="➕ Ещё один", callback_data="traffic:create:start"),
            types.InlineKeyboardButton(text="📋 В список", callback_data="traffic:list:page:0")
        )
        
        await message.answer(
            f"✅ <b>Источник создан успешно!</b>\n\n"
            f"<b>Ключ:</b> <code>{key}</code>\n"
            f"<b>Название:</b> {label}\n\n"
            f"Что дальше?",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        
    except Exception as e:
        logger.error(f"❌ Error creating source: {e}", exc_info=True)
        await message.answer(f"❌ Ошибка при создании: {str(e)[:100]}")
        await state.clear()

# ==========================
# ПОИСК
# ==========================
@router.callback_query(F.data == "traffic:search")
async def start_search(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    await state.clear()
    await state.set_state(TrafficSourceFSM.awaiting_search_query)
    
    await cb.message.answer(
        "🔍 <b>Поиск источников</b>\n\n"
        "Введите часть названия или ключа для поиска:\n"
        "(минимум 2 символа)",
        parse_mode="HTML"
    )
    await cb.answer()

@router.message(TrafficSourceFSM.awaiting_search_query)
async def process_search_query(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    query = message.text.strip()
    
    if len(query) < 2:
        await message.answer("❌ Введите минимум 2 символа для поиска.")
        return
    
    all_sources = await get_all_sources()
    found_sources = []
    
    for source in all_sources:
        if (query.lower() in source['source_key'].lower() or 
            query.lower() in source['label'].lower()):
            found_sources.append(source)
    
    await state.clear()
    
    if not found_sources:
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(text="🔄 Новый поиск", callback_data="traffic:search"),
            types.InlineKeyboardButton(text="⬅️ В меню", callback_data="admin:traffic_sources")
        )
        
        await message.answer(
            f"🔍 <b>По запросу '{query}' ничего не найдено</b>\n\n"
            f"Всего источников в системе: {len(all_sources)}",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        return
    
    text = f"🔍 <b>Результаты поиска '{query}':</b>\n\n"
    text += f"Найдено: <b>{len(found_sources)}</b> источник(ов)\n\n"
    
    builder = InlineKeyboardBuilder()
    
    for source in found_sources[:10]:
        builder.row(
            types.InlineKeyboardButton(text=f"⚙️ {source['source_key'][:15]}", callback_data=f"traffic:manage:{source['source_key']}"),
            types.InlineKeyboardButton(text=f"✏️", callback_data=f"traffic:edit:{source['source_key']}")
        )
    
    if len(found_sources) > 10:
        text += f"... и ещё {len(found_sources) - 10} источник(ов)\n\n"
    
    builder.row(
        types.InlineKeyboardButton(text="🔄 Новый поиск", callback_data="traffic:search"),
        types.InlineKeyboardButton(text="⬅️ В меню", callback_data="admin:traffic_sources")
    )
    
    await message.answer(text, parse_mode="HTML", reply_markup=builder.as_markup())

# ==========================
# СПИСОК ИСТОЧНИКОВ
# ==========================
@router.callback_query(F.data.startswith("traffic:list:page:"))
async def list_sources_page(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    try:
        page = int(cb.data.split(":")[-1])
    except:
        page = 0
    
    all_sources = await get_all_sources()
    
    if not all_sources:
        await cb.message.edit_text(
            "📭 <b>Нет источников трафика</b>\n\n"
            "Нажмите 'Добавить', чтобы создать первый источник.",
            parse_mode="HTML",
            reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[
                [types.InlineKeyboardButton(text="➕ Добавить", callback_data="traffic:create:start")],
                [types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:traffic_sources")]
            ])
        )
        await cb.answer()
        return
    
    items_per_page = 8
    total_pages = max(1, (len(all_sources) - 1) // items_per_page + 1)
    
    if page < 0:
        page = 0
    elif page >= total_pages:
        page = total_pages - 1
    
    start_idx = page * items_per_page
    end_idx = start_idx + items_per_page
    page_sources = all_sources[start_idx:end_idx]
    
    text = f"📋 <b>Все источники трафика</b>\n\n"
    text += f"Страница <b>{page + 1}</b> из <b>{total_pages}</b>\n"
    text += f"Всего: <b>{len(all_sources)}</b> источников\n\n"
    
    for i, source in enumerate(page_sources, start_idx + 1):
        banks = await get_blogger_banks(source['source_key'])
        bank_count = len(banks) if banks else 0
        bank_icon = "🏦" if bank_count > 0 else "📭"
        text += f"{i}. <b>{source['source_key'][:20]}</b> {bank_icon}{bank_count if bank_count > 0 else ''}\n"
    
    builder = InlineKeyboardBuilder()
    
    for source in page_sources:
        builder.row(
            types.InlineKeyboardButton(text=f"⚙️ {source['source_key'][:12]}", callback_data=f"traffic:manage:{source['source_key']}"),
            types.InlineKeyboardButton(text=f"✏️", callback_data=f"traffic:edit:{source['source_key']}"),
            types.InlineKeyboardButton(text=f"🗑", callback_data=f"traffic:delete_ask:{source['source_key']}")
        )
    
    pagination_buttons = []
    
    if page > 0:
        pagination_buttons.append(types.InlineKeyboardButton(text="◀️", callback_data=f"traffic:list:page:{page - 1}"))
    
    pagination_buttons.append(types.InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="traffic:list:page:0"))
    
    if page < total_pages - 1:
        pagination_buttons.append(types.InlineKeyboardButton(text="▶️", callback_data=f"traffic:list:page:{page + 1}"))
    
    if pagination_buttons:
        builder.row(*pagination_buttons)
    
    builder.row(
        types.InlineKeyboardButton(text="➕ Добавить", callback_data="traffic:create:start"),
        types.InlineKeyboardButton(text="🔍 Поиск", callback_data="traffic:search")
    )
    
    builder.row(
        types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:traffic_sources")
    )
    
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await cb.answer()

# ==========================
# УПРАВЛЕНИЕ ИСТОЧНИКОМ
# ==========================
@router.callback_query(F.data.startswith("traffic:manage:"))
async def manage_source(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    banks = await get_blogger_banks(key)
    
    text = f"⚙️ <b>Управление источником</b>\n\n"
    text += f"<b>Ключ:</b> <code>{key}</code>\n"
    text += f"<b>Название:</b> {source.get('label', 'Не указано')}\n\n"
    
    text += f"<b>🏦 Привязанные банки:</b>\n"
    if banks:
        for bank in banks:
            text += f"• {bank.get('bank_title', bank.get('bank_key', 'Неизвестно'))}\n"
    else:
        text += "— не привязано\n"
    
    text += f"\n<b>📝 Приветственное сообщение:</b>\n"
    intro = source.get('intro_message', 'Не указано')
    if len(intro) > 150:
        text += f"<code>{intro[:150]}...</code>"
    else:
        text += f"<code>{intro}</code>"
    
    builder = InlineKeyboardBuilder()
    
    builder.row(
        types.InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"traffic:edit:{key}"),
        types.InlineKeyboardButton(text="🏦 Банки", callback_data=f"traffic:banks:{key}")
    )
    
    builder.row(
        types.InlineKeyboardButton(text="🗑 Удалить", callback_data=f"traffic:delete_ask:{key}"),
        types.InlineKeyboardButton(text="📊 Статистика", callback_data=f"traffic:stats:{key}")
    )
    
    builder.row(
        types.InlineKeyboardButton(text="⬅️ К списку", callback_data="traffic:list:page:0"),
        types.InlineKeyboardButton(text="🏠 В меню", callback_data="admin:traffic_sources")
    )
    
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await cb.answer()

# ==========================
# РЕДАКТИРОВАНИЕ
# ==========================
@router.callback_query(F.data.startswith("traffic:edit:"))
async def start_edit_source(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    builder = InlineKeyboardBuilder()
    builder.row(
        types.InlineKeyboardButton(text="🏷️ Изменить название", callback_data=f"traffic:edit_field:label:{key}"),
        types.InlineKeyboardButton(text="📝 Изменить сообщение", callback_data=f"traffic:edit_field:intro:{key}")
    )
    builder.row(
        types.InlineKeyboardButton(text="❌ Отмена", callback_data=f"traffic:manage:{key}")
    )
    
    await cb.message.edit_text(
        f"✏️ <b>Редактирование источника</b>\n\n"
        f"<b>Ключ:</b> <code>{key}</code>\n"
        f"<b>Текущее название:</b> {source.get('label', 'Не указано')}\n\n"
        f"Что хотите изменить?",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    await cb.answer()

@router.callback_query(F.data.startswith("traffic:edit_field:label:"))
async def edit_label_source(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    await state.clear()
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    await state.update_data(edit_key=key, edit_field='label')
    await state.set_state(TrafficSourceFSM.awaiting_edit_label)
    
    await cb.message.edit_text(
        f"✏️ <b>Редактирование названия</b>\n\n"
        f"<b>Ключ источника:</b> <code>{key}</code>\n"
        f"<b>Текущее название:</b> {source.get('label', '')}\n\n"
        f"Введите новое название:",
        parse_mode="HTML"
    )
    await cb.answer()

@router.message(TrafficSourceFSM.awaiting_edit_label)
async def input_edit_label(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    value = message.text.strip()
    
    if not value or len(value) < 3:
        await message.answer("❌ Название должно быть не менее 3 символов.")
        return
    
    if len(value) > 100:
        await message.answer("❌ Название должно быть не более 100 символов.")
        return
    
    data = await state.get_data()
    key = data.get('edit_key')
    
    if not key:
        await message.answer("❌ Ошибка данных.")
        await state.clear()
        return
    
    try:
        await update_source(key, label=value)
        
        await state.clear()
        
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(text="⚙️ К управлению", callback_data=f"traffic:manage:{key}"),
            types.InlineKeyboardButton(text="✏️ Ещё изменить", callback_data=f"traffic:edit:{key}")
        )
        
        await message.answer(
            f"✅ <b>Название обновлено: {value}</b>\n\n"
            f"<b>Источник:</b> <code>{key}</code>",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        
    except Exception as e:
        logger.error(f"❌ Error updating label: {e}")
        await message.answer(f"❌ Ошибка при обновлении: {str(e)[:100]}")
        await state.clear()

@router.callback_query(F.data.startswith("traffic:edit_field:intro:"))
async def edit_intro_source(cb: types.CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    await state.clear()
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    await state.update_data(edit_key=key, edit_field='intro')
    await state.set_state(TrafficSourceFSM.awaiting_edit_intro)
    
    intro_preview = source.get('intro_message', '')
    if len(intro_preview) > 200:
        intro_preview = intro_preview[:200] + "..."
    
    await cb.message.edit_text(
        f"✏️ <b>Редактирование приветственного сообщения</b>\n\n"
        f"<b>Ключ источника:</b> <code>{key}</code>\n"
        f"<b>Текущее сообщение:</b>\n<code>{intro_preview}</code>\n\n"
        f"Введите новое сообщение:",
        parse_mode="HTML"
    )
    await cb.answer()

@router.message(TrafficSourceFSM.awaiting_edit_intro)
async def input_edit_intro(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return
    
    value = message.text.strip()
    
    if not value:
        await message.answer("❌ Сообщение не может быть пустым.")
        return
    
    data = await state.get_data()
    key = data.get('edit_key')
    
    if not key:
        await message.answer("❌ Ошибка данных.")
        await state.clear()
        return
    
    try:
        await update_source(key, intro_message=value)
        
        await state.clear()
        
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(text="⚙️ К управлению", callback_data=f"traffic:manage:{key}"),
            types.InlineKeyboardButton(text="✏️ Ещё изменить", callback_data=f"traffic:edit:{key}")
        )
        
        await message.answer(
            f"✅ <b>Приветственное сообщение обновлено</b>\n\n"
            f"<b>Источник:</b> <code>{key}</code>",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        
    except Exception as e:
        logger.error(f"❌ Error updating intro: {e}")
        await message.answer(f"❌ Ошибка при обновлении: {str(e)[:100]}")
        await state.clear()

# ==========================
# УПРАВЛЕНИЕ БАНКАМИ
# ==========================
@router.callback_query(F.data.startswith("traffic:banks:"))
async def manage_source_banks(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    all_banks = await get_active_banks()
    linked_banks = await get_blogger_banks(key)
    linked_keys = {b['bank_key'] for b in linked_banks} if linked_banks else set()
    
    text = f"🏦 <b>Управление банками</b>\n\n"
    text += f"<b>Источник:</b> {source.get('label', key)}\n"
    text += f"<b>Ключ:</b> <code>{key}</code>\n\n"
    text += f"Привязано банков: <b>{len(linked_keys)}</b> из <b>{len(all_banks)}</b>\n\n"
    text += "Выберите банки:"
    
    builder = InlineKeyboardBuilder()
    
    for bank in all_banks:
        is_linked = bank['bank_key'] in linked_keys
        icon = "✅" if is_linked else "☐"
        action = "unlink" if is_linked else "link"
        
        builder.row(
            types.InlineKeyboardButton(
                text=f"{icon} {bank['bank_title']}", 
                callback_data=f"traffic:bank_toggle:{key}:{bank['bank_key']}:{action}"
            )
        )
    
    builder.row(
        types.InlineKeyboardButton(text="✅ Привязать все", callback_data=f"traffic:bank_all:{key}:link"),
        types.InlineKeyboardButton(text="❌ Очистить все", callback_data=f"traffic:bank_all:{key}:unlink")
    )
    
    builder.row(
        types.InlineKeyboardButton(text="⬅️ Назад", callback_data=f"traffic:manage:{key}"),
        types.InlineKeyboardButton(text="🏠 В меню", callback_data="admin:traffic_sources")
    )
    
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await cb.answer()

@router.callback_query(F.data.startswith("traffic:bank_toggle:"))
async def toggle_bank_link(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    parts = cb.data.split(":")
    key = parts[2]
    bank_key = parts[3]
    action = parts[4]
    
    try:
        if action == 'link':
            await add_blogger_bank_relationship(key, bank_key)
            await cb.answer(f"✅ Банк привязан", show_alert=False)
        else:
            await remove_blogger_bank_relationship(key, bank_key)
            await cb.answer(f"✅ Банк отвязан", show_alert=False)
        
        await manage_source_banks(cb)
        
    except Exception as e:
        logger.error(f"Error toggling bank: {e}")
        await cb.answer(f"❌ Ошибка: {str(e)[:50]}", show_alert=True)

# ==========================
# УДАЛЕНИЕ
# ==========================
@router.callback_query(F.data.startswith("traffic:delete_ask:"))
async def ask_delete_source(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    key = cb.data.split(":")[-1]
    
    source = await get_source(key)
    if not source:
        await cb.answer("❌ Источник не найден", show_alert=True)
        return
    
    banks = await get_blogger_banks(key)
    
    text = f"🗑 <b>Подтверждение удаления</b>\n\n"
    text += f"<b>Ключ:</b> <code>{key}</code>\n"
    text += f"<b>Название:</b> {source.get('label', 'Не указано')}\n"
    text += f"<b>Привязано банков:</b> {len(banks) if banks else 0}\n\n"
    text += f"<b>Внимание!</b> Это действие нельзя отменить.\n"
    text += f"Удалить источник?"
    
    builder = InlineKeyboardBuilder()
    builder.row(
        types.InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"traffic:delete_confirm:{key}"),
        types.InlineKeyboardButton(text="❌ Нет, отмена", callback_data=f"traffic:manage:{key}")
    )
    
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
    await cb.answer()

@router.callback_query(F.data.startswith("traffic:delete_confirm:"))
async def confirm_delete_source(cb: types.CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)
    
    key = cb.data.split(":")[-1]
    
    try:
        source = await get_source(key)
        source_label = source.get('label', key) if source else key
        
        await delete_source(key)
        
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(text="📋 К списку", callback_data="traffic:list:page:0"),
            types.InlineKeyboardButton(text="🏠 В меню", callback_data="admin:traffic_sources")
        )
        
        await cb.message.edit_text(
            f"✅ <b>Источник удалён</b>\n\n"
            f"• <b>Ключ:</b> <code>{key}</code>\n"
            f"• <b>Название:</b> {source_label}\n\n"
            f"Источник успешно удалён из системы.",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        
    except Exception as e:
        logger.error(f"Error deleting source: {e}")
        await cb.answer(f"❌ Ошибка при удалении: {str(e)[:50]}", show_alert=True)


# ==========================
# КОМАНДЫ ДЛЯ ТЕСТИРОВАНИЯ
# ==========================
@router.message(F.text == "/test_state")
async def test_state_command(message: types.Message, state: FSMContext):
    """Тестовая команда для проверки состояния"""
    current_state = await state.get_state()
    state_data = await state.get_data()
    
    # Маппинг состояний на русские названия
    state_names = {
        "TrafficSourceFSM:awaiting_source_key": "⏳ Ожидает ключ источника",
        "TrafficSourceFSM:awaiting_label": "⏳ Ожидает название",
        "TrafficSourceFSM:awaiting_intro": "⏳ Ожидает сообщение",
        "TrafficSourceFSM:awaiting_search_query": "🔍 Ожидает поисковый запрос",
        "TrafficSourceFSM:awaiting_edit_label": "✏️ Ожидает новое название",
        "TrafficSourceFSM:awaiting_edit_intro": "📝 Ожидает новое сообщение",
        None: "❌ Нет активного состояния"
    }
    
    state_name = state_names.get(current_state, current_state)
    
    await message.answer(
        f"🧪 <b>ТЕСТ СОСТОЯНИЯ</b>\n\n"
        f"👤 User ID: <code>{message.from_user.id}</code>\n"
        f"📊 FSM State: {state_name}\n"
        f"📦 State Data: <code>{state_data}</code>\n\n"
        f"<b>Команды:</b>\n"
        f"/clear_state - очистить состояние\n"
        f"/start_creation - начать создание источника\n"
        f"/force_step2 - принудительно перейти к шагу 2",
        parse_mode="HTML"
    )

@router.message(F.text == "/clear_state")
async def clear_state_command(message: types.Message, state: FSMContext):
    """Очистить состояние FSM"""
    old_state = await state.get_state()
    await state.clear()
    await message.answer(
        f"✅ <b>Состояние очищено</b>\n\n"
        f"Было: <code>{old_state}</code>\n"
        f"Стало: <code>{await state.get_state()}</code>",
        parse_mode="HTML"
    )

@router.message(F.text == "/start_creation")
async def start_creation_command(message: types.Message, state: FSMContext):
    """Начать создание источника"""
    await state.clear()
    await state.set_state(TrafficSourceFSM.awaiting_source_key)
    
    await message.answer(
        "🔄 <b>Принудительный запуск создания</b>\n\n"
        "Отправьте технический ключ источника:",
        parse_mode="HTML"
    )

@router.message(F.text == "/force_step2")
async def force_step2_command(message: types.Message, state: FSMContext):
    """Принудительно перейти к шагу 2 (для тестирования)"""
    await state.update_data(source_key="test_key_from_command")
    await state.set_state(TrafficSourceFSM.awaiting_label)
    
    await message.answer(
        "🔄 <b>Принудительный переход к шагу 2</b>\n\n"
        "Ключ сохранён: <code>test_key_from_command</code>\n\n"
        "Теперь отправьте название источника:",
        parse_mode="HTML"
    )


# ==========================
# КОМАНДЫ ДЛЯ ТЕСТИРОВАНИЯ
# ==========================
@router.message(F.text == "/test_fsm")
async def test_fsm_command(message: types.Message, state: FSMContext):
    """Тест FSM состояния"""
    current_state = await state.get_state()
    state_data = await state.get_data()
    
    response = (
        f"🧪 <b>FSM Тест</b>\n\n"
        f"👤 User: <code>{message.from_user.id}</code>\n"
        f"📊 State: <code>{current_state}</code>\n"
        f"📦 Data: <code>{state_data}</code>\n\n"
        f"<b>Команды:</b>\n"
        f"/fsm_clear - очистить FSM\n"
        f"/fsm_start - начать создание\n"
        f"/fsm_step2 - тест шага 2"
    )
    
    await message.answer(response, parse_mode="HTML")

@router.message(F.text == "/fsm_clear")
async def clear_fsm_command(message: types.Message, state: FSMContext):
    """Очистить FSM"""
    await state.clear()
    await message.answer("✅ FSM очищен")

@router.message(F.text == "/fsm_start")
async def start_fsm_command(message: types.Message, state: FSMContext):
    """Принудительно начать FSM"""
    await state.clear()
    await state.set_state(TrafficSourceFSM.awaiting_source_key)
    await message.answer(
        "🔄 <b>Принудительный старт FSM</b>\n\n"
        "Введите технический ключ:",
        parse_mode="HTML"
    )


from aiogram import BaseMiddleware
from typing import Callable, Dict, Any, Awaitable

class FSMDebugMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[types.Message, Dict[str, Any]], Awaitable[Any]],
        event: types.Message,
        data: Dict[str, Any]
    ) -> Any:
        if event.from_user and event.from_user.id in settings.ADMIN_IDS:
            state: FSMContext = data.get('state')
            if state:
                current_state = await state.get_state()
                logger.debug(f"[Middleware] Message: '{event.text}', State: {current_state}")
        
        return await handler(event, data)

router.message.middleware(FSMDebugMiddleware())
