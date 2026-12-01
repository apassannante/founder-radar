"""Notifiche Founder Radar. Canale primario: Telegram. Fallback: stdout (dry-run).
Stesso pattern di polypulse/notify.py — solo alert riassuntivi (mai il digest completo,
quello vive nella webapp).

Setup Telegram:
  1. Su Telegram cerca @BotFather -> /newbot -> ottieni il token (bot DEDICATO
     founder-radar, non riusare quello di altri progetti)
  2. Crea un canale/gruppo, aggiungi il bot come admin
  3. In .env:  TELEGRAM_BOT_TOKEN=...  e  TELEGRAM_CHAT_ID=...
Senza credenziali gli alert vengono stampati a terminale, niente si perde.
"""

import sys

import httpx

from .config import load_env

TG_API = "https://api.telegram.org"
MAX_CHUNK = 4000  # Telegram limita i messaggi a 4096 caratteri


def _safe_print(text):
    """Print robusto: la console Windows (cp1252) non codifica tutti gli unicode."""
    enc = sys.stdout.encoding or "utf-8"
    print(text.encode(enc, errors="replace").decode(enc))


def _strip_html(text):
    return text.replace("<b>", "").replace("</b>", "")


def _chunk_text(text, limit=MAX_CHUNK):
    """Spezza il messaggio sui confini "\\n\\n" (i separatori tra item dell'alert)
    invece che a caratteri fissi: un taglio cieco puo' spezzare un tag <b> a meta'
    e Telegram rifiuta il messaggio (parse_mode=HTML). Se un singolo blocco supera
    da solo il limite (mai visto con item reali), fallback al taglio duro."""
    if len(text) <= limit:
        return [text]
    chunks = []
    current = ""
    for block in text.split("\n\n"):
        candidate = block if not current else current + "\n\n" + block
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
        while len(block) > limit:
            chunks.append(block[:limit])
            block = block[limit:]
        current = block
    if current:
        chunks.append(current)
    return chunks


def send(text):
    """Invia su Telegram se configurato, altrimenti stampa (dry-run).
    Ritorna il canale usato: 'telegram' o 'stdout'. Best-effort: se l'invio Telegram
    fallisce (rete, token invalido...), non perde il messaggio — lo stampa e lo dice."""
    env = load_env()
    token = env.get("TELEGRAM_BOT_TOKEN")
    chat_id = env.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        _safe_print("\n[notify:dry-run] TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID mancanti in .env — "
                     "stampo l'alert qui invece di perderlo:\n" + _strip_html(text) + "\n")
        return "stdout"

    chunks = _chunk_text(text)
    for idx, chunk in enumerate(chunks, 1):
        try:
            r = httpx.post(
                f"{TG_API}/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": chunk,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": False,
                },
                timeout=15,
            )
            r.raise_for_status()
        except httpx.HTTPError as e:
            print(f"[notify] invio Telegram fallito (chunk {idx}/{len(chunks)}): {e}. "
                  f"Fallback stdout per il resto del messaggio:")
            _safe_print(_strip_html("\n\n".join(chunks[idx - 1:])))
            return "stdout"

    return "telegram"
