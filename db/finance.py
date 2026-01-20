from typing import List, Dict
from .base import get_db_connection

# =========================
# TRAFFIC OVERVIEW
# =========================

async def get_admin_traffic_overview() -> List[Dict]:
    async with get_db_connection() as db:
        async with db.execute("""
            SELECT traffic_source, COUNT(DISTINCT user_id) AS users
            FROM users
            GROUP BY traffic_source
        """) as cursor:
            users_data = await cursor.fetchall()

        async with db.execute("""
            SELECT a.user_id, a.product_key, a.variant_key, u.traffic_source
            FROM applications a
            LEFT JOIN users u ON a.user_id = u.user_id
        """) as cursor:
            apps_data = await cursor.fetchall()

    overview = {}
    for row in users_data:
        overview[row["traffic_source"]] = {"users": row["users"], "products_selected": 0}

    products_by_source = {}
    for app in apps_data:
        source = app["traffic_source"] or "unknown"
        key = (app["product_key"], app["variant_key"])
        products_by_source.setdefault(source, set()).add(key)

    for source, products in products_by_source.items():
        if source in overview:
            overview[source]["products_selected"] = len(products)
        else:
            overview[source] = {"users": 0, "products_selected": len(products)}

    return [{"traffic_source": k, **v} for k, v in overview.items()]

# =========================
# TRAFFIC PROJECTION
# =========================

async def get_admin_traffic_finance_projection() -> Dict:
    """
    Подсчёт общего количества пользователей.
    Доходы больше не учитываются.
    """
    async with get_db_connection() as db:
        cur = await db.execute("SELECT COUNT(DISTINCT user_id) AS total_users FROM users")
        row = await cur.fetchone()
        total_users = row["total_users"] if row else 0
        return {"total_users": total_users}


async def get_user_applications(user_id: int) -> List[Dict]:
    """Return list of applications for a given user."""
    async with get_db_connection() as db:
        cur = await db.execute(
            "SELECT * FROM applications WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,)
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]
