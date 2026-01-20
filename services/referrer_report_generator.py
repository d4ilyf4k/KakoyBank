"""
ValidateReferralsBot - Referral Traffic Analytics Platform

Copyright (c) 2025-2026 Arthur Galyas (d4ilyf4k)
All rights reserved.

PROPRIETARY NOTICE:
The Hotness Score algorithm and traffic temperature calculation methodology 
in this module is proprietary and protected intellectual property.

Unauthorized copying, modification, or redistribution is strictly prohibited.
See LICENSE file for details.
"""


import json
from datetime import datetime
from db.base import get_db_connection
from utils.traffic_sources import TRAFFIC_SOURCES
from db.traffic_sources import get_source as get_source_from_db

async def generate_admin_dashboard_text(days: int = 7) -> str:
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT date('now', ?) AS start_date", (f'-{(days-1)} days',))
        start_date = (await cursor.fetchone())["start_date"]

        # ===== ОСНОВНЫЕ МЕТРИКИ =====
        cursor = await db.execute("""
            SELECT
                COUNT(*) AS applications,
                COUNT(DISTINCT user_id) AS app_users
            FROM applications
            WHERE created_at >= ?
        """, (start_date,))
        summary_row = await cursor.fetchone()
        total_apps = summary_row["applications"] if summary_row["applications"] is not None else 0
        app_users = summary_row["app_users"] if summary_row["app_users"] is not None else 0

        cursor = await db.execute("""
            SELECT COUNT(DISTINCT user_id) AS total_users
            FROM users
            WHERE created_at >= ?
        """, (start_date,))
        total_users_row = await cursor.fetchone()
        total_users = total_users_row["total_users"] if total_users_row["total_users"] is not None else 0

        cursor = await db.execute("""
            SELECT COUNT(DISTINCT user_id) AS consented
            FROM users
            WHERE full_name IS NOT NULL 
              AND created_at >= ?
        """, (start_date,))
        consented_row = await cursor.fetchone()
        consented_users = consented_row["consented"] if consented_row["consented"] is not None else 0
        
        cursor = await db.execute("""
            SELECT COUNT(DISTINCT u.user_id) AS consented_with_apps
            FROM users u
            INNER JOIN applications a ON u.user_id = a.user_id
            WHERE u.full_name IS NOT NULL
              AND a.created_at >= ?
        """, (start_date,))
        consented_with_apps_row = await cursor.fetchone()
        consented_with_apps = consented_with_apps_row["consented_with_apps"] if consented_with_apps_row["consented_with_apps"] is not None else 0

        conversion_fio = round(consented_users / total_users * 100, 1) if total_users else 0
        conversion_fio_app_users = round(consented_with_apps / app_users * 100, 1) if app_users else 0

        # ===== ВОРОНКА =====
        cursor = await db.execute("""
            SELECT 
                event_type,
                COUNT(DISTINCT user_id) AS users
            FROM funnel_events
            WHERE created_at >= ?
            GROUP BY event_type
        """, (start_date,))
        funnel_rows = await cursor.fetchall()
        
        funnel = {}
        for row in funnel_rows:
            funnel[row["event_type"]] = row["users"]

        catalog_views = funnel.get("catalog_view", 0)
        bank_selected = funnel.get("bank_selected", 0)
        product_selected = funnel.get("product_selected", 0)
        applied = funnel.get("application_created", total_apps)

        conv_bank = round(bank_selected / catalog_views * 100, 1) if catalog_views else 0
        conv_product = round(product_selected / bank_selected * 100, 1) if bank_selected else 0
        conv_apply = round(applied / product_selected * 100, 1) if product_selected else 0

        # ===== СКОРОСТЬ ПРИНЯТИЯ РЕШЕНИЯ =====
        thresholds = [60, 3600, 86400]
        cursor = await db.execute("""
            WITH views AS (
                SELECT user_id, MIN(created_at) AS v_at
                FROM funnel_events
                WHERE event_type = 'catalog_view' AND created_at >= ?
                GROUP BY user_id
            ), applies AS (
                SELECT user_id, MIN(created_at) AS a_at
                FROM funnel_events
                WHERE event_type IN ('product_selected','application_created') AND created_at >= ?
                GROUP BY user_id
            )
            SELECT v.user_id, COALESCE(u.traffic_source, 'unknown') AS traffic_source, v.v_at, a.a_at
            FROM views v
            LEFT JOIN applies a ON a.user_id = v.user_id
            LEFT JOIN users u ON u.user_id = v.user_id
        """, (start_date, start_date))
        speed_rows = await cursor.fetchall()

        total_viewers = len(speed_rows)
        speed_counts = {t: 0 for t in thresholds}
        speed_by_source = {}

        for r in speed_rows:
            v_at = r["v_at"]
            a_at = r["a_at"]
            source_key = r["traffic_source"] or 'unknown'

            if not a_at or not v_at:
                continue

            try:
                from datetime import datetime
                fmt = "%Y-%m-%d %H:%M:%S"
                dt_v = datetime.fromisoformat(v_at) if isinstance(v_at, str) and 'T' in v_at else datetime.strptime(v_at, fmt)
                dt_a = datetime.fromisoformat(a_at) if isinstance(a_at, str) and 'T' in a_at else datetime.strptime(a_at, fmt)
                diff = (dt_a - dt_v).total_seconds()
            except Exception:
                continue

            for t in thresholds:
                if diff <= t:
                    speed_counts[t] += 1
                    speed_by_source.setdefault(source_key, {}).setdefault(t, 0)
                    speed_by_source[source_key][t] += 1
                    break

        speed_percent = {t: round((speed_counts[t] / total_viewers * 100), 1) if total_viewers else 0 for t in thresholds}

        # ===== ТОП БАНКОВ (С НАЗВАНИЯМИ ИЗ БАЗЫ) =====
        cursor = await db.execute("""
            SELECT
                a.bank_key,
                COUNT(*) AS applications,
                COALESCE(b.bank_title, b.bank_name, a.bank_key) AS bank_name
            FROM applications a
            LEFT JOIN banks b ON a.bank_key = b.bank_key AND b.is_active = 1
            WHERE a.created_at >= ?
            GROUP BY a.bank_key
            ORDER BY applications DESC
            LIMIT 10
        """, (start_date,))
        banks_data = await cursor.fetchall()
        
        banks = []
        for row in banks_data:
            banks.append({
                "key": row["bank_key"],
                "name": row["bank_name"],
                "applications": row["applications"] if row["applications"] is not None else 0
            })

        # ===== ТОП ПРОДУКТОВ (С НАЗВАНИЯМИ БАНКОВ) =====
        cursor = await db.execute("""
            SELECT
                a.bank_key,
                a.product_key,
                a.variant_key,
                COUNT(DISTINCT CASE WHEN a.bank_key IS NOT NULL THEN a.id END) AS applications,
                COUNT(DISTINCT CASE WHEN f.event_type = 'product_selected' AND f.user_id = a.user_id THEN f.user_id END) AS views,
                COALESCE(b.bank_title, b.bank_name, a.bank_key) AS bank_name
            FROM applications a
            LEFT JOIN funnel_events f ON (
                f.user_id = a.user_id 
                AND f.event_type = 'product_selected' 
                AND f.created_at >= ?
            )
            LEFT JOIN banks b ON a.bank_key = b.bank_key AND b.is_active = 1
            WHERE a.created_at >= ?
            GROUP BY a.bank_key, a.product_key, a.variant_key
            ORDER BY applications DESC
        """, (start_date, start_date))
        products_raw = await cursor.fetchall()

        products = []
        for p in products_raw[:5]:
            bank_name = p["bank_name"]
            label = p["product_key"]
            if p["variant_key"]:
                label = f"{label} / {p['variant_key']}"
            views = p["views"] if p["views"] is not None else 0
            apps = p["applications"] if p["applications"] is not None else 0
            conversion = (apps / views * 100) if views > 0 else 0.0
            products.append(f"• <b>{bank_name}</b> — {label}: {apps} заявок ({conversion:.1f}% конверсия)")

        cursor = await db.execute("""
            SELECT
                COALESCE(traffic_source, 'unknown') AS source_key,
                COUNT(DISTINCT user_id) AS users
            FROM applications
            WHERE created_at >= ?
            GROUP BY traffic_source
            ORDER BY users DESC
        """, (start_date,))
        traffic_raw = await cursor.fetchall()
        
        traffic = []
        for row in traffic_raw:
            source_key = row["source_key"]
            
            # Используем ту же логику, что и в /start
            if source_key in TRAFFIC_SOURCES:
                label = TRAFFIC_SOURCES[source_key].get("label", source_key)
            else:
                # Пробуем получить из БД
                try:
                    db_src = await get_source_from_db(source_key)
                    if db_src:
                        label = db_src["label"] if db_src["label"] is not None else source_key
                    else:
                        label = source_key
                except:
                    label = source_key
            
            traffic.append({
                "label": label,
                "users": row["users"] if row["users"] is not None else 0
            })

        # ===== ПОДРОБНАЯ СТАТИСТИКА ПО ИСТОЧНИКАМ =====
        cur = await db.execute("""
            SELECT
                COALESCE(u.traffic_source, 'unknown') AS source_key,
                COUNT(DISTINCT a.user_id) AS users,
                COUNT(a.id) AS applications,
                SUM(CASE WHEN a.is_approved = 1 THEN 1 ELSE 0 END) AS approved
            FROM applications a
            LEFT JOIN users u ON u.user_id = a.user_id
            WHERE a.created_at >= ?
            GROUP BY u.traffic_source
            ORDER BY applications DESC
            LIMIT 200
        """, (start_date,))
        sources_stats_raw = await cur.fetchall()
        
        sources_stats = []
        for row in sources_stats_raw:
            source_key = row["source_key"]
            
            # Определяем label так же как выше
            if source_key in TRAFFIC_SOURCES:
                label = TRAFFIC_SOURCES[source_key].get("label", source_key)
            else:
                try:
                    db_src = await get_source_from_db(source_key)
                    if db_src:
                        label = db_src["label"] if db_src["label"] is not None else source_key
                    else:
                        label = source_key
                except:
                    label = source_key
            
            sources_stats.append({
                "source_key": source_key,
                "source_label": label,
                "users": row["users"] if row["users"] is not None else 0,
                "applications": row["applications"] if row["applications"] is not None else 0,
                "approved": row["approved"] if row["approved"] is not None else 0
            })

        # ===== ВОРОНКА ПО ИСТОЧНИКАМ =====
        cur = await db.execute("""
            SELECT COALESCE(u.traffic_source, 'unknown') AS source_key, 
                   fe.event_type, 
                   COUNT(DISTINCT fe.user_id) AS users
            FROM funnel_events fe
            LEFT JOIN users u ON u.user_id = fe.user_id
            WHERE fe.created_at >= ?
            GROUP BY u.traffic_source, fe.event_type
        """, (start_date,))
        funnel_by_source_rows = await cur.fetchall()
        
        funnel_by_source = {}
        for r in funnel_by_source_rows:
            source_key = r['source_key']
            
            # Определяем label
            if source_key in TRAFFIC_SOURCES:
                label = TRAFFIC_SOURCES[source_key].get("label", source_key)
            else:
                try:
                    db_src = await get_source_from_db(source_key)
                    if db_src:
                        label = db_src["label"] if db_src["label"] is not None else source_key
                    else:
                        label = source_key
                except:
                    label = source_key
            
            funnel_by_source.setdefault(label, {})[r['event_type']] = r['users']

        # ===== ВРЕМЯ ПО ИСТОЧНИКАМ =====
        time_sum_by_source = {}
        time_count_by_source = {}
        
        for r in speed_rows:
            v_at = r["v_at"]
            a_at = r["a_at"]
            source_key = r["traffic_source"] or 'unknown'
            
            # Определяем label
            if source_key in TRAFFIC_SOURCES:
                label = TRAFFIC_SOURCES[source_key].get("label", source_key)
            else:
                try:
                    db_src = await get_source_from_db(source_key)
                    if db_src:
                        label = db_src["label"] if db_src["label"] is not None else source_key
                    else:
                        label = source_key
                except:
                    label = source_key
            
            if not a_at or not v_at:
                continue
                
            try:
                fmt = "%Y-%m-%d %H:%M:%S"
                dt_v = datetime.fromisoformat(v_at) if isinstance(v_at, str) and 'T' in v_at else datetime.strptime(v_at, fmt)
                dt_a = datetime.fromisoformat(a_at) if isinstance(a_at, str) and 'T' in a_at else datetime.strptime(a_at, fmt)
                diff = (dt_a - dt_v).total_seconds()
            except Exception:
                continue
                
            time_sum_by_source[label] = time_sum_by_source.get(label, 0) + diff
            time_count_by_source[label] = time_count_by_source.get(label, 0) + 1

        # ===== ОБОГАЩЕННАЯ СТАТИСТИКА ИСТОЧНИКОВ =====
        enriched_sources = []
        max_conv = 0
        
        for s in sources_stats:
            source_label = s["source_label"]
            users = s["users"]
            apps = s["applications"]
            approved = s["approved"]
            conv = (apps / users * 100) if users else 0
            approval_rate = (approved / apps * 100) if apps else 0
            
            avg_time = (time_sum_by_source.get(source_label, 0) / time_count_by_source.get(source_label, 1)) if time_count_by_source.get(source_label) else None
            
            funnel = funnel_by_source.get(source_label, {})
            quick_count = speed_by_source.get(s["source_key"], {}).get(60, 0)
            fast_percent = round((quick_count / (funnel.get('catalog_view', users) or 1) * 100), 1) if users else 0

            enriched = {
                'source_label': source_label,
                'source_key': s["source_key"],
                'users': users,
                'applications': apps,
                'approved': approved,
                'approval_rate': round(approval_rate, 1),
                'conversion_rate': round(conv, 2),
                'avg_time_seconds': round(avg_time, 1) if avg_time is not None else None,
                'fast_percent': fast_percent,
            }
            enriched_sources.append(enriched)
            if enriched['conversion_rate'] > max_conv:
                max_conv = enriched['conversion_rate']

        # Hotness Score Calculation
        for e in enriched_sources:
            norm_conv = (e['conversion_rate'] / max_conv * 100) if max_conv else 0
            score = (
                0.5 * norm_conv +
                0.3 * (e['approval_rate']) +
                0.2 * (e['fast_percent'])
            )
            e['hotness_score'] = round(score, 1)

        enriched_sources.sort(key=lambda x: x['hotness_score'], reverse=True)
        top_hot_sources = enriched_sources[:5]
        
        # Форматируем топ горячих источников
        top_hot_text_lines = []
        for e in top_hot_sources:
            top_hot_text_lines.append(
                f"• {e['source_label']}: score {e['hotness_score']} — "
                f"conv {e['conversion_rate']}%, approve {e['approval_rate']}%, fast {e['fast_percent']}%"
            )
        top_hot_text = "\n".join(top_hot_text_lines) or "—"

    # ===== ФОРМАТИРОВАНИЕ ОТЧЁТА =====
    funnel_text = (
        f"• Каталог: {catalog_views}\n"
        f"• Выбрали банк: {bank_selected} ({conv_bank}%)\n"
        f"• Выбрали продукт: {product_selected} ({conv_product}%)\n"
        f"• Оформили: {applied} ({conv_apply}%)"
    )

    # Топ банков с красивыми названиями
    banks_text_lines = []
    for bank in banks[:5]:
        banks_text_lines.append(f"• <b>{bank['name']}</b>: {bank['applications']} заявок")
    banks_text = "\n".join(banks_text_lines) if banks_text_lines else "—"
    
    # Топ продуктов
    products_text = "\n".join(products) or "—"

    # Источники трафика
    traffic_list_lines = []
    for source in traffic[:5]:
        traffic_list_lines.append(f"• {source['label']}: {source['users']} пользователей")
    traffic_list = "\n".join(traffic_list_lines) if traffic_list_lines else "—"

    # Скорость принятия решений
    speed_text = (
        f"⏱ Быстрота принятия (из {total_viewers} пользователей, кто заходил в каталог):\n"
        f"• до 1мин: {speed_counts.get(60,0)} ({speed_percent.get(60,0)}%)\n"
        f"• до 1ч: {speed_counts.get(3600,0)} ({speed_percent.get(3600,0)}%)\n"
        f"• до 24ч: {speed_counts.get(86400,0)} ({speed_percent.get(86400,0)}%)\n"
    )

    # Топ источников по быстрым реакциям (СТОЛБИКОМ)
    top_sources_speed = []
    for source_key, data in speed_by_source.items():
        # Определяем label для этого source_key
        if source_key in TRAFFIC_SOURCES:
            label = TRAFFIC_SOURCES[source_key].get("label", source_key)
        else:
            try:
                db_src = await get_source_from_db(source_key)
                if db_src:
                    label = db_src["label"] if db_src["label"] is not None else source_key
                else:
                    label = source_key
            except:
                label = source_key
        
        quick = data.get(60, 0)
        h = data.get(3600, 0)
        d = data.get(86400, 0)
        top_sources_speed.append((label, quick, h, d))
    
    top_sources_speed.sort(key=lambda x: x[1], reverse=True)
    
    # НОВЫЙ ФОРМАТ: столбиком с <pre> для выравнивания
    if top_sources_speed:
        top_sources_text = "<b>🚀 Топ источников по быстрым реакциям</b>\n\n"
        top_sources_text += "<pre>"
        top_sources_text += f"{'Источник':<15} {'До 1 мин':<10} {'До 1 ч':<10} {'До 24 ч':<10}\n"
        top_sources_text += "-" * 45 + "\n"
        
        for source_label, quick, hour, day in top_sources_speed[:8]:
            top_sources_text += f"{source_label:<15} {quick:<10} {hour:<10} {day:<10}\n"
        
        top_sources_text += "</pre>"
    else:
        top_sources_text = "• Нет данных о скорости по источникам"

    # ===== ФИНАЛЬНЫЙ ОТЧЁТ =====
    formatted_report = (
        f"📊 <b>Аналитический отчёт (последние {days} дней)</b>\n\n"
        
        f"📈 <b>Ключевые метрики:</b>\n"
        f"• Всего заявок: {total_apps}\n"
        f"• Уникальных пользователей: {total_users}\n\n"
        
        f"🔽 <b>Воронка конверсии:</b>\n"
        f"{funnel_text}\n\n"
        
        f"🏦 <b>Топ банков по заявкам:</b>\n"
        f"{banks_text}\n\n"
        
        f"🏆 <b>Топ продуктов с конверсией:</b>\n"
        f"{products_text}\n\n"
        
        f"📡 <b>Источники трафика:</b>\n"
        f"{traffic_list}\n\n"
        
        f"{speed_text}\n"
        
        f"{top_sources_text}\n\n"
        
        f"🔥 <b>Горячие источники (Hotness Score):</b>\n"
        f"{top_hot_text}\n\n"
        
        f"✅ <b>Предоставили ФИО:</b> {consented_users} из {total_users} ({conversion_fio}%)\n"
        f"✅ <b>ФИО среди оформивших:</b> {consented_with_apps} из {app_users} ({conversion_fio_app_users}%)\n\n"
        
        f"<i>Отчёт основан на активности пользователей в системе.</i>"
    )
    
    return formatted_report

