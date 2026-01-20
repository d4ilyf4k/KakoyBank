from datetime import datetime
import logging
from aiogram import Router, F, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command
from db.base import get_db_connection
from config import settings

router = Router()
logger = logging.getLogger(__name__)


class FeedbackFSM(StatesGroup):
    awaiting_feedback = State()
    awaiting_rating = State()


@router.callback_query(F.data.startswith("rate_bot:"))
async def rate_bot(callback: types.CallbackQuery, state: FSMContext):

    try:
        rating = callback.data.split(":")[-1]
        
        if rating not in ["1", "2", "3", "4", "5"]:
            await callback.answer("❌ Неверная оценка", show_alert=True)
            return
        
        await state.update_data(rating=rating)
        
        rating_text = {
            "1": "😢 Очень плохо",
            "2": "😕 Плохо",
            "3": "😐 Нормально",
            "4": "😊 Хорошо",
            "5": "😍 Отлично"
        }.get(rating, rating)
        
        user = callback.from_user
        logger.info(f"User {user.id} rated bot: {rating} ({rating_text})")
        
        await save_rating_to_db(user.id, rating)
        
        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(
                text="💬 Рассказать подробнее",
                callback_data="share_feedback"
            )],
            [types.InlineKeyboardButton(
                text="✅ Готово",
                callback_data="close_rating"
            )]
        ])
        
        await callback.message.edit_text(
            f"✅ <b>Спасибо за оценку {rating}★!</b>\n\n"
            f"<i>Хотите рассказать подробнее, что вам понравилось или не понравилось?</i>",
            parse_mode="HTML",
            reply_markup=kb
        )
        
    except Exception as e:
        logger.error(f"Error in rate_bot: {e}")
        await callback.answer("❌ Произошла ошибка", show_alert=True)


# ========== ЗАПРОС ТЕКСТОВОГО ОТЗЫВА ==========
@router.callback_query(F.data == "share_feedback")
async def request_feedback_text(callback: types.CallbackQuery, state: FSMContext):
    """Запрашивает текстовый отзыв у пользователя"""
    
    data = await state.get_data()
    rating = data.get("rating", "не указана")
    
    instruction = (
        f"✍️ <b>Напишите ваш отзыв</b>\n\n"
        f"Ваша оценка: <b>{rating}★</b>\n\n"
        f"<b>О чём можно написать:</b>\n"
        f"• Что вам особенно понравилось в боте?\n"
        f"• Какие функции оказались полезными?\n"
        f"• Что можно улучшить или добавить?\n"
        f"• Были ли сложности в использовании?\n\n"
        f"<i>Просто напишите сообщение сюда, и я опубликую его в нашем канале отзывов.</i>"
    )

    examples_kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(
            text="📋 Показать примеры",
            callback_data="feedback_examples"
        )],
        [types.InlineKeyboardButton(
            text="👀 Посмотреть канал отзывов",
            url=f"https://t.me/{settings.FEEDBACK_CHANNEL_USERNAME}"
            if hasattr(settings, 'FEEDBACK_CHANNEL_USERNAME') and settings.FEEDBACK_CHANNEL_USERNAME else None
        )] if hasattr(settings, 'FEEDBACK_CHANNEL_USERNAME') and settings.FEEDBACK_CHANNEL_USERNAME else [],
        [types.InlineKeyboardButton(
            text="❌ Отмена",
            callback_data="close_feedback"
        )]
    ])
    
    await callback.message.edit_text(
        instruction,
        parse_mode="HTML",
        reply_markup=examples_kb,
        disable_web_page_preview=True
    )
    
    await state.set_state(FeedbackFSM.awaiting_feedback)
    await callback.answer()


# ========== ПОКАЗАТЬ ПРИМЕРЫ ОТЗЫВОВ ==========
@router.callback_query(F.data == "feedback_examples")
async def show_feedback_examples(callback: types.CallbackQuery):
    """Показывает примеры хороших отзывов"""
    
    examples = (
        "📝 <b>Примеры хороших отзывов</b>\n\n"
        
        "<b>✅ Конструктивно:</b>\n"
        "«Отличный бот для сравнения банков! Особенно понравилась функция "
        "подбора по параметрам. Предлагаю добавить уведомления об акциях.»\n\n"
        
        "<b>✅ С конкретикой:</b>\n"
        "«Использовал для оформления кредита. Всё заняло 10 минут. "
        "Хотелось бы видеть больше региональных банков в списке.»\n\n"
        
        "<b>✅ С предложением:</b>\n"
        "«Бот удобный, но сложно найти историю заявок. "
        "Можно добавить раздел \"Мои обращения\"?»\n\n"
        
        "<b>❌ Избегайте:</b>\n"
        "• «Всё плохо» (без объяснений)\n"
        "• Оскорбления\n"
        "• Спам\n\n"
        
        "<i>Чем подробнее ваш отзыв, тем полезнее он для нас!</i>"
    )
    
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(
            text="⬅️ Назад",
            callback_data="share_feedback"
        )]
    ])
    
    await callback.message.edit_text(
        examples,
        parse_mode="HTML",
        reply_markup=kb,
        disable_web_page_preview=True
    )
    await callback.answer()


