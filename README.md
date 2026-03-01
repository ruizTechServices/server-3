# Server 3

Flask web app with an Ollama-powered chatbot and a SQLite database viewer.

## Pages

| Route | Description |
|-------|-------------|
| `/` | Home |
| `/hailo-hat` | Hailo Hat (placeholder) |
| `/ollama-chat` | Chat with lfm2.5-thinking via Ollama |
| `/sqlite-db` | Browse and edit the SQLite database (CRUD) |

## Prerequisites

- Python 3
- [Ollama](https://ollama.com) installed and running (`ollama serve`, default port 11434)
- The chat model pulled: `ollama pull lfm2.5-thinking:latest`

## Setup & Run

```bash
# commence virtual environment
#linux
source server-3/bin/activate
#windows
source server-3/Scripts/activate

# Install dependencies
pip install -r requirements.txt

# Start the server
python app.py
```

The server runs on **http://0.0.0.0:5000** — accessible at `http://localhost:5000` or via your local network IP on port 5000.

## Project Structure

```
server-3/
├── app.py              # Flask app — routes and API endpoints
├── database.py         # SQLite schema, connection management, helpers
├── requirements.txt    # Python dependencies (flask, requests)
├── chat.db             # SQLite database (auto-created on first run)
├── templates/
│   ├── base.html       # Shared layout (dark theme + nav)
│   ├── index.html      # Home page
│   ├── hailo_hat.html  # Hailo Hat page
│   ├── ollama_chat.html# Chat page
│   └── sqlite_db.html  # DB viewer page
└── static/
    ├── css/
    │   └── style.css   # Shared styles
    └── js/
        ├── chat.js     # Chat frontend logic
        └── db_viewer.js# DB viewer frontend logic
```