# ==============================
# СОВМЕСТИМОСТЬ (не используется в основном отчёте)
# ==============================

async def get_all_applications():
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM applications ORDER BY created_at")
        return [dict(row) for row in await cursor.fetchall()]


async def build_referrer_report():
    apps = await get_all_applications()
    return {
        "generated_at": datetime.utcnow().isoformat(),
        "totals": {
            "applications": len(apps),
            "users": len(set(a["user_id"] for a in apps))
        },
        "by_bank": [],
        "applications": apps
    }


async def build_weekly_traffic_report(weeks: int = 1):
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT
                strftime('%Y-%W', created_at) AS week,
                COALESCE(traffic_source, 'unknown') AS traffic_source,
                COUNT(DISTINCT user_id) AS users,
                COUNT(id) AS applications
            FROM applications
            WHERE created_at >= date('now', ?)
            GROUP BY week, traffic_source
        """, (f"-{weeks * 7} days",))
        rows = await cursor.fetchall()
    from collections import defaultdict
    report = defaultdict(list)
    for r in rows:
        report[r["week"]].append(dict(r))
    return dict(report)


def render_weekly_report_text(data: dict) -> str:
    lines = ["📆 <b>Еженедельный отчёт (устаревший)</b>\n"]
    for week, rows in data.items():
        lines.append(f"🗓 Неделя {week}")
        for r in rows:
            lines.append(f"• {r['traffic_source']}: {r['users']} пользователей")
    return "\n".join(lines)


async def export_referrer_report_to_json():
    return await build_referrer_report()


async def export_admin_report_json(days: int = 7) -> str:
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT date('now', ?) AS start_date", (f'-{(days-1)} days',))
        start_date = (await cursor.fetchone())["start_date"]

        cur = await db.execute("""
            SELECT
                COUNT(*) AS applications,
                COUNT(DISTINCT user_id) AS users
            FROM applications
            WHERE created_at >= ?
        """, (start_date,))
        row = await cur.fetchone()
        total_apps = row["applications"] or 0
        total_users = row["users"] or 0

        cur = await db.execute("""
            SELECT event_type, COUNT(DISTINCT user_id) AS users
            FROM funnel_events
            WHERE created_at >= ?
            GROUP BY event_type
        """, (start_date,))
        funnel_rows = [dict(r) for r in await cur.fetchall()]

        cur = await db.execute("""
            SELECT bank_key, COUNT(*) AS applications
            FROM applications
            WHERE created_at >= ?
            GROUP BY bank_key
            ORDER BY applications DESC
            LIMIT 50
        """, (start_date,))
        banks = [dict(r) for r in await cur.fetchall()]

        cur = await db.execute("""
            SELECT 
                a.bank_key, 
                a.product_key, 
                a.variant_key,
                COUNT(DISTINCT CASE WHEN a.bank_key IS NOT NULL THEN a.id END) AS applications,
                COUNT(DISTINCT CASE WHEN f.event_type = 'product_selected' AND f.user_id = a.user_id THEN f.user_id END) AS views
            FROM applications a
            LEFT JOIN funnel_events f ON (
                f.user_id = a.user_id 
                AND f.event_type = 'product_selected' 
                AND f.created_at >= ?
            )
            WHERE a.created_at >= ?
            GROUP BY a.bank_key, a.product_key, a.variant_key
            ORDER BY applications DESC
            LIMIT 200
        """, (start_date, start_date))
        products_raw = [dict(r) for r in await cur.fetchall()]

        products = []
        for p in products_raw:
            views = p.get('views') or 0
            apps = p.get('applications') or 0
            conversion_rate = (apps / views * 100) if views > 0 else 0.0
            p['conversion_rate'] = round(conversion_rate, 2)
            products.append(p)

        cur = await db.execute("""
            SELECT COALESCE(u.traffic_source, 'unknown') AS source,
                   COUNT(DISTINCT a.user_id) AS users,
                   COUNT(a.id) AS applications
            FROM applications a
            LEFT JOIN users u ON u.user_id = a.user_id
            WHERE a.created_at >= ?
            GROUP BY source
            ORDER BY users DESC
        """, (start_date,))
        traffic = [dict(r) for r in await cur.fetchall()]

        cur = await db.execute("""
            SELECT
                COALESCE(u.traffic_source, 'unknown') AS source,
                COUNT(DISTINCT a.user_id) AS users,
                COUNT(a.id) AS applications,
                SUM(CASE WHEN a.is_approved = 1 THEN 1 ELSE 0 END) AS approved
            FROM applications a
            LEFT JOIN users u ON u.user_id = a.user_id
            WHERE a.created_at >= ?
            GROUP BY source
            ORDER BY applications DESC
            LIMIT 500
        """, (start_date,))
        traf = [dict(r) for r in await cur.fetchall()]

        cur = await db.execute("""
            SELECT COALESCE(u.traffic_source,'unknown') AS source, fe.event_type, COUNT(DISTINCT fe.user_id) AS users
            FROM funnel_events fe
            LEFT JOIN users u ON u.user_id = fe.user_id
            WHERE fe.created_at >= ?
            GROUP BY source, fe.event_type
        """, (start_date,))
        frows = [dict(r) for r in await cur.fetchall()]
        funnel_map = {}
        for r in frows:
            funnel_map.setdefault(r['source'], {})[r['event_type']] = r['users']

        cur = await db.execute("""
            WITH views AS (
                SELECT user_id, MIN(created_at) AS v_at
                FROM funnel_events
                WHERE event_type = 'catalog_view' AND created_at >= ?
                GROUP BY user_id
            ), applies AS (
                SELECT user_id, MIN(created_at) AS a_at
                FROM funnel_events
                WHERE event_type IN ('product_selected','application_created') AND created_at >= ?
                GROUP BY user_id
            )
            SELECT v.user_id, COALESCE(u.traffic_source, 'unknown') AS source, v.v_at, a.a_at
            FROM views v
            LEFT JOIN applies a ON a.user_id = v.user_id
            LEFT JOIN users u ON u.user_id = v.user_id
        """, (start_date, start_date))
        time_rows = [dict(r) for r in await cur.fetchall()]

        time_sum = {}
        time_count = {}
        fast_counts = {}
        for r in time_rows:
            src = r.get('source') or 'unknown'
            v_at = r.get('v_at')
            a_at = r.get('a_at')
            if not v_at or not a_at:
                continue
            try:
                fmt = "%Y-%m-%d %H:%M:%S"
                dt_v = datetime.fromisoformat(v_at) if isinstance(v_at, str) and 'T' in v_at else datetime.strptime(v_at, fmt)
                dt_a = datetime.fromisoformat(a_at) if isinstance(a_at, str) and 'T' in a_at else datetime.strptime(a_at, fmt)
                diff = (dt_a - dt_v).total_seconds()
            except Exception:
                continue
            time_sum[src] = time_sum.get(src, 0) + diff
            time_count[src] = time_count.get(src, 0) + 1
            if diff <= 60:
                fast_counts[src] = fast_counts.get(src, 0) + 1

        enriched_traffic = []
        max_conv = 0
        max_avg_bonus = 0
        for s in traf:
            users = s.get('users') or 0
            apps = s.get('applications') or 0
            approved = s.get('approved') or 0
            conv = (apps / users * 100) if users else 0
            approval_rate = (approved / apps * 100) if apps else 0
            avg_time = (time_sum.get(s['source'], 0) / time_count.get(s['source'], 1)) if time_count.get(s['source']) else None
            fast = fast_counts.get(s['source'], 0)
            funnel = funnel_map.get(s['source'], {})
            fast_percent = round((fast / (funnel.get('catalog_view', users) or 1) * 100), 1) if users else 0
            enriched = {
                'source': s['source'],
                'users': users,
                'applications': apps,
                'approved': approved,
                'approval_rate': round(approval_rate, 1),
                'conversion_rate': round(conv, 2),
                'avg_time_seconds': round(avg_time, 1) if avg_time is not None else None,
                'avg_time_seconds': round(avg_time, 1) if avg_time is not None else None,
                'fast_percent': fast_percent,
            }
            enriched_traffic.append(enriched)
            if enriched['conversion_rate'] > max_conv:
                max_conv = enriched['conversion_rate']

        # ========================================================================
        # HOTNESS SCORE™ CALCULATION - PROPRIETARY ALGORITHM (Extended Version)
        # ========================================================================
        # Copyright (c) 2025-2026 Arthur Galyas (d4ilyf4k)
        #
        # Extended formula with bonus pool weighting:
        # HS = (Conv% * 0.4) + (Approval% * 0.3) + (Speed% * 0.2) + (Bonus% * 0.1)
        # ========================================================================
        
        for e in enriched_traffic:
            norm_conv = (e['conversion_rate'] / max_conv * 100) if max_conv else 0
            norm_bonus = (e['avg_bonus'] / max_avg_bonus * 100) if max_avg_bonus else 0
            score = (
                0.4 * norm_conv +
                0.3 * (e['approval_rate']) +
                0.2 * (e['fast_percent']) +
                0.1 * norm_bonus
            )
            e['hotness_score'] = round(score, 1)

        traffic = enriched_traffic

        report = {
            "meta": {
                "period_start": start_date,
                "period_days": days,
                "generated_at": datetime.utcnow().isoformat()
            },
            "summary": {"applications": total_apps, "users": total_users},
            "funnel": funnel_rows,
            "banks": banks,
            "products": products,
            "traffic": traffic
        }

    return json.dumps(report, ensure_ascii=False, indent=2)


async def export_report_as_markdown(days: int = 7) -> str:
    json_str = await export_admin_report_json(days=days)
    report = json.loads(json_str)
    
    summary = report.get("summary", {})
    funnel = report.get("funnel", [])
    banks = report.get("banks", [])
    products = report.get("products", [])
    traffic = report.get("traffic", [])
    
    now = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    
    md = f"""# 📊 Аналитический отчёт

