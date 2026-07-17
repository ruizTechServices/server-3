# =============================================================================
# Server 3 — Flask App with Ollama / Claude Chat + SQLite DB Viewer
#
# Prerequisites:
#   1. Python 3 installed
#   2. Install dependencies:  pip install -r requirements.txt
#   3. Copy .env.example to .env and add your ANTHROPIC_API_KEY
#   4. Ollama running locally: ollama serve  (default port 11434)
#   5. Pull the model:        ollama pull lfm2.5-thinking:latest
#
# To run:
#   python app.py
#
# The server starts on http://0.0.0.0:5000 (accessible on your local network).
# =============================================================================

import logging
import os
import re
import threading

import anthropic
import requests
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify

import database
import filesystem
import memory

load_dotenv()

app = Flask(__name__)

# Ollama config
OLLAMA_URL = "http://localhost:11434"
OLLAMA_MODEL = "lfm2.5-thinking:latest" # I want make more models available here for selection. I want a fucntion that calls the `ollama list` API and populates a dropdown in the frontend with available models. The selected model should then be used for subsequent calls to `call_ollama`. This allows users to easily switch between different models without changing the code.

# Anthropic config
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = "claude-sonnet-4-20250514"# I want to add more models for available use

BASE_SYSTEM_PROMPT = "You are a helpful AI assistant."# This should be a detailed description as an AI who is on a raspberry pi. More should be implemented for customization. Maybe enable the llm to rewrite the system prompt itself based on user interactions and feedback.

# // Todo:This function is supposed to parse the thinking of the model output. Is this function actually enabling this? I want to make sure that the model can output its thinking process in a structured way that can be extracted and displayed separately from the main response. The current implementation looks for <think>...</think> tags in the model's output and extracts the content within those tags as the "thinking". The rest of the content is returned as the "clean" response. This allows us to display the model's thinking process separately in the frontend, which can be useful for debugging and understanding how the model arrived at its answer.    
def parse_thinking(content):
    """Extract <think>...</think> from model output. Returns (clean_content, thinking_or_None)."""
    match = re.search(r"<think>(.*?)</think>", content, re.DOTALL)
    if match:
        thinking = match.group(1).strip()
        clean = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        return clean, thinking
# // Todo:This function is supposed to parse the thinking of the model output. Is this function actually enabling this? I want to make sure that the model can output its thinking process in a structured way that can be extracted and displayed toately from the main response. The current implementation looks for <think>...</think> tags in the model's output and extracts the content within those tags as the "thinking". The rest of the content is returned as the "clean" response. This allows us to display the model's thinking process separately in the frontend, which can be useful for debugging and understanding how the model arrived at its answer.    
    return content, None


# ---------- Page Routes ----------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/hailo-hat")
def hailo_hat():
    return render_template("hailo_hat.html")# // Todo:This is the page for the Hailo HAT, which is a hardware accelerator for AI workloads. On this page, I want to provide information about the Hailo HAT, including its features, specifications, and how to use it with the server. I also want to include instructions for setting up the Hailo HAT and integrating it with the Ollama models for improved performance. This page should serve as a resource for users who have the Hailo HAT and want to leverage its capabilities in their AI projects.


@app.route("/ollama-chat")
def ollama_chat():
    return render_template("ollama_chat.html")


@app.route("/sqlite-db")
def sqlite_db():
    return render_template("sqlite_db.html") # // Todo: This page will provide a user interface for viewing and managing the SQLite database used by the server. Users will be able to see the list of tables, view the contents of each table, and perform CRUD (Create, Read, Update, Delete) operations on the data. This will allow users to easily manage their conversations and messages stored in the database without needing to use command-line tools or external database viewers. The page should also include information about the database schema and how the data is structured for better understanding and navigation.


# ---------- Conversation API ----------

@app.route("/api/conversations", methods=["GET"])
def api_list_conversations():
    return jsonify({"conversations": database.list_conversations()})


@app.route("/api/conversations", methods=["POST"])
def api_create_conversation():
    conv_id = database.create_conversation()
    conv = database.get_conversation(conv_id)
    return jsonify({"conversation": conv})


@app.route("/api/conversations/<int:conv_id>/messages", methods=["GET"])
def api_get_messages(conv_id):
    msgs = database.get_messages(conv_id)
    return jsonify({"conversation_id": conv_id, "messages": msgs})


@app.route("/api/conversations/<int:conv_id>", methods=["DELETE"])
def api_delete_conversation(conv_id):
    database.delete_conversation(conv_id)
    return jsonify({"ok": True})


# ---------- Chat API ----------

def call_ollama(context):
    """Send conversation context to Ollama and return the raw content string."""
    resp = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={"model": OLLAMA_MODEL, "messages": context, "stream": False},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json().get("message", {}).get("content", "")


