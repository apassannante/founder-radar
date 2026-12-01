"""
Founder Radar — news engine
----------------------------
Funzioni pure di ingestion/cernita, riusate sia dal server MCP (mcp_server/server.py,
per query ad-hoc da Claude Code in terminale) sia dallo scheduler FastAPI (scheduler.py,
per il ciclo continuo che alimenta la webapp). Nessuna API key richiesta per le fonti
di base; nessuna dipendenza da FastAPI o da MCP qui dentro — solo logica.

Stesso pattern di polypulse/news_engine.py: fonti gratuite, best-effort, mai un errore
silenzioso che si spaccia per "nessun risultato".
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional

import httpx
from bs4 import BeautifulSoup
import feedparser

from .config import load_env

HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search_by_date"
DEFAULT_HEADERS = {"User-Agent": "Mozilla/5.0 (FounderRadar/1.0)"}

DEFAULT_FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.theverge.com/rss/index.xml",
    "https://feeds.arstechnica.com/arstechnica/technology-lab",
    "https://www.anthropic.com/rss.xml",
    "https://openai.com/blog/rss.xml",
    "https://deepmind.google/blog/rss.xml",  # verificato reale (content-type xml), aggiunto 01/07
    "https://blogs.nvidia.com/feed/",  # verificato reale, aggiunto 01/07
    "https://nvidianews.nvidia.com/cats/generative_al.xml",  # NVIDIA Newsroom, categoria Generative AI, verificato reale
    "https://ir.amd.com/news-events/press-releases/rss",  # comunicati AMD, verificato reale, molto AI/GPU
    "https://engineering.fb.com/feed/",  # Meta non ha RSS su ai.meta.com/blog (verificato assente) — questo e' il blog
                                          # engineering piu' ampio, include ML/AI ma non e' AI-only, tienilo a mente
    # Feed RSS ufficiali YouTube dei canali delle aziende in NO_RSS_SEARCH_QUERIES.
    # channel_id verificati uno per uno il 02/07 (canonical link della pagina canale +
    # titolo feed controllato — @Synthesia "nudo" e' il software per pianoforte, quello
    # giusto e' @synthesia-io). Riverificati il 02/07 (fetch + entry count): Mistral AI
    # e Kling AI RIMOSSI, channel_id corretto (titolo combacia) ma feed a 0 entry —
    # rumore silenzioso, nessun valore. Se ripubblicano, si possono reinserire
    # riverificando (UCRaz_dquopKtb4ptswKcxTA per Mistral, UCScFj8erJ91w8-jzNrNzrDA per Kling).
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCh13OyDSm-Kb8ij3yZArtFg",  # Higgsfield AI (@higgsfieldai)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC-ew9TfeD887qUSiWWAAj1w",  # ElevenLabs (@ElevenLabs)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCUBqu_z5uP0AZhYtuyFZB3g",  # Runway (@RunwayML)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC0SclYU4iiQRihtmDnak-gQ",  # Pika Labs (@pika_labs)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC0Rqs6pyPoGaMT5HFMFdslg",  # Synthesia (@synthesia-io)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCV0FmNF3iM-022BF1KbVtxA",  # HeyGen (@HeyGen_Official)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC45T0I4p7A3dI0XvhivafZQ",  # Luma (@LumaLabsAI)
]

# Canali YouTube scelti A MANO dal founder (channel_id verificati uno per uno, 02/07).
# Comportamento diverso da DEFAULT_FEEDS: gli item di questi feed NON passano dal filtro
# keyword — due canali sono in italiano e le keyword sono inglesi, altri parlano di
# business senza keyword tech, il colino li ucciderebbe. Entrano con score 1 e vanno
# SEMPRE al deep pass, che leggendo la trascrizione decide punteggio vero o esclusione.
CURATED_YOUTUBE_FEEDS = [
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCbMlkb79E12CwveGAtdFj-A",  # Simone Rizzo (AI, ita)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCoy6cTJ7Tg0dqS-DI-_REsA",  # Chase AI (no-code AI)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC1e1Xt2nsUy9lqP_R7ES5yA",  # Riccardo Belli Contarini (AI per imprese, ita)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC_x5XG1OV2P6uZZ5FSM9Ttw",  # Google for Developers
    "https://www.youtube.com/feeds/videos.xml?channel_id=UC2wTiY8JLWNub751LN-5QvQ",  # Sam Ovens (business)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCBJycsmduvYEL83R_U4JriQ",  # MKBHD (consumer tech)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCGznz4NfW5iymkvn1l40qyA",  # Simon Squibb (imprenditoria)
    "https://www.youtube.com/feeds/videos.xml?channel_id=UCUyDOdBWhC1MCxEjC46d-zw",  # Alex Hormozi (business/scaling)
]

# Query aggiuntive per hn_search/web_search nello scheduler — coprono aziende senza RSS
# ufficiale verificato (provato e fallito: Mistral, Higgsfield, ElevenLabs, Runway). Non e'
# un feed, e' una lista di nomi da cercare a rotazione ad ogni giro dello scheduler.
NO_RSS_SEARCH_QUERIES = [
    "Mistral AI", "Higgsfield AI", "ElevenLabs", "Runway ML", "Pika Labs",
    "Synthesia AI", "HeyGen", "Kling AI", "Luma AI",
]

# Stesse keyword usate da rank_relevance nel server MCP — tenute qui come unica fonte
# di verita' cosi' webapp e terminale giudicano rilevanza allo stesso modo.
RELEVANCE_KEYWORDS = {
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
    # "mistral" mancava qui: era in NO_RSS_SEARCH_QUERIES (query di ricerca) ma non veniva mai
    # punteggiato, quindi i risultati della rotazione finivano sempre a score 0 — bug trovato
    # nel test reale del 01/07 (5 risultati Mistral senza punteggio visibile in tabella).
    "ai_models": ["mistral", "mistral ai", "llama", "gemini", "gpt-4", "gpt-5", "open source llm",
                  "foundation model", "frontier model"],
}


def hn_search(query: str, hours: int = 3, min_points: int = 15) -> List[dict]:
    """Storie recenti su Hacker News. Ritorna lista di dict (mai stringa formattata —
    quello lo fa il chiamante, MCP tool o endpoint FastAPI che sia)."""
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
        return [{"error": f"[hn_search] errore rete: {e}"}]

    hits = r.json().get("hits", [])
    out = []
    for h in hits[:10]:
        out.append({
            "title": h.get("title") or h.get("story_title") or "(senza titolo)",
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
            "points": h.get("points", 0),
            "comments": h.get("num_comments", 0),
            "source": "hackernews",
        })
    return out


def github_trending(language: str = "", since: str = "daily") -> List[dict]:
    """Repo GitHub in tendenza (scraping pagina pubblica, no key)."""
    path = f"/trending/{language}" if language else "/trending"
    url = f"https://github.com{path}"
    try:
        r = httpx.get(url, params={"since": since}, headers=DEFAULT_HEADERS, timeout=15, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return [{"error": f"[github_trending] errore rete: {e}"}]

    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for repo in soup.select("article.Box-row")[:10]:
        h2 = repo.select_one("h2 a")
        if not h2 or not h2.get("href"):
            continue
        name = h2["href"].strip("/")
        desc_tag = repo.select_one("p")
        stars_tag = repo.select_one("a[href$='/stargazers']")
        out.append({
            "title": name,
            "url": f"https://github.com/{name}",
            "description": desc_tag.get_text(strip=True) if desc_tag else "",
            "stars": stars_tag.get_text(strip=True) if stars_tag else "?",
            "source": "github_trending",
        })
    return out


def rss_digest(feed_urls: Optional[List[str]] = None, hours: int = 3, max_items: int = 5) -> List[dict]:
    """Articoli da feed RSS/Atom nelle ultime N ore."""
    urls = feed_urls or DEFAULT_FEEDS
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    out = []
    for url in urls:
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            out.append({"error": f"{url} — errore parsing: {e}"})
            continue
        title_feed = feed.feed.get("title", url) if feed.feed else url
        count = 0
        for entry in feed.entries:
            published = entry.get("published_parsed") or entry.get("updated_parsed")
            if published:
                pub_dt = datetime(*published[:6], tzinfo=timezone.utc)
                if pub_dt < cutoff:
                    continue
            out.append({
                "title": entry.get("title", "(senza titolo)"),
                "url": entry.get("link", ""),
                "source": title_feed,
            })
            count += 1
            if count >= max_items:
                break
    return out


def web_search(query: str, max_results: int = 5) -> List[dict]:
    """Ricerca web generica DuckDuckGo, no key, best-effort."""
    try:
        from ddgs import DDGS

        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
    except Exception as e:
        return [{"error": f"[web_search] errore o rate limit: {e}"}]

    return [
        {
            "title": r.get("title", "(senza titolo)"),
            "url": r.get("href", ""),
            "description": (r.get("body") or "")[:280],
            "source": "web_search",
        }
        for r in results
    ]


YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
_youtube_key_warned = False  # log "chiave assente" una volta sola per processo, non a ogni query


def youtube_search(query: str, hours: int = 24, max_results: int = 10) -> List[dict]:
    """Video YouTube recenti via Data API v3 (endpoint search, order=date). Richiede
    YOUTUBE_API_KEY in .env: se manca, la fonte e' disattivata — una riga di log e lista
    vuota, senza errori ripetuti. Costo quota: 100 unita' per chiamata search, quindi il
    chiamante (scheduler) deve limitarsi a poche query per ciclo."""
    global _youtube_key_warned
    api_key = load_env().get("YOUTUBE_API_KEY")
    if not api_key:
        if not _youtube_key_warned:
            print("[youtube] YOUTUBE_API_KEY assente, fonte disattivata")
            _youtube_key_warned = True
        return []

    published_after = (datetime.now(timezone.utc) - timedelta(hours=hours)) \
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "order": "date",
        "publishedAfter": published_after,
        "maxResults": max_results,
        "key": api_key,
    }
    try:
        r = httpx.get(YOUTUBE_SEARCH_URL, params=params, timeout=15)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return [{"error": f"[youtube_search] errore rete/quota: {e}"}]

    out = []
    skipped_shorts = 0
    for it in r.json().get("items", []):
        video_id = (it.get("id") or {}).get("videoId")
        snippet = it.get("snippet") or {}
        if not video_id:
            continue
        # Filtro #shorts a monte (deciso 2026-07-03 su dati del collaudo: 10 item
        # #shorts nel DB, 5 finiti unavailable e 2 esclusi — bruciano cap deep senza
        # produrre nulla). Segnale: hashtag nel titolo/descrizione. I shorts non
        # taggati passano comunque; upgrade possibile con videos.list(contentDetails)
        # per filtrare su durata, costa 1 unita' quota per batch.
        text_blob = f"{snippet.get('title', '')} {snippet.get('description', '')}".lower()
        if "#short" in text_blob:
            skipped_shorts += 1
            continue
        out.append({
            "title": snippet.get("title", "(senza titolo)"),
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "description": (snippet.get("description") or "")[:280],
            "source": "youtube",
        })
    if skipped_shorts:
        print(f"[youtube_search] filtrati {skipped_shorts} #shorts a monte per '{query}'")
    return out


def score_relevance(title: str, description: str = "") -> tuple[int, list[str]]:
    """Punteggio 0-10 di un item rispetto all'ecosistema attivo (BRAIAN/Incentio/
    PolyPulse/GTM). Stessa euristica del tool MCP rank_relevance, isolata qui cosi'
    la usano sia lo scheduler (per marcare gli item in DB) sia l'endpoint di ricerca.

    IMPORTANTE: valuta title + description insieme. Molte repo GitHub trending hanno
    nomi generici (es. "zephyr-core") con la rilevanza vera solo nella descrizione
    ("multi-agent framework for Claude") — scorare solo il titolo le farebbe sparire.
    Il chiamante (scheduler.py) deve passare description quando disponibile
    (github_trending e web_search la restituiscono gia' nel dict item)."""
    low = f"{title} {description}".lower()
    score = 0
    reasons = []
    for project, kws in RELEVANCE_KEYWORDS.items():
        hits = [kw for kw in kws if kw in low]
        if hits:
            score += 3 + (len(hits) - 1)
            reasons.append(f"{project}:{','.join(hits)}")
    return min(score, 10), reasons