**Период:** Последние {days} дней  
**Дата отчёта:** {now}

---

## 📈 Ключевые метрики

| Метрика | Значение |
|---------|----------|
| Всего заявок | {summary.get('applications', 0)} |
| Всего пользователей | {summary.get('users', 0)} |

---

## 🎯 Воронка конверсии

"""
    
    if funnel:
        md += "| Этап | Пользователи |\n|------|---------------|\n"
        for item in funnel:
            event = item.get("event_type", "unknown")
            count = item.get("users", 0)
            event_names = {
                "catalog_view": "📱 Просмотр каталога",
                "bank_selected": "🏦 Выбор банка",
                "product_selected": "💳 Выбор продукта",
                "application_created": "✅ Переход к оформлению"
            }
            display_name = event_names.get(event, event)
            md += f"| {display_name} | {count} |\n"
    else:
        md += "Данные воронки недоступны\n"
    
    md += "\n---\n\n"
    
    if banks:
        md += "## 🏦 Банки\n\n"
        md += "| Банк | Заявок | Пользователей | Продуктов |\n"
        md += "|------|--------|----------------|----------|\n"
        for bank in banks[:10]:  # Топ 10
            md += (f"| {bank.get('bank_key', 'N/A')} | "
                  f"{bank.get('applications', 0)} | "
                  f"{bank.get('users', 0)} | "
                  f"{bank.get('products', 0)} |\n")
    else:
        md += "## 🏦 Банки\n\nДанные не доступны\n"
    
    md += "\n---\n\n"
    
    if products:
        md += "## 💳 Продукты\n\n"
        md += "| Банк | Продукт | Заявок | Конверсия | Просмотров |\n"
        md += "|------|---------|--------|-----------|----------|\n"
        for prod in products[:10]:  # Топ 10
            conversion = prod.get('conversion_rate', 0)
            views = prod.get('views', 0)
            md += (f"| {prod.get('bank_key', 'N/A')} | "
                  f"{prod.get('product_key', 'N/A')} | "
                  f"{prod.get('applications', 0)} | "
                  f"{conversion:.2f}% | "
                  f"{views} |\n")
    else:
        md += "## 💳 Продукты\n\nДанные не доступны\n"
    
    md += "\n---\n\n"
    
    if traffic:
        md += "## 📡 Источники трафика\n\n"
        md += "| Источник | Заявок | Пользователей | Conversion |\n"
        md += "|----------|--------|----------------|------------|\n"
        for src in traffic[:10]:  # Топ 10
            conv = src.get('conversion_rate', 0)
            md += (f"| {src.get('traffic_source', 'N/A')} | "
                  f"{src.get('applications', 0)} | "
                  f"{src.get('users', 0)} | "
                  f"{conv:.1f}% |\n")
    else:
        md += "## 📡 Источники трафика\n\nДанные не доступны\n"
    
    md += f"""

