from .base import get_db_connection

async def log_funnel_event(
    user_id: int,
    event_type: str,
    bank_key: str = None,
    product_key: str = None,
    variant_key: str = None,
    traffic_source: str = None
):
    async with get_db_connection() as db:
        await db.execute("""
            INSERT INTO funnel_events (
                user_id, event_type, bank_key, product_key, variant_key, traffic_source
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, event_type, bank_key, product_key, variant_key, traffic_source))
        await db.commit()