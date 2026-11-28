"""Persistencia en SQLite (biblioteca estándar, sin dependencias externas)."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import date

from . import engine

DB_PATH = os.environ.get("PULSO_DB", "pulso.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  name       TEXT NOT NULL,
  cut        TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS tasks (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  num          INTEGER NOT NULL,
  name         TEXT NOT NULL,
  start        TEXT NOT NULL,
  planned_days REAL NOT NULL DEFAULT 1,
  progress     REAL NOT NULL DEFAULT 0,
  spent        REAL NOT NULL DEFAULT 0,
  blocked_days REAL NOT NULL DEFAULT 0,
  scope_added  REAL NOT NULL DEFAULT 0,
  deps         TEXT NOT NULL DEFAULT '',
  added        INTEGER NOT NULL DEFAULT 0,
  note         TEXT NOT NULL DEFAULT '',
  UNIQUE (project_id, num)
);
-- Un único líder: la restricción id = 1 hace atómica la regla "solo un registro".
CREATE TABLE IF NOT EXISTS users (
  id         INTEGER PRIMARY KEY CHECK (id = 1),
  name       TEXT NOT NULL,
  email      TEXT NOT NULL UNIQUE,
  pw_hash    TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
"""

TASK_FIELDS = ("name", "start", "planned_days", "progress", "spent",
               "blocked_days", "scope_added", "deps", "added", "note")


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(path: str | None = None) -> None:
    with session(path) as c:
        c.executescript(SCHEMA)


@contextmanager
def session(path: str | None = None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def task_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["added"] = bool(d["added"])
    return d


def list_projects(c):
    return [dict(r) for r in c.execute("SELECT id, name, cut FROM projects ORDER BY id")]


def get_project(c, pid: int):
    r = c.execute("SELECT id, name, cut FROM projects WHERE id = ?", (pid,)).fetchone()
    if not r:
        return None
    p = dict(r)
    p["tasks"] = [task_dict(t) for t in c.execute(
        "SELECT * FROM tasks WHERE project_id = ? ORDER BY num", (pid,))]
    return p


def create_project(c, name: str, cut: str) -> int:
    return c.execute("INSERT INTO projects (name, cut) VALUES (?, ?)", (name, cut)).lastrowid


def update_project(c, pid: int, name: str, cut: str) -> None:
    c.execute("UPDATE projects SET name = ?, cut = ? WHERE id = ?", (name, cut, pid))


def delete_project(c, pid: int) -> bool:
    return c.execute("DELETE FROM projects WHERE id = ?", (pid,)).rowcount > 0


def add_task(c, pid: int, t: dict) -> int:
    num = c.execute("SELECT COALESCE(MAX(num), 0) + 1 FROM tasks WHERE project_id = ?", (pid,)).fetchone()[0]
    c.execute(
        "INSERT INTO tasks (project_id, num, name, start, planned_days, progress, spent, blocked_days,"
        " scope_added, deps, added, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, num, t["name"], t["start"], t["planned_days"], t["progress"], t["spent"],
         t["blocked_days"], t["scope_added"], t["deps"], int(t["added"]), t["note"]))
    return num


def get_task(c, task_id: int):
    r = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return task_dict(r) if r else None


def update_task(c, task_id: int, t: dict) -> None:
    c.execute(
        "UPDATE tasks SET name=?, start=?, planned_days=?, progress=?, spent=?, blocked_days=?,"
        " scope_added=?, deps=?, added=?, note=? WHERE id=?",
        (t["name"], t["start"], t["planned_days"], t["progress"], t["spent"], t["blocked_days"],
         t["scope_added"], t["deps"], int(t["added"]), t["note"], task_id))


def delete_task(c, task_id: int) -> bool:
    return c.execute("DELETE FROM tasks WHERE id = ?", (task_id,)).rowcount > 0


def seed_demo(c, pid: int, today: date | None = None) -> None:
    today = today or date.today()
    c.execute("DELETE FROM tasks WHERE project_id = ?", (pid,))
    c.execute("UPDATE projects SET cut = ? WHERE id = ?", (today.isoformat(), pid))
    for t in engine.demo_tasks(today):
        c.execute(
            "INSERT INTO tasks (project_id, num, name, start, planned_days, progress, spent, blocked_days,"
            " scope_added, deps, added, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, t["num"], t["name"], t["start"], t["planned_days"], t["progress"], t["spent"],
             t["blocked_days"], t["scope_added"], t["deps"], int(t["added"]), t["note"]))


# ---------- usuario líder y sesiones ----------
def user_count(c) -> int:
    return c.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_leader(c, name: str, email: str, pw_hash: str) -> int:
    """Lanza sqlite3.IntegrityError si ya hay un líder registrado."""
    c.execute("INSERT INTO users (id, name, email, pw_hash) VALUES (1, ?, ?, ?)", (name, email, pw_hash))
    return 1


def get_user_by_email(c, email: str):
    r = c.execute("SELECT * FROM users WHERE email = ?", (email.lower(),)).fetchone()
    return dict(r) if r else None


def set_password(c, pw_hash: str) -> bool:
    n = c.execute("UPDATE users SET pw_hash = ? WHERE id = 1", (pw_hash,)).rowcount
    c.execute("DELETE FROM sessions")  # cierra todas las sesiones abiertas
    return n > 0


def create_session(c, token_hash: str, user_id: int, expires_at: int) -> None:
    c.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)",
              (token_hash, user_id, expires_at))


def purge_sessions(c, now: int) -> None:
    c.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))


def session_user(c, token_hash: str, now: int):
    r = c.execute(
        "SELECT u.id, u.name, u.email FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, now)).fetchone()
    return dict(r) if r else None


def delete_session(c, token_hash: str) -> None:
    c.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