# ========== ОБРАБОТКА ТЕКСТА ОТЗЫВА ==========
@router.message(FeedbackFSM.awaiting_feedback)
async def process_feedback_text(message: types.Message, state: FSMContext):
    """Обрабатывает текстовый отзыв от пользователя"""
    
    feedback_text = message.text.strip()
    
    if len(feedback_text) < 10:
        await message.answer(
            "❌ <b>Слишком короткий отзыв</b>\n\n"
            "Пожалуйста, напишите более развёрнуто (минимум 10 символов).",
            parse_mode="HTML"
        )
        return
    
    if len(feedback_text) > 4000:
        await message.answer(
            "❌ <b>Слишком длинный отзыв</b>\n\n"
            "Пожалуйста, сократите до 4000 символов.",
            parse_mode="HTML"
        )
        return
    
    processing_msg = await message.answer("⏳ <b>Публикую ваш отзыв...</b>", 
                                         parse_mode="HTML")
    
    try:
        data = await state.get_data()
        rating = data.get("rating", "не указано")
        
        user = message.from_user
        user_info = f"{user.full_name}" + (f" (@{user.username})" if user.username else "")
        
        channel_message_id = await publish_feedback_to_channel(
            bot=message.bot,
            user_info=user_info,
            user_id=user.id,
            rating=rating,
            feedback_text=feedback_text
        )
        
        await save_feedback_to_db(
            user_id=user.id,
            rating=rating,
            feedback_text=feedback_text,
            user_info=user_info,
            channel_message_id=channel_message_id
        )
        
        await processing_msg.delete()
        
        await send_thank_you_message(message, channel_message_id, feedback_text)
        
        await state.clear()
        
    except Exception as e:
        logger.error(f"Error processing feedback: {e}")
        
        try:
            await processing_msg.delete()
        except:
            pass
        
        await message.answer(
            "❌ <b>Не удалось опубликовать отзыв</b>\n\n"
            "Пожалуйста, попробуйте позже или свяжитесь с администратором.",
            parse_mode="HTML"
        )


# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========

async def publish_feedback_to_channel(bot, user_info: str, user_id: int, rating: str, feedback_text: str, message_date: int | None = None) -> int:
    if message_date and isinstance(message_date, (int, float)):
        try:
            dt = datetime.fromtimestamp(message_date)
            date_str = dt.strftime('%d.%m.%Y %H:%M')
        except Exception as e:
            logger.warning(f"Error converting timestamp {message_date}: {e}")
            date_str = datetime.now().strftime('%d.%m.%Y %H:%M')
    elif hasattr(message_date, 'strftime'):
        date_str = message_date.strftime('%d.%m.%Y %H:%M')
    else:
        date_str = datetime.now().strftime('%d.%m.%Y %H:%M')

    message_text = (
        f"📝 <b>НОВЫЙ ОТЗЫВ</b>\n\n"
        f"👤 <b>От:</b> {user_info}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"⭐ <b>Оценка:</b> {rating}★\n\n"
        f"💬 <b>Текст отзыва:</b>\n"
        f"{feedback_text}\n\n"
        f"<i>Опубликовано: {date_str}</i>\n"
        f"⚠️ <i>Мнение пользователя, не редакции. </i>\n\n"
        f"#отзыв #бот #фидбек"
    )
    
    msg = await bot.send_message(
        chat_id=settings.FEEDBACK_CHANNEL_ID,
        text=message_text,
        parse_mode="HTML",
        disable_web_page_preview=True
    )
    
    logger.info(f"Feedback published to channel. Message ID: {msg.message_id}")
    return msg.message_id


async def send_thank_you_message(message: types.Message, channel_message_id: int, feedback_text: str):

    response = (
        "✅ <b>Спасибо за ваш отзыв!</b>\n\n"
        "Ваше мнение очень важно для нас и поможет сделать бота лучше.\n\n"
    )
    
    if hasattr(settings, 'FEEDBACK_CHANNEL_USERNAME') and settings.FEEDBACK_CHANNEL_USERNAME:
        channel_url = f"https://t.me/{settings.FEEDBACK_CHANNEL_USERNAME}/{channel_message_id}"
        response += f"📢 <b>Отзыв опубликован:</b>\n<a href='{channel_url}'>Посмотреть в канале</a>\n\n"
    
    preview = feedback_text[:150] + "..." if len(feedback_text) > 150 else feedback_text
    response += f"<i>Ваш отзыв:</i>\n«{preview}»\n\n"
    
    response += "❤️ <b>Спасибо, что помогаете нам развиваться!</b>"
    
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(
            text="📢 Посмотреть канал отзывов",
            url=f"https://t.me/{settings.FEEDBACK_CHANNEL_USERNAME}"
        )] if hasattr(settings, 'FEEDBACK_CHANNEL_USERNAME') and settings.FEEDBACK_CHANNEL_USERNAME else [],
        [types.InlineKeyboardButton(
            text="💬 Оставить ещё один отзыв",
            callback_data="share_feedback"
        )],
        [types.InlineKeyboardButton(
            text="🏠 В главное меню",
            callback_data="main_menu"
        )]
    ])
    
    await message.answer(response, parse_mode="HTML", reply_markup=kb)


