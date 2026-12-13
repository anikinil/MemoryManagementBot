# Memory Management Bot

A Telegram bot for saving and retrieving everyday notes, powered by Google Gemini.
It categorizes tasks, ideas, and shopping items with tags and stores them locally
in JSON, so notes remain available after restarting the bot.

## Demo

Saving tasks and meal ideas, assigning tags, and retrieving relevant notes:

The demo starts with six preloaded sample notes.

<img src="demo.png" alt="Saving, categorizing and retrieving notes" width="350">

## Setup

Requires Python 3.12, a Telegram bot token from [BotFather](https://t.me/BotFather),
and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/anikinil/MemoryManagementBot.git
cd MemoryManagementBot

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install "python-telegram-bot==13.15" google-genai \
  "urllib3>=1.26,<2" "setuptools>=68,<81"

export TELEGRAM_BOT_TOKEN="your-telegram-bot-token"
export GEMINI_API_KEY="your-gemini-api-key"

python bot.py
```

To use another supported Gemini model, update `MODEL_NAME` in `llm.py`.

## Usage

1. Start the bot and open its chat in Telegram
2. Send a note in natural language
3. Ask a question in natural language
4. Press Ctrl+C in the terminal to stop the bot


## How it works

The bot uses two LLM agents working together: a chat agent that interprets your messages
and a memory agent that organizes, stores, and retrieves notes.

1. The chat agent interprets your message and sends a request to the memory agent
2. The memory agent selects tools to save, retrieve, or modify notes using tags
3. Python applies the actions to `memory.json` and returns the results to the model
4. The memory agent uses those results to produce a reply in Telegram
