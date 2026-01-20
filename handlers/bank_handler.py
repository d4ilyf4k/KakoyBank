import logging
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.filters import StateFilter
from aiogram.fsm.state import StatesGroup, State
from aiogram.utils.keyboard import InlineKeyboardBuilder
from urllib.parse import urlparse, urlencode, urlunparse, parse_qs
from db.applications import create_application
from utils.traffic_sources import DEFAULT_SOURCE
from utils.keyboards import get_user_main_menu_kb, get_feedback_kb
from db.users import get_user
from db.banks import get_active_banks
from db.products import get_products_by_bank
from db.variants import get_variants
from db.referrals import get_referral_link, shorten_link
from db.conditions import get_conditions
from db.funnel import log_funnel_event

router = Router()
logger = logging.getLogger(__name__)

# -------------------- FSM --------------------
class UserCatalogFSM(StatesGroup):
    choosing_bank = State()
    choosing_product = State()
    choosing_variant = State()
    viewing_conditions = State()


# -------------------- helpers --------------------
def build_kb(items: list, callback_prefix: str, bank_key: str | None = None) -> types.InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    
    # 1. Основные кнопки (продукты или варианты)
    for item in items:
        # Пропускаем неактивные (синхронизация с админкой)
        if item.get("is_active") == 0:
            continue
            
        key = item.get('product_key') or item.get('variant_key')
        text = item.get("product_name") or item.get("title") or str(key)
        kb.button(text=text, callback_data=f"{callback_prefix}:{key}")
    
    kb.adjust(1) # Выстраиваем основные кнопки в колонку

    # 2. Кнопки навигации (Назад и Отмена)
    nav_buttons = []
    
    # Если передан bank_key, кнопка "Назад" ВСЕГДА вызовет bank_selected_inline
    if bank_key:
        nav_buttons.append(
            types.InlineKeyboardButton(
                text="⬅ Назад", 
                callback_data=f"user_bank:{bank_key}" # Прямой вызов вашего хэндлера
            )
        )
    
    nav_buttons.append(
        types.InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_flow")
    )
    
    # Добавляем их отдельным рядом снизу
    kb.row(*nav_buttons)
    
    return kb.as_markup()



def build_banks_kb(banks: list[dict]) -> types.InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    
    for bank in banks:
        bank_title = bank.get("bank_title", "")
        display_text = f"🏦 {bank_title}"
        
        kb.button(
            text=display_text,
            callback_data=f"user_bank:{bank['bank_key']}"
        )
    
    # Кнопка отмены/назад
    kb.button(text="❌ Отмена", callback_data="cancel_flow")
    
    kb.adjust(1)
    return kb.as_markup()


