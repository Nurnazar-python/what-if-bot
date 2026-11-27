"""Supabase PostgreSQL memory - zero Railway credits, no GitHub pushes."""
import os
import json
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

import psycopg2
from psycopg2.pool import SimpleConnectionPool

logger = logging.getLogger(__name__)

_pool: Optional[SimpleConnectionPool] = None
_db_enabled: bool = False


def _check_db() -> bool:
    """Check if Supabase DATABASE_URL is configured."""
    global _db_enabled
    if _db_enabled:
        return True
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        return False
    _db_enabled = True
    return True


def get_pool() -> Optional[SimpleConnectionPool]:
    """Get or create Supabase connection pool."""
    global _pool
    if not _check_db():
        return None
    if _pool is None:
        db_url = os.getenv("DATABASE_URL")
        _pool = SimpleConnectionPool(1, 5, db_url)
        logger.info("Supabase connection pool created")
    return _pool


@contextmanager
def get_conn():
    pool = get_pool()
    if pool is None:
        yield None
        return
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def init_db() -> None:
    """Initialize Supabase tables."""
    if not _check_db():
        logger.info("DATABASE_URL not set - running without external memory")
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata JSONB DEFAULT '{}',
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_chat_id 
                ON conversations(chat_id);
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS video_tasks (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    slug TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    title TEXT,
                    status TEXT DEFAULT 'pending',
                    workflow_run_id BIGINT,
                    github_run_url TEXT,
                    error TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    updated_at TIMESTAMPTZ DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_video_tasks_chat_id 
                ON video_tasks(chat_id);
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    category TEXT DEFAULT 'fact',
                    confidence REAL DEFAULT 1.0,
                    source TEXT DEFAULT 'conversation',
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    updated_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(chat_id, key)
                );
                CREATE INDEX IF NOT EXISTS idx_memories_chat_id 
                ON memories(chat_id);
                CREATE INDEX IF NOT EXISTS idx_memories_category 
                ON memories(category);
            """)
        conn.commit()
    logger.info("Supabase tables initialized")


# ============ MEMORY FUNCTIONS ============

def save_memory(chat_id: int, key: str, value: str, category: str = "fact", confidence: float = 1.0, source: str = "conversation") -> None:
    if not _check_db():
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO memories (chat_id, key, value, category, confidence, source)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (chat_id, key) DO UPDATE SET
                    value = EXCLUDED.value,
                    category = EXCLUDED.category,
                    confidence = EXCLUDED.confidence,
                    source = EXCLUDED.source,
                    updated_at = NOW()
            """, (chat_id, key, value, category, confidence, source))
        conn.commit()


def get_memories(chat_id: int, category: str = None, limit: int = 50) -> List[Dict[str, Any]]:
    if not _check_db():
        return []
    with get_conn() as conn:
        with conn.cursor() as cur:
            if category:
                cur.execute(
                    """SELECT key, value, category, confidence, source, created_at, updated_at
                       FROM memories WHERE chat_id = %s AND category = %s
                       ORDER BY confidence DESC, updated_at DESC LIMIT %s""",
                    (chat_id, category, limit)
                )
            else:
                cur.execute(
                    """SELECT key, value, category, confidence, source, created_at, updated_at
                       FROM memories WHERE chat_id = %s
                       ORDER BY confidence DESC, updated_at DESC LIMIT %s""",
                    (chat_id, limit)
                )
            rows = cur.fetchall()
    return [
        {"key": r[0], "value": r[1], "category": r[2], "confidence": r[3], "source": r[4], "created_at": r[5], "updated_at": r[5]}
        for r in rows
    ]


def get_memory(chat_id: int, key: str) -> Optional[Dict[str, Any]]:
    if not _check_db():
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT key, value, category, confidence, source, created_at, updated_at
                   FROM memories WHERE chat_id = %s AND key = %s""",
                (chat_id, key)
            )
            row = cur.fetchone()
    if not row:
        return None
    return {"key": row[0], "value": row[1], "category": row[2], "confidence": row[3], "source": row[4], "created_at": row[5], "updated_at": row[5]}


def build_memory_context(chat_id: int, max_chars: int = 2000) -> str:
    memories = get_memories(chat_id, limit=30)
    if not memories:
        return ""
    lines = ["[Long-term memories about this user]"]
    for m in memories:
        lines.append(f"- {m['key']}: {m['value']} ({m['category']}, confidence: {m['confidence']:.1f})")
    context = "\n".join(lines)
    if len(context) > max_chars:
        context = context[:max_chars] + "... [truncated]"
    return context


# ============ EXISTING FUNCTIONS ============

def add_message(chat_id: int, role: str, content: str, metadata: Dict = None) -> None:
    if not _check_db():
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO conversations (chat_id, role, content, metadata) VALUES (%s, %s, %s, %s)",
                (chat_id, role, content, json.dumps(metadata or {}))
            )
        conn.commit()


def get_history(chat_id: int, limit: int = 20) -> List[Dict[str, Any]]:
    if not _check_db():
        return []
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT role, content, metadata, created_at 
                   FROM conversations WHERE chat_id = %s ORDER BY created_at DESC LIMIT %s""",
                (chat_id, limit)
            )
            rows = cur.fetchall()
    return [{"role": r[0], "content": r[1], "metadata": r[2], "created_at": r[3]} for r in reversed(rows)]


def create_video_task(chat_id: int, slug: str, topic: str, title: str = None) -> Optional[int]:
    if not _check_db():
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO video_tasks (chat_id, slug, topic, title) VALUES (%s, %s, %s, %s) RETURNING id""",
                (chat_id, slug, topic, title)
            )
            task_id = cur.fetchone()[0]
        conn.commit()
    return task_id


def get_latest_task(chat_id: int) -> Optional[Dict]:
    if not _check_db():
        return None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, chat_id, slug, topic, title, status, workflow_run_id, github_run_url, error, created_at, updated_at
                   FROM video_tasks WHERE chat_id = %s ORDER BY created_at DESC LIMIT 1""",
                (chat_id,)
            )
            row = cur.fetchone()
    if not row:
        return None
    return {"id": row[0], "chat_id": row[1], "slug": row[2], "topic": row[3], "title": row[4], "status": row[5], "workflow_run_id": row[6], "github_run_url": row[7], "error": row[8], "created_at": row[9], "updated_at": row[10]}

# Need imports at top
import os
import json
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from contextlib import contextmanager
import psycopg2
from psycopg2.pool import SimpleConnectionPool