from typing import List, Optional, Dict
from .base import get_db_connection


async def get_all_sources() -> List[Dict]:
    async with get_db_connection() as db:
        cur = await db.execute("SELECT source_key, label, intro, created_at FROM traffic_sources ORDER BY created_at DESC")
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def get_source(key: str) -> Optional[Dict]:
    async with get_db_connection() as db:
        cur = await db.execute("SELECT source_key, label, intro FROM traffic_sources WHERE source_key = ?", (key,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def add_source(key: str, label: str, intro: str = None):
    async with get_db_connection() as db:
        await db.execute(
            "INSERT INTO traffic_sources (source_key, label, intro) VALUES (?, ?, ?)",
            (key, label, intro)
        )
        await db.commit()


async def update_source(key: str, label: str = None, intro: str = None):
    async with get_db_connection() as db:
        cur = await db.execute("SELECT source_key FROM traffic_sources WHERE source_key = ?", (key,))
        if not await cur.fetchone():
            raise KeyError("Source not found")
        if label is not None:
            await db.execute("UPDATE traffic_sources SET label = ? WHERE source_key = ?", (label, key))
        if intro is not None:
            await db.execute("UPDATE traffic_sources SET intro = ? WHERE source_key = ?", (intro, key))
        await db.commit()


async def delete_source(key: str):
    async with get_db_connection() as db:
        await db.execute("DELETE FROM traffic_sources WHERE source_key = ?", (key,))
        await db.commit()


async def get_blogger_banks(blogger_key: str) -> List[Dict]:
    """Get all banks associated with a blogger."""
    async with get_db_connection() as db:
        cur = await db.execute("""
            SELECT b.bank_key, b.bank_name, b.bank_title, bbr.partner_code, bbr.is_active
            FROM blogger_bank_relationships bbr
            JOIN banks b ON bbr.bank_key = b.bank_key
            WHERE bbr.blogger_key = ? AND bbr.is_active = 1
            ORDER BY b.bank_title
        """, (blogger_key,))
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def add_blogger_bank_relationship(blogger_key: str, bank_key: str, partner_code: str = None):
    """Associate a blogger with a bank."""
    async with get_db_connection() as db:
        await db.execute("""
            INSERT OR IGNORE INTO blogger_bank_relationships (blogger_key, bank_key, partner_code, is_active)
            VALUES (?, ?, ?, 1)
        """, (blogger_key, bank_key, partner_code))
        await db.commit()


async def remove_blogger_bank_relationship(blogger_key: str, bank_key: str):
    """Remove or deactivate association between blogger and bank."""
    async with get_db_connection() as db:
        await db.execute("""
            UPDATE blogger_bank_relationships
            SET is_active = 0
            WHERE blogger_key = ? AND bank_key = ?
        """, (blogger_key, bank_key))
        await db.commit()


async def get_all_blogger_associations() -> List[Dict]:
    """Get all blogger-bank associations."""
    async with get_db_connection() as db:
        cur = await db.execute("""
            SELECT bbr.blogger_key, b.bank_key, b.bank_title, bbr.partner_code, bbr.is_active
            FROM blogger_bank_relationships bbr
            JOIN banks b ON bbr.bank_key = b.bank_key
            ORDER BY bbr.blogger_key, b.bank_title
        """)
        rows = await cur.fetchall()
        return [dict(r) for r in rows]
