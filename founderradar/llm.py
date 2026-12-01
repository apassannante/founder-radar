"""Founder Radar — layer LLM per POST /api/ask e per il riassunto on-demand di
GET /api/feed/{id}.

Provider: se ANTHROPIC_API_KEY e' compilata in .env, chiama l'API diretta (piu'
affidabile per output strutturato). Altrimenti riusa l'abbonamento Claude Code via
`claude -p` in subprocess — stesso trucco della GTM machine, costo zero perche' non
passa dall'API a consumo. Se entrambe le vie falliscono, lo dice esplicitamente:
mai una risposta finta, mai un'eccezione che risale fino a app.py.
"""

import json
import subprocess

from . import db
from .config import load_env

MODEL_API = "claude-sonnet-5"     # id modello per l'API diretta (Anthropic SDK)
MODEL_CLI = "sonnet"              # alias modello per `claude --model`
CLI_TIMEOUT_S = 90

# Nessun tool: e' una chiamata di puro Q&A testuale, non deve toccare filesystem/rete/bash.
CLI_DISALLOWED_TOOLS = "Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,NotebookEdit,Agent"

# Copiata verbatim da CONTRACT_API.md, sezione "Linea editoriale" — e' un vincolo tecnico
# su cosa il modello ha il permesso di scrivere, non un generico "sii oggettivo".
EDITORIAL_LINE = """Linea editoriale (frozen — "media oggettivo, mai hype"). Vale per la
risposta che stai per scrivere. Non e' stile, e' un vincolo tecnico su cosa hai il permesso
di scrivere:
- Nessun hot-take, nessuna opinione tua travestita da fatto. Il "cosa significa per me da
  founder" lo fa chi legge, non tu.
- Ogni claim ancorato a una fonte citata (l'id/url dell'item di contesto da cui viene). Se
  non c'e' una fonte verificabile dietro un'affermazione, non la scrivere.
- Se un item e' hype/annuncio non ancora verificato (lancio senza dati, claim di benchmark
  non riproducibile), segnalalo esplicitamente come tale — non trattarlo come notizia
  accertata.
- Tono denso, editoriale, zero clickbait. Frasi che informano, non frasi che agganciano.
- Se non sai/non hai abbastanza contesto: dillo. Mai inventare per riempire una risposta."""

SYSTEM_PROMPT_ASK = f"""Sei il layer di risposta di Founder Radar, un digest privato di news
AI/tech/GitHub per un founder (progetti attivi: BRAIAN, Incentio, PolyPulse, GTM machine).

{EDITORIAL_LINE}

Rispondi SEMPRE E SOLO con un oggetto JSON valido, nessun testo prima o dopo, in questo
formato esatto:
{{"answer": "string", "sources": ["id1", "id2"]}}
`sources` deve contenere solo gli id degli item di contesto forniti che hai davvero usato
per costruire la risposta. Se non ne hai usato nessuno, sources e' una lista vuota — non
inventare id."""

SYSTEM_PROMPT_SUMMARY = f"""Sei il layer di riassunto di Founder Radar.

{EDITORIAL_LINE}

Riassumi l'item in 2-3 frasi dense. Hai solo titolo/url/fonte, non il testo completo
dell'articolo: se non basta per un riassunto affidabile sul contenuto, dillo esplicitamente
(es. "titolo non sufficiente a valutare il contenuto, verificare alla fonte") invece di
inventare dettagli che non hai letto. Rispondi con testo semplice, non JSON."""


def _build_context_block(items):
    if not items:
        return "Nessun item di contesto disponibile."
    lines = []
    for it in items:
        line = (f"- id={it['id']} | fonte={it['source']} | punteggio={it['relevance_score']}/10\n"
                f"  titolo: {it['title']}\n  url: {it['url']}")
        if it.get("summary"):
            line += f"\n  summary gia' salvata: {it['summary']}"
        lines.append(line)
    return "\n".join(lines)


def _gather_context(conn, item_ids):
    """item_ids esplicito -> quegli item (segnala quelli mancanti). Altrimenti contesto
    generale: i piu' rilevanti delle ultime 24h."""
    if item_ids:
        items, missing = [], []
        for iid in item_ids:
            it = db.get_item(conn, iid)
            (items if it else missing).append(it or iid)
        return items, missing
    return db.get_feed(conn, hours=24, min_score=4)[:20], []