---

## 📝 Примечания

- Данные основаны на активности пользователей в системе
- Все временные метки в МСК (UTC+3)
- Отчёт сгенерирован автоматически

**Для конверсии в PDF используйте:**
```
pandoc report.md -o report.pdf
```

---

*Отчёт сгенерирован: {now}*
"""
    
    return md


def format_report_for_telegram(report_text: str, days: int) -> str:
    """
    Улучшает форматирование отчёта для Telegram.
    
    Args:
        report_text: Исходный текст отчёта
        days: Количество дней
        
    Returns:
        Отформатированный текст
    """
    from datetime import datetime
    
    # Заголовок с эмодзи
    header = (
        f"📊 <b>АНАЛИТИЧЕСКИЙ ОТЧЁТ</b>\n"
        f"<i>Период: {days} дней</i>\n"
        f"{'═' * 30}\n\n"
    )
    
    # Улучшаем форматирование разделов
    sections = report_text.split('\n\n')
    formatted_sections = []
    
    for section in sections:
        if section.startswith('📊'):
            # Главный заголовок
            section = f"<b>{section}</b>"
        elif section.startswith('🔽'):
            # Воронка
            section = f"<b>{section}</b>"
        elif section.startswith('🏦'):
            # Банки
            section = f"<b>{section}</b>"
        elif section.startswith('🏆'):
            # Продукты
            section = f"<b>{section}</b>"
        elif section.startswith('📡'):
            # Источники трафика
            section = f"<b>{section}</b>"
        elif section.startswith('⏱'):
            # Скорость
            section = f"<b>{section}</b>"
        elif section.startswith('✅'):
            # ФИО
            section = f"<b>{section}</b>"
        
        formatted_sections.append(section)
    
    # Собираем обратно
    formatted_text = '\n\n'.join(formatted_sections)
    
    # Добавляем подвал
    footer = (
        f"\n{'═' * 30}\n"
        f"📅 <i>Сгенерирован: {datetime.now().strftime('%d.%m.%Y %H:%M')}</i>\n"
        f"👨‍💼 <i>Для администратора</i>"
    )
    
    return header + formatted_text + footer