def call_claude(context):
    """Send conversation context to the Anthropic API and return (content, thinking)."""
    if not ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    # Separate an optional system message from the conversation turns
    system_text = ""
    messages = []
    for msg in context:
        if msg["role"] == "system":
            system_text += msg["content"] + "\n"
        else:
            messages.append({"role": msg["role"], "content": msg["content"]})

    kwargs = {
        "model": CLAUDE_MODEL,
        "max_tokens": 4096,
        "messages": messages,
    }
    if system_text.strip():
        kwargs["system"] = system_text.strip()

    response = client.messages.create(**kwargs)

    content = ""
    for block in response.content:
        if block.type == "text":
            content += block.text

    return content


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.get_json()
    conv_id = data.get("conversation_id")
    user_text = data.get("message", "").strip()
    provider = data.get("provider", "ollama")

    if not user_text:
        return jsonify({"error": "Empty message"}), 400

    # Create conversation if needed
    if not conv_id:
        title = user_text[:50] + ("..." if len(user_text) > 50 else "")
        conv_id = database.create_conversation(title)
    else:
        # Auto-title on first message
        existing = database.get_messages(conv_id)
        if not existing:
            title = user_text[:50] + ("..." if len(user_text) > 50 else "")
            database.update_conversation_title(conv_id, title)

    # Store user message
    database.add_message(conv_id, "user", user_text)

    # Recall memory (failure-safe — empty string on any error)
    db = database.get_db()
    try:
        recalled_context = memory.recall_memory(conv_id, user_text, db)
    except Exception:
        logging.exception("Memory recall failed (non-fatal)")
        recalled_context = ""
    system_prompt = BASE_SYSTEM_PROMPT + (
        "\n\n" + recalled_context if recalled_context else ""
    )

    # Load full history for context (last 50 messages)
    all_msgs = database.get_messages(conv_id)
    context = [{"role": "system", "content": system_prompt}]
    context += [{"role": m["role"], "content": m["content"]} for m in all_msgs[-50:]]

    # Route to the selected provider
    try:
        if provider == "claude":
            raw_content = call_claude(context)
        else:
            raw_content = call_ollama(context)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except (requests.RequestException, anthropic.APIError) as e:
        return jsonify({"error": str(e)}), 502

    clean_content, thinking = parse_thinking(raw_content)

    # Store assistant message
    msg_id = database.add_message(conv_id, "assistant", clean_content, thinking)

    # Filesystem save (synchronous, failure-safe)
    try:
        model_used = CLAUDE_MODEL if provider == "claude" else OLLAMA_MODEL
        filesystem.save_turn(str(conv_id), user_text, clean_content, model_used)
    except Exception:
        logging.exception("Filesystem save failed (non-fatal)")

    # Memory extraction (background thread — crash here never affects response)
    threading.Thread(
        target=memory.extract_memory_cells,
        args=(conv_id, user_text, clean_content, OLLAMA_URL),
        daemon=True,
    ).start()

    # Periodic consolidation (every 10 assistant turns)
    try:
        turn_count = db.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ? AND role = 'assistant'",
            (conv_id,),
        ).fetchone()[0]
        if turn_count > 0 and turn_count % 10 == 0:
            threading.Thread(
                target=memory.consolidate_memory,
                args=(conv_id, OLLAMA_URL),
                daemon=True,
            ).start()
    except Exception:
        logging.exception("Turn count check failed (non-fatal)")

    return jsonify({
        "conversation_id": conv_id,
        "message": {
            "id": msg_id,
            "role": "assistant",
            "content": clean_content,
            "thinking": thinking,
            "created_at": "",
        },
    })


@app.route("/api/providers", methods=["GET"])
def api_providers():
    """Return available providers and whether they are configured."""
    return jsonify({
        "providers": [
            {"id": "ollama", "name": f"Ollama — {OLLAMA_MODEL}"},
            {
                "id": "claude",
                "name": f"Claude — {CLAUDE_MODEL}",
                "configured": bool(ANTHROPIC_API_KEY),
            },
        ]
    })


# ---------- DB Viewer API ----------

@app.route("/api/db/tables", methods=["GET"])
def api_list_tables():
    return jsonify({"tables": database.list_tables()})


@app.route("/api/db/tables/<table_name>", methods=["GET"])
def api_get_table(table_name):
    try:
        schema = database.get_table_schema(table_name)
        rows = database.get_table_rows(table_name)
        pk = database.get_pk_column(table_name)
        return jsonify({"table": table_name, "schema": schema, "rows": rows, "pk_column": pk})
    except ValueError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/db/tables/<table_name>/rows", methods=["POST"])
def api_insert_row(table_name):
    data = request.get_json().get("data", {})
    try:
        database.insert_row(table_name, data)
        return jsonify({"ok": True})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/db/tables/<table_name>/rows/<pk_value>", methods=["PUT"])
def api_update_row(table_name, pk_value):
    data = request.get_json().get("data", {})
    try:
        database.update_row(table_name, pk_value, data)
        return jsonify({"ok": True})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/db/tables/<table_name>/rows/<pk_value>", methods=["DELETE"])
def api_delete_row(table_name, pk_value):
    try:
        database.delete_row(table_name, pk_value)
        return jsonify({"ok": True})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


# ---------- Init ----------

database.init_db(app)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
