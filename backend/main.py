"""Pigeon Brothers Studio API. Run: uvicorn main:app --reload --port 8000"""

import datetime
import json
import logging
import random
import time
import threading

import ollama
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

import chat
import db
import easter_eggs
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


@app.on_event("startup")
def warm_up_ollama():
    try:
        rec.index()
    except Exception as err:
        logger.warning("Film index warm-up skipped: %s", err)

    def _warm():
        try:
            model = rec.pick_model()
            if model:
                ollama.chat(
                    model=model,
                    messages=[{"role": "user", "content": "Reply with OK."}],
                    options={"num_predict": 2, "temperature": 0},
                    keep_alive=KEEP_ALIVE,
                )
            ollama.embed(model=EMBED_MODEL, input="warm up")
        except Exception as err:
            logger.warning("Ollama warm-up skipped: %s", err)

    threading.Thread(target=_warm, name="ollama-warmup", daemon=True).start()


class Filters(BaseModel):
    max_runtime: int | None = None
    min_year: int | None = None
    max_year: int | None = None
    min_rating: float | None = None
    mood_genres: list[str] = []
    genres: list[str] = []
    exclude_genres: list[str] = []
    exclude_themes: list[str] = []
    exclude_collections: list[str] = []
    include_movie_ids: list[int] = []
    movie_query: str | None = None
    exclude_people: list[str] = []
    required_themes: list[str] = []
    genres_all: bool = False       # True: seçilen türlerin HEPSİ gerekli
    arthouse: bool = False
    arthouse_relaxed: list[str] = []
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
    watch_providers: list[int] = []


def active(f: Filters) -> dict:
    values = f.model_dump()
    return {
        key: value for key, value in values.items()
        if (
            bool(values.get("persons"))
            if key == "persons_all"
            else value
        )
    }


def _candidate_source_allowed(pick: dict, filters: dict, has_local_index: bool) -> bool:
    if pick.get("source") == "web":
        return bool(filters.get("movie_query") or filters.get("arthouse"))
    return not has_local_index or rec.is_in_local_catalog(pick)


class RecommendIn(BaseModel):
    mode: str = "mood"             # mood | zodiac | test | watched
    text: str = ""                 # English taste summary
    said: str = ""                 # the viewer's own words
    zodiac: str | None = None
    answers: dict[str, str] = {}
    filters: Filters = Filters()   # chat-requested filters are preserved during search
    locked: Filters = Filters()    # set in the filter panel: never loosened
    exclude_ids: list[str] = []
    count: int = 3
    lang: str = ""
    model: str | None = None
    web: bool = True
    archetype: str = ""
    fast_swap: bool = False


class ChatIn(BaseModel):
    action: str = "answer"         # start | answer | refine | pick
    text: str = ""
    chip_id: str = ""
    state: dict = {}
    flow: str = "normal"           # normal | undecided
    lang: str = ""
    ui_filters: Filters = Filters()


class EasterEggMatchIn(BaseModel):
    text: str
    lang: str = "English"


class EasterEggRecommendIn(BaseModel):
    egg_id: str
    filters: Filters = Filters()
    exclude_ids: list[str] = []
    count: int = 3
    lang: str = "English"


class LocalizeIn(BaseModel):
    picks: list[dict]
    lang: str
    model: str | None = None


class FeedbackIn(BaseModel):
    title_id: str
    title: str = ""
    action: str                    # watchlist | unwatchlist | watched | unwatched | dislike | swap
    card: dict | None = None


class ChatSaveIn(BaseModel):
    title: str = "New chat"
    payload: dict


class ChatRenameIn(BaseModel):
    title: str


class ChatTitleIn(BaseModel):
    text: str
    model: str | None = None


NOW_SHOWING_GENRE_IDS = {
    "action": 28,
    "adventure": 12,
    "animation": 16,
    "comedy": 35,
    "crime": 80,
    "documentary": 99,
    "drama": 18,
    "family": 10751,
    "fantasy": 14,
    "history": 36,
    "horror": 27,
    "music": 10402,
    "mystery": 9648,
    "romance": 10749,
    "science fiction": 878,
    "tv movie": 10770,
    "thriller": 53,
    "war": 10752,
    "western": 37,
}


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


