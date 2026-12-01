"""Founder Radar — deep reading layer (secondo passaggio dopo il filtro keyword).

Prende un item sopravvissuto al colino keyword + il suo contenuto vero (articolo,
README, trascrizione — vedi content.py) e chiede a Sonnet di rileggere e ridecidere:
punteggio, riassunto denso basato sul contenuto letto, ed eventuale esclusione.

VINCOLO COSTI (non negoziabile): chiama SEMPRE `claude -p` via subprocess
(llm._call_cli), MAI l'API diretta anche se ANTHROPIC_API_KEY e' presente.
A 10-30 letture per ciclo l'API a consumo costa soldi veri; la CLI e' coperta
dalla sottoscrizione. L'API diretta resta riservata a /api/ask e ai summary
on-demand (llm.py, invariato).
"""

import json

from .llm import EDITORIAL_LINE, _call_cli

# Descrizioni brevi dei 4 progetti attivi: il punteggio del deep pass misura la
# rilevanza rispetto a QUESTI, non un generico "quanto e' interessante".
PROJECTS_BLOCK = """I 4 progetti attivi del founder (il punteggio misura la rilevanza per questi):
- BRAIAN: agente AI verticale / AI cofounder proattivo per piccole imprese (multi-agent,
  agentic AI, AI for SMB).
- Incentio: piattaforma per bandi/incentivi/grant alle PMI (stack Supabase, Next.js,
  DeepSeek; public grants, SME funding).
- PolyPulse: radar su prediction market (Polymarket, Kalshi), aggregazione news e alert
  via Telegram bot (DeepSeek, Groq).
- GTM machine: motore di outreach/lead generation (cold email, site generator per local
  business, Cloudflare Pages, Google Places API, web scraping).
Interessa anche l'infrastruttura comune (Claude Code, MCP, Anthropic, FastAPI, SQLite),
l'hardware AI (NVIDIA/AMD/GPU) e i tool di content AI (video/voice generation)."""

SYSTEM_PROMPT_DEEP = f"""Sei il deep reading layer di Founder Radar, un digest privato di
news AI/tech/GitHub per un founder. Un filtro keyword ha gia' selezionato questo item come
candidato; tu hai il contenuto vero (articolo integrale, README o trascrizione video) e
devi ridecidere punteggio, riassunto ed eventuale esclusione definitiva.

{PROJECTS_BLOCK}

{EDITORIAL_LINE}

Regole di giudizio:
- "score" (0-10) misura la rilevanza per i 4 progetti sopra, giudicata sul CONTENUTO
  letto, non sul titolo. Un titolo accattivante con contenuto vuoto merita un punteggio
  basso; un titolo anonimo con contenuto centrale per un progetto merita un punteggio alto.
- "verdict": "discard" SOLO se il contenuto non c'entra NIENTE con l'ecosistema descritto
  (es. gossip, sport, prodotto consumer irrilevante). Un item mediocre ma pertinente resta
  "keep" con punteggio basso — l'esclusione e' definitiva, usala con parsimonia.
- "summary": 2-3 frasi dense basate su cio' che hai letto davvero nel contenuto fornito.
- "reason": una riga che spiega il verdetto.
- Scrivi "summary" e "reason" in italiano (come il resto del digest), qualunque sia la
  lingua del contenuto letto.

Rispondi SEMPRE E SOLO con un oggetto JSON valido, nessun testo prima o dopo:
{{"score": 0, "summary": "string", "verdict": "keep" | "discard", "reason": "string"}}"""


def _parse_deep_json(raw):
    """Parsing robusto (stesso pattern di llm._parse_json_answer): JSON diretto, poi
    sottostringa {{...}}. Ritorna dict validato o None se non interpretabile."""
    text = (raw or "").strip()
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                data = None

    if not isinstance(data, dict):
        return None

    try:
        score = max(0, min(10, int(data.get("score"))))
    except (TypeError, ValueError):
        return None
    summary = data.get("summary")
    verdict = data.get("verdict")
    if not summary or not isinstance(summary, str) or verdict not in ("keep", "discard"):
        return None

    return {
        "score": score,
        "summary": summary.strip(),
        "verdict": verdict,
        "reason": str(data.get("reason") or "").strip() or "(nessuna motivazione fornita)",
    }


def deep_evaluate(item, content_text):
    """Fa leggere a Sonnet (via CLI, mai API) il contenuto vero di un item e ritorna
    {"score", "summary", "verdict", "reason"} oppure {"error": str} se la chiamata o il
    parsing falliscono. Non solleva mai eccezioni: il chiamante (scheduler) decide come
    degradare — tipicamente tiene score/summary del filtro keyword."""
    user_prompt = (
        f"ITEM (dal filtro keyword):\n"
        f"titolo: {item['title']}\n"
        f"url: {item['url']}\n"
        f"fonte: {item['source']}\n"
        f"punteggio keyword: {item['relevance_score']}/10 "
        f"(motivi: {', '.join(item.get('relevance_reasons') or []) or 'nessuno'})\n\n"
        f"CONTENUTO LETTO (troncato a ~8000 caratteri):\n{content_text}"
    )
    try:
        raw = _call_cli(SYSTEM_PROMPT_DEEP, user_prompt)
    except Exception as e:
        return {"error": f"chiamata CLI fallita: {e}"}

    parsed = _parse_deep_json(raw)
    if parsed is None:
        return {"error": f"output non interpretabile come JSON deep-pass: {raw[:200]}"}
    return parsed
