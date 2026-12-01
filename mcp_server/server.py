"""
Founder Radar MCP Server
-------------------------
Server MCP (stdio) per Claude Code: raccoglie news AI, repo GitHub in tendenza,
articoli da feed RSS editoriali, e ricerca web generica (nessuna API key richiesta).

Uso:
    pip install -r requirements.txt
    python server.py            # avviato da Claude Code via .mcp.json, non a mano

Fonti:
- Hacker News (Algolia API, pubblica, no key)
- GitHub Trending (scraping pagina pubblica github.com/trending, no key)
- Feed RSS editoriali (TechCrunch, The Verge, Ars Technica, Anthropic, OpenAI...)
- DuckDuckGo web search via libreria ddgs (no key, best-effort: puo' avere rate limit)
"""

import os
from datetime import datetime, timedelta, timezone
from typing import List

import httpx
from bs4 import BeautifulSoup
import feedparser
from dotenv import load_dotenv

from mcp.server.fastmcp import FastMCP

load_dotenv()

mcp = FastMCP("founder-radar")

TELEGRAM_API = "https://api.telegram.org"

HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"
DEFAULT_HEADERS = {"User-Agent": "Mozilla/5.0 (FounderRadar/1.0)"}

# Feed RSS di default: puoi aggiungerne/toglierne quando vuoi.
DEFAULT_FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.arstechnica.com/arstechnica/technology-lab",
    "https://www.anthropic.com/rss.xml",
    "https://openai.com/blog/rss.xml",
    "https://deepmind.google/blog/rss.xml",  # verificato reale (content-type xml), aggiunto 01/07
    "https://blogs.nvidia.com/feed/",
    "https://nvidianews.nvidia.com/cats/generative_al.xml",
    "https://ir.amd.com/news-events/press-releases/rss",
    "https://engineering.fb.com/feed/",  # Meta: niente RSS su ai.meta.com/blog, questo e' il blog eng piu' ampio
]

# Higgsfield, ElevenLabs, Runway, Mistral: nessun RSS ufficiale trovato (provato e verificato
# assente). Usa /radar con web_search o hn_search su questi nomi invece di aspettare un feed
# che non esiste.


@mcp.tool()
def hn_search(query: str, hours: int = 3, min_points: int = 15) -> str:
    """Cerca storie recenti su Hacker News che matchano la query, filtrate per finestra
    temporale (ore) e punteggio minimo. Utile per news AI/tech/dev in tempo reale.
    """
    since_ts = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp())
    params = {
        "query": query,
        "tags": "story",
        "numericFilters": f"created_at_i>{since_ts},points>={min_points}",
    }
    try:
        r = httpx.get(HN_ALGOLIA_URL, params=params, timeout=15)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return f"[hn_search] errore rete: {e}"

    hits = r.json().get("hits", [])
    if not hits:
        return f"Nessun risultato HN per '{query}' nelle ultime {hours}h con almeno {min_points} punti."

    lines = []
    for h in hits[:10]:
        title = h.get("title") or h.get("story_title") or "(senza titolo)"
        url = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        points = h.get("points", 0)
        comments = h.get("num_comments", 0)
        lines.append(f"- [{title}]({url}) — {points} pt, {comments} commenti")
    return "\n".join(lines)


