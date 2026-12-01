"""Founder Radar — FastAPI app. Implementa CONTRACT_API.md e serve la webapp statica
(ui/) su "/". Bind SOLO su 127.0.0.1 e CORS ristretto a localhost: il server non ha
auth e usa ANTHROPIC_API_KEY, esporlo in LAN permetterebbe a chiunque di bruciare
crediti API via /api/ask.

USO:
  python app.py                       # dev, uvicorn con reload
  uvicorn app:app --host 127.0.0.1 --port 8000
"""

import os

from fastapi import BackgroundTasks, FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from founderradar import db, llm, scheduler
from founderradar.config import ROOT


class AskRequest(BaseModel):
    question: str
    item_ids: list[str] | None = None

app = FastAPI(title="Founder Radar API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

VALID_SOURCES = set(db.SOURCE_ALIASES.keys())


@app.get("/api/feed")
def api_feed(
    hours: int = Query(24, ge=1, description="Finestra temporale in ore"),
    min_score: int = Query(0, ge=0, le=10, description="Punteggio minimo di rilevanza"),
    source: str | None = Query(None, description="hn | github | rss | web"),
    include_excluded: int = Query(0, ge=0, le=1, description="1 = vista audit, include gli esclusi dal deep pass"),
):
    if source is not None and source not in VALID_SOURCES:
        return JSONResponse(
            status_code=400,
            content={"error": f"source '{source}' non valido. Valori ammessi: "
                               f"{sorted(VALID_SOURCES)}"},
        )
    try:
        conn = db.connect()
        try:
            items = db.get_feed(conn, hours=hours, min_score=min_score, source=source,
                                 include_excluded=bool(include_excluded))
        finally:
            conn.close()
        return items
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"[api_feed] errore DB: {e}"})


@app.get("/api/feed/{item_id}")
def api_feed_item(item_id: str):
    try:
        conn = db.connect()
        try:
            item = db.get_item(conn, item_id)
            if item is None:
                return JSONResponse(status_code=404, content={"error": f"item '{item_id}' non trovato"})
            if item["summary"] is None:
                summary = llm.summarize_item(item)
                db.set_summary(conn, item_id, summary)
                item["summary"] = summary
        finally:
            conn.close()
        return item
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"[api_feed_item] errore: {e}"})


@app.post("/api/ask")
def api_ask(body: AskRequest):
    try:
        return llm.ask(body.question, body.item_ids)
    except Exception as e:
        # llm.ask() non dovrebbe mai sollevare, ma se succede non e' un 500 muto.
        return {"answer": f"Errore interno inatteso in /api/ask: {e}", "sources": []}


def _run_scan_background():
    """Eseguito da BackgroundTasks dopo la risposta HTTP. Il lock e' gia' stato preso
    dall'endpoint prima di rispondere — qui gira la logica nuda e si rilascia sempre,
    successo o errore che sia (mai un giro che lascia il lock orfano per un'eccezione)."""
    try:
        scheduler.run_cycle()
    except Exception as e:
        print(f"[api_scan_trigger] errore nel giro in background: {e}")
    finally:
        conn = db.connect()
        db.release_scan_lock(conn)
        conn.close()


@app.post("/api/scan/trigger")
def api_scan_trigger(background_tasks: BackgroundTasks):
    try:
        conn = db.connect()
        try:
            acquired = db.try_acquire_scan_lock(conn)
        finally:
            conn.close()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"[api_scan_trigger] errore DB: {e}"})

    if not acquired:
        return {"status": "already_running"}

    background_tasks.add_task(_run_scan_background)
    return {"status": "started"}


@app.get("/api/stats")
def api_stats():
    try:
        conn = db.connect()
        try:
            stats = db.get_stats(conn)
        finally:
            conn.close()
        return stats
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"[api_stats] errore DB: {e}"})


# Serve la webapp statica (ui/) su "/". Registrato per ultimo cosi' le route /api/*
# sopra hanno priorita' sul mount.
ui_dir = os.path.join(ROOT, "ui")
if os.path.isdir(ui_dir):
    app.mount("/", StaticFiles(directory=ui_dir, html=True), name="ui")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
