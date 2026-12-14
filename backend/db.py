"""SQLite for Pigeon Brothers Studio: watchlist, watched films, swapped titles."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).parent / "studio.db"
EXCLUDING = ("watched", "dislike", "swap")  # never recommend these again


def _run(sql: str, params: tuple = (), fetch: bool = False):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        cur = conn.execute(sql, params)
        rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows


def init() -> None:
    _run(
        """CREATE TABLE IF NOT EXISTS interactions (
            title_id TEXT NOT NULL, title TEXT NOT NULL, action TEXT NOT NULL,
            ts REAL NOT NULL, payload TEXT, UNIQUE (title_id, action))"""
    )
    cols = [r[1] for r in _run("PRAGMA table_info(interactions)", fetch=True)]
    if "payload" not in cols:  # database created by an older version
        _run("ALTER TABLE interactions ADD COLUMN payload TEXT")


def add(title_id: str, title: str, action: str, payload: dict | None = None) -> None:
    _run(
        "INSERT OR REPLACE INTO interactions (title_id, title, action, ts, payload) VALUES (?, ?, ?, ?, ?)",
        (title_id, title, action, time.time(), json.dumps(payload) if payload else None),
    )


def remove(title_id: str, action: str) -> None:
    _run("DELETE FROM interactions WHERE title_id = ? AND action = ?", (title_id, action))


def excluded_ids() -> set[str]:
    marks = ",".join("?" * len(EXCLUDING))
    rows = _run(f"SELECT title_id FROM interactions WHERE action IN ({marks})", EXCLUDING, fetch=True)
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
        "SELECT title_id, title, payload FROM interactions WHERE action = ? ORDER BY ts DESC",
        (action,), fetch=True,
    )
    return [{"id": r[0], "title": r[1], "payload": json.loads(r[2]) if r[2] else None} for r in rows]
