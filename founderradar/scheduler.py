"""Scheduler Founder Radar: il ciclo che alimenta DB e alert.

USO:
  python -m founderradar.scheduler --once    # un ciclo singolo (test / task pianificato)
  python -m founderradar.scheduler           # loop continuo ogni FOUNDERRADAR_CYCLE_HOURS ore (default 3)

Ogni ciclo: hn_search (query multiple) + github_trending + rss_digest + youtube_search
-> punteggio keyword subito -> salva in DB (dedup per url, score 0 scartati a monte)
-> deep reading layer sui candidati nuovi (score >= 1, max 25: contenuto vero + Sonnet
via CLI che ridecide punteggio/summary/esclusione), piu' un backlog di retry per gli
'unavailable' transitori dei cicli precedenti (IP YouTube bloccato, rete, timeout — max
db.MAX_DEEP_RETRIES tentativi, cap separato di 8 trascrizioni YouTube per ciclo con
pacing 6-8s tra un fetch e il successivo) -> alert riassuntivo via notify.py SOLO per
item con deep_status='done' (letti e verificati) e score >= ALERT_THRESHOLD, mai per
score keyword puro; dedup via db.alerted, mai lo stesso item due volte (non uno spam
per item).
Best-effort: una fonte giu' non blocca le altre; nessun 500/crash silenzioso, gli
errori vengono stampati per intero.
"""

import argparse
import os
import sys
import time
from datetime import datetime, timezone

from . import content, db, deep_pass, news_engine


def _safe_print(text):
    """Print robusto per testo di provenienza esterna (titoli, errori): la console
    Windows (cp1252) non codifica emoji/unicode arbitrario — stesso pattern di
    notify._safe_print. Trovato dal vivo: titolo YouTube con emoji ha fatto crashare
    un intero ciclo a meta' deep pass."""
    enc = sys.stdout.encoding or "utf-8"
    print(str(text).encode(enc, errors="replace").decode(enc))

HN_QUERIES = ["AI", "agent", "Claude", "MCP"]
GITHUB_TRENDING_LANGUAGES = ["", "python", "typescript"]
# score_relevance da' 3 + (n-1) per categoria: 7 richiederebbe 3 categorie nello stesso
# titolo, mai osservato su dati reali (max 6 su 90 item). 5 = due categorie forti.
ALERT_THRESHOLD = 5
DEFAULT_CYCLE_HOURS = 3
# Finestra di raccolta: 24h e non 3h, cosi' se il PC resta spento (notte, weekend corto)
# non si perde nulla — il dedup per url in db.insert_item assorbe le sovrapposizioni.
COLLECT_HOURS = 24
# Deep reading layer: solo i candidati sopravvissuti al filtro keyword (score >= 1),
# max 25 per ciclo, i piu' alti prima. Ogni lettura e' una chiamata `claude -p` (CLI,
# coperta dalla sottoscrizione — MAI API a consumo qui).
DEEP_PASS_MIN_SCORE = 1
DEEP_PASS_MAX_ITEMS = 25
# Cap separato SOLO per le trascrizioni YouTube, dentro il cap generale: nel test reale
# del 02/07 14 fetch ravvicinati hanno bloccato l'IP. 8 + pacing 6-8s tra un fetch e il
# successivo (content._throttle_youtube) restano ben dentro un comportamento umano.
YOUTUBE_TRANSCRIPT_CAP_PER_CYCLE = 8
# youtube_search costa 100 unita' di quota a chiamata (10.000/giorno gratuite):
# 3 query per ciclo = 2.400 unita'/giorno a ciclo 3h, largamente dentro quota.
YOUTUBE_QUERIES_PER_CYCLE = 3
NO_RSS_QUERY_IDX_KEY = "no_rss_query_idx"  # rotazione: una query NO_RSS_SEARCH_QUERIES per giro


def _send_alert(text):
    """Invia l'alert riassuntivo. Lazy-import di notify.py: se non esiste ancora (o e'
    rotto), non deve far cadere il ciclo — stampa a stdout e lo dice chiaramente."""
    try:
        from . import notify
    except ImportError as e:
        print(f"[scheduler] notify.py non disponibile ({e}), alert solo a schermo:")
        print(text)
        return "stdout(no-notify)"
    return notify.send(text)


