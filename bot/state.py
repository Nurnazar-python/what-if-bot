"""Conversation state for the AI-driven video creation flow (Supabase)."""
import os
import logging
from typing import Optional, Dict, Any

import psycopg2
from contextlib import contextmanager

logger = logging.getLogger(__name__)


@contextmanager
def get_conn():
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        yield None
        return
    conn = psycopg2.connect(db_url)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_states():
    with get_conn() as conn:
        if conn is None:
            return
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS conversation_state (
                    chat_id BIGINT PRIMARY KEY,
                    stage TEXT DEFAULT 'idle',
                    topic TEXT,
                    slug TEXT,
                    title TEXT,
                    video_format TEXT,
                    updated_at TIMESTAMPTZ DEFAULT NOW()
                );
            """)
    logger.info("conversation_state table ready")


def get_state(chat_id: int) -> Dict[str, Any]:
    with get_conn() as conn:
        if conn is None:
            return {"stage": "idle"}
        with conn.cursor() as cur:
            cur.execute("SELECT stage, topic, slug, title, video_format FROM conversation_state WHERE chat_id = %s", (chat_id,))
            row = cur.fetchone()
    if not row:
        return {"stage": "idle"}
    return {"stage": row[0], "topic": row[1], "slug": row[2], "title": row[3], "video_format": row[4]}


def set_state(chat_id: int, **fields):
    with get_conn() as conn:
        if conn is None:
            return
        current = get_state(chat_id)
        current.update(fields)
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO conversation_state (chat_id, stage, topic, slug, title, video_format, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (chat_id) DO UPDATE SET
                    stage = EXCLUDED.stage,
                    topic = EXCLUDED.topic,
                    slug = EXCLUDED.slug,
                    title = EXCLUDED.title,
                    video_format = EXCLUDED.video_format,
                    updated_at = NOW()
            """, (
                chat_id,
                current.get("stage", "idle"),
                current.get("topic"),
                current.get("slug"),
                current.get("title"),
                current.get("video_format"),
            ))


def reset_state(chat_id: int):
    set_state(chat_id, stage="idle", topic=None, slug=None, title=None, video_format=None)
