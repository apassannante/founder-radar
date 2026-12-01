"""Database SQLite di Founder Radar: item raccolti (news/repo), meta scheduler.
Stesso pattern di polypulse/db.py: PRAGMA journal_mode=WAL, schema inizializzato una
sola volta per processo, thread-safe (una connessione per chiamata).
"""

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone

from .config import ROOT

DB_PATH = os.path.join(ROOT, "founderradar.db")

# Alias di fonte usati dal contratto API (?source=) -> valore/prefisso reale in colonna `source`.
SOURCE_ALIASES = {
    "hn": "hackernews",
    "hackernews": "hackernews",
    "github": "github_trending",
    "github_trending": "github_trending",
    "rss": "rss:",       # prefisso, i feed salvano "rss:<nome feed>"
    "youtube": "youtube",
    "web": "web_search",
    "web_search": "web_search",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id                  TEXT PRIMARY KEY,
    title               TEXT NOT NULL,
    url                 TEXT UNIQUE NOT NULL,
    source              TEXT NOT NULL,
    collected_at        TEXT NOT NULL,
    relevance_score     INTEGER DEFAULT 0,
    relevance_reasons   TEXT,               -- JSON list di stringhe
    summary             TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_collected_at ON items(collected_at);
CREATE INDEX IF NOT EXISTS idx_items_source ON items(source);

CREATE TABLE IF NOT EXISTS meta (
    key     TEXT PRIMARY KEY,
    value   TEXT
);
"""

# Colonne aggiunte dopo la prima release (deep reading layer): migrazione idempotente,
# ALTER TABLE con try/except su "duplicate column name" — i DB esistenti non si toccano
# nei dati, guadagnano solo le colonne nuove (NULL sulle righe vecchie).
MIGRATIONS = [
    "ALTER TABLE items ADD COLUMN deep_status TEXT",   # 'pending'|'done'|'unavailable'|'excluded'
    "ALTER TABLE items ADD COLUMN deep_reason TEXT",
    "ALTER TABLE items ADD COLUMN content_kind TEXT",  # 'article'|'readme'|'transcript'|'unavailable'
    # Coda di retry per gli 'unavailable' transitori (IP bloccato, rete, timeout):
    # deep_transient=1 finche' vale la pena ritentare, deep_retry_count conta i tentativi
    # falliti. DEFAULT 0 (non NULL) cosi' le righe pre-migrazione non hanno bisogno di
    # fallback IS NULL nelle query, a differenza delle 3 colonne sopra (senza DEFAULT).
    "ALTER TABLE items ADD COLUMN deep_retry_count INTEGER DEFAULT 0",
    "ALTER TABLE items ADD COLUMN deep_transient INTEGER DEFAULT 0",
    # Dedup dell'alert Telegram: un item puo' superare la soglia in un ciclo (deep pass
    # riuscito o retry riuscito) e restare sopra soglia nei cicli dopo — senza questo
    # flag verrebbe re-incluso nel riassunto di ogni giro finche' resta in DB.
    "ALTER TABLE items ADD COLUMN alerted INTEGER DEFAULT 0",
]

# Oltre questa soglia di tentativi falliti un item 'unavailable' transitorio smette di
# essere ritentato (deep_transient torna a 0) — resta unavailable in modo definitivo.
MAX_DEEP_RETRIES = 5

_init_lock = threading.Lock()
_initialized = False


def _init_db():
    """Schema una sola volta per processo."""
    global _initialized
    with _init_lock:
        if _initialized:
            return
        conn = sqlite3.connect(DB_PATH, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.executescript(SCHEMA)
        for stmt in MIGRATIONS:
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError as e:
                if "duplicate column name" not in str(e).lower():
                    raise
        conn.commit()
        conn.close()
        _initialized = True


def connect():
    _init_db()
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _row_to_item(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "url": row["url"],
        "source": row["source"],
        "collected_at": row["collected_at"],
        "relevance_score": row["relevance_score"],
        "relevance_reasons": json.loads(row["relevance_reasons"] or "[]"),
        "summary": row["summary"],
        "deep_status": row["deep_status"],
        "deep_reason": row["deep_reason"],
        "deep_transient": bool(row["deep_transient"]),
    }


def insert_item(conn, *, title, url, source, relevance_score=0, relevance_reasons=None, summary=None):
    """Inserisce un item, dedup per `url`. Ritorna (id, inserted: bool) — se l'url esiste
    gia', ritorna l'id esistente e inserted=False (non tocca i dati gia' salvati).

    INSERT OR IGNORE (atomico, sfrutta l'UNIQUE su url) invece di check-then-insert:
    scheduler e trigger manuale sono processi diversi, il check separato aveva una race
    che poteva far esplodere il secondo INSERT con IntegrityError."""
    item_id = str(uuid.uuid4())
    cur = conn.execute(
        "INSERT OR IGNORE INTO items (id, title, url, source, collected_at, relevance_score, "
        "relevance_reasons, summary, deep_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            item_id,
            title,
            url,
            source,
            datetime.now(timezone.utc).isoformat(),
            relevance_score,
            json.dumps(relevance_reasons or []),
            summary,
            "pending",
        ),
    )
    conn.commit()
    if cur.rowcount == 0:
        existing = conn.execute("SELECT id FROM items WHERE url = ?", (url,)).fetchone()
        return existing["id"], False
    return item_id, True


def get_item(conn, item_id):
    row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    return _row_to_item(row) if row else None


def set_summary(conn, item_id, summary):
    conn.execute("UPDATE items SET summary = ? WHERE id = ?", (summary, item_id))
    conn.commit()


def set_deep_result(conn, item_id, *, deep_status, deep_reason=None, content_kind=None,
                    relevance_score=None, summary=None, transient=False):
    """Salva l'esito del deep pass. score/summary vengono aggiornati solo se forniti
    (deep_status='unavailable' tiene quelli del filtro keyword).

    transient=True (solo insieme a deep_status='unavailable') incrementa deep_retry_count
    e tiene l'item eligibile per un nuovo tentativo nei cicli successivi (vedi
    get_deep_backlog), fino a MAX_DEEP_RETRIES — oltre, deep_transient torna a 0 e l'item
    smette di essere ritentato. Qualsiasi altro esito (done/excluded/unavailable
    permanente) azzera il contatore: l'item e' uscito dal circuito di retry."""
    sets = ["deep_status = ?", "deep_reason = ?", "content_kind = ?"]
    params = [deep_status, deep_reason, content_kind]
    if relevance_score is not None:
        sets.append("relevance_score = ?")
        params.append(relevance_score)
    if summary is not None:
        sets.append("summary = ?")
        params.append(summary)

    if deep_status == "unavailable" and transient:
        sets.append("deep_retry_count = COALESCE(deep_retry_count, 0) + 1")
        sets.append("deep_transient = CASE WHEN COALESCE(deep_retry_count, 0) + 1 >= "
                    f"{MAX_DEEP_RETRIES} THEN 0 ELSE 1 END")
    else:
        sets.append("deep_retry_count = 0")
        sets.append("deep_transient = 0")

    params.append(item_id)
    conn.execute(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", params)
    conn.commit()


def get_deep_backlog(conn, exclude_ids=(), limit=100):
    """Item da riprendere nei prossimi giri del deep pass: 'pending' mai tentati (saltati
    per i cap del ciclo precedente) + 'unavailable' con fallimento transitorio non ancora
    esaurito (deep_transient=1). Ordinati per meno tentativi prima, cosi' i mai-tentati
    (retry_count 0 di default) precedono chi ha gia' fallito almeno una volta."""
    query = ("SELECT id, title, url, source, relevance_score, relevance_reasons, deep_status "
             "FROM items WHERE (deep_status = 'pending' "
             "OR (deep_status = 'unavailable' AND deep_transient = 1))")
    params = []
    exclude_ids = list(exclude_ids)
    if exclude_ids:
        query += f" AND id NOT IN ({','.join('?' * len(exclude_ids))})"
        params.extend(exclude_ids)
    query += " ORDER BY COALESCE(deep_retry_count, 0) ASC, collected_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [
        {
            "id": r["id"], "title": r["title"], "url": r["url"], "source": r["source"],
            "relevance_score": r["relevance_score"],
            "relevance_reasons": json.loads(r["relevance_reasons"] or "[]"),
            "backlog_kind": "retry" if r["deep_status"] == "unavailable" else "pending",
        }
        for r in rows
    ]


def get_unalerted_hits(conn, min_score):
    """Item da alertare: SOLO deep_status='done' (letti e verificati dal deep pass) con
    score post-deep >= min_score, mai gia' alertati. Niente score keyword puro — un item
    mai letto (pending/unavailable/excluded) non genera mai un alert, anche con score
    keyword alto (falso positivo osservato dal vivo il 02/07: video spam a score 5 da
    keyword match, alertato perche' il deep pass non l'aveva ancora letto)."""
    rows = conn.execute(
        "SELECT id, title, url, relevance_score, relevance_reasons FROM items "
        "WHERE deep_status = 'done' AND relevance_score >= ? "
        "AND (alerted IS NULL OR alerted = 0)",
        (min_score,),
    ).fetchall()
    return [
        {
            "id": r["id"], "title": r["title"], "url": r["url"],
            "relevance_score": r["relevance_score"],
            "relevance_reasons": json.loads(r["relevance_reasons"] or "[]"),
        }
        for r in rows
    ]


def mark_alerted(conn, item_ids):
    """Segna gli item come gia' inclusi in un alert — non ripeterli nei cicli dopo,
    anche se restano deep_status='done' e sopra soglia per sempre."""
    item_ids = list(item_ids)
    if not item_ids:
        return
    placeholders = ",".join("?" * len(item_ids))
    conn.execute(f"UPDATE items SET alerted = 1 WHERE id IN ({placeholders})", item_ids)
    conn.commit()


def get_feed(conn, hours=24, min_score=0, source=None, include_excluded=False):
    """Item raccolti nelle ultime N ore, punteggio >= min_score, piu' recenti prima.
    `source` accetta gli alias del contratto (hn|github|rss|web) oltre ai valori reali.

    Gli item esclusi dal deep pass (verdict=discard) non appaiono per default —
    include_excluded=True toglie il filtro (vista audit, changelog 2026-07-03 di
    CONTRACT_API.md: ?include_excluded=1 li include con deep_status='excluded')."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    query = "SELECT * FROM items WHERE collected_at >= ? AND relevance_score >= ?"
    params = [cutoff, min_score]
    if not include_excluded:
        query += " AND (deep_status IS NULL OR deep_status != 'excluded')"

    if source:
        real = SOURCE_ALIASES.get(source, source)
        if real == "rss:":
            query += " AND source LIKE ?"
            params.append("rss:%")
        else:
            query += " AND source = ?"
            params.append(real)

    query += " ORDER BY collected_at DESC"
    rows = conn.execute(query, params).fetchall()
    return [_row_to_item(r) for r in rows]


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    conn.commit()


def get_stats(conn):
    """Per /api/stats: item nelle ultime 24h (totale e per fonte) + ultimo giro scheduler."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    rows = conn.execute(
        "SELECT source FROM items WHERE collected_at >= ?", (cutoff,)
    ).fetchall()

    by_source = {"hackernews": 0, "github_trending": 0, "rss": 0, "youtube": 0, "web_search": 0}
    for r in rows:
        s = r["source"]
        if s.startswith("rss:"):
            by_source["rss"] += 1
        elif s in by_source:
            by_source[s] += 1

    return {
        "last_cycle_at": get_meta(conn, "last_cycle_at"),
        "items_24h": len(rows),
        "by_source": by_source,
        "scan_in_progress": is_scan_in_progress(conn),
    }