def _ingest(conn, items, source_label, new_items, source_fn=None):
    """Salva una lista di item gia' normalizzati (title/url) in DB con punteggio subito
    calcolato. Ritorna (inseriti, scartati): scartati = item con score 0, che non
    vengono proprio salvati (rumore, quasi tutto web_search: homepage aziendali,
    articoli vecchi). Ogni item NUOVO inserito viene accodato a `new_items` — il deep
    pass e l'alert (post-deep) lavorano su quella lista.

    source_fn(it) -> stringa da salvare in `source`; default usa it["source"] cosi'
    com'e'. rss_digest ritorna il nome del feed in `source` (es. "The Verge"), che va
    prefissato "rss:" per rispettare il formato del contratto — vedi chiamata sotto."""
    if items and isinstance(items[0], dict) and "error" in items[0]:
        print(f"[cycle] {source_label} fallita: {items[0]['error']}")
        return 0, 0

    inserted = 0
    discarded = 0
    for it in items:
        if "error" in it:
            _safe_print(f"[cycle] {source_label} — item saltato per errore: {it['error']}")
            continue
        title = it.get("title") or "(senza titolo)"
        url = it.get("url") or ""
        if not url:
            continue
        score, reasons = news_engine.score_relevance(title, it.get("description", ""))
        if score == 0:
            discarded += 1
            continue
        source = source_fn(it) if source_fn else it.get("source", source_label)
        item_id, was_new = db.insert_item(
            conn,
            title=title,
            url=url,
            source=source,
            relevance_score=score,
            relevance_reasons=reasons,
        )
        if was_new:
            inserted += 1
            new_items.append({"id": item_id, "title": title, "url": url, "source": source,
                              "relevance_score": score, "relevance_reasons": reasons})
    return inserted, discarded


def _ingest_curated_youtube(conn, new_items):
    """Ingest dei canali YouTube curati a mano (news_engine.CURATED_YOUTUBE_FEEDS).
    NIENTE filtro keyword: sono canali gia' scelti dal founder, il colino li ucciderebbe
    (canali italiani, canali business senza keyword tech). Entrano con score 1,
    source='youtube', flag curated=True — il deep pass legge la trascrizione e decide
    punteggio vero, summary o esclusione. Ritorna il conteggio inseriti."""
    items = news_engine.rss_digest(feed_urls=news_engine.CURATED_YOUTUBE_FEEDS,
                                   hours=COLLECT_HOURS)
    inserted = 0
    for it in items:
        if "error" in it:
            _safe_print(f"[cycle] curated_youtube — item saltato per errore: {it['error']}")
            continue
        title = it.get("title") or "(senza titolo)"
        url = it.get("url") or ""
        if not url:
            continue
        channel = it.get("source", "canale curato")
        item_id, was_new = db.insert_item(
            conn,
            title=title,
            url=url,
            source="youtube",
            relevance_score=1,
            relevance_reasons=[f"curated:{channel}"],
        )
        if was_new:
            inserted += 1
            new_items.append({"id": item_id, "title": title, "url": url, "source": "youtube",
                              "relevance_score": 1,
                              "relevance_reasons": [f"curated:{channel}"],
                              "curated": True})
    return inserted


def _select_deep_candidates(conn, all_new):
    """Pool ordinato per il deep pass: item nuovi di QUESTO ciclo (priorita' massima),
    poi il backlog da db.get_deep_backlog (pending mai tentati + unavailable transitori
    dei cicli precedenti — gia' ordinato per meno tentativi prima). Applica il cap
    generale (DEEP_PASS_MAX_ITEMS) e quello separato sulle sole trascrizioni YouTube
    (YOUTUBE_TRANSCRIPT_CAP_PER_CYCLE): oltre il cap YouTube l'item resta nel suo stato
    attuale (pending o unavailable-transiente) e rientra nel pool di un ciclo successivo."""
    fresh = sorted(
        [i for i in all_new if i["relevance_score"] >= DEEP_PASS_MIN_SCORE],
        key=lambda x: (-x["relevance_score"], not x.get("curated")),
    )
    fresh_ids = {i["id"] for i in fresh}
    backlog = db.get_deep_backlog(conn, exclude_ids=fresh_ids, limit=DEEP_PASS_MAX_ITEMS)

    candidates = []
    youtube_count = 0
    skipped_youtube_cap = 0
    for it in fresh + backlog:
        if len(candidates) >= DEEP_PASS_MAX_ITEMS:
            break
        if content.is_youtube_url(it["url"]):
            if youtube_count >= YOUTUBE_TRANSCRIPT_CAP_PER_CYCLE:
                skipped_youtube_cap += 1
                continue
            youtube_count += 1
        candidates.append(it)
    return candidates, youtube_count, skipped_youtube_cap