@mcp.tool()
def github_trending(language: str = "", since: str = "daily") -> str:
    """Repo GitHub in tendenza (scraping della pagina pubblica github.com/trending).
    language: es. 'python', 'typescript', vuoto per tutte.
    since: 'daily' | 'weekly' | 'monthly'.
    """
    path = f"/trending/{language}" if language else "/trending"
    url = f"https://github.com{path}"
    try:
        r = httpx.get(url, params={"since": since}, headers=DEFAULT_HEADERS, timeout=15, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return f"[github_trending] errore rete: {e}"

    soup = BeautifulSoup(r.text, "html.parser")
    lines = []
    for repo in soup.select("article.Box-row")[:10]:
        h2 = repo.select_one("h2 a")
        if not h2 or not h2.get("href"):
            continue
        name = h2["href"].strip("/")
        desc_tag = repo.select_one("p")
        desc = desc_tag.get_text(strip=True) if desc_tag else ""
        stars_tag = repo.select_one("a[href$='/stargazers']")
        stars = stars_tag.get_text(strip=True) if stars_tag else "?"
        lines.append(f"- [{name}](https://github.com/{name}) — {desc} ({stars} stelle totali)")

    return "\n".join(lines) if lines else "Nessun dato trovato su GitHub Trending (possibile cambio di layout della pagina)."


@mcp.tool()
def rss_digest(feed_urls: List[str] = None, hours: int = 3, max_items: int = 5) -> str:
    """Legge una lista di feed RSS/Atom e ritorna i titoli pubblicati nelle ultime N ore.
    Se feed_urls e' vuoto usa la lista di default (TechCrunch AI, The Verge, Ars Technica,
    Anthropic, OpenAI).
    """
    urls = feed_urls or DEFAULT_FEEDS
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for url in urls:
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            out.append(f"**{url}** — errore parsing: {e}")
            continue
        title_feed = feed.feed.get("title", url) if feed.feed else url
        items = []
        for entry in feed.entries:
            published = entry.get("published_parsed") or entry.get("updated_parsed")
            if published:
                pub_dt = datetime(*published[:6], tzinfo=timezone.utc)
                if pub_dt < cutoff:
                    continue
            items.append(f"  - [{entry.get('title', '(senza titolo)')}]({entry.get('link', '')})")
            if len(items) >= max_items:
                break
        if items:
            out.append(f"**{title_feed}**\n" + "\n".join(items))
    return "\n\n".join(out) if out else f"Nessun articolo nuovo nelle ultime {hours}h nei feed forniti."


@mcp.tool()
def web_search(query: str, max_results: int = 5) -> str:
    """Ricerca web generica via DuckDuckGo (no API key). Best-effort: puo' fallire per
    rate limiting, in quel caso il chiamante dovrebbe segnalarlo all'utente invece di
    inventare risultati.
    """
    try:
        from ddgs import DDGS

        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
    except Exception as e:
        return f"[web_search] errore o rate limit DuckDuckGo: {e}. Riprova tra qualche minuto o valuta una API key di ricerca a pagamento (Brave Search, Tavily) per affidabilita' su un task schedulato."

    if not results:
        return f"Nessun risultato web per '{query}'."

    lines = []
    for r in results:
        title = r.get("title", "(senza titolo)")
        href = r.get("href", "")
        body = (r.get("body") or "")[:140]
        lines.append(f"- [{title}]({href}) — {body}")
    return "\n".join(lines)



@mcp.tool()
def rank_relevance(items: List[str], context: str = "") -> str:
    """Assegna un punteggio di rilevanza 0-10 a una lista di titoli/notizie rispetto
    all'ecosistema attivo di Alessio: BRAIAN (AI cofounder in scatola per PMI, agenti
    Alpha/Beta/Gamma), Incentio (matching PMI-bandi pubblici, DeepSeek+Claude, Next.js/
    Supabase/Render), PolyPulse (media su mercati predittivi Polymarket, DeepSeek R1,
    Telegram, FastAPI), GTM machine / Vetrina (lead-gen 0-costo + demo siti AI + outreach,
    Claude CLI locale). Euristica per keyword, no chiamata LLM esterna (0 costo, deterministico) —
    la cernita fine sul senso la fa comunque Claude Code leggendo l'output, questo tool
    scarta il rumore palese prima.

    Ritorna solo gli item con punteggio >= 4, ordinati per punteggio decrescente, con il
    motivo del match. Se nulla supera la soglia, dillo esplicitamente invece di forzare risultati.
    """
    KEYWORDS = {
        "braian": ["braian", "ai agent", "agentic", "ai cofounder", "vertical ai", "ai for smb",
                   "small business ai", "proactive agent", "multi-agent"],
        "incentio": ["bandi", "grant", "incentivi", "pmi", "supabase", "next.js", "deepseek",
                     "public grant", "sme funding"],
        "polypulse": ["polymarket", "prediction market", "kalshi", "forecasting platform",
                      "deepseek", "groq", "telegram bot api", "news aggregation"],
        "gtm": ["outreach", "cold email", "lead gen", "lead generation", "gtm", "cloudflare pages",
                "site generator", "local business", "google places api", "web scraping"],
        "infra_comune": ["claude code", "mcp server", "model context protocol", "anthropic",
                          "claude sonnet", "claude opus", "fastapi", "sqlite", "vercel", "render.com"],
        "hardware_ai": ["nvidia", "amd", "gpu", "cuda", "rocm", "chip", "nemotron", "blackwell",
                         "ai accelerator", "data center gpu"],
        "content_ai_tools": ["higgsfield", "runway", "elevenlabs", "pika labs", "synthesia",
                              "heygen", "kling ai", "luma ai", "sora", "veo", "video generation",
                              "ai video", "voice cloning", "text-to-speech ai"],
        "ai_models": ["mistral", "mistral ai", "llama", "gemini", "gpt-4", "gpt-5",
                      "open source llm", "foundation model", "frontier model"],
    }

    results = []
    for item in items:
        low = item.lower()
        score = 0
        reasons = []
        for project, kws in KEYWORDS.items():
            hits = [kw for kw in kws if kw in low]
            if hits:
                score += 3 + (len(hits) - 1)
                reasons.append(f"{project}:{','.join(hits)}")
        if score > 10:
            score = 10
        if score >= 4:
            results.append((score, item, "; ".join(reasons)))

    if not results:
        return "Nessun item sopra soglia di rilevanza (>=4) per BRAIAN/Incentio/PolyPulse/GTM."

    results.sort(key=lambda r: -r[0])
    return "\n".join(f"[{s}/10] {it} — match: {why}" for s, it, why in results)



@mcp.tool()
def send_telegram(text: str) -> str:
    """Invia il digest come messaggio Telegram al bot dedicato founder-radar (TELEGRAM_BOT_TOKEN
    + TELEGRAM_CHAT_ID in .env, vedi .env.example). Se le credenziali non sono compilate, NON
    fallisce silenziosamente: ritorna un messaggio chiaro che dice di stampare il digest a
    schermo invece, cosi' non perdi il contenuto solo perche' manca il setup Telegram.
    Markdown semplice supportato (parse_mode Markdown): *grassetto*, _corsivo_, [testo](url).
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        return ("[send_telegram] TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID non compilati in .env "
                "(vedi .env.example nel progetto). Stampa il digest qui in chat invece di perderlo.")

    # Telegram limita i messaggi a 4096 caratteri: spezza se serve, non troncare in silenzio.
    chunks = [text[i:i + 4000] for i in range(0, len(text), 4000)] or [text]
    sent = 0
    for chunk in chunks:
        try:
            r = httpx.post(
                f"{TELEGRAM_API}/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": chunk,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": False,
                },
                timeout=15,
            )
            r.raise_for_status()
            sent += 1
        except httpx.HTTPError as e:
            return (f"[send_telegram] errore invio (chunk {sent + 1}/{len(chunks)}): {e}. "
                    f"Stampa il resto del digest qui in chat, non perderlo.")

    return f"Digest inviato su Telegram ({sent} messaggio/i)."


if __name__ == "__main__":
    mcp.run()
