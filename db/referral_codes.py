import secrets
import string
from datetime import datetime, timedelta
from db.base import get_db_connection


async def generate_safe_ref_code(blogger_key: str, bank_key: str, max_uses: int = None, expires_days: int = None) -> str:
    chars = string.ascii_letters + string.digits
    code = ''.join(secrets.choice(chars) for _ in range(8))
    
    expires_at = None
    if expires_days:
        expires_at = (datetime.utcnow() + timedelta(days=expires_days)).isoformat()
    
    async with get_db_connection() as db:
        await db.execute("""
            INSERT INTO ref_codes (code, blogger_key, bank_key, is_active, expires_at, max_uses)
            VALUES (?, ?, ?, 1, ?, ?)
        """, (code, blogger_key, bank_key, expires_at, max_uses))
        await db.commit()
    
    return code


async def resolve_ref_code(code: str) -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT code, blogger_key, bank_key, partner_code, is_active, expires_at, max_uses, use_count
            FROM ref_codes
            WHERE code = ?
        """, (code,))
        row = await cursor.fetchone()
        
        if not row:
            return {}
        
        row = dict(row)
        
        if not row['is_active']:
            return {}
        
        if row['expires_at']:
            expires = datetime.fromisoformat(row['expires_at'])
            if datetime.utcnow() > expires:
                return {}
        
        if row['max_uses'] is not None and row['use_count'] >= row['max_uses']:
            return {}
        
        await db.execute("""
            UPDATE ref_codes SET use_count = use_count + 1 WHERE code = ?
        """, (code,))
        await db.commit()
        
        remaining = None
        if row['max_uses'] is not None:
            remaining = row['max_uses'] - (row['use_count'] + 1)
        
        return {
            'blogger_key': row['blogger_key'],
            'bank_key': row['bank_key'],
            'partner_code': row['partner_code'],
            'is_active': bool(row['is_active']),
            'remaining_uses': remaining
        }


async def deactivate_ref_code(code: str) -> bool:
    async with get_db_connection() as db:
        await db.execute("UPDATE ref_codes SET is_active = 0 WHERE code = ?", (code,))
        await db.commit()
        return True


async def get_ref_code_stats(code: str) -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT 
                code, 
                blogger_key, 
                bank_key,
                is_active,
                created_at,
                expires_at,
                max_uses,
                use_count
            FROM ref_codes
            WHERE code = ?
        """, (code,))
        row = await cursor.fetchone()
        
        if not row:
            return {}
        
        return dict(row)


async def list_codes_for_blogger(blogger_key: str, active_only: bool = True) -> list:
    query = "SELECT * FROM ref_codes WHERE blogger_key = ?"
    params = [blogger_key]
    
    if active_only:
        query += " AND is_active = 1"
    
    query += " ORDER BY created_at DESC"
    
    async with get_db_connection() as db:
        cursor = await db.execute(query, params)
        rows = await cursor.fetchall()
    
    return [dict(r) for r in rows]


async def create_partnership(blogger_key: str, bank_key: str, partner_code: str = None) -> dict:
    async with get_db_connection() as db:
        await db.execute("""
            INSERT OR REPLACE INTO blogger_bank_relationships 
            (blogger_key, bank_key, partner_code, is_active, agreement_date)
            VALUES (?, ?, ?, 1, DATE('now'))
        """, (blogger_key, bank_key, partner_code))
        await db.commit()
    
    return {
        'blogger_key': blogger_key,
        'bank_key': bank_key,
        'partner_code': partner_code,
        'is_active': True
    }


async def get_partnership(blogger_key: str, bank_key: str) -> dict:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT * FROM blogger_bank_relationships
            WHERE blogger_key = ? AND bank_key = ?
        """, (blogger_key, bank_key))
        row = await cursor.fetchone()
    
    return dict(row) if row else {}


async def list_partnerships_for_blogger(blogger_key: str) -> list:
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT * FROM blogger_bank_relationships
            WHERE blogger_key = ? AND is_active = 1
            ORDER BY created_at DESC
        """, (blogger_key,))
        rows = await cursor.fetchall()
    
    return [dict(r) for r in rows]


async def deactivate_partnership(blogger_key: str, bank_key: str) -> bool:
    async with get_db_connection() as db:
        await db.execute("""
            UPDATE blogger_bank_relationships 
            SET is_active = 0 
            WHERE blogger_key = ? AND bank_key = ?
        """, (blogger_key, bank_key))
        await db.commit()
    
    return True
