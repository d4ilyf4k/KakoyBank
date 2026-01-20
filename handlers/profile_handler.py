from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext

from utils.validation import is_valid_full_name
from db.users import get_user_full_data, update_user_field
from config import settings
from utils.keyboards import (
    get_edit_profile_kb,
    get_user_main_menu_kb,
    get_admin_panel_kb
)
from utils.states import ProfileEdit

router = Router()


# =========================
# Профиль пользователя
# =========================
async def format_profile_text(user_id: int) -> str:
    user_data = await get_user_full_data(user_id)
    if not user_data:
        raise ValueError("User not found")

    traffic_label = user_data.get("traffic_source", "organic").capitalize()
    full_name_display = user_data['full_name'] or "—"

    return (
        "👤 <b>Ваш профиль</b>\n\n"
        f"ФИО: {full_name_display}\n"
        f"Банк(и): {', '.join(user_data.get('banks', [])) or '—'}\n"
        f"Источник: {traffic_label}\n\n"
        "<i>Данные используются для аналитики и отчётности банкам.\n"
        "Подробнее — команда /privacy</i>"
    )

@router.message(F.text == "✏️ Редактировать профиль")
async def edit_profile(message: types.Message):
    try:
        profile_text = await format_profile_text(message.from_user.id)
        await message.answer(
            profile_text,
            reply_markup=get_edit_profile_kb(),
            parse_mode="HTML"
        )
    except ValueError:
        await message.answer("Сначала завершите регистрацию с помощью /start.")



# =========================
# Выбор поля для редактирования
# =========================
@router.callback_query(F.data.startswith("edit_"))
async def handle_edit_field(callback: types.CallbackQuery, state: FSMContext):
    field = callback.data[5:]  # "edit_full_name" → "full_name"

    if field == "full_name":
        await state.set_state(ProfileEdit.full_name)
        await callback.message.answer(
            "✍️ Введите новое <b>ФИО</b> (как в паспорте):",
            parse_mode="HTML"
        )
    elif field == "bank":
        await callback.message.answer(
            "Выбор банка осуществляется через меню «🏦 Выбрать банк»."
        )
    else:
        await callback.message.answer("Неизвестное поле для редактирования.")

    await callback.answer()


# =========================
# Обработка ФИО (с единой валидацией)
# =========================
@router.message(ProfileEdit.full_name)
async def process_full_name(message: types.Message, state: FSMContext):
    full_name = message.text.strip()

    if not is_valid_full_name(full_name):
        await message.answer(
            "❌ ФИО должно быть на русском языке, без цифр и спецсимволов.\n"
            "Пример: <b>Иванов Иван</b>",
            parse_mode="HTML"
        )
        return

    await update_user_field(message.from_user.id, "full_name", full_name)
    await _finalize_profile_edit(message, state)


# =========================
# Финализация редактирования
# =========================
async def _finalize_profile_edit(obj, state: FSMContext):
    is_admin = obj.from_user.id in settings.ADMIN_IDS
    menu_kb = get_admin_panel_kb() if is_admin else get_user_main_menu_kb()

    if isinstance(obj, types.Message):
        await obj.answer("✅ Профиль обновлён!", reply_markup=menu_kb)
    else:
        await obj.message.answer("✅ Профиль обновлён!", reply_markup=menu_kb)

    await state.clear()
    
    
__all__ = ["router", "format_profile_text"]