def _run_deep_pass(conn, all_new):
    """Deep reading layer: per ogni candidato recupera il contenuto vero (content.py)
    e lo fa rileggere a Sonnet via CLI (deep_pass.py), poi aggiorna score/summary in DB
    e marca deep_status. L'alert (vedi run_cycle) legge lo stato finale dal DB dopo
    questa funzione, non da all_new — cosi' include anche i retry riusciti su item di
    cicli precedenti che qui non sono in all_new.

    Degradazione: contenuto unavailable o deep_evaluate fallito -> l'item tiene score e
    summary del filtro keyword, deep_status='unavailable'. Se il motivo e' transitorio
    (fetched["transient"]), l'item rientra nel backlog di un ciclo successivo (vedi
    _select_deep_candidates), fino a db.MAX_DEEP_RETRIES tentativi totali."""
    candidates, youtube_count, skipped_youtube_cap = _select_deep_candidates(conn, all_new)

    stats = {"candidates": len(candidates), "done": 0, "unavailable": 0, "excluded": 0,
             "youtube_fetched": youtube_count, "skipped_youtube_cap": skipped_youtube_cap,
             "retry_attempted": 0, "retry_succeeded": 0}
    for it in candidates:
        is_retry = it.get("backlog_kind") == "retry"
        if is_retry:
            stats["retry_attempted"] += 1

        fetched = content.fetch_content(it["url"], it["source"])
        if fetched["kind"] == "unavailable":
            stats["unavailable"] += 1
            db.set_deep_result(conn, it["id"], deep_status="unavailable",
                               deep_reason=fetched["error"], content_kind="unavailable",
                               transient=fetched.get("transient", False))
            tag = "transitorio, in coda" if fetched.get("transient") else "definitivo"
            _safe_print(f"[deep] unavailable ({tag}): '{it['title'][:60]}' — {fetched['error']}")
            continue

        result = deep_pass.deep_evaluate(it, fetched["text"])
        if "error" in result:
            stats["unavailable"] += 1
            db.set_deep_result(conn, it["id"], deep_status="unavailable",
                               deep_reason=f"deep_evaluate fallito: {result['error']}",
                               content_kind=fetched["kind"], transient=True)
            _safe_print(f"[deep] deep_evaluate fallito su '{it['title'][:60]}': {result['error']}")
            continue

        if is_retry:
            stats["retry_succeeded"] += 1

        if result["verdict"] == "discard":
            stats["excluded"] += 1
            db.set_deep_result(conn, it["id"], deep_status="excluded",
                               deep_reason=result["reason"], content_kind=fetched["kind"],
                               relevance_score=result["score"], summary=result["summary"])
            _safe_print(f"[deep] ESCLUSO '{it['title'][:60]}' — {result['reason']}")
        else:
            stats["done"] += 1
            db.set_deep_result(conn, it["id"], deep_status="done",
                               deep_reason=result["reason"], content_kind=fetched["kind"],
                               relevance_score=result["score"], summary=result["summary"])
            old = it["relevance_score"]
            it["relevance_score"] = result["score"]
            _safe_print(f"[deep] riscorato {old} -> {result['score']}/10 "
                        f"[{fetched['kind']}] '{it['title'][:60]}'")
    return stats


