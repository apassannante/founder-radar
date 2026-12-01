# Architettura di Sistema — Founder Radar

Founder Radar è un sistema integrato progettato come compagno 24/7 per monitorare e approfondire le novità in ambito AI, tecnologia e sviluppo software, filtrandole per rilevanza rispetto ad aree di business specifiche (BRAIAN, Incentio, PolyPulse, GTM).

L'architettura è divisa in due canali di output principali:
1. **Canale Principale (Webapp)**: Un'applicazione web ospitata localmente per consultare il feed completo, visualizzare i dettagli degli articoli estratti e interagire con l'assistente AI.
2. **Canale di Notifica (Telegram)**: Un bot dedicato per l'invio di alert di riepilogo in tempo reale per le sole notizie ad altissimo impatto strategico (punteggio di rilevanza ≥ 7).

---

## Componenti Principali e Organizzazione delle Cartelle

Il codebase è organizzato come segue:

```
founder-radar/
├── founderradar/               # Core Logica & Moduli Python
│   ├── __init__.py
│   ├── config.py               # Path root e configurazioni ambientali
│   ├── db.py                   # Gestione database SQLite (WAL) e migrazioni
│   ├── news_engine.py          # Script di estrazione fonti e calcolo dello score primario
│   ├── scheduler.py            # Servizio in loop per l'ingestione periodica (ogni 3 ore)
│   ├── notify.py               # Modulo di messaggistica integrato con Telegram Bot API
│   └── llm.py                  # Layer di discussione AI (/api/ask) con Claude Sonnet
│
├── mcp_server/                 # Integrazione MCP per query ad-hoc
│   ├── server.py               # Strumenti registrati (hn_search, github_trending, ecc.)
│   └── requirements.txt
│
├── ui/                         # Frontend Statico (Vanilla HTML/JS/CSS)
│   ├── css/
│   │   └── style.css           # Design System & stili per desktop, tablet e mobile
│   ├── js/
│   │   ├── api.js              # Client API relativo (/api) con fallback mock
│   │   ├── mockData.js         # Dati statici per test offline
│   │   └── app.js              # Logica applicativa e gestione eventi DOM
│   └── index.html              # Layout HTML a 3 pannelli
│
├── app.py                      # Server FastAPI e mount del frontend statico
├── launch-radar.bat            # Script batch per lanciare la console MCP ad-hoc
├── requirements.txt            # Dependency backend
└── founderradar.db             # Database SQLite locale (incluso in .gitignore)
```

---

## Database SQLite (`founderradar.db`)

Il database è gestito tramite il driver standard `sqlite3` in Python ed implementa un pattern a connessioni singole thread-safe, con abilitazione forzata della modalità **WAL (Write-Ahead Logging)** per evitare lock in scrittura e consentire letture parallele veloci.

### Schema della Tabella `items`
Rappresenta tutti gli elementi raccolti da HackerNews, GitHub, Feed RSS o Ricerche Web:

| Colonna | Tipo | Descrizione |
| :--- | :--- | :--- |
| `id` | TEXT (PK) | Identificativo univoco UUID generato all'inserimento |
| `title` | TEXT | Titolo originale dell'articolo o della repository |
| `url` | TEXT (UNIQUE) | Collegamento URL originale (chiave di deduplicazione) |
| `source` | TEXT | Identificativo della sorgente (es. `hackernews`, `github_trending`, `rss:<nome_feed>`) |
| `collected_at` | TEXT | Timestamp ISO in UTC del momento dell'ingestione |
| `relevance_score` | INTEGER | Punteggio da 0 a 10 calcolato rispetto all'interesse per i progetti |
| `relevance_reasons` | TEXT | JSON string rappresentante la lista dei motivi (es. `["braian:ai agent"]`) |
| `summary` | TEXT | Sommario editoriale generato dal deep pass dell'LLM (nullable) |
| `deep_status` | TEXT | Stato di lettura e arricchimento del deep pass (`pending`, `done`, `unavailable`, `excluded`, `null`) |
| `deep_reason` | TEXT | Descrizione testuale dell'esito o del fallimento del deep pass (es. errore o motivazione esclusione) |
| `content_kind` | TEXT | Tipologia di contenuto analizzato (`article`, `readme`, `transcript`, `unavailable`) |
| `deep_retry_count` | INTEGER | Numero di tentativi effettuati in caso di errore transitorio |
| `deep_transient` | INTEGER | Flag (0 o 1) che indica se il fallimento è transitorio e l'item deve essere riprovato |
| `alerted` | INTEGER | Flag (0 o 1) per tenere traccia delle notifiche già inviate su Telegram |

### Schema della Tabella `meta`
Conserva variabili di stato globali del sistema (es. data dell'ultimo ciclo eseguito o stato del lock di scansione in corso).

---

## Server MCP (`mcp_server/server.py`)

Espone 6 strumenti per l'esecuzione di interrogazioni manuali e comandi rapidi da terminale tramite l'interfaccia di Claude Code:
1. `hn_search(query)`: Cerca item specifici su HackerNews.
2. `github_trending(language)`: Estrae le repository di tendenza del giorno.
3. `rss_digest()`: Analizza i feed RSS configurati nel sistema.
4. `web_search(query)`: Esegue una ricerca web ad-hoc via DuckDuckGo.
5. `rank_relevance(title, description)`: Forza il calcolo della rilevanza per una coppia titolo/descrizione.
6. `send_telegram(message)`: Invia un messaggio ad-hoc al canale configurato.

Il server è registrato nel sistema locale tramite il file di configurazione del progetto `.mcp.json`.
