
"""Pigeon Brothers Studio API. Run: uvicorn main:app --reload --port 8000"""

import datetime
import json
import logging
import random
import time

import ollama
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

import chat
import db
import recommender as rec
import vibes
from config import EMBED_MODEL, KEEP_ALIVE, OMDB_API_KEY

app = FastAPI(title="Pigeon Brothers Studio")
logger = logging.getLogger(__name__)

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
    exclude_collections: list[str] = []
    exclude_people: list[str] = []
    required_themes: list[str] = []
    genres_all: bool = False
    arthouse: bool = False
    country: str | None = None
    countries: list[str] = []
    exclude_countries: list[str] = []
    person: str | None = None
    persons: list[str] = []
    persons_all: bool = True
    directors: list[str] = []
    exclude_persons: list[str] = []
    person_role: str | None = None
    max_cert: str | None = None


def active(f: Filters) -> dict:
    values = f.model_dump()
    return {
        key: value
        for key, value in values.items()
        if (
            bool(values.get("persons"))
            if key == "persons_all"
            else value
        )
    }


class RecommendIn(BaseModel):
    mode: str = "mood"
    text: str = ""
    said: str = ""
    zodiac: str | None = None
    answers: dict[str, str] = {}
    filters: Filters = Filters()
    locked: Filters = Filters()
    exclude_ids: list[str] = []
    count: int = 3
    lang: str = ""
    model: str | None = None
    web: bool = True
    archetype: str = ""
    fast_swap: bool = False


class ChatIn(BaseModel):
    action: str = "answer"
    text: str = ""
    chip_id: str = ""
    state: dict = {}
    flow: str = "normal"
    lang: str = ""
    ui_filters: Filters = Filters()


class FeedbackIn(BaseModel):
    title_id: str
    title: str = ""
    action: str
    card: dict | None = None


class ChatSaveIn(BaseModel):
    title: str = "New chat"
    payload: dict


class ChatRenameIn(BaseModel):
    title: str


@app.get("/api/health")
def health():
    try:
        n, certs = rec.index_size(), rec.has_certs()
    except Exception:
        n, certs = 0, False

    try:
        web_reason = rec.web_status()
    except Exception:
        web_reason = "offline"

    return {
        "model": rec.pick_model(),
        "titles": n,
        "has_certs": certs,
        "web_ready": web_reason == "ok",
        "web_reason": web_reason,
    }


@app.get("/api/models")
def models():
    return {
        "models": rec.chat_models(),
        "default": rec.pick_model(),
    }


@app.get("/api/facets")
def facets():
    try:
        return rec.facets()
    except Exception as err:
        raise HTTPException(
            503,
            f"Film index not ready: run python ingest.py ({err})",
        ) from err


@app.get("/api/people")
def people(q: str):
    try:
        return rec.people_search(q)
    except Exception:
        return []


@app.get("/api/titles")
def titles(q: str):
    try:
        return rec.titles_search(q)
    except Exception:
        return []


@app.get("/api/poster/{title_id}")
def poster(title_id: str):
    path = rec.ensure_poster(title_id)

    if not path:
        raise HTTPException(404, "No poster")

    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "max-age=86400"},
    )


@app.get("/api/ai-check")
def ai_check(model: str | None = None):
    out = {
        "ollama": False,
        "model": None,
        "chat_ms": None,
        "embed_ms": None,
        "titles": 0,
        "error": "",
    }

    try:
        ollama.list()
        out["ollama"] = True
    except Exception:
        out["error"] = "Ollama is not reachable. Start the Ollama app."
        return out

    chosen = rec.pick_model(model)
    out["model"] = chosen
    problems = []

    if not chosen:
        problems.append(
            "No chat model installed. Run: ollama pull qwen2.5:7b"
        )
    else:
        try:
            t = time.time()
            ollama.chat(
                model=chosen,
                messages=[
                    {
                        "role": "user",
                        "content": "Reply with the single word OK.",
                    }
                ],
                options={"num_predict": 5},
                keep_alive=KEEP_ALIVE,
            )
            out["chat_ms"] = int((time.time() - t) * 1000)
        except Exception as err:
            problems.append(f"Chat model failed: {err}")

    try:
        t = time.time()
        ollama.embed(model=EMBED_MODEL, input="test")
        out["embed_ms"] = int((time.time() - t) * 1000)
    except Exception:
        problems.append(
            f"Embedding model missing. Run: ollama pull {EMBED_MODEL}"
        )

    try:
        out["titles"] = rec.index_size()
    except Exception:
        problems.append("Film index not built. Run: python ingest.py")

    out["error"] = " ".join(problems)
    return out