@router.callback_query(F.data == "cancel_flow")
async def process_cancel_flow(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("❌ Выбор отменен")
    
    try:
        await callback.message.delete()
    except Exception:
        await callback.message.edit_reply_markup(reply_markup=None)

    await callback.message.answer(
        "Вы вернулись в главное меню. Используйте кнопки ниже для навигации:",
        reply_markup=get_user_main_menu_kb()
    )


async def build_final_referral_url(
    base_url: str,
    bank_key: str,
    product_key: str,
    variant_key: str | None,
    traffic_source: str
) -> str:

    base_url = await get_referral_link(bank_key, product_key, variant_key, shorten=False)
    if not base_url:
        return None

    utm_source = "KakoyBank"
    utm_medium = traffic_source
    utm_campaign = variant_key or product_key

    parsed = urlparse(base_url)
    existing = parse_qs(parsed.query)

    merged = {
        **existing,
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": utm_campaign,
    }

    merged = {
        k: v[0] if isinstance(v, list) else v
        for k, v in merged.items()
    }

    final_url = urlunparse(
        parsed._replace(query=urlencode(merged))
    )

    short_url = await shorten_link(final_url)
    return short_url


# -------------------- start: choose_bank --------------------
@router.message(F.text == "🏦 Выбрать банк")
async def choose_bank(message: types.Message, state: FSMContext):
    await state.clear()
    await state.set_state(UserCatalogFSM.choosing_bank)

    user = await get_user(message.from_user.id)
    traffic_source = user["traffic_source"] if user else DEFAULT_SOURCE

    try:
        await log_funnel_event(
            user_id=message.from_user.id,
            event_type="catalog_view",
            traffic_source=traffic_source
        )
    except Exception as e:
        logger.warning(f"Failed to log catalog_view: {e}")

    banks = await get_active_banks()
    
    if not banks:
        await message.answer(
            "🏦 <b>Список банков</b>\n\n"
            "⚠️ В данный момент нет доступных банков.\n"
            "Попробуйте позже.",
            parse_mode="HTML"
        )
        return
    
    kb = build_banks_kb(banks)
    
    await message.answer(
        "🏦 <b>Выберите банк:</b>\n\n"
        "Нажмите на банк для выбора:",
        reply_markup=kb,
        parse_mode="HTML"
    )


# -------------------- ОБРАБОТКА ВЫБОРА БАНКА ЧЕРЕЗ ИНЛАЙН-КНОПКИ --------------------
@router.callback_query(F.data.startswith("user_bank:"))
async def bank_selected_inline(callback: types.CallbackQuery, state: FSMContext):
    try:
        bank_key = callback.data.split(":")[1]
        banks = await get_active_banks()
        bank = next((b for b in banks if b["bank_key"] == bank_key), None)
        
        if not bank:
            await callback.answer("⚠️ Банк не найден")
            return
        
        user = await get_user(callback.from_user.id)
        traffic_source = user["traffic_source"] if user else DEFAULT_SOURCE

        try:
            await log_funnel_event(
                user_id=callback.from_user.id,
                event_type="bank_selected",
                bank_key=bank_key,
                traffic_source=traffic_source
            )
        except Exception as e:
            logger.warning(f"Failed to log bank_selected: {e}")

        await state.update_data(bank_key=bank_key)
        await state.set_state(UserCatalogFSM.choosing_product)

        all_products = await get_products_by_bank(bank_key)
        
        active_products = [p for p in all_products if p.get("is_active") == 1]

        if not active_products:
            await callback.message.edit_text(
                "⚠️ <b>Продукты временно недоступны</b>\n\n"
                "Для выбранного банка нет доступных продуктов.",
                parse_mode="HTML"
            )
            
            kb = InlineKeyboardBuilder()
            kb.button(text="◀️ Выбрать другой банк", callback_data="back_to_banks")
            kb.button(text="🏠 Главное меню", callback_data="main_menu")
            kb.adjust(1)
            
            await callback.message.edit_reply_markup(reply_markup=kb.as_markup())
            await callback.answer()
            return
        
        kb = build_kb(active_products, "user_product")
        
        await callback.message.edit_text(
            f"🏦 <b>Банк:</b> {bank['bank_title']}\n\n"
            "💳 <b>Выберите продукт:</b>",
            parse_mode="HTML",
            reply_markup=kb
        )
        
        await callback.answer(f"Выбрали банк: {bank['bank_title']}")
        
    except Exception as e:
        logger.error(f"Error in bank_selected_inline: {e}")
        await callback.answer("❌ Ошибка выбора банка")


# -------------------- choose_variant --------------------
@router.callback_query(F.data.startswith("user_product:"), StateFilter("*"))
async def choose_product(callback: types.CallbackQuery, state: FSMContext):
    # 1. Извлечение данных
    parts = callback.data.split(":")
    if len(parts) < 2:
        return await callback.answer("⚠️ Ошибка данных")
    product_key = parts[1]
    
    data = await state.get_data()
    bank_key = data.get("bank_key")

    if not bank_key:
        await callback.answer("⚠️ Сессия истекла, выберите банк снова", show_alert=True)
        return
        
    # 2. Проверка активности продукта
    all_products = await get_products_by_bank(bank_key)
    product = next(
        (p for p in all_products 
         if str(p["product_key"]) == product_key and p.get("is_active", 1) == 1), 
        None
    )

    if not product:
        await callback.answer("⚠️ Этот продукт временно недоступен", show_alert=True)
        # Возвращаем пользователя на уровень банка, если продукт скрыт в CRUD
        return await bank_selected_inline(callback, state) 
    
    # 3. Аналитика
    await state.update_data(product_key=product_key)
    # ВАЖНО: Мы на экране выбора вариантов, но аналитически это шаг выбора продукта
    await state.set_state(UserCatalogFSM.choosing_product) 

    # ... (логика логгирования Funnel без изменений) ...

    # 4. Подготовка интерфейса
    product_name = product.get("product_name") or product.get("title") or product_key
    
    kb = InlineKeyboardBuilder()
    kb.button(
        text=f"📋 Показать условия {product_name}",
        callback_data=f"view_product_conditions:{product_key}"
    )

    variants = await get_variants(bank_key, product_key)
    # Синхронизация с CRUD: берем только те, что админ включил (1)
    active_variants = [v for v in variants if v.get("is_active") == 1]
    
    if active_variants:
        for v in active_variants:
            if v.get('variant_key'):
                kb.button(
                    text=f"📌 Вариант: {v.get('title', '...')}",
                    callback_data=f"user_variant:{v['variant_key']}"
                )

    kb.adjust(1)

    # 5. Навигация (Всегда снизу отдельным рядом)
    nav_row = [
        types.InlineKeyboardButton(text="⬅ Назад", callback_data=f"user_bank:{bank_key}"),
        types.InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_flow")
    ]
    kb.row(*nav_row)

    # 6. Обновление интерфейса
    try:
        await callback.message.edit_text(
            f"🛍 <b>Продукт:</b> {product_name}\n\nВыберите интересующий вариант или ознакомьтесь с условиями:",
            reply_markup=kb.as_markup(),
            parse_mode="HTML"
        )
        # Если переход к вариантам (следующий шаг) — меняем стейт ТОЛЬКО ПОСЛЕ успешного отображения
        await state.set_state(UserCatalogFSM.choosing_variant)
    except Exception as e:
        if "message is not modified" not in str(e).lower():
            logger.error(f"UI Error: {e}")
    
    await callback.answer()

# -------------------- show_conditions --------------------
@router.callback_query(UserCatalogFSM.choosing_variant, F.data.startswith("user_variant:"))
async def show_conditions(callback: types.CallbackQuery, state: FSMContext):
    variant_key = callback.data.split(":", 1)[1]
    data = await state.get_data()
    product_key = data.get("product_key")
    bank_key = data.get("bank_key")

    if not product_key or not bank_key:
        await callback.answer("❌ Ошибка: продукт или банк не выбран.", show_alert=True)
        return

    variant_conditions = await get_conditions("variant", variant_key)
    variant_text = "\n".join(f"{i+1}️⃣ {c['text']}" for i, c in enumerate(variant_conditions)) \
                   if variant_conditions else "Условия для варианта отсутствуют."

    product_conditions = await get_conditions("product", product_key)
    product_text = "\n".join(f"{i+1}️⃣ {c['text']}" for i, c in enumerate(product_conditions)) \
                   if product_conditions else "Условия для продукта отсутствуют."

    full_text = (
        f"📌 <b>Общие условия продукта:</b>\n{product_text}\n\n"
        f"📌 <b>Условия варианта:</b>\n{variant_text}"

    )

    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отказаться", callback_data="cancel_offer")
    kb.button(text="✅ Оформить", callback_data=f"apply_offer:{product_key}|{variant_key}")
    kb.button(text="⬅ Назад", callback_data=f"user_product:{product_key}")
    kb.adjust(1)

    await callback.message.edit_text(
        full_text,
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await state.update_data(variant_key=variant_key)
    await state.set_state(UserCatalogFSM.viewing_conditions)
    await callback.answer()


# -------------------- view_product_conditions --------------------
@router.callback_query(UserCatalogFSM.choosing_variant, F.data.startswith("view_product_conditions:"))
async def view_product_conditions(callback: types.CallbackQuery, state: FSMContext):
    product_key = callback.data.split(":", 1)[1]
    product_conditions = await get_conditions("product", product_key)
    product_text = "\n".join(f"{i+1}️⃣ {c['text']}" for i, c in enumerate(product_conditions)) \
                   if product_conditions else "Условия отсутствуют."

    data = await state.get_data()
    variant_key = data.get("variant_key")

    kb = InlineKeyboardBuilder()
    kb.button(text="❌ Отказаться", callback_data="cancel_offer")
    if variant_key:
        kb.button(text="✅ Оформить", callback_data=f"apply_offer:{product_key}|{variant_key}")
    else:
        kb.button(text="✅ Оформить", callback_data=f"apply_offer:{product_key}|0")
                
    kb.button(text="⬅ Назад", callback_data=f"user_variant:{variant_key}" if variant_key else f"user_product:{product_key}")
    kb.adjust(1)

    await callback.message.edit_text(
        f"📋 <b>Общие условия продукта:</b>\n\n{product_text}",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# -------------------- apply_offer --------------------
@router.callback_query(F.data.startswith("apply_offer:"))
async def apply_offer(callback: types.CallbackQuery, state: FSMContext):
    try:
        logging.info(f"=== APPLY OFFER STARTED ===")
        logging.info(f"User ID: {callback.from_user.id}")
        
        data = await state.get_data()
        bank_key = data.get("bank_key")
        if not bank_key:
            await callback.answer("❌ Ошибка: банк не выбран.", show_alert=True)
            return

        user = await get_user(callback.from_user.id)
        logging.info(f"User from DB: {user}")

        traffic_source = user["traffic_source"] if user else DEFAULT_SOURCE
        if not traffic_source:
            user = await get_user(callback.from_user.id)
            traffic_source = user.get("traffic_source", DEFAULT_SOURCE)
        
        payload = callback.data.split(":", 1)[1]
        product_key, variant_key = payload.split("|") if "|" in payload else (payload, None)
        if variant_key == "0":
            variant_key = None

        logging.info(
            f"User {callback.from_user.id} is generating a referral link | "
            f"Bank: {bank_key} | Product: {product_key} | Variant: {variant_key} | Source: {traffic_source}"
        )
        
        try:
            await create_application(
                user_id=callback.from_user.id,
                bank_key=bank_key,
                product_key=product_key,
                variant_key=variant_key,
                traffic_source=traffic_source
            )
            await log_funnel_event(
                user_id=callback.from_user.id,
                event_type="application_created",
                bank_key=bank_key,
                product_key=product_key,
                variant_key=variant_key,
                traffic_source=traffic_source
            )
        except Exception as e:
            logger.warning(f"Failed to create application and funnel record: {e}")
    
        final_url = await build_final_referral_url(
            base_url=None,
            bank_key=bank_key,
            product_key=str(product_key),
            variant_key=str(variant_key) if variant_key else None,
            traffic_source=traffic_source
        )

        if not final_url:
            raise ValueError("Ссылка не найдена")


        await callback.message.answer(
            f"🔗 <b>Ваша уникальная ссылка:</b>\n{final_url}\n\n"
            f"<i>Спасибо, что используете наш бот! 💙</i>",
            disable_web_page_preview=False,
            parse_mode="HTML"
        )
        
        # Показываем опрос сразу после ссылки
        await callback.message.answer(
            "😊 <b>Помогите улучшить бот!</b>\n\n"
            "Оцените наш сервис и поделитесь впечатлениями:",
            parse_mode="HTML",
            reply_markup=get_feedback_kb()
        )
        
        await state.clear()
        await callback.answer()

    except Exception:
        logging.exception("apply_offer failed")
        await callback.message.answer(
            "❌ Ссылка временно недоступна.\n"
            "Пожалуйста, выберите продукт заново.",
            reply_markup=get_user_main_menu_kb()
        )
        await callback.answer()


# -------------------- cancel_offer --------------------
@router.callback_query(F.data == "cancel_offer")
async def cancel_offer(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("❌ Действие отменено", reply_markup=get_user_main_menu_kb())
    await callback.answer()