async def save_rating_to_db(user_id: int, rating: str):
    try:
        async with get_db_connection() as db:
            await db.execute(
        logger.info(f"Rating saved to DB: user={user_id}, rating={rating}"))
    except Exception as e:
        logger.error(f"Error saving rating to DB: {e}")
        

async def save_feedback_to_db(user_id: int, rating: str, feedback_text: str,user_info: str, channel_message_id: int):
    try:
        async with get_db_connection() as db:
                    await db.execute(
        logger.info(f"Feedback saved to DB: user={user_id}, rating={rating}, "
                   f"chars={len(feedback_text)}"))
    except Exception as e:
        logger.error(f"Error saving feedback to DB: {e}")


# ========== ОТМЕНА ФИДБЕКА ==========
@router.callback_query(F.data == "close_feedback")
async def close_feedback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    
    await callback.message.edit_text(
        "👌 <b>Хорошо!</b>\n\n"
        "Если передумаете - всегда можно оставить отзыв через меню.",
        parse_mode="HTML"
    )
    await callback.answer()


# ========== КОМАНДА ДЛЯ РУЧНОГО ОТЗЫВА ==========
@router.message(Command("feedback"))
async def feedback_command(message: types.Message, state: FSMContext):
    """Команда для оставления отзыва"""
    
    # Показываем рейтинг или сразу запрашиваем текст
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [
            types.InlineKeyboardButton(text="1★", callback_data="rate_bot:1"),
            types.InlineKeyboardButton(text="2★", callback_data="rate_bot:2"),
            types.InlineKeyboardButton(text="3★", callback_data="rate_bot:3"),
            types.InlineKeyboardButton(text="4★", callback_data="rate_bot:4"),
            types.InlineKeyboardButton(text="5★", callback_data="rate_bot:5"),
        ],
        [types.InlineKeyboardButton(
            text="💬 Пропустить оценку, сразу написать отзыв",
            callback_data="share_feedback"
        )]
    ])
    
    await message.answer(
        "💬 <b>Оставить отзыв о боте</b>\n\n"
        "Сначала оцените бота от 1 до 5 звёзд:\n\n"
        "1★ - Очень плохо\n"
        "2★ - Плохо\n"
        "3★ - Нормально\n"
        "4★ - Хорошо\n"
        "5★ - Отлично",
        parse_mode="HTML",
        reply_markup=kb
    )


# ========== ОСТАЛЬНЫЕ ХЭНДЛЕРЫ (без изменений) ==========
@router.callback_query(F.data == "share_bot")
async def share_bot(callback: types.CallbackQuery):
    """Предложить поделиться ботом с другом"""
    
    bot_username = (await callback.bot.get_me()).username
    
    share_text = (
        f"🔗 <b>Поделись ботом с другом!</b>\n\n"
        f"Пошли ему ссылку на бота:\n"
        f"<code>https://t.me/{bot_username}</code>\n\n"
        f"Или нажми кнопку ниже 👇"
    )
    
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(
            text="📤 Поделиться",
            url=f"https://t.me/share/url?url=https://t.me/{bot_username}&text=Крутой+бот+для+выбора+банков!"
        )],
        [types.InlineKeyboardButton(
            text="⬅️ Вернуться",
            callback_data="close_share"
        )]
    ])
    
    await callback.message.edit_text(
        share_text,
        parse_mode="HTML",
        reply_markup=kb
    )
    await callback.answer()


@router.callback_query(F.data == "close_share")
async def close_share(callback: types.CallbackQuery):
    """Вернуться в главное меню"""
    await callback.message.delete()
    await callback.answer()


@router.callback_query(F.data == "close_rating")
async def close_rating(callback: types.CallbackQuery, state: FSMContext):
    """Закрыть опрос и вернуться в главное меню"""
    await state.clear()
    await callback.message.delete()
    await callback.answer()


@router.callback_query(F.data == "main_menu")
async def back_to_main_menu(callback: types.CallbackQuery, state: FSMContext):
    """Вернуться в главное меню"""
    await state.clear()
    # Здесь ваша логика возврата в главное меню
    # await callback.message.answer(...)
    await callback.answer()