def run_cycle():
    """Un ciclo completo: raccolta multi-fonte -> DB -> alert riassuntivo se serve."""
    conn = db.connect()
    t0 = datetime.now(timezone.utc)
    print(f"\n=== FOUNDER RADAR — ciclo {t0.strftime('%Y-%m-%d %H:%M UTC')} ===")

    all_new = []  # tutti gli item NUOVI (non duplicati) del ciclo — input del deep pass
    counts = {"hackernews": 0, "github_trending": 0, "rss": 0, "youtube": 0, "web_search": 0}
    total_discarded = 0  # item con score 0 scartati prima del DB

    for q in HN_QUERIES:
        hits = news_engine.hn_search(q, hours=COLLECT_HOURS)
        n, d = _ingest(conn, hits, f"hn_search('{q}')", all_new)
        counts["hackernews"] += n
        total_discarded += d
        print(f"[cycle] hn_search('{q}'): {n} nuovi")

    for lang in GITHUB_TRENDING_LANGUAGES:
        repos = news_engine.github_trending(language=lang)
        label = f"github_trending(lang={lang or 'all'})"
        n, d = _ingest(conn, repos, label, all_new)
        counts["github_trending"] += n
        total_discarded += d
        print(f"[cycle] {label}: {n} nuovi")

    # Rotazione su NO_RSS_SEARCH_QUERIES (aziende senza RSS ufficiale: Mistral, Higgsfield,
    # ElevenLabs, Runway, Pika, Synthesia, HeyGen, Kling, Luma) — una per giro via
    # hn_search + web_search, non tutte insieme (evita di martellare DuckDuckGo ogni giro).
    no_rss_queries = news_engine.NO_RSS_SEARCH_QUERIES
    idx = int(db.get_meta(conn, NO_RSS_QUERY_IDX_KEY, 0) or 0) % len(no_rss_queries)
    rotation_query = no_rss_queries[idx]

    hits = news_engine.hn_search(rotation_query, hours=COLLECT_HOURS)
    n, d = _ingest(conn, hits, f"hn_search('{rotation_query}') [no-rss rotation]", all_new)
    counts["hackernews"] += n
    total_discarded += d
    print(f"[cycle] hn_search('{rotation_query}') [no-rss rotation]: {n} nuovi")

    web_hits = news_engine.web_search(rotation_query)
    n, d = _ingest(conn, web_hits, f"web_search('{rotation_query}') [no-rss rotation]", all_new)
    counts["web_search"] += n
    total_discarded += d
    print(f"[cycle] web_search('{rotation_query}') [no-rss rotation]: {n} nuovi")

    # YouTube Data API: 3 query per giro dalla stessa rotazione no-RSS (le aziende senza
    # feed ufficiale sono quelle per cui i video contano di piu'). Senza YOUTUBE_API_KEY
    # youtube_search ritorna [] con una riga di log, il ciclo non si accorge di niente.
    yt_queries = [no_rss_queries[(idx + k) % len(no_rss_queries)]
                  for k in range(YOUTUBE_QUERIES_PER_CYCLE)]
    for q in yt_queries:
        vids = news_engine.youtube_search(q, hours=COLLECT_HOURS)
        n, d = _ingest(conn, vids, f"youtube_search('{q}')", all_new)
        counts["youtube"] += n
        total_discarded += d
        if vids:
            print(f"[cycle] youtube_search('{q}'): {n} nuovi")

    db.set_meta(conn, NO_RSS_QUERY_IDX_KEY, (idx + 1) % len(no_rss_queries))

    articles = news_engine.rss_digest(hours=COLLECT_HOURS)
    n, d = _ingest(conn, articles, "rss_digest", all_new,
                   source_fn=lambda it: f"rss:{it.get('source', 'feed')}")
    counts["rss"] += n
    total_discarded += d
    print(f"[cycle] rss_digest: {n} nuovi")

    n = _ingest_curated_youtube(conn, all_new)
    counts["youtube"] += n
    print(f"[cycle] curated_youtube (canali scelti a mano, no filtro keyword): {n} nuovi")

    total_new = sum(counts.values())
    ingest_duration = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[cycle] totale nuovi item: {total_new} ({counts})")
    print(f"[cycle] item score-0 scartati (non salvati in DB): {total_discarded}")
    print(f"[cycle] ingest completato in {ingest_duration:.1f}s")

    # --- Deep reading layer: dopo l'ingest, prima dell'alert ---
    t_deep = datetime.now(timezone.utc)
    deep_stats = _run_deep_pass(conn, all_new)
    deep_duration = (datetime.now(timezone.utc) - t_deep).total_seconds()
    yt_note = (f", {deep_stats['skipped_youtube_cap']} in coda per cap YouTube"
               if deep_stats["skipped_youtube_cap"] else "")
    print(f"[deep] candidati: {deep_stats['candidates']} (youtube fetch: "
          f"{deep_stats['youtube_fetched']}{yt_note}) | letti+riscorati: {deep_stats['done']} | "
          f"unavailable: {deep_stats['unavailable']} | esclusi: {deep_stats['excluded']} | "
          f"retry: {deep_stats['retry_attempted']} tentati / {deep_stats['retry_succeeded']} riusciti | "
          f"durata deep pass: {deep_duration:.1f}s")

    # L'alert scatta SOLO per item verificati (deep_status='done') con score post-deep
    # >= ALERT_THRESHOLD, mai per score keyword puro — un item mai letto (pending,
    # unavailable, excluded) non arriva mai sul telefono, anche con score keyword alto.
    # Query diretta sul DB (non su all_new): include anche i retry riusciti in QUESTO
    # ciclo su item inseriti in cicli precedenti. dedup via alerted, mai due volte.
    alert_items = db.get_unalerted_hits(conn, ALERT_THRESHOLD)
    sent = "no-alert"
    if alert_items:
        lines = [f"<b>Founder Radar</b> — {len(alert_items)} item verificati "
                f"(>={ALERT_THRESHOLD}/10, letti dal deep pass)"]
        for i in sorted(alert_items, key=lambda x: -x["relevance_score"]):
            reasons = "; ".join(i["relevance_reasons"])
            lines.append(f"[{i['relevance_score']}/10] {i['title']}\n{i['url']}\n{reasons}")
        sent = _send_alert("\n\n".join(lines))
        db.mark_alerted(conn, [i["id"] for i in alert_items])
        print(f"[cycle] alert riassuntivo inviato via: {sent}")
    else:
        print(f"[cycle] nessun item verificato (deep_status=done) >= {ALERT_THRESHOLD}/10, nessun alert.")

    db.set_meta(conn, "last_cycle_at", t0.isoformat())
    duration = (datetime.now(timezone.utc) - t0).total_seconds()
    print(f"[cycle] completato in {duration:.1f}s (ingest {ingest_duration:.1f}s + "
          f"deep {deep_duration:.1f}s)")
    conn.close()
    return {"new_items": total_new, "alerted": len(alert_items), "alert_channel": sent,
            "deep": deep_stats}


