"""Pigeon Brothers Studio API. Run: uvicorn main:app --reload --port 8000"""

import datetime
import random
import time

import numpy as np
import ollama
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

import chat
import db
import recommender as rec
import vibes
from config import EMBED_MODEL, KEEP_ALIVE, OMDB_API_KEY

app = FastAPI(title="Pigeon Brothers Studio")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
db.init()


class Filters(BaseModel):
    max_runtime: int | None = None
    min_year: int | None = None
    max_year: int | None = None
    min_rating: float | None = None
    genres: list[str] = []
    exclude_genres: list[str] = []
    exclude_themes: list[str] = []
    country: str | None = None
    language: str | None = None
    person: str | None = None
    max_cert: str | None = None


def active(f: Filters) -> dict:
    return {k: v for k, v in f.model_dump().items() if v}


class RecommendIn(BaseModel):
    mode: str = "mood"             # mood | zodiac | test | watched
    text: str = ""                 # English taste summary
    said: str = ""                 # the viewer's own words
    zodiac: str | None = None
    answers: dict[str, str] = {}
    filters: Filters = Filters()   # derived from the chat: soft ones may be loosened
    locked: Filters = Filters()    # set in the filter panel: never loosened
    exclude_ids: list[str] = []
    count: int = 3
    lang: str = ""
    model: str | None = None
    web: bool = True
    archetype: str = ""


class ChatIn(BaseModel):
    action: str = "answer"         # start | answer | refine | pick
    text: str = ""
    chip_id: str = ""
    state: dict = {}
    flow: str = "normal"           # normal | undecided
    lang: str = ""
    ui_filters: Filters = Filters()


class FeedbackIn(BaseModel):
    title_id: str
    title: str = ""
    action: str                    # watchlist | unwatchlist | watched | unwatched | dislike | swap
    card: dict | None = None


@app.get("/api/health")
def health():
    try:
        n, certs = rec.index_size(), rec.has_certs()
    except Exception:  # noqa: BLE001
        n, certs = 0, False
    try:
        web_reason = rec.web_status()
    except Exception:  # noqa: BLE001
        web_reason = "offline"
    return {"model": rec.pick_model(), "titles": n, "has_certs": certs,
            "web_ready": web_reason == "ok", "web_reason": web_reason}


@app.get("/api/models")
def models():
    return {"models": rec.chat_models(), "default": rec.pick_model()}


@app.get("/api/facets")
def facets():
    try:
        return rec.facets()
    except Exception as err:  # noqa: BLE001
        raise HTTPException(503, f"Film index not ready: run python ingest.py ({err})") from err


@app.get("/api/people")
def people(q: str):
    try:
        return rec.people_search(q)
    except Exception:  # noqa: BLE001
        return []


@app.get("/api/titles")
def titles(q: str):
    try:
        return rec.titles_search(q)
    except Exception:  # noqa: BLE001
        return []


@app.get("/api/poster/{title_id}")
def poster(title_id: str):
    path = rec.ensure_poster(title_id)
    if not path:
        raise HTTPException(404, "No poster")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/ai-check")
def ai_check(model: str | None = None):
    out = {"ollama": False, "model": None, "chat_ms": None, "embed_ms": None, "titles": 0, "error": ""}
    try:
        ollama.list()
        out["ollama"] = True
    except Exception:  # noqa: BLE001
        out["error"] = "Ollama is not reachable. Start the Ollama app."
        return out
    chosen = rec.pick_model(model)
    out["model"] = chosen
    problems = []
    if not chosen:
        problems.append("No chat model installed. Run: ollama pull qwen2.5:7b")
    else:
        try:
            t = time.time()
            ollama.chat(model=chosen, messages=[{"role": "user", "content": "Reply with the single word OK."}],
                        options={"num_predict": 5}, keep_alive=KEEP_ALIVE)
            out["chat_ms"] = int((time.time() - t) * 1000)
        except Exception as err:  # noqa: BLE001
            problems.append(f"Chat model failed: {err}")
    try:
        t = time.time()
        ollama.embed(model=EMBED_MODEL, input="test")
        out["embed_ms"] = int((time.time() - t) * 1000)
    except Exception:  # noqa: BLE001
        problems.append(f"Embedding model missing. Run: ollama pull {EMBED_MODEL}")
    try:
        out["titles"] = rec.index_size()
    except Exception:  # noqa: BLE001
        problems.append("Film index not built. Run: python ingest.py")
    out["error"] = " ".join(problems)
    return out


