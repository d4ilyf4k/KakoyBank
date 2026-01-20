from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
import logging
from .profile_handler import format_profile_text
from db.users import (
    delete_user_all_data
)
from utils.keyboards import (
    get_consent_kb,
    get_edit_profile_kb
)

router = Router()
logger = logging.getLogger(__name__)

# =========================
# 🗑 УДАЛЕНИЕ ДАННЫХ
# =========================
@router.message(F.text == "🗑 Удалить данные")
async def clear_history(message: types.Message):
    user_id = message.from_user.id
    logger.info("User %s requested data deletion", user_id)

    try:
        deleted = await delete_user_all_data(user_id)

        if deleted:
            logger.info("User %s data deleted successfully", user_id)
            await message.answer(    
                "✅ <b>Ваши данные успешно удалены</b>\n\n"
                "Все данные полностью удалены из системы.\n\n"
                "Вы можете начать заново:",
                parse_mode="HTML",
                reply_markup=types.InlineKeyboardMarkup(
                    inline_keyboard=[
                        [
                            types.InlineKeyboardButton(
                                text="🔄 Начать заново",
                                callback_data="start_over"
                            )
                        ]
                    ]
                )
            )
        else:
            logger.info("User %s has no data to delete", user_id)
            await message.answer(
            "📭 <b>Данные не найдены</b>\n\n"
            "Похоже, вы ещё не зарегистрированы.\n"
            "Начните с команды /start",
            parse_mode="HTML"
        )

    except Exception as e:
        logger.exception(
            "Error while deleting data for user %s",
            user_id
        )        
        await message.answer(
            "❌ <b>Ошибка при удалении данных</b>\n\n"
            "Пожалуйста, попробуйте позже.",
            parse_mode="HTML"
        )


# =========================
# 🔄 НАЧАТЬ ЗАНОВО
# =========================
@router.callback_query(F.data == "start_over")
async def start_over_callback(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    logger.info("User %s started over", user_id)
    await state.clear()
    await callback.message.answer(
        "🌟 <b>Добро пожаловать!</b>\n\n"
        "<b>🤖 Что делает бот:</b>\n"
        "✅ Ведёт только на официальный сайт банка\n"
        "✅ Показывает актуальную информацию и акции\n"
        "✅ Помогает в выборе карт для себя и не только\n\n"
        
        "<b>ℹ️ Для аналитики и отчётности банкам</b> мы можем сохранить ваше ФИО.\n"
        "Это <u>не обязательно</u>. Вы можете пользоваться ботом без этого.\n\n"
        
        "<i>Подробнее — команда /privacy</i>\n\n"
        
        "<b>Хотите помочь нам улучшить сервис?</b>",
        parse_mode="HTML",
        reply_markup=get_consent_kb()
    )
    await callback.answer()

@router.callback_query(F.data == "cancel_edit")
async def cancel_edit_profile(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    
    try:
        profile_text = await format_profile_text(callback.from_user.id)
        await callback.message.edit_text(
            profile_text,
            reply_markup=get_edit_profile_kb(),
            parse_mode="HTML"
        )
    except ValueError:
        await callback.message.edit_text("Ошибка: профиль не найден.")
    
    await callback.answer()