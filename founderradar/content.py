"""Founder Radar — estrazione contenuto per il deep reading layer.

Una sola funzione pubblica: fetch_content(url, source) -> {"text", "kind", "error"}.
Tre percorsi:
  - repo GitHub  -> README via raw.githubusercontent.com (HEAD, fallback master/main)
  - video YouTube -> trascrizione via youtube-transcript-api
  - tutto il resto -> testo integrale articolo via trafilatura

Degradazione pulita obbligatoria: paywall, 403, video senza sottotitoli, timeout ->
kind="unavailable" con il motivo in `error`. MAI un'eccezione che risale al chiamante,
MAI stringa vuota spacciata per contenuto valido.

Ogni esito "unavailable" porta anche `transient` (bool): True se vale la pena ritentare
in un ciclo successivo (rete, rate limit, IP bloccato), False se il motivo e' intrinseco
all'item (video senza sottotitoli, paywall, 404) e ritentare non cambierebbe nulla.
Il chiamante (scheduler._run_deep_pass) usa questo flag per la coda di retry.
"""

import random
import re
import time

import httpx

FETCH_TIMEOUT_S = 15
MAX_CHARS = 8000
DEFAULT_HEADERS = {"User-Agent": "Mozilla/5.0 (FounderRadar/1.0)"}

_GITHUB_REPO_RE = re.compile(r"^https?://github\.com/([^/]+)/([^/#?]+)")
_YOUTUBE_ID_RES = [
    re.compile(r"youtube\.com/watch\?.*v=([A-Za-z0-9_-]{11})"),
    re.compile(r"youtu\.be/([A-Za-z0-9_-]{11})"),
    re.compile(r"youtube\.com/shorts/([A-Za-z0-9_-]{11})"),
]

# YouTube ha bloccato l'IP dopo ~14 fetch di trascrizioni ravvicinati nel test reale del
# 02/07 (IpBlocked). Pacing minimo tra un fetch e il successivo, random per non essere
# un pattern troppo regolare. Stato a livello di modulo: vale per l'intero processo,
# indipendentemente da chi chiama fetch_content.
_YOUTUBE_MIN_GAP_RANGE_S = (6.0, 8.0)
_last_youtube_fetch_ts = None

# Eccezioni di youtube-transcript-api che significano "questo video non avra' mai una
# trascrizione", non "riprova piu' tardi" — l'unico caso in cui NON si ritenta.
_PERMANENT_TRANSCRIPT_ERRORS = {"TranscriptsDisabled", "NoTranscriptFound", "VideoUnavailable"}


def _unavailable(reason, transient=False):
    return {"text": None, "kind": "unavailable", "error": reason, "transient": transient}


def _ok(text, kind):
    return {"text": text[:MAX_CHARS], "kind": kind, "error": None, "transient": False}


def _youtube_video_id(url):
    for rx in _YOUTUBE_ID_RES:
        m = rx.search(url or "")
        if m:
            return m.group(1)
    return None


def is_youtube_url(url):
    """Wrapper pubblico: usato dallo scheduler per applicare il cap separato sulle
    trascrizioni YouTube dentro il cap generale del deep pass."""
    return _youtube_video_id(url) is not None


def _throttle_youtube():
    """Aspetta che sia passato un intervallo casuale (6-8s) dall'ultimo fetch di
    trascrizione YouTube in questo processo, prima di farne un altro."""
    global _last_youtube_fetch_ts
    now = time.monotonic()
    if _last_youtube_fetch_ts is not None:
        required_gap = random.uniform(*_YOUTUBE_MIN_GAP_RANGE_S)
        elapsed = now - _last_youtube_fetch_ts
        if elapsed < required_gap:
            time.sleep(required_gap - elapsed)
    _last_youtube_fetch_ts = time.monotonic()


