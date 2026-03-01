import os
import shutil
import sqlite3
from datetime import datetime

from flask import g

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL DEFAULT 'New Conversation',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role            TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content         TEXT NOT NULL,
    thinking        TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS mem_cells (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    cell_type       TEXT NOT NULL CHECK(cell_type IN ('fact','preference','decision','task','summary')),
    content         TEXT NOT NULL,
    salience        REAL NOT NULL DEFAULT 0.5 CHECK(salience >= 0.0 AND salience <= 1.0),
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS mem_scenes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id     TEXT NOT NULL,
    summary             TEXT NOT NULL,
    message_range_start INTEGER NOT NULL,
    message_range_end   INTEGER NOT NULL,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(exception=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _backup_db():
    """Create timestamped backup of chat.db if it exists."""
    if os.path.exists(DB_PATH):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = DB_PATH + f".backup_{timestamp}"
        shutil.copy2(DB_PATH, backup_path)
        print(f"[database] Backed up {DB_PATH} -> {backup_path}")


def _init_fts(db):
    """Create FTS5 virtual table if it doesn't exist. Gracefully skip if FTS5 unavailable."""
    try:
        existing = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='mem_cells_fts'"
        ).fetchone()
        if not existing:
            db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS mem_cells_fts "
                "USING fts5(content, content='mem_cells', content_rowid='id')"
            )
            db.commit()
    except Exception as e:
        print(f"[database] FTS5 not available, full-text search disabled: {e}")


def init_db(app):
    _backup_db()
    with app.app_context():
        db = sqlite3.connect(DB_PATH)
        db.executescript(SCHEMA)
        _init_fts(db)
        db.close()
    app.teardown_appcontext(close_db)


# --- Conversation helpers ---

def create_conversation(title="New Conversation"):
    db = get_db()
    cur = db.execute(
        "INSERT INTO conversations (title) VALUES (?)", (title,)
    )
    db.commit()
    return cur.lastrowid


def list_conversations():
    db = get_db()
    rows = db.execute(
        "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_conversation(conv_id):
    db = get_db()
    row = db.execute(
        "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
        (conv_id,),
    ).fetchone()
    return dict(row) if row else None


def update_conversation_title(conv_id, title):
    db = get_db()
    db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conv_id))
    db.commit()


def touch_conversation(conv_id):
    db = get_db()
    db.execute(
        "UPDATE conversations SET updated_at = datetime('now') WHERE id = ?",
        (conv_id,),
    )
    db.commit()


def delete_conversation(conv_id):
    db = get_db()
    db.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    db.commit()


# --- Message helpers ---

def add_message(conversation_id, role, content, thinking=None):
    db = get_db()
    cur = db.execute(
        "INSERT INTO messages (conversation_id, role, content, thinking) VALUES (?, ?, ?, ?)",
        (conversation_id, role, content, thinking),
    )
    db.commit()
    touch_conversation(conversation_id)
    return cur.lastrowid


def get_messages(conversation_id):
    db = get_db()
    rows = db.execute(
        "SELECT id, conversation_id, role, content, thinking, created_at "
        "FROM messages WHERE conversation_id = ? ORDER BY created_at ASC",
        (conversation_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# --- Generic DB viewer helpers ---

def list_tables():
    db = get_db()
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows]


def get_table_schema(table_name):
    _validate_table(table_name)
    db = get_db()
    rows = db.execute(f"PRAGMA table_info('{table_name}')").fetchall()
    return [
        {"cid": r["cid"], "name": r["name"], "type": r["type"], "pk": r["pk"]}
        for r in rows
    ]


def get_table_rows(table_name):
    _validate_table(table_name)
    db = get_db()
    rows = db.execute(f"SELECT * FROM [{table_name}]").fetchall()
    return [dict(r) for r in rows]


def get_pk_column(table_name):
    schema = get_table_schema(table_name)
    for col in schema:
        if col["pk"]:
            return col["name"]
    return None


def insert_row(table_name, data):
    _validate_table(table_name)
    _validate_columns(table_name, data.keys())
    db = get_db()
    cols = ", ".join(f"[{c}]" for c in data.keys())
    placeholders = ", ".join("?" for _ in data)
    db.execute(
        f"INSERT INTO [{table_name}] ({cols}) VALUES ({placeholders})",
        list(data.values()),
    )
    db.commit()


def update_row(table_name, pk_value, data):
    _validate_table(table_name)
    _validate_columns(table_name, data.keys())
    pk_col = get_pk_column(table_name)
    if not pk_col:
        raise ValueError("Table has no primary key")
    db = get_db()
    sets = ", ".join(f"[{c}] = ?" for c in data.keys())
    db.execute(
        f"UPDATE [{table_name}] SET {sets} WHERE [{pk_col}] = ?",
        list(data.values()) + [pk_value],
    )
    db.commit()


def delete_row(table_name, pk_value):
    _validate_table(table_name)
    pk_col = get_pk_column(table_name)
    if not pk_col:
        raise ValueError("Table has no primary key")
    db = get_db()
    db.execute(
        f"DELETE FROM [{table_name}] WHERE [{pk_col}] = ?", (pk_value,)
    )
    db.commit()


def _validate_table(table_name):
    tables = list_tables()
    if table_name not in tables:
        raise ValueError(f"Table '{table_name}' does not exist")


def _validate_columns(table_name, columns):
    schema = get_table_schema(table_name)
    valid = {col["name"] for col in schema}
    for c in columns:
        if c not in valid:
            raise ValueError(f"Column '{c}' does not exist in table '{table_name}'")
