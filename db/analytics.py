from datetime import datetime
from db.base import get_db_connection


async def calculate_user_funnel_metrics(user_id: int) -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT event_type, created_at
            FROM funnel_events
            WHERE user_id = ?
            ORDER BY created_at ASC
        """, (user_id,))
        events = [dict(r) for r in await cursor.fetchall()]
    
    if not events:
        return {'completed': False, 'dropout_at': 'no_events'}
    
    times = {}
    for event in events:
        event_type = event['event_type']
        if event_type not in times:
            times[event_type] = datetime.fromisoformat(event['created_at'])
    
    result = {
        'view_time': times.get('catalog_view'),
        'bank_select_time': times.get('bank_selected'),
        'product_select_time': times.get('product_selected'),
        'apply_time': times.get('application_created'),
        'completed': 'application_created' in times,
        'dropout_at': None
    }
    
    if result['view_time'] and result['bank_select_time']:
        result['view_to_bank_seconds'] = int((result['bank_select_time'] - result['view_time']).total_seconds())
    
    if result['bank_select_time'] and result['product_select_time']:
        result['bank_to_product_seconds'] = int((result['product_select_time'] - result['bank_select_time']).total_seconds())
    
    if result['product_select_time'] and result['apply_time']:
        result['product_to_apply_seconds'] = int((result['apply_time'] - result['product_select_time']).total_seconds())
    
    if result['view_time'] and result['apply_time']:
        result['total_funnel_seconds'] = int((result['apply_time'] - result['view_time']).total_seconds())
    
    if not result['completed']:
        if not result['view_time']:
            result['dropout_at'] = 'catalog_view'
        elif not result['bank_select_time']:
            result['dropout_at'] = 'bank_selected'
        elif not result['product_select_time']:
            result['dropout_at'] = 'product_selected'
        else:
            result['dropout_at'] = 'application_created'
    
    return result


async def calculate_blogger_cac(blogger_key: str, days: int = 30) -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT COALESCE(SUM(amount), 0) as total
            FROM marketing_spend
            WHERE blogger_key = ? 
            AND spend_date >= date('now', ?)
        """, (blogger_key, f'-{days} days'))
        spend_row = await cursor.fetchone()
        total_spend = spend_row['total'] if spend_row else 0
        
        cursor = await db.execute("""
            SELECT COUNT(*) as count
            FROM applications a
            LEFT JOIN users u ON a.user_id = u.user_id
            WHERE COALESCE(u.traffic_source, 'unknown') = ?
            AND a.created_at >= date('now', ?)
        """, (blogger_key, f'-{days} days'))
        app_row = await cursor.fetchone()
        app_count = app_row['count'] if app_row else 0
    
    cac = total_spend / app_count if app_count > 0 else 0
    
    return {
        'total_spend': round(total_spend, 2),
        'applications_count': app_count,
        'cac': round(cac, 2),
        'period_days': days
    }


