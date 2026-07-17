"""Memory layer — curated, salience-scored knowledge cells.

Extracts atomic memory cells from conversations via Ollama, stores them in SQLite
with FTS5 indexing, and auto-consolidates low-salience cells into compressed scenes.

Zero Flask imports. Background functions open their own DB connections (thread-safe).
The recall function accepts a db_conn for use in the request thread.
"""

import json
import logging
import os
import re
import sqlite3

import requests

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat.db")

EXTRACTION_SYSTEM_PROMPT = (
    "Extract key memory items from this conversation turn.\n"
    "Return ONLY a JSON array, nothing else:\n"
    '[{"cell_type": "fact"|"preference"|"decision"|"task"|"summary", '
    '"content": "...", "salience": 0.0-1.0}]\n'
    "If nothing worth remembering, return: []"
)

OLLAMA_MODEL = "lfm2.5-thinking:latest"


def extract_memory_cells(conversation_id, user_msg, assistant_msg, ollama_url):
    """Extract memory cells from a conversation turn via Ollama and insert into DB.

    Runs in a background thread. Entire function wrapped in try/except —
    a crash here must never affect the main route.
    """
    try:
        prompt = f"User: {user_msg}\nAssistant: {assistant_msg}"
        resp = requests.post(
            f"{ollama_url}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "stream": False,
                "options": {"num_predict": 200},
            },
            timeout=60,
        )
        resp.raise_for_status()
        raw = resp.json().get("message", {}).get("content", "")

        # Strip <think> tags if model includes them
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

        # Extract JSON array from response
        start = raw.find("[")
        end = raw.rfind("]")
        if start == -1 or end == -1:
            logger.info("No JSON array in memory extraction response")
            return
        cells = json.loads(raw[start : end + 1])

        if not isinstance(cells, list) or not cells:
            return

        conv_id_str = str(conversation_id)
        db = sqlite3.connect(DB_PATH)
        try:
            for cell in cells:
                ct = cell.get("cell_type", "fact")
                content = cell.get("content", "")
                salience = max(0.0, min(1.0, float(cell.get("salience", 0.5))))
                if ct not in ("fact", "preference", "decision", "task", "summary"):
                    ct = "fact"
                if not content:
                    continue
                cur = db.execute(
                    "INSERT INTO mem_cells (conversation_id, cell_type, content, salience) "
                    "VALUES (?, ?, ?, ?)",
                    (conv_id_str, ct, content, salience),
                )
                # Sync FTS index
                try:
                    db.execute(
                        "INSERT INTO mem_cells_fts(rowid, content) VALUES (?, ?)",
                        (cur.lastrowid, content),
                    )
                except Exception:
                    pass  # FTS may not be available
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.exception("Memory extraction failed (non-fatal)")


def consolidate_memory(conversation_id, ollama_url, threshold=30):
    """Compress low-salience memory cells into scenes when count exceeds threshold.

    1. Count mem_cells for the conversation
    2. If count > threshold, select bottom 50% by salience
    3. Summarize them via Ollama
    4. Insert summary into mem_scenes
    5. Delete the compressed cells from mem_cells (the ONLY permitted DELETE)
    6. Update FTS index for affected rows
    """
    try:
        conv_id_str = str(conversation_id)
        db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        try:
            count = db.execute(
                "SELECT COUNT(*) FROM mem_cells WHERE conversation_id = ?",
                (conv_id_str,),
            ).fetchone()[0]

            if count <= threshold:
                return

            # Get bottom 50% by salience
            half = count // 2
            rows = db.execute(
                "SELECT id, content FROM mem_cells "
                "WHERE conversation_id = ? ORDER BY salience ASC LIMIT ?",
                (conv_id_str, half),
            ).fetchall()

            if not rows:
                return

            # Summarize via Ollama
            text = "\n".join(f"- {r['content']}" for r in rows)
            resp = requests.post(
                f"{ollama_url}/api/chat",
                json={
                    "model": OLLAMA_MODEL,
                    "messages": [
                        {
                            "role": "system",
                            "content": "Summarize this memory scene in under 100 words.",
                        },
                        {"role": "user", "content": text},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.05},
                },
                timeout=60,
            )
            resp.raise_for_status()
            raw = resp.json().get("message", {}).get("content", "")
            summary = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

            ids = [r["id"] for r in rows]
            range_start = min(ids)
            range_end = max(ids)

            # Insert scene
            db.execute(
                "INSERT INTO mem_scenes "
                "(conversation_id, summary, message_range_start, message_range_end) "
                "VALUES (?, ?, ?, ?)",
                (conv_id_str, summary, range_start, range_end),
            )

            # Delete compressed cells from FTS first, then from mem_cells
            for row in rows:
                try:
                    db.execute(
                        "INSERT INTO mem_cells_fts(mem_cells_fts, rowid, content) "
                        "VALUES('delete', ?, ?)",
                        (row["id"], row["content"]),
                    )
                except Exception:
                    pass  # FTS may not be available
            placeholders = ",".join("?" * len(ids))
            db.execute(f"DELETE FROM mem_cells WHERE id IN ({placeholders})", ids)
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.exception("Memory consolidation failed (non-fatal)")


def recall_memory(conversation_id, user_query, db_conn):
    """Search for relevant memories using FTS5 with salience-ordered fallback.

    Args:
        conversation_id: The conversation identifier.
        user_query: The user's message to search against.
        db_conn: A sqlite3 connection (from the request thread).

    Returns:
        Formatted string with recalled memories, or empty string if none found.
    """
    try:
        conv_id_str = str(conversation_id)
        # Tokenize query for FTS OR search (skip short words)
        words = [w for w in user_query.split() if len(w) > 2]
        cells = []

        if words:
            fts_query = " OR ".join(words)
            try:
                cells = db_conn.execute(
                    "SELECT mc.cell_type, mc.content, mc.salience "
                    "FROM mem_cells_fts fts "
                    "JOIN mem_cells mc ON fts.rowid = mc.id "
                    "WHERE mem_cells_fts MATCH ? AND mc.conversation_id = ? "
                    "ORDER BY mc.salience DESC LIMIT 5",
                    (fts_query, conv_id_str),
                ).fetchall()
            except Exception:
                pass  # FTS may not be available, fall through to fallback

        # Fallback: salience-ordered if FTS returned nothing
        if not cells:
            cells = db_conn.execute(
                "SELECT cell_type, content, salience "
                "FROM mem_cells WHERE conversation_id = ? "
                "ORDER BY salience DESC LIMIT 5",
                (conv_id_str,),
            ).fetchall()

        if not cells:
            return ""

        lines = [f"- [{c['cell_type']}] {c['content']}" for c in cells]
        return "## Long-term Memory\n" + "\n".join(lines)
    except Exception:
        logger.exception("Memory recall failed (non-fatal)")
        return ""
