import logging
from aiogram import Router, F, types
from aiogram.types import CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from config import settings
from services.referrer_report_generator import generate_admin_dashboard_text, format_report_for_telegram
from utils.keyboards import (
    get_admin_panel_kb,
    get_admin_dashboard_kb,
    get_admin_reports_kb
)

logger = logging.getLogger(__name__)
router = Router()


def is_admin(user_id: int) -> bool:
    return user_id in settings.ADMIN_IDS


# ==========================
# ADMIN PANEL
# ==========================

@router.callback_query(F.data == "admin_dashboard")
async def admin_dashboard(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        return await callback.answer("⛔️ Нет доступа", show_alert=True)

    text = await generate_admin_dashboard_text(days=1)

    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=get_admin_dashboard_kb()
    )
    await callback.answer()

@router.callback_query(F.data == "admin_reports")
async def admin_reports_root(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    await cb.message.edit_text(
        "📑 <b>Отчёты</b>\n\n"
        "Выберите тип отчёта:",
        parse_mode="HTML",
        reply_markup=get_admin_reports_kb()
    )
    await cb.answer()


class ReportPeriodFSM(StatesGroup):
    awaiting_days = State()


@router.callback_query(F.data == "admin:report:custom")
async def admin_report_custom(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="3 дня", callback_data="admin:report:days:3"),
         types.InlineKeyboardButton(text="5 дней", callback_data="admin:report:days:5")],
        [types.InlineKeyboardButton(text="Ввести вручную", callback_data="admin:report:custom:input")],
        [types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_reports")]
    ])

    await cb.message.edit_text(
        "Выберите период отчёта или введите количество дней вручную:",
        reply_markup=kb,
        parse_mode="HTML"
    )
    await cb.answer()


@router.callback_query(F.data == "admin:report:custom:input")
async def admin_report_custom_input(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    await state.set_state(ReportPeriodFSM.awaiting_days)
    await cb.message.answer("Введите количество дней (целое число, например 3):")
    await cb.answer()


@router.message(ReportPeriodFSM.awaiting_days)
async def admin_report_custom_days(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    if not is_admin(user_id):
        await message.answer("⛔️ Нет доступа")
        await state.clear()
        return

    text = message.text.strip()
    try:
        days = int(text)
        if days <= 0 or days > 365:
            raise ValueError()
    except Exception:
        await message.answer("Неверное число. Введите целое положительное число дней (макс 365).")
        return

    LARGE_THRESHOLD = 30
    if days > LARGE_THRESHOLD:
        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(text="✅ Продолжить", callback_data=f"admin:report:confirm:{days}"),
             types.InlineKeyboardButton(text="❌ Отмена", callback_data="admin_reports")]
        ])
        await message.answer(
            f"Вы запросили отчёт за {days} дней. Это большой период и формирование может занять время. Продолжить?",
            reply_markup=kb
        )
        await state.clear()
        return

    report_text = await generate_admin_dashboard_text(days=days)
    await message.answer(report_text, parse_mode="HTML")
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="📥 Скачать отчёт", callback_data=f"admin:report:download:{days}"),
         types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_reports")]
    ])
    await message.answer("Хотите скачать отчёт как файл?", reply_markup=kb)
    await state.clear()


@router.callback_query(F.data.startswith("admin:report:days:"))
async def admin_report_days(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    parts = cb.data.split(":")
    try:
        days = int(parts[-1])
    except Exception:
        return await cb.answer("Неверный диапазон", show_alert=True)

    # For large periods ask confirmation
    LARGE_THRESHOLD = 30
    if days > LARGE_THRESHOLD:
        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(text="✅ Продолжить", callback_data=f"admin:report:confirm:{days}"),
             types.InlineKeyboardButton(text="❌ Отмена", callback_data="admin_reports")]
        ])
        await cb.message.answer(
            f"Вы запросили отчёт за {days} дней. Это большой период и формирование может занять время. Продолжить?",
            reply_markup=kb
        )
        await cb.answer()
        return

    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [
            types.InlineKeyboardButton(text="📊 Просмотреть в чате", 
                                     callback_data=f"admin:report:view:{days}")
        ],
        [
            types.InlineKeyboardButton(text="📥 JSON (для анализа)", 
                                     callback_data=f"admin:report:format:json:{days}"),
            types.InlineKeyboardButton(text="📄 Markdown (для отчётов)", 
                                     callback_data=f"admin:report:format:md:{days}")
        ],
        [
            types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_reports")
        ]
    ])
    
    await cb.message.edit_text(
        f"📊 <b>Отчёт за {days} дней</b>\n\n"
        "Выберите формат:\n\n"
        "• <b>JSON</b> - для анализа данных, интеграций, обработки в Excel\n"
        "• <b>Markdown</b> - для отчётов, презентаций, конвертации в PDF\n\n"
        "<i>Или просмотрите отчёт прямо здесь</i>",
        parse_mode="HTML",
        reply_markup=kb
    )
    await cb.answer()