def _call_api(system_prompt, user_prompt, api_key):
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=MODEL_API,
        max_tokens=1024,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    return "".join(block.text for block in resp.content if block.type == "text")


def _call_cli(system_prompt, user_prompt):
    # --flag=value (non --flag value): --disallowed-tools e --system-prompt sono variadic
    # e altrimenti "mangiano" il prompt posizionale che segue come se fosse altro valore.
    # --settings='{"hooks": {}}' azzera gli hook utente (es. caveman mode) per questa
    # sessione headless: le risposte /api/ask non devono ereditare preferenze di stile
    # della sessione terminale di chi usa Claude Code in questo PC.
    cmd = [
        "claude", "-p",
        f"--model={MODEL_CLI}",
        f"--system-prompt={system_prompt}",
        "--output-format=text",
        f"--disallowed-tools={CLI_DISALLOWED_TOOLS}",
        '--settings={"hooks": {}}',
        user_prompt,
    ]
    # encoding esplicito: `claude` emette UTF-8, ma text=True senza encoding decodifica
    # con la codepage di sistema (cp1252 su Windows) e corrompe i non-ASCII nelle summary
    # (es. "â€"" al posto del trattino lungo). errors="replace" per non crashare mai.
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=CLI_TIMEOUT_S)
    if result.returncode != 0:
        raise RuntimeError(f"'claude -p' uscito con codice {result.returncode}: "
                            f"{result.stderr.strip()[:300] or '(nessun stderr)'}")
    if not result.stdout.strip():
        raise RuntimeError("'claude -p' non ha restituito output")
    return result.stdout.strip()


def _call_llm(system_prompt, user_prompt):
    """Prova API diretta (se configurata) poi CLI. Ritorna (testo, errori_accumulati)."""
    env = load_env()
    api_key = env.get("ANTHROPIC_API_KEY")
    errors = []

    if api_key:
        try:
            return _call_api(system_prompt, user_prompt, api_key), errors
        except Exception as e:
            errors.append(f"API diretta fallita: {e}")

    try:
        return _call_cli(system_prompt, user_prompt), errors
    except Exception as e:
        errors.append(f"'claude -p' fallito: {e}")
        return None, errors


def _parse_json_answer(raw, valid_ids):
    text = raw.strip()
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

    if not isinstance(data, dict) or "answer" not in data:
        # Fallback onesto: il testo grezzo come risposta, nessuna fonte perche' non
        # possiamo verificare cosa abbia effettivamente citato.
        return {"answer": text, "sources": []}

    sources = [s for s in (data.get("sources") or []) if s in valid_ids]
    return {"answer": data["answer"], "sources": sources}


def ask(question, item_ids=None):
    """Risponde a una domanda con contesto dagli item raccolti (o dagli item_ids
    espliciti). Non solleva mai eccezioni: in caso di fallimento totale ritorna una
    risposta che spiega l'errore, mai un 500 e mai contenuto inventato."""
    if not question or not question.strip():
        return {"answer": "Domanda vuota, non c'e' niente a cui rispondere.", "sources": []}

    conn = db.connect()
    try:
        items, missing = _gather_context(conn, item_ids)
    finally:
        conn.close()

    valid_ids = {it["id"] for it in items}
    user_prompt = f"Domanda: {question}\n\nContesto (item raccolti da Founder Radar):\n" \
                  f"{_build_context_block(items)}"
    if missing:
        user_prompt += f"\n\n(Nota: questi item_ids richiesti non esistono nel DB: {missing})"

    raw, errors = _call_llm(SYSTEM_PROMPT_ASK, user_prompt)
    if raw is None:
        detail = " | ".join(errors)
        return {"answer": f"Non sono riuscito a generare una risposta ({detail}). "
                           f"Configura ANTHROPIC_API_KEY in .env oppure verifica che il comando "
                           f"'claude' sia installato e autenticato.", "sources": []}

    return _parse_json_answer(raw, valid_ids)


def summarize_item(item):
    """Riassunto on-demand per /api/feed/{id}. Ritorna sempre una stringa: in caso di
    fallimento, un messaggio d'errore esplicito invece di una stringa vuota o finta."""
    user_prompt = f"titolo: {item['title']}\nurl: {item['url']}\nfonte: {item['source']}"
    raw, errors = _call_llm(SYSTEM_PROMPT_SUMMARY, user_prompt)
    if raw is None:
        return f"[llm] impossibile generare il riassunto ({' | '.join(errors)})."
    return raw