# Guardia per un solo giro alla volta, condivisa tra il loop schedulato (scheduler.py, un
# processo) e il trigger manuale da /api/scan/trigger (app.py, un altro processo) — per
# questo vive nel meta DB e non in un threading.Lock in memoria, che non sarebbe visibile
# tra due processi diversi.
SCAN_LOCK_KEY = "scan_in_progress"
SCAN_LOCK_STARTED_KEY = "scan_started_at"
# Oltre questa soglia il lock si considera orfano (processo crashato). 60 e non 30:
# il deep pass legge fino a 25 item con una chiamata CLI ciascuno (timeout 90s l'una),
# un giro legittimo puo' superare i 30 minuti nel caso peggiore.
SCAN_LOCK_STALE_MINUTES = 60


def is_scan_in_progress(conn):
    if get_meta(conn, SCAN_LOCK_KEY, "0") != "1":
        return False
    started_raw = get_meta(conn, SCAN_LOCK_STARTED_KEY)
    if not started_raw:
        return True
    started = datetime.fromisoformat(started_raw)
    return (datetime.now(timezone.utc) - started) <= timedelta(minutes=SCAN_LOCK_STALE_MINUTES)


def try_acquire_scan_lock(conn):
    """Ritorna True se il lock e' stato preso, False se un giro e' gia' in corso
    (lock scaduto/orfano dopo SCAN_LOCK_STALE_MINUTES viene ripreso comunque)."""
    if is_scan_in_progress(conn):
        return False
    set_meta(conn, SCAN_LOCK_KEY, "1")
    set_meta(conn, SCAN_LOCK_STARTED_KEY, datetime.now(timezone.utc).isoformat())
    return True


def release_scan_lock(conn):
    set_meta(conn, SCAN_LOCK_KEY, "0")
