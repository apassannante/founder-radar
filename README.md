# Founder Radar: AI and tech news, filtered by what matters to your projects

Following everything that comes out about AI every day is impossible, and reading at random wastes hours. Founder Radar collects the news, scores each item against the projects you follow, and sends only the strong alerts to Telegram.

## How it works
- **Collection** (`founderradar/news_engine.py`, `scheduler.py`): Hacker News, GitHub, RSS feeds and YouTube, every three hours, into SQLite (WAL).
- **Scoring:** each item gets a relevance score for each followed project; the same news can be worth 10 for one project and 0 for another.
- **Deep pass** (`deep_pass.py`): the most relevant items are read in full and summarised.
- **Alerts** (`notify.py`): only items scoring 7 or more go to a Telegram bot; the full feed stays in the web app.
- **Ask** (`llm.py`, `app.py`): a local web app (`ui/`) to browse the feed and ask questions about the collected news.
- **MCP server** (`mcp_server/`): the same sources as tools for an AI assistant (Hacker News search, GitHub trending, Telegram send).

Architecture notes (Italian): [`contesto/architettura.md`](contesto/architettura.md).

## Run it
```bash
pip install -r requirements.txt
cp .env.example .env      # Anthropic key, Telegram bot token and chat id (optional: without them it runs in dry-run)
python app.py
```

## What it does not do
It does not publish anything. It does not send the full digest to Telegram, only the alerts.

---
Alessio Passannante · [LinkedIn](https://www.linkedin.com/in/alessiopassannante)