@router.callback_query(F.data.startswith("admin:report:view:"))
async def admin_report_view(cb: CallbackQuery):
    """Показывает отчёт прямо в чате."""
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    parts = cb.data.split(":")
    try:
        days = int(parts[-1])
    except Exception:
        return await cb.answer("Неверный диапазон", show_alert=True)

    await cb.answer("Формирую отчёт...", show_alert=False)
    
    try:
        # Генерируем улучшенный отчёт
        text = await generate_admin_dashboard_text(days=days)
        
        # Улучшаем форматирование
        formatted_report = format_report_for_telegram(text, days)
        
        # Отправляем отчёт
        await cb.message.answer(formatted_report, parse_mode="HTML")
        
        # Показываем кнопки для скачивания после просмотра
        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [
                types.InlineKeyboardButton(text="📥 Скачать JSON", 
                                         callback_data=f"admin:report:format:json:{days}"),
                types.InlineKeyboardButton(text="📄 Скачать Markdown", 
                                         callback_data=f"admin:report:format:md:{days}")
            ],
            [
                types.InlineKeyboardButton(text="🔄 Другой отчёт", 
                                         callback_data="admin_reports")
            ]
        ])
        
        await cb.message.answer(
            "💾 <b>Хотите скачать этот отчёт?</b>\n"
            "Выберите формат:",
            parse_mode="HTML",
            reply_markup=kb
        )
        
    except Exception as e:
        logger.error(f"Error generating report view: {e}", exc_info=True)
        await cb.message.answer(
            "❌ <b>Ошибка при формировании отчёта</b>\n\n"
            f"<code>{str(e)[:200]}</code>",
            parse_mode="HTML"
        )

@router.callback_query(F.data.startswith("admin:report:confirm:"))
async def admin_report_confirm(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    parts = cb.data.split(":")
    try:
        days = int(parts[-1])
    except Exception:
        return await cb.answer("Неверный диапазон", show_alert=True)

    await cb.answer("Формирую отчёт...", show_alert=False)
    
    # Показываем выбор формата сразу
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [
            types.InlineKeyboardButton(text="📊 Просмотреть в чате", 
                                     callback_data=f"admin:report:view:{days}")
        ],
        [
            types.InlineKeyboardButton(text="📥 Скачать JSON", 
                                     callback_data=f"admin:report:format:json:{days}"),
            types.InlineKeyboardButton(text="📄 Скачать Markdown", 
                                     callback_data=f"admin:report:format:md:{days}")
        ],
        [
            types.InlineKeyboardButton(text="📝 Скачать TXT", 
                                     callback_data=f"admin:report:format:txt:{days}")
        ],
        [
            types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_reports")
        ]
    ])
    
    await cb.message.edit_text(
        f"✅ <b>Подтверждено!</b>\n\n"
        f"Теперь выберите формат для отчёта за {days} дней:",
        parse_mode="HTML",
        reply_markup=kb
    )


@router.callback_query(F.data.startswith("admin:report:format:"))
async def admin_report_download_format(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return await cb.answer("⛔️ Нет доступа", show_alert=True)

    parts = cb.data.split(":")
    try:
        format_type = parts[3]
        days = int(parts[4])
    except Exception:
        return await cb.answer("Ошибка в параметрах", show_alert=True)

    await cb.answer("Формирую файл...", show_alert=False)
    
    if format_type == "json":
        from services.referrer_report_generator import export_admin_report_json
        json_str = await export_admin_report_json(days=days)
        
        file = types.BufferedInputFile(
            json_str.encode("utf-8"),
            filename=f"report_{days}days.json"
        )
        
        await cb.message.answer_document(
            document=file,
            caption=f"📊 Отчёт за {days} дней в формате JSON"
        )
    
    elif format_type == "md":
        from services.referrer_report_generator import export_report_as_markdown
        md_str = await export_report_as_markdown(days=days)
        
        file = types.BufferedInputFile(
            md_str.encode("utf-8"),
            filename=f"report_{days}days.md"
        )
        
        await cb.message.answer_document(
            document=file,
            caption=f"📝 Отчёт за {days} дней в формате Markdown\n\n"
                   f"<i>Для конверсии в PDF используйте Pandoc:</i>\n"
                   f"<code>pandoc report_{days}days.md -o report_{days}days.pdf</code>",
            parse_mode="HTML"
        )
    
    await cb.answer()


@router.callback_query(F.data == "admin_back")
async def admin_back(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("🚫 Доступ запрещён.", show_alert=True)
        return

    await callback.message.edit_text(
        "🛠 <b>Админ-меню</b>",
        reply_markup=get_admin_panel_kb(),
        parse_mode="HTML"
    )
    await callback.answer()