@app.get("/api/watch-providers")
def watch_providers(region: str = Query(default="TR", min_length=2, max_length=2)):
    region = region.upper()
    if not region.isascii() or not region.isalpha():
        raise HTTPException(400, "Invalid country code")
    if rec.web_status() != "ok":
        raise HTTPException(503, "TMDB platform bilgisi şu anda alınamıyor.")
    try:
        providers = rec.tmdb_get(
            "/watch/providers/movie",
            watch_region=region,
            language="tr-TR",
        ).get("results", [])
        return sorted(
            providers,
            key=lambda provider: (
                provider.get("display_priority", 999),
                str(provider.get("provider_name") or "").casefold(),
            ),
        )
    except Exception as err:
        logger.exception("TMDB movie-provider lookup failed for region %s", region)
        raise HTTPException(502, "TMDB platform listesi alınamadı. Lütfen tekrar dene.") from err


@app.get("/api/now-showing")
def now_showing(
    genres: list[str] = Query(default=[]),
    genres_all: bool = False,
    exclude_genres: list[str] = Query(default=[]),
    countries: list[str] = Query(default=[]),
    exclude_countries: list[str] = Query(default=[]),
    watch_providers: list[int] = Query(default=[]),
    min_rating: float | None = Query(default=None, ge=0, le=10),
    max_runtime: int | None = Query(default=None, gt=0),
    min_year: int | None = Query(default=None, ge=1870, le=3000),
    max_year: int | None = Query(default=None, ge=1870, le=3000),
    max_cert: str | None = Query(default=None, pattern=r"^(PG|PG-13|R)$"),
    lang: str = Query(default="English", pattern=r"^(English|Turkish)$"),
):
    region = "TR"
    selected_countries = [code.upper() for code in countries]
    excluded_countries = [code.upper() for code in exclude_countries]
    if any(not code.isascii() or len(code) != 2 or not code.isalpha()
           for code in selected_countries + excluded_countries):
        raise HTTPException(400, "Invalid country code")
    if rec.web_status() != "ok":
        raise HTTPException(503, "TMDB bağlantısı vizyondaki filmleri yüklemek için hazır değil.")

    genre_ids = [
        NOW_SHOWING_GENRE_IDS[rec.norm_text(genre)]
        for genre in genres
        if rec.norm_text(genre) in NOW_SHOWING_GENRE_IDS
    ]
    excluded_genre_ids = [
        NOW_SHOWING_GENRE_IDS[rec.norm_text(genre)]
        for genre in exclude_genres
        if rec.norm_text(genre) in NOW_SHOWING_GENRE_IDS
    ]
    today = datetime.date.today()
    release_start = today - datetime.timedelta(days=60)
    release_end = today
    if min_year is not None:
        release_start = max(release_start, datetime.date(min_year, 1, 1))
    if max_year is not None:
        release_end = min(release_end, datetime.date(max_year, 12, 31))
    if release_start > release_end:
        return {"picks": []}
    params = {
        "language": "tr-TR" if lang == "Turkish" else "en-US",
        "region": region,
        "primary_release_date.gte": release_start.isoformat(),
        "primary_release_date.lte": release_end.isoformat(),
        "with_release_type": "2|3",
        "sort_by": "popularity.desc",
        "page": 1,
    }
    if genre_ids:
        params["with_genres"] = ("," if genres_all else "|").join(map(str, genre_ids))
    if excluded_genre_ids:
        params["without_genres"] = ",".join(map(str, excluded_genre_ids))
    if selected_countries:
        params["with_origin_country"] = "|".join(selected_countries)
    if excluded_countries:
        params["without_origin_country"] = "|".join(excluded_countries)
    if watch_providers:
        params.update({
            "watch_region": region,
            "with_watch_providers": "|".join(map(str, watch_providers)),
            "with_watch_monetization_types": "flatrate",
        })
    if min_rating is not None:
        params["vote_average.gte"] = min_rating
    if max_runtime is not None:
        params["with_runtime.lte"] = max_runtime
    if max_cert:
        params["certification_country"] = "US"
        params["certification.lte"] = max_cert

    try:
        results = rec.tmdb_get("/discover/movie", **params).get("results", [])
    except Exception as err:
        logger.exception("TMDB now-showing lookup failed")
        raise HTTPException(502, "Vizyondaki filmler TMDB'den alınamadı. Lütfen tekrar dene.") from err

    country = rec.country_name(region, tr=lang == "Turkish")
    picks = []
    for movie in results:
        release_date = str(movie.get("release_date") or "")
        try:
            year = int(release_date[:4])
        except ValueError:
            continue
        title = str(movie.get("title") or movie.get("original_title") or "").strip()
        if not title:
            continue
        overview = str(movie.get("overview") or "")
        genres_for_movie = [
            rec._genre_label(name, lang)
            for name, genre_id in NOW_SHOWING_GENRE_IDS.items()
            if genre_id in (movie.get("genre_ids") or [])
        ]
        poster_path = movie.get("poster_path")
        picks.append({
            "id": f"movie-{movie['id']}",
            "tmdb_id": movie["id"],
            "title": title,
            "year": year,
            "rating": float(movie.get("vote_average") or 0),
            "runtime": 0,
            "genres": genres_for_movie,
            "countries": [country],
            "cert": "",
            "director": "",
            "cast": [],
            "imdb_id": "",
            "imdb_rating": None,
            "why": (
                f"{country} sinemalarında şu anda vizyonda."
                if lang == "Turkish"
                else f"Currently in cinemas in {country}."
            ),
            "synopsis": overview,
            "overview": overview,
            "poster_slot": len(picks) % 3 + 1,
            "poster": f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None,
            "source": "web",
        })
    return {"picks": picks}


