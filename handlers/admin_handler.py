import logging
from aiogram.types import InlineKeyboardButton
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from utils.keyboards import get_admin_panel_kb
from db.banks import get_active_banks
from db.products import get_products_by_bank
from db.variants import get_variants_by_product
from db.referrals import update_referral_link
from config import settings

logger = logging.getLogger(__name__)
router = Router()

# --------------------
# Админские проверки
# --------------------
def is_admin(user_id: int) -> bool:
    return user_id in settings.ADMIN_IDS

# --------------------
# FSM состояния
# --------------------
class UpdateLinkFSM(StatesGroup):
    select_bank = State()
    select_product = State()
    select_variant = State()
    input_link = State()

# =========================
# Админ-панель
# =========================
@router.callback_query(F.data == "admin_panel")
async def admin_panel(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        return await callback.answer("🚫 Доступ запрещён.", show_alert=True)

    await callback.message.edit_text(
        "🛠 <b>Админ-меню</b>",
        reply_markup=get_admin_panel_kb(),
        parse_mode="HTML"
    )
    await callback.answer()

# -----------------------------
# Шаг 1: выбрать банк
# -----------------------------
@router.callback_query(F.data == "admin_update_links")
async def handle_update_link_button(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return

    await state.clear()
    
    banks = await get_active_banks()
    if not banks:
        await callback.answer("❌ Нет активных банков", show_alert=True)
        return

    builder = InlineKeyboardBuilder()
    for b in banks:
        builder.button(
            text=b["bank_title"],
            callback_data=f"ul_bank:{b['bank_key']}"
        )
    builder.adjust(2)

    await state.set_state(UpdateLinkFSM.select_bank)
    
    await callback.message.answer(
        "📌 <b>Шаг 1 из 4: Выбор банка</b>\n\n"
        "Выберите банк для обновления реферальной ссылки:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

# -----------------------------
# Шаг 2: выбрать продукт (после выбора банка)
# -----------------------------
@router.callback_query(UpdateLinkFSM.select_bank, F.data.startswith("ul_bank:"))
async def select_bank(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return
    
    bank_key = callback.data.split(":")[1]
    await state.update_data(bank_key=bank_key)
    
    products = await get_products_by_bank(bank_key)
    if not products:
        await callback.message.answer("⚠️ У этого банка нет продуктов")
        await state.clear()
        return

    builder = InlineKeyboardBuilder()
    
    for p in products:
        product_key = p.get("product_key")
        name = p.get("product_name") or p.get("title") or str(product_key)
        
        builder.row(
            InlineKeyboardButton(
                text=f"📦 {name[:25]}",
                callback_data=f"ul_product:{product_key}"
            )
        )
    
    builder.row(
        InlineKeyboardButton(
            text="⬅️ Назад к выбору банка",
            callback_data="admin_update_links"
        )
    )

    await state.set_state(UpdateLinkFSM.select_product)
    
    await callback.message.edit_text(
        f"📌 <b>Шаг 2 из 4: Выбор продукта</b>\n\n"
        f"Банк: <b>{bank_key}</b>\n\n"
        f"Выберите продукт:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

# -----------------------------
# Шаг 3: выбрать вариант (после выбора продукта)
# -----------------------------
@router.callback_query(UpdateLinkFSM.select_product, F.data.startswith("ul_product:"))
async def select_product(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return
    
    product_key = callback.data.split(":")[1]
    await state.update_data(product_key=product_key)
    
    data = await state.get_data()
    bank_key = data.get("bank_key")
    
    variants = await get_variants_by_product(bank_key, product_key)
    
    builder = InlineKeyboardBuilder()
    
    if variants:
        for v in variants:
            variant_key = v.get("variant_key")
            title = v.get("title") or str(variant_key)
            
            builder.row(
                InlineKeyboardButton(
                    text=f"📋 {title[:25]}",
                    callback_data=f"ul_variant:{variant_key}"
                )
            )
    
    builder.row(
        InlineKeyboardButton(
            text="🚫 Без варианта (обновить продукт)",
            callback_data="ul_novariant"
        )
    )
    
    builder.row(
        InlineKeyboardButton(
            text="⬅️ Назад к продуктам",
            callback_data=f"ul_back_to_products:{bank_key}"
        )
    )

    await state.set_state(UpdateLinkFSM.select_variant)
    
    product_name = next((p.get("product_name") for p in await get_products_by_bank(bank_key) 
                        if p.get("product_key") == product_key), product_key)
    
    await callback.message.edit_text(
        f"📌 <b>Шаг 3 из 4: Выбор варианта</b>\n\n"
        f"Банк: <b>{bank_key}</b>\n"
        f"Продукт: <b>{product_name}</b>\n\n"
        f"Выберите вариант или нажмите 'Без варианта':",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

# -----------------------------
# Возврат к продуктам
# -----------------------------
@router.callback_query(UpdateLinkFSM.select_variant, F.data.startswith("ul_back_to_products:"))
async def back_to_products(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return
    
    bank_key = callback.data.split(":")[1]
    await state.set_state(UpdateLinkFSM.select_product)
    await state.update_data(bank_key=bank_key)
    
    products = await get_products_by_bank(bank_key)
    
    builder = InlineKeyboardBuilder()
    
    for p in products:
        product_key = p.get("product_key")
        name = p.get("product_name") or p.get("title") or str(product_key)
        
        builder.row(
            InlineKeyboardButton(
                text=f"📦 {name[:25]}",
                callback_data=f"ul_product:{product_key}"
            )
        )
    
    builder.row(
        InlineKeyboardButton(
            text="⬅️ Назад к выбору банка",
            callback_data="admin_update_links"
        )
    )
    
    await callback.message.edit_text(
        f"📌 <b>Выбор продукта</b>\n\n"
        f"Банк: <b>{bank_key}</b>\n\n"
        f"Выберите продукт:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    await callback.answer()

# -----------------------------
# Шаг 4: вариант выбран → ввод ссылки
# -----------------------------
@router.callback_query(UpdateLinkFSM.select_variant, F.data.startswith("ul_variant:"))
async def select_variant(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return
    
    variant_key = callback.data.split(":")[1]
    await state.update_data(variant_key=variant_key)
    await state.set_state(UpdateLinkFSM.input_link)
    
    data = await state.get_data()
    bank_key = data.get("bank_key")
    product_key = data.get("product_key")
    
    variant_info = ""
    if variant_key:
        variants = await get_variants_by_product(bank_key, product_key)
        variant = next((v for v in variants if v.get("variant_key") == variant_key), None)
        if variant:
            variant_info = f"\nВариант: <b>{variant.get('title', variant_key)}</b>"
    
    await callback.message.edit_text(
        f"📌 <b>Шаг 4 из 4: Ввод ссылки</b>\n\n"
        f"Банк: <b>{bank_key}</b>\n"
        f"Продукт: <b>{product_key}</b>{variant_info}\n\n"
        f"Введите ссылку от банка <b>без UTM-меток</b> (они добавятся автоматически):\n\n"
        f"Пример:\n<code>https://bank.com/credit-card</code>\n\n"
        f"<i>Ссылка должна начинаться с http:// или https://</i>",
        parse_mode="HTML"
    )
    await callback.answer()

# -----------------------------
# Без варианта → ввод ссылки
# -----------------------------
@router.callback_query(UpdateLinkFSM.select_variant, F.data == "ul_novariant")
async def no_variant_selected(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return
    
    await state.update_data(variant_key=None)
    await state.set_state(UpdateLinkFSM.input_link)
    
    data = await state.get_data()
    bank_key = data.get("bank_key")
    product_key = data.get("product_key")
    
    await callback.message.edit_text(
        f"📌 <b>Шаг 4 из 4: Ввод ссылки</b>\n\n"
        f"Банк: <b>{bank_key}</b>\n"
        f"Продукт: <b>{product_key}</b>\n"
        f"Вариант: <b>Без варианта</b>\n\n"
        f"Введите ссылку от банка <b>без UTM-меток</b> (они добавятся автоматически):\n\n"
        f"Пример:\n<code>https://bank.com/credit-card</code>\n\n"
        f"<i>Ссылка должна начинаться с http:// или https://</i>",
        parse_mode="HTML"
    )
    await callback.answer()

# -----------------------------
# Шаг 5: сохранение ссылки
# -----------------------------
@router.message(UpdateLinkFSM.input_link, F.text)
async def update_link_input(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return

    data = await state.get_data()
    bank_key = data.get("bank_key")
    product_key = data.get("product_key")
    variant_key = data.get("variant_key")

    if not bank_key or not product_key:
        await message.answer("❌ Ошибка: данные не найдены. Начните заново.")
        await state.clear()
        return

    base_url = message.text.strip()
    
    if not base_url:
        await message.answer("❌ Ссылка не может быть пустой.")
        return
        
    if not base_url.startswith(("http://", "https://")):
        await message.answer(
            "❌ URL должен начинаться с http:// или https://\n\n"
            "Пример правильной ссылки:\n"
            "<code>https://example.com/offer</code>",
            parse_mode="HTML"
        )
        return

    success = await update_referral_link(
        bank_key=bank_key,
        product_key=product_key,
        variant_key=variant_key,
        base_url=base_url,
        utm_source=None,
        utm_medium=None,
        utm_campaign=None
    )

    if success:
        variant_text = f"/ Вариант: {variant_key}" if variant_key else ""
        
        builder = InlineKeyboardBuilder()
        builder.row(
            types.InlineKeyboardButton(
                text="🔄 Обновить ещё ссылку",
                callback_data="admin_update_links"
            ),
            types.InlineKeyboardButton(
                text="📋 К списку ссылок",
                callback_data="admin_referral_links"
            )
        )
        
        await message.answer(
            f"✅ <b>Ссылка успешно сохранена!</b>\n\n"
            f"• Банк: <code>{bank_key}</code>\n"
            f"• Продукт: <code>{product_key}</code>\n"
            f"• Вариант: <code>{variant_key if variant_key else 'нет'}</code>\n\n"
            f"🔗 <b>Оригинальная ссылка:</b>\n"
            f"<code>{base_url[:100]}{'...' if len(base_url) > 100 else ''}</code>",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
    else:
        await message.answer(
            "❌ <b>Ошибка при сохранении ссылки</b>\n\n"
            "Возможные причины:\n"
            "• Ссылка уже существует\n"
            "• Ошибка подключения к БД\n"
            "• Неверные данные",
            parse_mode="HTML"
        )

    await state.clear()

# -----------------------------
# Обработка неправильных сообщений в процессе
# -----------------------------
# -----------------------------
# Обработка неправильных сообщений в процессе
# -----------------------------
@router.message(F.text, F.from_user.id.in_(settings.ADMIN_IDS))
async def handle_wrong_input_in_process(message: types.Message, state: FSMContext):
    """Обработка неправильных сообщений во время процесса"""
    current_state = await state.get_state()
    
    # Проверяем, находимся ли мы в одном из "кнопочных" состояний
    if current_state not in [UpdateLinkFSM.select_bank, UpdateLinkFSM.select_product, UpdateLinkFSM.select_variant]:
        return  # Если не в этих состояниях - пропускаем
    
    if current_state == UpdateLinkFSM.select_bank:
        state_name = "выбора банка"
    elif current_state == UpdateLinkFSM.select_product:
        state_name = "выбора продукта"
    else:  # UpdateLinkFSM.select_variant
        state_name = "выбора варианта"
    
    await message.answer(
        f"⚠️ <b>Сейчас шаг {state_name}</b>\n\n"
        f"Используйте кнопки выше для продолжения или:\n\n"
        f"• <code>/cancel</code> - отменить процесс\n"
        f"• <code>/startover</code> - начать заново",
        parse_mode="HTML"
    )

# -----------------------------
# Команды для управления процессом
# -----------------------------
@router.message(F.text == "/cancel")
async def cancel_process(message: types.Message, state: FSMContext):
    """Отмена текущего процесса"""
    if not is_admin(message.from_user.id):
        return
    
    await state.clear()
    await message.answer(
        "✅ Процесс обновления ссылки отменён.",
        reply_markup=get_admin_panel_kb()
    )

@router.message(F.text == "/startover")
async def start_over(message: types.Message, state: FSMContext):
    """Начать процесс заново"""
    if not is_admin(message.from_user.id):
        return
    
    await state.clear()
    await handle_update_link_button(
        types.CallbackQuery(
            message=message,
            data="admin_update_links",
            id="0",
            from_user=message.from_user
        ),
        state
    )

# ==========================
# ГЛОБАЛЬНЫЙ ОБРАБОТЧИК ДЛЯ АДМИНОВ
# ==========================
@router.message(F.from_user.id.in_(settings.ADMIN_IDS))
async def global_admin_handler(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    
    # ВАЖНО: Если есть активное состояние FSM - ПРОПУСКАЕМ!
    # Пусть FSM хэндлеры из других модулей обрабатывают сообщение
    if current_state:
        logger.debug(f"[Global] Skipping - FSM active: {current_state}")
        return  # Просто return, без await!
    
    # Если состояние пустое - обрабатываем здесь
    logger.info(f"[Global Admin] Processing: '{message.text}'")
    
    # Обработка команд
    if message.text and message.text.startswith('/'):
        cmd = message.text.lower()
        
        if cmd == '/help':
            await message.answer(
                "📋 <b>Админ-команды:</b>\n\n"
                "<b>Основные:</b>\n"
                "/start - главное меню\n"
                "/cancel - отмена процесса\n"
                "/clear - очистка состояния\n"
                "/debug - информация о состоянии\n\n"
                "<b>Управление:</b>\n"
                "/help_links - помощь по ссылкам\n"
                "/test_fsm - тест FSM\n"
                "/admin - админ-панель\n\n"
                "<i>Используйте меню для полного управления</i>",
                parse_mode="HTML"
            )
        
        elif cmd == '/help_links':
            await message.answer(
                "📋 <b>Команды для управления ссылками:</b>\n\n"
                "<code>/cancel</code> - отменить текущий процесс\n"
                "<code>/startover</code> - начать процесс заново\n\n"
                "Используйте кнопки в меню для управления.",
                parse_mode="HTML"
            )
        
        elif cmd == '/test_fsm':
            current_state = await state.get_state()
            state_data = await state.get_data()
            
            await message.answer(
                f"🧪 <b>FSM Тест</b>\n\n"
                f"Состояние: <code>{current_state or 'Нет'}</code>\n"
                f"Данные: <code>{state_data}</code>",
                parse_mode="HTML"
            )
        
        elif cmd == '/admin':
            await message.answer(
                "👋 <b>Админ-панель</b>\n\n"
                "Выберите раздел:",
                parse_mode="HTML",
                reply_markup=get_admin_panel_kb()
            )
        
        else:
            # Неизвестная команда
            await message.answer(
                f"❓ <b>Неизвестная команда:</b> <code>{message.text}</code>\n\n"
                f"Используйте /help для списка команд\n"
                f"или меню для управления:",
                parse_mode="HTML",
                reply_markup=get_admin_panel_kb()
            )
    
    else:
        # Обычное текстовое сообщение (не команда)
        await message.answer(
            "👋 <b>Админ-панель</b>\n\n"
            "Для управления используйте команды или меню:\n\n"
            "<code>/start</code> - главное меню\n"
            "<code>/help</code> - помощь по командам\n\n"
            "Или выберите раздел:",
            parse_mode="HTML",
            reply_markup=get_admin_panel_kb()
        )