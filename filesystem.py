"""Filesystem layer — raw archive of every conversation as navigable Markdown files.

Stores conversations under workspace/chat_history/YYYY/MM/DD_<session_id>.md
with YAML frontmatter and structured turn formatting.

Zero Flask imports — pure file I/O.
"""

import os
from datetime import datetime

HISTORY_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "workspace", "chat_history"
)


def save_turn(session_id, user_msg, assistant_msg, model):
    """Append a turn to workspace/chat_history/YYYY/MM/DD_<session_id>.md

    Creates the file with YAML frontmatter on the first call for that session.
    """
    now = datetime.now()
    month_dir = os.path.join(HISTORY_DIR, str(now.year), f"{now.month:02d}")
    os.makedirs(month_dir, exist_ok=True)

    filename = f"{now.day:02d}_{session_id}.md"
    filepath = os.path.join(month_dir, filename)

    if not os.path.exists(filepath):
        with open(filepath, "w") as f:
            f.write(
                f"---\n"
                f"session_id: {session_id}\n"
                f"date: {now.strftime('%Y-%m-%d')}\n"
                f"model: {model}\n"
                f"---\n\n"
                f"## Conversation\n\n"
            )

    with open(filepath, "a") as f:
        f.write(f"**User:** {user_msg}\n\n**Assistant:** {assistant_msg}\n\n")


def load_session(session_id, date_str):
    """Read and return full markdown content for a session file.

    Args:
        session_id: The session identifier.
        date_str: Date string in 'YYYY-MM-DD' format.

    Returns:
        Full file content as string, or empty string if file doesn't exist.
    """
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    filepath = os.path.join(
        HISTORY_DIR,
        str(dt.year),
        f"{dt.month:02d}",
        f"{dt.day:02d}_{session_id}.md",
    )
    if os.path.exists(filepath):
        with open(filepath, "r") as f:
            return f.read()
    return ""


def list_sessions(limit=20):
    """Walk workspace/chat_history/, return list of session dicts newest first.

    Returns:
        List of dicts: [{session_id, date, path}]
    """
    sessions = []
    if not os.path.exists(HISTORY_DIR):
        return sessions

    for root, dirs, files in os.walk(HISTORY_DIR):
        dirs.sort(reverse=True)
        for fname in sorted(files, reverse=True):
            if not fname.endswith(".md") or fname == ".gitkeep":
                continue
            parts = fname.rsplit(".", 1)[0].split("_", 1)
            if len(parts) == 2:
                day, sid = parts
                rel = os.path.relpath(root, HISTORY_DIR)
                path_parts = rel.split(os.sep)
                if len(path_parts) == 2:
                    date_str = f"{path_parts[0]}-{path_parts[1]}-{day}"
                    sessions.append({
                        "session_id": sid,
                        "date": date_str,
                        "path": os.path.join(root, fname),
                    })
            if len(sessions) >= limit:
                return sessions
    return sessions


def search_sessions(query, directory=None):
    """Search file contents for a query string (case-insensitive).

    Args:
        query: The search string.
        directory: Directory to search. Defaults to HISTORY_DIR.

    Returns:
        List of dicts: [{path, line_number, line_content}]
    """
    search_dir = directory or HISTORY_DIR
    results = []
    if not os.path.exists(search_dir):
        return results

    for root, _dirs, files in os.walk(search_dir):
        for fname in files:
            if not fname.endswith(".md"):
                continue
            filepath = os.path.join(root, fname)
            with open(filepath, "r") as f:
                for i, line in enumerate(f, 1):
                    if query.lower() in line.lower():
                        results.append({
                            "path": filepath,
                            "line_number": i,
                            "line_content": line.strip(),
                        })
    return results