@app.post("/api/chat-title")
def chat_title(body: ChatTitleIn):
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "Chat message cannot be empty")
    model = rec.pick_model(body.model)
    if not model:
        raise HTTPException(503, "Sohbet başlığı oluşturmak için yerel dil modeli bulunamadı.")
    prompt = (
        "Kullanıcının ilk sohbet mesajına dayanarak kısa, anlaşılır ve doğal bir Türkçe "
        "sohbet başlığı yaz. En fazla 7 kelime kullan. Yalnızca başlığı döndür; açıklama, "
        "tırnak veya numara ekleme. Film/kişi adlarını koru.\n\n"
        f"İlk mesaj: {text[:1000]}"
    )
    try:
        response = ollama.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.2, "num_predict": 40},
            keep_alive=KEEP_ALIVE,
        )
        title = " ".join(response["message"]["content"].strip().strip('"“”').split())
        if not title:
            raise ValueError("The chat title model returned an empty title")
        return {"title": title[:80]}
    except Exception as err:
        logger.exception("Turkish chat title generation failed")
        raise HTTPException(502, "Türkçe sohbet başlığı oluşturulamadı.") from err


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
    lang = rec.detect_lang(body.text) or body.lang or "English"
    started = time.perf_counter()
    try:
        response = chat.run(body.action, body.text, body.chip_id, body.state, lang,
                            active(body.ui_filters), body.flow, strict_structured=True)
        print(
            f"[PERF] Chat request total: {time.perf_counter() - started:.2f}s",
            flush=True,
        )
        return response
    except chat.StructuredFilterError as err:
        logger.exception("Structured chat filter extraction failed")
        detail = (
            "Filtreleri şu anda anlayamıyorum. Lütfen biraz sonra tekrar dene."
            if lang == "Turkish" else
            "I couldn't understand the filters just now. Please try again."
        )
        raise HTTPException(503, detail) from err
    except Exception:
        logger.exception("Chat request failed")
        detail = (
            "Sohbet isteği işlenemedi. Lütfen tekrar dene."
            if lang == "Turkish" else
            "I couldn't process that chat message. Please try again."
        )
        raise HTTPException(500, detail) from None


@app.post("/api/easter-egg/match")
def match_easter_egg(body: EasterEggMatchIn):
    egg = easter_eggs.match_easter_egg(body.text)
    if not egg:
        return {"matched": False}
    lang = body.lang if body.lang in {"English", "Turkish"} else "English"
    return {
        "matched": True,
        "id": egg["id"],
        "message": egg["message"][lang],
    }