@app.post("/api/chat")
def chat_endpoint(body: ChatIn):
    lang = body.lang or rec.detect_lang(body.text) or "English"
    try:
        return chat.run(body.action, body.text, body.chip_id, body.state, lang,
                        active(body.ui_filters), body.flow)
    except Exception as err:  # noqa: BLE001
        raise HTTPException(503, f"Film index not ready: run python ingest.py ({err})") from err


@app.post("/api/recommend")
def recommend(body: RecommendIn):
    model = rec.pick_model(body.model)
    if not model:
        raise HTTPException(503, "No chat model found. Run: ollama pull qwen2.5:7b")

    soft, locked = active(body.filters), active(body.locked)
    filters = {**soft, **locked}
    locked_keys = set(locked) | {k for k in soft if k in rec.HARD}
    archetype, said = body.archetype, body.said
    lang = body.lang or rec.detect_lang(said or body.text) or "English"

    if body.mode == "watched":
        entries = db.items("watched")
        vec, names = rec.watched_vector(entries) if entries else (None, [])
        if vec is None:
            raise HTTPException(400, "NO_WATCHED")
        english = "Films similar in feel to ones the viewer already watched and liked: " + ", ".join(names[:8])
        archetype = archetype or "The Seasoned Cinephile"
        said = said or ", ".join(names[:5])
    else:
        if body.mode == "test":
            query, test_filters, test_arch = vibes.from_test(body.answers)
            soft = {**test_filters, **soft}
            filters = {**soft, **locked}
            archetype = archetype or test_arch
        elif body.mode == "zodiac":
            query = f"{vibes.from_zodiac(body.zodiac or '')} {body.text}".strip()
        else:
            query = body.text.strip()
        if not query:
            raise HTTPException(400, "Empty request")
        english = rec.to_english(query, model)[-600:]
        vec = rec.embed_query(english)

    exclude = set(body.exclude_ids) | db.excluded_ids()
    excluded_movies_fn = getattr(db, "excluded_movies", None)
    excluded_movies = excluded_movies_fn() if callable(excluded_movies_fn) else []
    try:
        gather_args = (
            vec, filters, locked_keys, exclude, body.count,
            body.web,
        )
        if excluded_movies:
            cands, dropped, used_web, web_note = rec.gather(
                *gather_args,
                k=max(8, body.count * 2),
                excluded_movies=excluded_movies,
            )
        else:
            cands, dropped, used_web, web_note = rec.gather(
                *gather_args, k=max(8, body.count * 2)
            )
    except Exception as err:  # noqa: BLE001
        raise HTTPException(503, f"Film index not ready: run python ingest.py ({err})") from err
    if not cands:
        raise HTTPException(404, {
            "code": "NO_MATCH",
            "web": web_note,
            "relaxed": bool(dropped),
            "dropped": dropped,
        })

    intro, picks = rec.choose(english, said, cands, model, lang, body.count)
    return {
        "archetype": archetype or vibes.DEFAULT_ARCHETYPE,
        "intro": intro,
        "relaxed": bool(dropped),
        "dropped": dropped,
        "used_web": used_web,
        "query": english,
        "picks": [rec.card(p, i) for i, p in enumerate(picks)],
        "ticket": {
            "date": datetime.date.today().isoformat(),
            "seat": f"ROW: {random.choice('ABCDEFGH')} - SEAT: {random.randint(1, 24)}",
        },
    }


@app.get("/api/imdb")
def imdb(imdb_id: str):
    return {"rating": rec.imdb_rating(imdb_id), "enabled": bool(OMDB_API_KEY)}


@app.get("/api/buzz")
def buzz(title: str, year: int = 0, lang: str = "English", model: str | None = None):
    m = rec.pick_model(model)
    if not m:
        raise HTTPException(503, "No chat model found.")
    try:
        return rec.buzz(title, year, m) # no pre-check: show the real error if it fails
    except Exception as err:  # noqa: BLE001
        raise HTTPException(502, f"Web search failed: {err}") from err


@app.post("/api/feedback")
def feedback(body: FeedbackIn):
    a = body.action
    if a == "unwatchlist":
        db.remove(body.title_id, "watchlist")
    elif a == "unwatched":
        db.remove(body.title_id, "watched")
    elif a == "watched":
        db.add(body.title_id, body.title, "watched", body.card)
        db.remove(body.title_id, "watchlist")
    elif a in ("watchlist", "dislike", "swap"):
        db.add(body.title_id, body.title, a, body.card)
    else:
        raise HTTPException(400, "Unknown action")
    return {"ok": True}


@app.get("/api/watchlist")
def watchlist():
    return rec.cards_from_entries(db.items("watchlist"))


@app.get("/api/watched")
def watched():
    return rec.cards_from_entries(db.items("watched"))