async def calculate_blogger_conversion_by_bank(blogger_key: str, days: int = 30) -> list:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT 
                fe.bank_key,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'catalog_view' THEN fe.user_id END) as views,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'application_created' THEN fe.user_id END) as applications
            FROM funnel_events fe
            LEFT JOIN users u ON fe.user_id = u.user_id
            WHERE COALESCE(u.traffic_source, 'unknown') = ?
            AND fe.created_at >= date('now', ?)
            GROUP BY fe.bank_key
            ORDER BY applications DESC
        """, (blogger_key, f'-{days} days'))
        
        rows = [dict(r) for r in await cursor.fetchall()]
    
    for row in rows:
        views = row['views'] or 0
        apps = row['applications'] or 0
        row['conversion_rate'] = round((apps / views * 100), 2) if views > 0 else 0
    
    return rows


async def calculate_approval_rate(blogger_key: str = None, bank_key: str = None, days: int = 30) -> dict:
    query = "SELECT COUNT(*) as total, SUM(CASE WHEN is_approved = 1 THEN 1 ELSE 0 END) as approved FROM applications WHERE created_at >= date('now', ?)"
    params = [f'-{days} days']
    
    if blogger_key:
        query += " AND traffic_source = ?"
        params.append(blogger_key)
    
    if bank_key:
        query += " AND bank_key = ?"
        params.append(bank_key)
    
    async with get_db_connection() as db:
        cursor = await db.execute(query, params)
        row = await cursor.fetchone()
    
    total = row['total'] or 0
    approved = row['approved'] or 0
    rate = (approved / total * 100) if total > 0 else 0
    
    return {
        'total_applications': total,
        'approved': approved,
        'approval_rate': round(rate, 2),
        'period_days': days
    }


async def calculate_romi(blogger_key: str, bank_key: str = None, days: int = 30) -> dict:
    """
    Calculate ROMI (Return On Marketing Investment).
    ROMI = (Revenue - Marketing Spend) / Marketing Spend * 100%
    
    Note: Revenue is estimated based on LTV field in applications.
    
    Args:
        blogger_key: Source identifier
        bank_key: Optional filter by bank
        days: Period to analyze
    
    Returns:
        {
            'marketing_spend': float,
            'estimated_revenue': float,
            'romi': float (%),
            'approved_applications': int,
            'period_days': int
        }
    """
    async with get_db_connection() as db:
        # Get marketing spend
        cursor = await db.execute("""
            SELECT COALESCE(SUM(amount), 0) as total
            FROM marketing_spend
            WHERE blogger_key = ? AND spend_date >= date('now', ?)
        """, (blogger_key, f'-{days} days'))
        spend_row = await cursor.fetchone()
        spend = spend_row['total'] if spend_row else 0
        
        # Get approved applications and estimated LTV
        query = """
            SELECT 
                COUNT(*) as count,
                COALESCE(SUM(estimated_ltv), 0) as total_ltv
            FROM applications
            WHERE traffic_source = ? AND is_approved = 1 AND created_at >= date('now', ?)
        """
        params = [blogger_key, f'-{days} days']
        
        if bank_key:
            query += " AND bank_key = ?"
            params.append(bank_key)
        
        cursor = await db.execute(query, params)
        rev_row = await cursor.fetchone()
        
        revenue = rev_row['total_ltv'] if rev_row else 0
        approved = rev_row['count'] if rev_row else 0
    
    romi = 0
    if spend > 0:
        romi = ((revenue - spend) / spend * 100)
    
    return {
        'marketing_spend': round(spend, 2),
        'estimated_revenue': round(revenue, 2),
        'romi': round(romi, 2),
        'approved_applications': approved,
        'period_days': days
    }


async def get_engagement_summary(blogger_key: str, days: int = 7) -> dict:
    """
    Get overall engagement metrics for a blogger.
    
    Returns:
        {
            'users': int,
            'views': int,
            'bank_selections': int,
            'product_selections': int,
            'applications': int,
            'approvals': int,
            'view_to_app_rate': float (%),
            'app_to_approval_rate': float (%)
        }
    """
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT 
                COUNT(DISTINCT u.user_id) as users,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'catalog_view' THEN fe.user_id END) as views,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'bank_selected' THEN fe.user_id END) as bank_selects,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'product_selected' THEN fe.user_id END) as product_selects,
                COUNT(DISTINCT CASE WHEN fe.event_type = 'application_created' THEN fe.user_id END) as applications
            FROM funnel_events fe
            LEFT JOIN users u ON fe.user_id = u.user_id
            WHERE COALESCE(u.traffic_source, 'unknown') = ?
            AND fe.created_at >= date('now', ?)
        """, (blogger_key, f'-{days} days'))
        
        row = await cursor.fetchone()
        
        cursor = await db.execute("""
            SELECT COUNT(*) as approved FROM applications
            WHERE traffic_source = ? AND is_approved = 1 AND created_at >= date('now', ?)
        """, (blogger_key, f'-{days} days'))
        approval_row = await cursor.fetchone()
    
    row = dict(row) if row else {}
    users = row.get('users', 0) or 0
    views = row.get('views', 0) or 0
    apps = row.get('applications', 0) or 0
    approved = dict(approval_row)['approved'] if approval_row else 0
    
    return {
        'users': users,
        'views': views,
        'bank_selections': row.get('bank_selects', 0) or 0,
        'product_selections': row.get('product_selects', 0) or 0,
        'applications': apps,
        'approvals': approved,
        'view_to_app_rate': round((apps / views * 100), 2) if views > 0 else 0,
        'app_to_approval_rate': round((approved / apps * 100), 2) if apps > 0 else 0,
        'period_days': days
    }
