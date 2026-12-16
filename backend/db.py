"""SQLite for Pigeon Brothers Studio: watchlist, watched films,
swapped titles and chat history."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).parent / "studio.db"

EXCLUDING = ("watched", "dislike", "swap")


def _run(sql: str, params: tuple = (), fetch: bool = False):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.execute(sql, params)
        rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows


# ---- Database initialization ----

def init() -> None:
    _run(
        """CREATE TABLE IF NOT EXISTS interactions (
            title_id TEXT NOT NULL,
            title TEXT NOT NULL,
            action TEXT NOT NULL,
            ts REAL NOT NULL,
            payload TEXT,
            UNIQUE (title_id, action)
        )"""
    )

    cols = [
        r[1] for r in
        _run("PRAGMA table_info(interactions)", fetch=True)
    ]

    if "payload" not in cols:
        _run(
            "ALTER TABLE interactions ADD COLUMN payload TEXT"
        )

    # Chat history table
    _run(
        """CREATE TABLE IF NOT EXISTS chat_sessions (
            id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            payload TEXT NOT NULL,
            title_manual INTEGER NOT NULL DEFAULT 0
        )"""
    )

    _run(
        """CREATE INDEX IF NOT EXISTS idx_chat_updated
           ON chat_sessions(updated_at DESC)"""
    )

    # Migration for existing databases
    chat_cols = [
        r[1] for r in
        _run("PRAGMA table_info(chat_sessions)", fetch=True)
    ]

    if "title_manual" not in chat_cols:
        _run(
            """ALTER TABLE chat_sessions
               ADD COLUMN title_manual INTEGER NOT NULL DEFAULT 0"""
        )

        # Preserve existing non-default chat titles
        _run(
            """UPDATE chat_sessions
               SET title_manual = 1
               WHERE title NOT IN ('New chat', 'Yeni sohbet')"""
        )


# ---- Film interactions ----

def add(
    title_id: str,
    title: str,
    action: str,
    payload: dict | None = None
) -> None:
    _run(
        """
        INSERT OR REPLACE INTO interactions
            (title_id, title, action, ts, payload)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            title_id,
            title,
            action,
            time.time(),
            json.dumps(payload) if payload else None,
        ),
    )


def remove(title_id: str, action: str) -> None:
    _run(
        """
        DELETE FROM interactions
        WHERE title_id = ? AND action = ?
        """,
        (title_id, action),
    )


def excluded_ids() -> set[str]:
    marks = ",".join("?" * len(EXCLUDING))

    rows = _run(
        f"""
        SELECT title_id
        FROM interactions
        WHERE action IN ({marks})
        """,
        EXCLUDING,
        fetch=True,
    )

    return {r[0] for r in rows}


def excluded_movies() -> list[dict]:
    """Return excluded IDs with saved card metadata for cross-ID matching."""
    marks = ",".join("?" * len(EXCLUDING))
    rows = _run(
        f"SELECT title_id, title, payload FROM interactions WHERE action IN ({marks})",
        EXCLUDING,
        fetch=True,
    )
    excluded = []
    for title_id, title, payload in rows:
        try:
            card = json.loads(payload) if payload else {}
        except (TypeError, ValueError):
            card = {}
        if not isinstance(card, dict):
            card = {}
        excluded.append({**card, "id": title_id, "title": title})
    return excluded


def items(action: str) -> list[dict]:
    rows = _run(
        """
        SELECT title_id, title, payload
        FROM interactions
        WHERE action = ?
        ORDER BY ts DESC
        """,
        (action,),
        fetch=True,
    )

    return [
        {
            "id": r[0],
            "title": r[1],
            "payload": json.loads(r[2]) if r[2] else None,
        }
        for r in rows
    ]


# ---- Chat history ----

def save_chat(
    chat_id: str,
    title: str,
    payload: dict
) -> None:
    now = time.time()

    _run(
        """
        INSERT INTO chat_sessions
            (
                id,
                title,
                created_at,
                updated_at,
                payload,
                title_manual
            )
        VALUES (?, ?, ?, ?, ?, 0)

        ON CONFLICT(id) DO UPDATE SET

            title = CASE
                WHEN chat_sessions.title_manual = 0
                AND chat_sessions.title IN (
                    'New chat',
                    'Yeni sohbet'
                )
                AND excluded.title NOT IN (
                    'New chat',
                    'Yeni sohbet'
                )
                THEN excluded.title
                ELSE chat_sessions.title
            END,

            updated_at = excluded.updated_at,
            payload = excluded.payload
        """,
        (
            chat_id,
            title,
            now,
            now,
            json.dumps(payload, ensure_ascii=False),
        ),
    )


def list_chats() -> list[dict]:
    rows = _run(
        """
        SELECT id, title, created_at, updated_at
        FROM chat_sessions
        ORDER BY updated_at DESC
        """,
        fetch=True,
    )

    return [
        {
            "id": r[0],
            "title": r[1],
            "created_at": r[2],
            "updated_at": r[3],
        }
        for r in rows
    ]


def get_chat(chat_id: str) -> dict | None:
    rows = _run(
        """
        SELECT id, title, created_at, updated_at, payload
        FROM chat_sessions
        WHERE id = ?
        """,
        (chat_id,),
        fetch=True,
    )

    if not rows:
        return None

    r = rows[0]

    return {
        "id": r[0],
        "title": r[1],
        "created_at": r[2],
        "updated_at": r[3],
        "payload": json.loads(r[4]),
    }


def rename_chat(chat_id: str, title: str) -> None:
    _run(
        """
        UPDATE chat_sessions
        SET title = ?,
            updated_at = ?,
            title_manual = 1
        WHERE id = ?
        """,
        (title, time.time(), chat_id),
    )


def delete_chat(chat_id: str) -> None:
    _run(
        """
        DELETE FROM chat_sessions
        WHERE id = ?
        """,
        (chat_id,),
    )