@app.post("/api/chat")
def chat_endpoint(body: ChatIn):
    lang = rec.detect_lang(body.text) or body.lang or "English"

    try:
        return chat.run(
            body.action,
            body.text,
            body.chip_id,
            body.state,
            lang,
            active(body.ui_filters),
            body.flow,
            strict_structured=True,
        )

    except chat.StructuredFilterError as err:
        logger.exception("Structured chat filter extraction failed")

        detail = (
            "Filtreleri şu anda anlayamıyorum. Lütfen biraz sonra tekrar dene."
            if lang == "Turkish"
            else "I couldn't understand the filters just now. Please try again."
        )

        raise HTTPException(503, detail) from err

    except Exception:
        logger.exception("Chat request failed")

        detail = (
            "Sohbet isteği işlenemedi. Lütfen tekrar dene."
            if lang == "Turkish"
            else "I couldn't process that chat message. Please try again."
        )

        raise HTTPException(500, detail) from None


@app.post("/api/recommend")
def recommend(body: RecommendIn):
    total_start = time.perf_counter()

    t = time.perf_counter()
    model = rec.pick_model(body.model)

    print(
        f"[PERF] Model selection: {time.perf_counter() - t:.2f}s",
        flush=True,
    )
    print(f"[PERF] Selected model: {model}", flush=True)

    if not model:
        raise HTTPException(
            503,
            "No chat model found. Run: ollama pull qwen2.5:7b",
        )

    soft, locked = active(body.filters), active(body.locked)
    filters = {**soft, **locked}

    # Explicit chat and panel filters must never be silently dropped.
    locked_keys = set(soft) | set(locked)

    archetype, said = body.archetype, body.said

    latest_user_text = (
        said.rsplit(" ; ", 1)[-1] if said else body.text
    )

    lang = (
        rec.detect_lang(latest_user_text)
        or (
            body.lang
            if body.lang in {"English", "Turkish"}
            else "English"
        )
    )

    if body.mode == "watched":
        entries = db.items("watched")
        vec, names = (
            rec.watched_vector(entries)
            if entries
            else (None, [])
        )

        if vec is None:
            raise HTTPException(400, "NO_WATCHED")

        english = (
            "Films similar in feel to ones the viewer already watched "
            "and liked: " + ", ".join(names[:8])
        )

        archetype = archetype or "The Seasoned Cinephile"
        said = said or ", ".join(names[:5])

    else:
        if body.mode == "test":
            query, test_filters, test_arch = vibes.from_test(body.answers)

            soft = {**test_filters, **soft}
            filters = {**soft, **locked}
            archetype = archetype or test_arch

        elif body.mode == "zodiac":
            zodiac_taste = vibes.from_zodiac(body.zodiac or "")
            user_text = body.text.strip()

            if not zodiac_taste:
                raise HTTPException(
                    status_code=400,
                    detail="INVALID_ZODIAC",
                )

            if user_text:
                parsed = chat.parse_text(
                    user_text,
                    rec.facets()["genres"],
                )

                explicit_filters = parsed["filters"]

                soft = chat.merge(soft, explicit_filters)
                filters = {**soft, **locked}

                query = user_text
            else:
                query = zodiac_taste

        else:
            query = body.text.strip()

        if not query:
            raise HTTPException(400, "Empty request")

        t = time.perf_counter()
        english = rec.to_english(query, model)[-600:]

        print(
            f"[PERF] Translation: {time.perf_counter() - t:.2f}s",
            flush=True,
        )

        t = time.perf_counter()
        vec = rec.embed_query(english)

        print(
            f"[PERF] Embedding: {time.perf_counter() - t:.2f}s",
            flush=True,
        )

    exclude = set(body.exclude_ids) | db.excluded_ids()

    excluded_movies_fn = getattr(db, "excluded_movies", None)
    excluded_movies = (
        excluded_movies_fn()
        if callable(excluded_movies_fn)
        else []
    )

    unresolved_collections = []
    unresolved_people = []

    try:
        # Validate excluded collections.
        for collection_name in filters.get("exclude_collections", []):
            try:
                if not rec._collection_movie_ids(collection_name):
                    unresolved_collections.append(collection_name)

            except rec.CollectionLookupError as err:
                logger.warning(
                    "Could not verify excluded film series %r: %s",
                    collection_name,
                    err,
                )
                unresolved_collections.append(collection_name)

        # Validate excluded people and collect their movie IDs.
        resolved_people = []
        excluded_person_movie_ids = set()

        for person_name in filters.get("exclude_persons", []):
            local_person = rec.local_person_match(person_name)

            try:
                person, movie_ids = rec.excluded_person_movie_ids(
                    person_name
                )

            except rec.PersonLookupError as err:
                if local_person is None:
                    logger.warning(
                        "Could not verify excluded actor %r: %s",
                        person_name,
                        err,
                    )
                    unresolved_people.append(person_name)

                else:
                    logger.info(
                        "Using local cast data for excluded actor %r: %s",
                        local_person,
                        err,
                    )
                    resolved_people.append(local_person)

            else:
                resolved_people.append(person)
                excluded_person_movie_ids.update(movie_ids)

        if "exclude_persons" in filters:
            filters["exclude_persons"] = resolved_people

            if not resolved_people:
                filters.pop("exclude_persons")

        if excluded_person_movie_ids:
            filters["exclude_person_movie_ids"] = sorted(
                excluded_person_movie_ids
            )

    except Exception as err:
        logger.exception("Recommendation exclusion validation failed")

        detail = (
            "Hariç tutma kısıtlarını doğrulayamıyorum. Lütfen tekrar dene."
            if lang == "Turkish"
            else "I couldn't validate the exclusion filters. Please try again."
        )

        raise HTTPException(503, detail) from err

    if unresolved_collections or unresolved_people:
        raise HTTPException(
            422,
            {
                "code": "UNRESOLVED_EXCLUSIONS",
                "unresolved_exclusions": unresolved_collections,
                "unresolved_people": unresolved_people,
            },
        )

    try:
        t = time.perf_counter()

        gather_args = (
            vec,
            filters,
            locked_keys,
            exclude,
            body.count,
            body.web,
        )

        print(
            "[FILTERS] effective recommendation filters "
            + json.dumps(
                filters,
                ensure_ascii=False,
                sort_keys=True,
            ),
            flush=True,
        )

        if excluded_movies:
            cands, dropped, used_web, web_note = rec.gather(
                *gather_args,
                k=max(8, body.count * 2),
                excluded_movies=excluded_movies,
            )
        else:
            cands, dropped, used_web, web_note = rec.gather(
                *gather_args,
                k=max(8, body.count * 2),
            )

        print(
            f"[PERF] Film search: {time.perf_counter() - t:.2f}s",
            flush=True,
        )
        print(f"[PERF] Candidates: {len(cands)}", flush=True)
        print(f"[PERF] Web used: {used_web}", flush=True)
        print(f"[PERF] Web status: {web_note}", flush=True)

    except HTTPException:
        raise

    except rec.CollectionLookupError as err:
        print(
            f"[FILTERS] series exclusion lookup failed: {err}",
            flush=True,
        )

        raise HTTPException(
            422,
            {
                "code": "UNRESOLVED_EXCLUSIONS",
                "unresolved_exclusions": filters.get(
                    "exclude_collections", []
                ),
                "unresolved_people": [],
            },
        ) from err

    except Exception:
        logger.exception("Recommendation search failed")

        detail = (
            "Film arşivine şu anda erişemiyorum. Lütfen tekrar dene."
            if lang == "Turkish"
            else "I couldn't access the film library just now. Please try again."
        )

        raise HTTPException(503, detail) from None

    if not cands:
        if (
            filters.get("persons")
            and len(filters["persons"]) > 1
            and filters.get("persons_all", True)
        ):
            raise HTTPException(
                404,
                {
                    "code": "ACTORS_NO_COMMON_MOVIES",
                    "actors": filters["persons"],
                    "web": web_note,
                    "relaxed": bool(dropped),
                    "dropped": dropped,
                },
            )

        if filters.get("required_themes"):
            raise HTTPException(
                404,
                {
                    "code": "THEME_NO_MATCH",
                    "required_themes": filters["required_themes"],
                    "web": web_note,
                    "relaxable": [
                        "genres",
                        "min_year",
                        "max_year",
                        "country",
                        "countries",
                        "max_cert",
                        "max_runtime",
                        "min_rating",
                        "person",
                    ],
                },
            )

        raise HTTPException(
            404,
            {
                "code": "NO_MATCH",
                "web": web_note,
                "relaxed": bool(dropped),
                "dropped": dropped,
            },
        )

    if body.fast_swap:
        intro = ""
        picks = []

        for candidate in cands:
            if len(picks) >= body.count:
                break

            if any(
                p["id"] == candidate["id"]
                for p in picks
            ):
                continue

            pick = dict(candidate)
            pick["why"] = rec.template_why(pick, lang)
            pick["synopsis"] = rec.first_sentences(
                pick.get("overview") or ""
            )

            picks.append(pick)

    else:
        t = time.perf_counter()

        intro, picks = rec.choose(
            english,
            said,
            cands,
            model,
            lang,
            body.count,
        )

        print(
            f"[PERF] AI selection: {time.perf_counter() - t:.2f}s",
            flush=True,
        )

    effective_filters = dict(filters)

    for key in dropped:
        effective_filters.pop(key, None)

    # Keep recommendations inside the existing local catalog.
    has_local_index = rec._local_tmdb_ids() is not None

    picks = [
        pick
        for pick in picks
        if (
            pick.get("source") != "web"
            and rec.passes(pick, effective_filters)
            and (
                not has_local_index
                or rec.is_in_local_catalog(pick)
            )
        )
    ]

    if not picks:
        if (
            effective_filters.get("persons")
            and len(effective_filters["persons"]) > 1
            and effective_filters.get("persons_all", True)
        ):
            raise HTTPException(
                404,
                {
                    "code": "ACTORS_NO_COMMON_MOVIES",
                    "actors": effective_filters["persons"],
                    "web": web_note,
                    "relaxed": bool(dropped),
                    "dropped": dropped,
                },
            )

        raise HTTPException(
            404,
            {
                "code": "NO_MATCH",
                "web": web_note,
                "relaxed": bool(dropped),
                "dropped": dropped,
            },
        )

    try:
        picks = rec.localize_picks(picks, lang, model)

    except RuntimeError as err:
        message = (
            "Türkçe film özeti hazırlanamadı. Lütfen tekrar deneyin."
            if lang == "Turkish"
            else "Film text could not be localized. Please try again."
        )

        raise HTTPException(503, message) from err

    intro = rec.intro_for_picks(picks, lang)

    print(
        f"[PERF] Before response: {time.perf_counter() - total_start:.2f}s",
        flush=True,
    )

    return {
        "archetype": archetype or vibes.DEFAULT_ARCHETYPE,
        "intro": intro,
        "relaxed": bool(dropped),
        "dropped": dropped,
        "used_web": used_web,
        "query": english,
        "picks": [
            rec.card(
                p,
                i,
                required_actor=(
                    effective_filters["person"]
                    if effective_filters.get("person_role") == "cast"
                    and not effective_filters.get("persons")
                    else None
                ),
                lang=lang,
                **(
                    {
                        "required_actors": effective_filters["persons"]
                    }
                    if effective_filters.get("person_role") == "cast"
                    and effective_filters.get("persons")
                    and effective_filters.get("persons_all", True)
                    else {}
                ),
            )
            for i, p in enumerate(picks)
        ],
        "ticket": {
            "date": datetime.date.today().isoformat(),
            "seat": (
                f"ROW: {random.choice('ABCDEFGH')} "
                f"- SEAT: {random.randint(1, 24)}"
            ),
        },
    }


