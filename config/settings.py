from dotenv import load_dotenv
import os

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

# Канал для сбора отзывов (hardcoded)
FEEDBACK_CHANNEL_ID = -1003631701006
FEEDBACK_CHANNEL_USERNAME = "otzivi_kakoybank"

_admin_ids_raw = os.getenv("ADMIN_IDS", "").strip()
if _admin_ids_raw:
    try:
        ADMIN_IDS = set(
            int(x.strip()) for x in _admin_ids_raw.split(",") if x.strip()
        )
    except ValueError as e:
        raise ValueError(f"Ошибка в ADMIN_IDS: {e}. Убедитесь, что там только числа, разделённые запятыми.")
else:
    ADMIN_IDS = set()