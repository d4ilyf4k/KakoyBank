from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup

import logging
from db.funnel import log_funnel_event
from utils.traffic_sources import TRAFFIC_SOURCES, DEFAULT_SOURCE
from db.traffic_sources import get_source as get_source_from_db
from db.users import user_exists, create_user
from utils.validation import is_valid_full_name
from utils.keyboards import (
    get_consent_kb,
    get_user_main_menu_kb,
    get_admin_panel_kb
)
from config import settings

logger = logging.getLogger(__name__)
router = Router()


class Onboarding(StatesGroup):
    full_name = State()


@router.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()

    is_registered = await user_exists(message.from_user.id)

    source_key = DEFAULT_SOURCE
    source_data = TRAFFIC_SOURCES.get(DEFAULT_SOURCE)

    if message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1:
            raw = parts[1].lower()
            if raw in TRAFFIC_SOURCES:
                source_key = raw
                source_data = TRAFFIC_SOURCES.get(source_key)
            else:
                db_src = await get_source_from_db(raw)
                if db_src:
                    source_key = raw
                    source_data = {"label": db_src.get("label"), "intro": db_src.get("intro")}

    await state.update_data(traffic_source=source_key)

    if is_registered:
        if message.from_user.id in settings.ADMIN_IDS:
            await message.answer(
                "🛠 <b>Админ-меню</b>",
                reply_markup=get_admin_panel_kb(),
                parse_mode="HTML"
            )
        else:
            await message.answer(
                "👋 С возвращением!",
                reply_markup=get_user_main_menu_kb()
            )
        return

    text = (
        f"{source_data['intro']}\n\n"
        "<b>🤖 Что делает бот:</b>\n"
        "✅ Ведёт только на официальный сайт банка\n"
        "✅ Показывает актуальную информацию и акции\n"
        "✅ Помогает в выборе карт для себя и не только\n\n"
        
        "<b>ℹ️ Для аналитики и отчётности банкам</b> мы можем сохранить ваше ФИО.\n"
        "Это <u>не обязательно</u>. Вы можете пользоваться ботом без этого.\n\n"
        
        "<i>Подробнее — команда /privacy</i>\n\n"
        
        "<b>Хотите помочь нам улучшить сервис?</b>"
    )

    await message.answer(
        text,
        reply_markup=get_consent_kb(),
        parse_mode="HTML"
    )


@router.message(F.text == "✅ Да, я согласен(а) предоставить ФИО для аналитики")
async def handle_consent_yes(message: types.Message, state: FSMContext):
    await start_reg(message, state)


@router.message(F.text == "❌ Нет, спасибо — продолжить без регистрации")
async def handle_consent_no(message: types.Message, state: FSMContext):
    data = await state.get_data()
    source = data.get("traffic_source", DEFAULT_SOURCE)
    
    await create_user(
        user_id=message.from_user.id,
        full_name=None,
        source=source
    )
    
    try:
        await log_funnel_event(
            user_id=message.from_user.id,
            event_type="declined_fio",
            traffic_source=source
        )
    except Exception as e:
        logger.warning(f"Failed to log declined_fio: {e}")
            
    await state.clear()
    await message.answer(
        "Хорошо! Вы можете пользоваться всеми функциями бота.\n\n"
        "В любой момент вы можете добавить ФИО через меню:\n"
        "<b>✏️ Редактировать профиль</b>",
        reply_markup=get_user_main_menu_kb(),
        parse_mode="HTML"
    )


@router.message(F.text == "Начать регистрацию")
async def start_reg(message: types.Message, state: FSMContext):
    await state.set_state(Onboarding.full_name)
    await message.answer(
        "✍️ Введите ваше <b>ФИО</b> (как в паспорте):",
        parse_mode="HTML"
    )


@router.message(Onboarding.full_name)
async def process_name(message: types.Message, state: FSMContext):
    full_name = message.text.strip()

    if not is_valid_full_name(full_name):
        await message.answer(
            "❌ ФИО должно быть на русском языке, без цифр.\n"
            "Пример: <b>Иванов Иван</b>",
            parse_mode="HTML"
        )
        return

    data = await state.get_data()
    await create_user(
        user_id=message.from_user.id,
        full_name=full_name,
        source=data.get("traffic_source", DEFAULT_SOURCE)
    )
    try:
        await log_funnel_event(
            user_id=message.from_user.id,
            event_type="provided_fio",
            traffic_source=data.get("traffic_source", DEFAULT_SOURCE)
        )
    except Exception as e:
        logger.warning(f"Failed to log provided_fio: {e}")
    await state.clear()

    await message.answer(
        "✅ <b>Регистрация завершена!</b>\n\n"
        "Теперь вы можете выбрать банк и продукт.",
        parse_mode="HTML",
        reply_markup=get_user_main_menu_kb()
    )