@app.get("/api/imdb")
def imdb(imdb_id: str):
    return {
        "rating": rec.imdb_rating(imdb_id),
        "enabled": bool(OMDB_API_KEY),
    }


@app.get("/api/buzz")
def buzz(
    title: str,
    year: int = 0,
    lang: str = "English",
    model: str | None = None,
    tmdb_id: int = 0,
    people: list[str] | None = Query(default=None),
):
    m = rec.pick_model(model)

    if not m:
        raise HTTPException(503, "No chat model found.")

    try:
        return rec.buzz(
            title,
            year,
            m,
            lang,
            tmdb_id,
            people or [],
        )

    except Exception as err:
        print(
            f"[LOCALIZATION] review summary failed: {err}",
            flush=True,
        )

        message = (
            "Yorum özeti hazırlanamadı. Lütfen tekrar deneyin."
            if lang == "Turkish"
            else "Review summary could not be prepared. Please try again."
        )

        raise HTTPException(502, message) from err


@app.post("/api/feedback")
def feedback(body: FeedbackIn):
    a = body.action

    if a == "unwatchlist":
        db.remove(body.title_id, "watchlist")

    elif a == "unwatched":
        db.remove(body.title_id, "watched")

    elif a == "watched":
        db.add(
            body.title_id,
            body.title,
            "watched",
            body.card,
        )
        db.remove(body.title_id, "watchlist")

    elif a in ("watchlist", "dislike", "swap"):
        db.add(
            body.title_id,
            body.title,
            a,
            body.card,
        )

    else:
        raise HTTPException(400, "Unknown action")

    return {"ok": True}


