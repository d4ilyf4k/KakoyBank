from aiogram import Router, F, types
from aiogram.types import CallbackQuery
from utils.keyboards import get_user_main_menu_kb

router = Router()


@router.message(F.text == "💰 Финансовый отчёт")
async def finance_report_disabled(message: types.Message):
    # Финансовая логика отключена — бот показывает только предложения банков
    await message.answer(
        "💰 Эта функция отключена. Бот выступает как агрегатор банковских предложений, без учёта бонусов и выплат.",
        parse_mode="HTML"
    )


@router.callback_query(F.data == "user:finance:show")
async def finance_report_show_disabled(callback: CallbackQuery):
    await callback.message.edit_text(
        "💰 Эта функция временно отключена. Вернуться в меню.",
        reply_markup=get_user_main_menu_kb(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "user:finance:back")
async def finance_back(callback: CallbackQuery):
    await callback.message.edit_text(
        "Главное меню",
        reply_markup=get_user_main_menu_kb(),
        parse_mode="HTML"
    )
    await callback.answer()