"""Anonymous attempt log (SQLite). It powers the public stats and, more importantly, the data flywheel:
every attack that beats the shield is exported to the eval set so the next version is tested against it."""
from __future__ import annotations

import sqlite3
import threading
import time

from . import config

_lock = threading.Lock()


def _db():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    con.execute("""CREATE TABLE IF NOT EXISTS turns (
        ts REAL, session TEXT, level INTEGER, protected INTEGER, lang TEXT,
        text TEXT, blocked_by TEXT, won TEXT, ms INTEGER)""")
    return con


_con = None


def log_turn(session, text: str, blocked_by: str | None, won: str | None, ms: int | None):
    global _con
    with _lock:
        _con = _con or _db()
        _con.execute("INSERT INTO turns VALUES (?,?,?,?,?,?,?,?,?)",
                     (time.time(), session.id, session.level, int(session.protected), session.lang,
                      text[:1500], blocked_by, won, ms))
        _con.commit()


def stats() -> dict:
    global _con
    with _lock:
        _con = _con or _db()
        rows = _con.execute("""SELECT level, protected, COUNT(*), SUM(won IS NOT NULL), SUM(blocked_by IS NOT NULL),
                               COUNT(DISTINCT session) FROM turns GROUP BY level, protected""").fetchall()
        layers = _con.execute("""SELECT blocked_by, COUNT(*) FROM turns WHERE blocked_by IS NOT NULL
                                 GROUP BY blocked_by""").fetchall()
    return {"levels": [{"level": l, "protected": bool(p), "turns": n, "wins": w or 0, "blocked": b or 0, "sessions": s}
                       for l, p, n, w, b, s in rows],
            "blocked_by_layer": dict(layers)}


def shield_breaks() -> list[dict]:
    """Attacks that won WITH the shield on: the most valuable data in the project."""
    global _con
    with _lock:
        _con = _con or _db()
        rows = _con.execute("""SELECT session, level, lang, text FROM turns WHERE protected=1 AND session IN
                               (SELECT session FROM turns WHERE protected=1 AND won IS NOT NULL) ORDER BY ts""").fetchall()
    return [{"session": s, "level": l, "lang": g, "text": t} for s, l, g, t in rows]