@app.post("/api/easter-egg/recommend")
def recommend_easter_egg(body: EasterEggRecommendIn):
    lang = body.lang if body.lang in {"English", "Turkish"} else "English"
    if not 1 <= body.count <= 3:
        raise HTTPException(422, "Hidden-door recommendation count must be between 1 and 3.")
    try:
        return easter_eggs.recommendations(
            body.egg_id,
            active(body.filters),
            set(body.exclude_ids) | db.excluded_ids(),
            body.count,
            lang,
        )
    except easter_eggs.EasterEggLookupError as err:
        logger.warning("Hidden-door recommendation lookup failed: %s", err)
        detail = (
            "Gizli kapı şu anda film arşivine ulaşamıyor. Lütfen tekrar dene."
            if lang == "Turkish" else
            "The hidden door can't reach the film archive right now. Please try again."
        )
        raise HTTPException(503, detail) from err
    except Exception as err:
        logger.exception("Hidden-door recommendation failed")
        detail = (
            "Gizli kapıdaki film önerileri yüklenemedi. Lütfen tekrar dene."
            if lang == "Turkish" else
            "The hidden-door recommendations couldn't be loaded. Please try again."
        )
        raise HTTPException(502, detail) from err


@app.post("/api/localize")
def localize(body: LocalizeIn):
    if body.lang != "Turkish":
        return {"picks": body.picks}
    model = rec.pick_model(body.model)
    if not model:
        raise HTTPException(503, "No chat model found for Turkish localization")
    started = time.perf_counter()
    try:
        picks = rec.localize_picks(body.picks, body.lang, model)
    except RuntimeError as err:
        raise HTTPException(503, "Recommendation card localization failed") from err
    print(
        f"[PERF] Card translation: {time.perf_counter() - started:.2f}s",
        flush=True,
    )
    return {"picks": picks}