def run_cycle_guarded():
    """Wrapper con lock condiviso (meta DB, vedi db.try_acquire_scan_lock) attorno a
    run_cycle(): usato dal loop schedulato e da --once. /api/scan/trigger in app.py
    gestisce il lock a modo suo (acquisizione sincrona + esecuzione in background), per
    questo chiama run_cycle() nudo invece di questa funzione — stesso lock, due percorsi
    d'ingresso, mai due giri sovrapposti."""
    conn = db.connect()
    acquired = db.try_acquire_scan_lock(conn)
    conn.close()
    if not acquired:
        print("[scheduler] un giro e' gia' in corso (manuale o schedulato), salto questo.")
        return {"status": "already_running"}
    try:
        result = run_cycle()
        result["status"] = "completed"
        return result
    finally:
        conn = db.connect()
        db.release_scan_lock(conn)
        conn.close()


def main():
    ap = argparse.ArgumentParser(description="Founder Radar scheduler")
    ap.add_argument("--once", action="store_true", help="Esegue un solo ciclo ed esce")
    ap.add_argument("--test-alert", action="store_true",
                    help="Invia un messaggio di prova reale via notify.py ed esce")
    args = ap.parse_args()

    if args.test_alert:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        channel = _send_alert(f"<b>Founder Radar</b> — messaggio di prova ({ts}). "
                              f"Se lo leggi su Telegram, il canale alert funziona.")
        print(f"[scheduler] test alert inviato via: {channel}")
        return

    if args.once:
        run_cycle_guarded()
        return

    cycle_hours = max(1, int(os.environ.get("FOUNDERRADAR_CYCLE_HOURS", DEFAULT_CYCLE_HOURS)))
    interval = cycle_hours * 3600
    print(f"[scheduler] avviato, ciclo ogni {cycle_hours}h. Ctrl+C per fermare.")
    while True:
        try:
            run_cycle_guarded()
        except KeyboardInterrupt:
            print("\n[scheduler] fermato.")
            return
        except Exception as e:
            print(f"[scheduler] errore nel ciclo (continuo): {e}")
        time.sleep(interval)


if __name__ == "__main__":
    main()