def _fetch_github_readme(owner, repo):
    """README via raw.githubusercontent.com: prima HEAD (branch di default qualunque sia),
    poi master/main per repo che non risolvono HEAD."""
    last_err = "README non trovato"
    last_transient = False
    for ref in ("HEAD", "master", "main"):
        raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/README.md"
        try:
            r = httpx.get(raw_url, headers=DEFAULT_HEADERS, timeout=FETCH_TIMEOUT_S,
                          follow_redirects=True)
        except httpx.HTTPError as e:
            last_err = f"errore rete su {raw_url}: {e}"
            last_transient = True
            continue
        if r.status_code == 200 and r.text.strip():
            return _ok(r.text, "readme")
        last_err = f"HTTP {r.status_code} su {raw_url}"
        # 404 su tutti i branch tentati = il repo non ha README, motivo permanente.
        # 429/5xx = rate limit o problema momentaneo di GitHub, vale la pena ritentare.
        last_transient = r.status_code == 429 or r.status_code >= 500
    return _unavailable(f"[github] {last_err}", transient=last_transient)


def _fetch_youtube_transcript(video_id):
    _throttle_youtube()
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
        # Preferisce inglese/italiano, altrimenti la prima trascrizione disponibile.
        try:
            fetched = api.fetch(video_id, languages=["en", "it"])
        except Exception:
            listing = api.list(video_id)
            transcript = next(iter(listing))
            fetched = transcript.fetch()
        text = " ".join(snippet.text for snippet in fetched).strip()
        if not text:
            return _unavailable(f"[youtube] trascrizione vuota per video {video_id}")
        return _ok(text, "transcript")
    except Exception as e:
        # TranscriptsDisabled/NoTranscriptFound/VideoUnavailable = il video non avra' mai
        # sottotitoli, permanente. Tutto il resto (IpBlocked, timeout, rete) e' transitorio
        # — vale la pena ritentare in un ciclo successivo quando il blocco si scioglie.
        err_name = type(e).__name__
        transient = err_name not in _PERMANENT_TRANSCRIPT_ERRORS
        return _unavailable(f"[youtube] trascrizione non disponibile per {video_id}: "
                            f"{err_name}: {str(e)[:200]}", transient=transient)


def _fetch_article(url):
    try:
        import trafilatura

        try:
            r = httpx.get(url, headers=DEFAULT_HEADERS, timeout=FETCH_TIMEOUT_S,
                          follow_redirects=True)
        except httpx.HTTPError as e:
            return _unavailable(f"[article] errore rete: {e}", transient=True)
        if r.status_code != 200:
            # 403/404 = paywall o pagina sparita, permanente. 429/5xx = momentaneo.
            transient = r.status_code == 429 or r.status_code >= 500
            return _unavailable(f"[article] HTTP {r.status_code} (paywall/blocco probabile)",
                                transient=transient)

        text = trafilatura.extract(r.text, url=url, include_comments=False)
        if not text or not text.strip():
            # La pagina ha risposto 200 ma non c'e' testo estraibile (JS-only, paywall
            # soft): ripetere la stessa richiesta non cambia nulla, permanente.
            return _unavailable("[article] trafilatura non ha estratto testo "
                                "(paywall, pagina JS-only o contenuto non testuale)")
        return _ok(text.strip(), "article")
    except Exception as e:
        return _unavailable(f"[article] errore inatteso: {type(e).__name__}: {str(e)[:200]}",
                            transient=True)


def fetch_content(url, source):
    """Recupera il contenuto vero di un item. Ritorna sempre un dict
    {"text": str|None, "kind": "article"|"readme"|"transcript"|"unavailable", "error": str|None}.
    Non solleva mai eccezioni."""
    try:
        if not url:
            return _unavailable("url mancante")

        video_id = _youtube_video_id(url)
        if video_id:
            return _fetch_youtube_transcript(video_id)

        # Match sull'url e non su source == "github_trending": anche HN e web_search
        # possono linkare una repo, e il README e' comunque il contenuto giusto.
        gh = _GITHUB_REPO_RE.match(url)
        if gh:
            return _fetch_github_readme(gh.group(1), gh.group(2))

        return _fetch_article(url)
    except Exception as e:
        # Rete di sicurezza finale: qualunque cosa succeda, il chiamante riceve un dict.
        return _unavailable(f"errore inatteso in fetch_content: {type(e).__name__}: {str(e)[:200]}",
                            transient=True)