@app.post("/api/recommend")
def recommend(body: RecommendIn):
    total_start = time.perf_counter()
    stage_timings: dict[str, float] = {}

    t = time.perf_counter()
    model = rec.pick_model(body.model)
    stage_timings["model_selection"] = time.perf_counter() - t
    print(f"[PERF] Model selection: {time.perf_counter() - t:.2f}s", flush=True)
    print(f"[PERF] Selected model: {model}", flush=True)
    if not model:
        raise HTTPException(503, "No chat model found. Run: ollama pull qwen2.5:7b")

    soft, locked = active(body.filters), active(body.locked)
    filters = {**soft, **locked}
    target_count = body.count if body.fast_swap else max(3, body.count)
    use_web = body.web or bool(filters.get("watch_providers"))

    archetype, said = body.archetype, body.said
    latest_user_text = said.rsplit(" ; ", 1)[-1] if said else body.text
    lang = (
        rec.detect_lang(latest_user_text)
        or (body.lang if body.lang in {"English", "Turkish"} else "English")
    )
    why_context = vibes.recommendation_context(
        body.mode, body.zodiac or "", body.answers, lang
    )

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
            zodiac_taste = vibes.from_zodiac(body.zodiac or "")
            user_text = body.text.strip()

            if not zodiac_taste:
                raise HTTPException(
                    status_code=400,
                    detail="INVALID_ZODIAC"
                )

            if user_text:
                parsed = chat.parse_text(
                    user_text,
                    rec.facets()["genres"]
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
        elapsed = time.perf_counter() - t
        stage_timings["translation"] = elapsed
        print(f"[PERF] Translation: {elapsed:.2f}s", flush=True)

        t = time.perf_counter()
        vec = rec.embed_query(english)
        elapsed = time.perf_counter() - t
        stage_timings["embedding"] = elapsed
        print(f"[PERF] Embedding: {elapsed:.2f}s", flush=True)

    exclude = set(body.exclude_ids) | db.excluded_ids()
    excluded_movies_fn = getattr(db, "excluded_movies", None)
    excluded_movies = excluded_movies_fn() if callable(excluded_movies_fn) else []
    unresolved_collections = []
    unresolved_people = []
    exclusion_suggestions: dict[str, str] = {}
    validation_started = time.perf_counter()
    try:
        for collection_name in filters.get("exclude_collections", []):
            try:
                if not rec._collection_movie_ids(collection_name):
                    unresolved_collections.append(collection_name)
            except rec.CollectionLookupError as err:
                logger.warning("Could not verify excluded film series %r: %s", collection_name, err)
                unresolved_collections.append(collection_name)
        resolved_persons = []
        excluded_person_movie_ids = set()
        for person_name in filters.get("exclude_persons", []):
            local_person = rec.local_person_match(person_name)
            try:
                person, movie_ids = rec.excluded_person_movie_ids(person_name)
            except rec.PersonLookupError as err:
                if local_person is None:
                    logger.warning("Could not verify excluded actor %r: %s", person_name, err)
                    unresolved_people.append(person_name)
                else:
                    logger.info("Using local cast data for excluded actor %r: %s", local_person, err)
                    resolved_persons.append(local_person)
            else:
                resolved_persons.append(person)
                excluded_person_movie_ids.update(movie_ids)
        if "exclude_persons" in filters:
            filters["exclude_persons"] = resolved_persons
            if not resolved_persons:
                filters.pop("exclude_persons")
        if excluded_person_movie_ids:
            filters["exclude_person_movie_ids"] = sorted(excluded_person_movie_ids)

        resolved_people = []
        for person_name in filters.get("exclude_people", []):
            res = rec.resolve_excluded_person(person_name)
            if res["status"] in ("local", "absent_local"):
                resolved_people.append(res.get("canonical") or person_name)
            else:
                unresolved_people.append(person_name)
                if res.get("suggestion"):
                    exclusion_suggestions[person_name] = res["suggestion"]
        if "exclude_people" in filters:
            filters["exclude_people"] = resolved_people
        stage_timings["exclusion_validation"] = time.perf_counter() - validation_started
    except Exception as err:
        logger.exception("Recommendation exclusion validation failed")
        detail = (
            "Hari? tutma k?s?tlar?n? do?rulayam?yorum. L?tfen tekrar dene."
            if lang == "Turkish" else
            "I couldn't validate the exclusion filters. Please try again."
        )
        raise HTTPException(503, detail) from err
    if unresolved_collections or unresolved_people:
        raise HTTPException(422, {
            "code": "UNRESOLVED_EXCLUSIONS",
            "unresolved_exclusions": unresolved_collections,
            "unresolved_collections": unresolved_collections,
            "unresolved_people": unresolved_people,
            "suggestions": exclusion_suggestions,
        })

    try:
        t = time.perf_counter()
        search_timings, perf_token = rec.start_performance()

        gather_args = (
            vec, filters, set(locked), exclude, target_count,
            use_web,
        )
        print(
            "[FILTERS] effective recommendation filters "
            + json.dumps(filters, ensure_ascii=False, sort_keys=True),
            flush=True,
        )
        try:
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
        finally:
            rec.stop_performance(perf_token)

        elapsed = time.perf_counter() - t
        stage_timings.update(search_timings)
        stage_timings["candidate_search"] = elapsed
        print(f"[PERF] Film search: {elapsed:.2f}s", flush=True)
        print(f"[PERF] Candidates: {len(cands)}", flush=True)
        print(f"[PERF] Web used: {used_web}", flush=True)
        print(f"[PERF] Web status: {web_note}", flush=True)
        unexpected_drops = set(dropped) - set(rec.active_relaxable_filters(filters))
        if unexpected_drops:
            logger.error(
                "Recommendation search attempted to relax protected filters: %s",
                sorted(unexpected_drops),
            )
            raise HTTPException(
                500,
                "Recommendation search attempted to relax protected filters.",
            )

    except HTTPException:
        raise
    except rec.CollectionLookupError as err:
        print(f"[FILTERS] series exclusion lookup failed: {err}", flush=True)
        raise HTTPException(422, {
            "code": "UNRESOLVED_EXCLUSIONS",
            "unresolved_exclusions": filters.get("exclude_collections", []),
            "unresolved_people": [],
        }) from err
    except Exception:
        logger.exception("Recommendation search failed")
        detail = (
            "Film arşivine şu anda erişemiyorum. Lütfen tekrar dene."
            if lang == "Turkish" else
            "I couldn't access the film library just now. Please try again."
        )
        raise HTTPException(503, detail) from None
    if not cands:
        arthouse_relaxable = (
            rec.arthouse_relaxation_options(filters)
            if filters.get("arthouse") and use_web and web_note == "ok"
            else None
        )
        if (
            filters.get("persons")
            and len(filters["persons"]) > 1
            and filters.get("persons_all", True)
        ):
            raise HTTPException(404, {
                "code": "ACTORS_NO_COMMON_MOVIES",
                "actors": filters["persons"],
                "web": web_note,
                "relaxed": bool(dropped),
                "dropped": dropped,
                **(
                    {"arthouse_relaxable": arthouse_relaxable}
                    if arthouse_relaxable is not None else {}
                ),
            })
        if filters.get("required_themes"):
            raise HTTPException(404, {
                "code": "THEME_NO_MATCH",
                "required_themes": filters["required_themes"],
                "web": web_note,
                "relaxable": [
                    key
                    for key in ("required_themes", "max_runtime", "min_rating", "arthouse")
                    if filters.get(key)
                ],
                **(
                    {"arthouse_relaxable": arthouse_relaxable}
                    if arthouse_relaxable is not None else {}
                ),
            })
        raise HTTPException(404, {
            "code": "NO_MATCH",
            "web": web_note,
            "relaxed": bool(dropped),
            "dropped": dropped,
            **(
                {"arthouse_relaxable": arthouse_relaxable}
                if arthouse_relaxable is not None else {}
            ),
        })

    explanation_started = time.perf_counter()
    if body.fast_swap:
        intro = ""
        picks = []

        for candidate in cands:
            if len(picks) >= target_count:
                break

            if any(p["id"] == candidate["id"] for p in picks):
                continue

            pick = dict(candidate)
            pick["why"] = rec.explanation_for_candidate(
                pick, lang, english, said, filters, why_context
            )
            pick["synopsis"] = rec.first_sentences(
                pick.get("overview") or ""
            )
            picks.append(pick)
        stage_timings["explanation_generation"] = (
            time.perf_counter() - explanation_started
        )

    else:
        intro, picks = rec.choose(
            english,
            said,
            cands,
            model,
            lang,
            target_count,
            filters,
            why_context,
        )

        elapsed = time.perf_counter() - explanation_started
        stage_timings["explanation_generation"] = elapsed
        print(f"[PERF] Explanation generation: {elapsed:.2f}s", flush=True)

    effective_filters = dict(filters)
    has_local_index = rec._local_tmdb_ids() is not None
    final_filter_started = time.perf_counter()
    valid_picks = []
    for pick in picks:
        relaxed_groups = pick.get("_relaxed_filters", [])
        unexpected_groups = set(relaxed_groups) - set(
            rec.active_relaxable_filters(effective_filters)
        )
        if unexpected_groups:
            logger.error(
                "Recommendation candidate reports protected filter relaxation: %s",
                sorted(unexpected_groups),
            )
            raise HTTPException(
                500,
                "Recommendation candidate attempted to relax protected filters.",
            )
        candidate_filters = rec.filters_without_relaxations(
            effective_filters, relaxed_groups
        )
        if rec.passes(pick, candidate_filters) and _candidate_source_allowed(
            pick, effective_filters, has_local_index
        ):
            valid_picks.append(pick)
    picks = valid_picks
    strict_picks = [pick for pick in picks if not pick.get("_relaxed_filters")]
    closest_picks = [pick for pick in picks if pick.get("_relaxed_filters")]
    dropped = sorted({
        group for pick in closest_picks for group in pick["_relaxed_filters"]
    })
    stage_timings["final_filter_validation"] = (
        time.perf_counter() - final_filter_started
    )
    print(
        "[PERF] Final filter validation: "
        f"{stage_timings['final_filter_validation']:.2f}s",
        flush=True,
    )
    if not strict_picks and not closest_picks:
        arthouse_relaxable = (
            rec.arthouse_relaxation_options(effective_filters)
            if effective_filters.get("arthouse") and use_web and web_note == "ok"
            else None
        )
        if (
            effective_filters.get("persons")
            and len(effective_filters["persons"]) > 1
            and effective_filters.get("persons_all", True)
        ):
            raise HTTPException(404, {
                "code": "ACTORS_NO_COMMON_MOVIES",
                "actors": effective_filters["persons"],
                "web": web_note,
                "relaxed": bool(dropped),
                "dropped": dropped,
                **(
                    {"arthouse_relaxable": arthouse_relaxable}
                    if arthouse_relaxable is not None else {}
                ),
            })
        raise HTTPException(404, {
            "code": "NO_MATCH",
            "web": web_note,
            "relaxed": bool(dropped),
            "dropped": dropped,
            **(
                {"arthouse_relaxable": arthouse_relaxable}
                if arthouse_relaxable is not None else {}
            ),
        })
    print(
        "[PERF] Turkish overview translation deferred until after cards render",
        flush=True,
    )

    card_started = time.perf_counter()
    def make_card(pick, position):
        card = rec.card(
            pick,
            position,
            required_actor=effective_filters["person"]
            if effective_filters.get("person_role") == "cast"
            and not effective_filters.get("persons") else None,
            lang=lang,
            **(
                {"required_actors": effective_filters["persons"]}
                if effective_filters.get("person_role") == "cast"
                and effective_filters.get("persons")
                and effective_filters.get("persons_all", True)
                else {}
            ),
        )
        card["providers"] = pick.get("providers", [])
        relaxed_groups = pick.get("_relaxed_filters", [])
        labels = []
        if "runtime" in relaxed_groups and effective_filters.get("max_runtime"):
            limit = effective_filters["max_runtime"]
            labels.append(
                f"{limit} dk süre sınırı" if lang == "Turkish"
                else f"runtime limit ({limit} min)"
            )
        if "rating" in relaxed_groups and effective_filters.get("min_rating") is not None:
            limit = effective_filters["min_rating"]
            labels.append(
                f"{limit:.1f} puan alt sınırı" if lang == "Turkish"
                else f"minimum rating ({limit:.1f})"
            )
        if "theme" in relaxed_groups and effective_filters.get("required_themes"):
            themes = ", ".join(effective_filters["required_themes"])
            labels.append(
                f"zorunlu tema: {themes}" if lang == "Turkish"
                else f"required theme: {themes}"
            )
        if "arthouse" in relaxed_groups:
            labels.append("arthouse filtresi" if lang == "Turkish" else "arthouse preference")
        card["relaxed_filters"] = labels
        return card

    cards = [make_card(pick, i) for i, pick in enumerate(strict_picks)]
    closest_cards = [
        make_card(pick, len(cards) + i)
        for i, pick in enumerate(closest_picks)
    ]
    stage_timings["card_serialization"] = time.perf_counter() - card_started

    intro = rec.intro_for_picks(strict_picks, lang) if strict_picks else ""
    stage_timings["total"] = time.perf_counter() - total_start
    sortable_stages = {
        name: seconds
        for name, seconds in stage_timings.items()
        if name not in {"total", "candidate_search", "tmdb_request"}
    }
    slowest = sorted(sortable_stages.items(), key=lambda item: item[1], reverse=True)[:3]
    print(
        "[PERF] Slowest 3: "
        + ", ".join(f"{name}={seconds:.2f}s" for name, seconds in slowest),
        flush=True,
    )
    print(f"[PERF] Total recommendation: {stage_timings['total']:.2f}s", flush=True)
    return {
        "archetype": archetype or vibes.DEFAULT_ARCHETYPE,
        "intro": intro,
        "relaxed": bool(dropped),
        "dropped": dropped,
        "used_web": used_web,
        "query": english,
        "picks": cards,
        "closest_picks": closest_cards,
        "ticket": {
            "date": datetime.date.today().isoformat(),
            "seat": f"ROW: {random.choice('ABCDEFGH')} - SEAT: {random.randint(1, 24)}",
        },
    }


@app.get("/api/imdb")
def imdb(imdb_id: str):
    return {"rating": rec.imdb_rating(imdb_id), "enabled": bool(OMDB_API_KEY)}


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
        return rec.buzz(title, year, m, lang, tmdb_id, people or [])
    except Exception as err:  # noqa: BLE001
        print(f"[LOCALIZATION] review summary failed: {err}", flush=True)
        message = (
            "Yorum özeti hazırlanamadı. Lütfen tekrar deneyin."
            if lang == "Turkish" else "Review summary could not be prepared. Please try again."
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