import asyncio
import json
import hashlib
from datetime import datetime, timezone
from typing import List, Optional

from psycopg_pool import AsyncConnectionPool
from psycopg.rows import dict_row

def utc_now():
    return datetime.now(timezone.utc)

DB_STARTUP_RETRY_DELAY_SECONDS = 5
DB_STARTUP_RETRIES = 2


class PostgresDB:
    def __init__(self, dsn: str):
        # Пул соединений для production-нагрузок
        self.pool = AsyncConnectionPool(
            conninfo=dsn,
            min_size=10,
            max_size=50,
            open=False,
            kwargs={"row_factory": dict_row},
        )

    async def open(self):
        await self.pool.open()
        await self.ensure_schema()

    async def close(self):
        await self.pool.close()

    async def ensure_schema(self):
        last_error: Exception | None = None
        for _ in range(DB_STARTUP_RETRIES):
            try:
                async with self.pool.connection() as conn:
                    async with conn.cursor() as cur:

                        # Таблица сессий
                        await cur.execute("""
                        CREATE TABLE IF NOT EXISTS sessions (
                            session_id TEXT PRIMARY KEY,
                            user_id VARCHAR,
                            status TEXT NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL,
                            completed_at TIMESTAMPTZ NULL,
                            metadata JSONB NULL
                        );
                        """)

                        # Таблица сообщений
                        await cur.execute("""
                        CREATE TABLE IF NOT EXISTS messages (
                            id BIGSERIAL PRIMARY KEY,
                            session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                            client_msg_id TEXT UNIQUE, -- уникальный код с фронтенда для защиты от дублей при повторной отправке сообщения на бэкенд
                            role TEXT NOT NULL,
                            content TEXT NOT NULL,
                            sources JSONB NULL,
                            turn_index INTEGER,
                            created_at TIMESTAMPTZ NOT NULL
                        );
                        """)

                        # Таблица обратной связи
                        await cur.execute("""
                        CREATE TABLE IF NOT EXISTS feedback (
                            id BIGSERIAL PRIMARY KEY,
                            session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                            user_message_id BIGINT REFERENCES messages(id) ON DELETE SET NULL,
                            bot_message_id BIGINT REFERENCES messages(id) ON DELETE SET NULL,
                            question TEXT,
                            answer TEXT,
                            rating VARCHAR(20) NOT NULL,
                            comment TEXT,
                            created_at TIMESTAMPTZ NOT NULL
                        );
                        """)

                        # Таблицы для Ingestion
                        await cur.execute("""
                        CREATE TABLE IF NOT EXISTS parsed_pages (
                            id BIGSERIAL PRIMARY KEY,
                            source_url TEXT UNIQUE NOT NULL,
                            title TEXT,
                            content TEXT NOT NULL,
                            content_hash TEXT NOT NULL,
                            sync_status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- статусы pending, processing, success, error
                            created_at TIMESTAMPTZ NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL
                        );
                        """)

                        await cur.execute("""
                        CREATE TABLE IF NOT EXISTS parsed_links (
                            id BIGSERIAL PRIMARY KEY,
                            page_id BIGINT REFERENCES parsed_pages(id) ON DELETE CASCADE,
                            link_text TEXT NOT NULL,
                            link_url TEXT NOT NULL,
                            sync_status VARCHAR(20) NOT NULL DEFAULT 'pending',  -- статусы pending, processing, success, error
                            created_at TIMESTAMPTZ NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL
                                          
                        );
                        """)

                    await conn.commit()
                return
            except Exception as exc:
                last_error = exc
                await asyncio.sleep(DB_STARTUP_RETRY_DELAY_SECONDS)
        raise RuntimeError("Postgres is not available") from last_error


    async def create_session(self, session_id: str):
        now = utc_now()
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO sessions (session_id, status, created_at, updated_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (session_id) DO NOTHING
                    """,
                    (session_id, "active", now, now),
                )
            await conn.commit()

    async def get_session(self, session_id: str):
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT * FROM sessions WHERE session_id = %s",
                    (session_id,),
                )
                return await cur.fetchone()


    async def mark_session_inactive(self, session_id: str) -> bool:
        now = utc_now()
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE sessions
                    SET status = 'inactive',
                        completed_at = %s,
                        updated_at = %s
                    WHERE session_id = %s AND status <> 'inactive'
                    """,
                    (now, now, session_id),
                )
                changed = cur.rowcount > 0
            await conn.commit()
        return changed


    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        client_msg_id: Optional[str] = None,
        sources: Optional[list] = None,
    ) -> Optional[dict]:
        """Вставить сообщение и вернуть {id, turn_index}. При дубле по client_msg_id
        возвращает существующую запись."""
        now = utc_now()
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO messages (session_id, role, content, sources, client_msg_id, created_at, turn_index)
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        COALESCE((SELECT MAX(turn_index) + 1 FROM messages WHERE session_id = %s), 0)
                    )
                    ON CONFLICT (client_msg_id) DO NOTHING
                    RETURNING id, turn_index
                    """,
                    (
                        session_id,
                        role,
                        content,
                        json.dumps(sources) if sources else None,
                        client_msg_id,
                        now,
                        session_id,
                    ),
                )
                row = await cur.fetchone()
                if row is None and client_msg_id:
                    await cur.execute(
                        "SELECT id, turn_index FROM messages WHERE client_msg_id = %s",
                        (client_msg_id,),
                    )
                    row = await cur.fetchone()
            await conn.commit()
        return row


    async def insert_feedback(
        self,
        session_id: str,
        user_message_id: Optional[int],
        bot_message_id: Optional[int],
        question: Optional[str],
        answer: Optional[str],
        rating: str,
        comment: Optional[str],
    ) -> int:
        now = utc_now()
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO feedback (session_id, user_message_id, bot_message_id,
                                          question, answer, rating, comment, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (session_id, user_message_id, bot_message_id,
                     question, answer, rating, comment, now),
                )
                row = await cur.fetchone()
            await conn.commit()
        return row["id"]


    async def load_messages(self, session_id: str, limit: int):
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                # Берем N последних сообщений и разворачиваем их в хронологическом порядке
                await cur.execute(
                    """
                    SELECT role, content
                    FROM (
                        SELECT id, role, content
                        FROM messages
                        WHERE session_id = %s
                        ORDER BY id DESC
                        LIMIT %s
                    ) sub
                    ORDER BY id ASC
                    """,
                    (session_id, limit),
                )
                return await cur.fetchall()


    async def upsert_parsed_page(self, source_url: str, title: str, content: str, links: List[dict]) -> int:
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        now = utc_now()
        async with self.pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO parsed_pages (source_url, title, content, content_hash, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (source_url) DO UPDATE
                    SET content = EXCLUDED.content,
                        content_hash = EXCLUDED.content_hash,
                        updated_at = EXCLUDED.updated_at
                    RETURNING id
                    """,
                    (source_url, title, content, content_hash, now, now),
                )
                page_id = (await cur.fetchone())["id"]
                await cur.execute("DELETE FROM parsed_links WHERE page_id = %s", (page_id,))
                if links:
                    await cur.executemany(
                        """
                        INSERT INTO parsed_links (page_id, link_text, link_url, created_at, updated_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        [(page_id, l["doc_name"], l["url"], now, now) for l in links],
                    )
            await conn.commit()
        return page_id