@app.get("/api/watchlist")
def watchlist():
    return rec.cards_from_entries(db.items("watchlist"))


@app.get("/api/watched")
def watched():
    return rec.cards_from_entries(db.items("watched"))


# ---- Chat history endpoints ----

@app.get("/api/chats")
def list_chat_sessions():
    return db.list_chats()


@app.get("/api/chats/{chat_id}")
def get_chat_session(chat_id: str):
    session = db.get_chat(chat_id)

    if session is None:
        raise HTTPException(404, "Chat not found")

    return session


@app.put("/api/chats/{chat_id}")
def save_chat_session(chat_id: str, body: ChatSaveIn):
    title = body.title.strip()[:100] or "New chat"

    db.save_chat(
        chat_id=chat_id,
        title=title,
        payload=body.payload,
    )

    return db.get_chat(chat_id)


@app.patch("/api/chats/{chat_id}")
def rename_chat_session(chat_id: str, body: ChatRenameIn):
    if db.get_chat(chat_id) is None:
        raise HTTPException(404, "Chat not found")

    title = body.title.strip()

    if not title:
        raise HTTPException(400, "Chat title cannot be empty")

    if len(title) > 100:
        raise HTTPException(400, "Chat title is too long")

    db.rename_chat(chat_id, title)

    return db.get_chat(chat_id)


@app.delete("/api/chats/{chat_id}")
def delete_chat_session(chat_id: str):
    if db.get_chat(chat_id) is None:
        raise HTTPException(404, "Chat not found")

    db.delete_chat(chat_id)

    return {
        "ok": True,
        "id": chat_id,
    }
