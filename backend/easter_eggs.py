"""Hidden cinema-door matching and TMDB-backed film suggestions."""

import datetime
import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import recommender as rec


_CONFIG_PATH = Path(__file__).resolve().parents[1] / "easter_eggs.json"
EASTER_EGGS = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))


class EasterEggLookupError(RuntimeError):
    pass


def _normalize(text: str) -> str:
    folded = unicodedata.normalize(
        "NFKD", text.replace("İ", "I").replace("ı", "i").casefold()
    )
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _contains_fuzzy(message: str, trigger: str) -> bool:
    if not message or not trigger:
        return False
    if f" {trigger} " in f" {message} ":
        return True

    message_words = message.split()
    trigger_words = trigger.split()
    minimum = max(1, len(trigger_words) - 1)
    maximum = len(trigger_words) + 1
    for window_size in range(minimum, maximum + 1):
        for start in range(len(message_words) - window_size + 1):
            window = " ".join(message_words[start:start + window_size])
            if SequenceMatcher(None, trigger, window, autojunk=False).ratio() >= 0.82:
                return True
    return False


def match_easter_egg(text: str) -> dict | None:
    normalized_text = _normalize(text)
    for egg in EASTER_EGGS:
        for trigger in egg["triggers"]:
            normalized_trigger = _normalize(trigger)
            if egg["match"] == "exact":
                matched = normalized_text == normalized_trigger
            else:
                matched = _contains_fuzzy(normalized_text, normalized_trigger)
            if matched:
                return egg
    return None


def _best_result(results: list[dict], query: str, name_key: str) -> dict | None:
    normalized_query = _normalize(query)
    scored = []
    for result in results:
        name = _normalize(str(result.get(name_key) or ""))
        if not name:
            continue
        similarity = SequenceMatcher(
            None, normalized_query, name, autojunk=False
        ).ratio()
        if name == normalized_query:
            similarity = 2.0
        elif normalized_query and normalized_query in name:
            similarity += 0.5
        elif name and name in normalized_query:
            similarity += 0.3
        scored.append((similarity, float(result.get("popularity") or 0), result))
    if not scored:
        return None
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best = scored[0]
    return best[2] if best[0] >= 0.7 else None


def _prioritize_movies(movies: list[dict]) -> list[dict]:
    unique = {int(movie["id"]): movie for movie in movies if movie.get("id")}
    values = list(unique.values())
    if len(values) <= 3:
        return values
    first = min(values, key=lambda movie: str(movie.get("release_date") or "9999"))
    popular = max(
        values,
        key=lambda movie: (
            int(movie.get("vote_count") or 0),
            float(movie.get("popularity") or 0),
        ),
    )
    newest = max(values, key=lambda movie: str(movie.get("release_date") or ""))
    ordered = []
    for movie in (first, popular, newest):
        if movie not in ordered:
            ordered.append(movie)
    ordered.extend(sorted(
        (movie for movie in values if movie not in ordered),
        key=lambda movie: (
            int(movie.get("vote_count") or 0),
            float(movie.get("popularity") or 0),
        ),
        reverse=True,
    ))
    return ordered


def _film_ids(target: dict) -> list[dict]:
    target_type, name = target["type"], target["name"]
    if target_type == "film":
        results = rec.tmdb_get("/search/movie", query=name).get("results", [])
        movie = _best_result(results, name, "title")
        if not movie:
            return []
        related = rec.tmdb_get(
            f"/movie/{int(movie['id'])}/recommendations"
        ).get("results", [])
        if len(related) < 2:
            similar = rec.tmdb_get(
                f"/movie/{int(movie['id'])}/similar"
            ).get("results", [])
            related.extend(similar)
        return [movie, *_prioritize_movies(related)]

    if target_type == "series":
        collections = rec.tmdb_get(
            "/search/collection", query=name
        ).get("results", [])
        collection = _best_result(collections, name, "name")
        if collection:
            parts = rec.tmdb_get(
                f"/collection/{int(collection['id'])}"
            ).get("parts", [])
            return _prioritize_movies(parts)
        return _film_ids({"type": "film", "name": name})

    if target_type == "director":
        people = rec.tmdb_get("/search/person", query=name).get("results", [])
        person = _best_result(people, name, "name")
        if not person:
            return []
        credits = rec.tmdb_get(
            f"/person/{int(person['id'])}/movie_credits"
        )
        crew = [
            movie for movie in credits.get("crew", [])
            if movie.get("job") == "Director"
        ]
        return _prioritize_movies(crew)

    if target_type == "studio":
        companies = rec.tmdb_get("/search/company", query=name).get("results", [])
        company = _best_result(companies, name, "name")
        if not company:
            return []
        movies = rec.tmdb_get(
            "/discover/movie",
            **{
                "with_companies": int(company["id"]),
                "sort_by": "vote_count.desc",
                "vote_count.gte": 1,
                "page": 1,
            },
        ).get("results", [])
        return _prioritize_movies(movies)

    raise EasterEggLookupError(f"Unknown easter-egg target type: {target_type}")


def _candidate(movie_id: int, filters: dict) -> dict | None:
    movie = rec.tmdb_get(
        f"/movie/{movie_id}", append_to_response="credits"
    )
    release_date = str(movie.get("release_date") or "")
    if len(release_date) < 4:
        return None
    credits = movie.get("credits") or {}
    cast = [
        person["name"] for person in credits.get("cast", [])
        if person.get("name")
    ]
    crew = credits.get("crew", [])
    directors = [
        person["name"] for person in crew
        if person.get("name") and person.get("job") == "Director"
    ]
    countries = [
        country["iso_3166_1"] for country in movie.get("production_countries", [])
        if country.get("iso_3166_1")
    ]
    production_companies = movie.get("production_companies", [])
    candidate = {
        "id": f"movie-{movie_id}",
        "tmdb_id": movie_id,
        "title": movie.get("title") or movie.get("original_title") or "",
        "year": int(release_date[:4]),
        "type": "movie",
        "genres": "|".join(
            genre.get("name", "") for genre in movie.get("genres", [])
            if genre.get("name")
        ),
        "rating": float(movie.get("vote_average") or 0),
        "runtime": int(movie.get("runtime") or 0),
        "vote_count": int(movie.get("vote_count") or 0),
        "popularity": float(movie.get("popularity") or 0),
        "director": "|".join(directors),
        "cast": "|".join(cast),
        "_p": rec.norm_text(" ".join([*directors, *cast])),
        "countries": "|".join(countries),
        "country_names": ", ".join(rec.country_name(code) for code in countries),
        "overview": movie.get("overview") or "",
        "imdb_id": movie.get("imdb_id") or "",
        "cert": "",
        "source": "web",
        "_matched_company_ids": [
            int(company["id"]) for company in production_companies
            if company.get("id")
        ],
    }

    if filters.get("watch_providers"):
        region = (
            (filters.get("countries") or [None])[0]
            or filters.get("country")
            or "TR"
        )
        providers = rec.tmdb_get(
            f"/movie/{movie_id}/watch/providers"
        ).get("results", {}).get(region, {})
        candidate["_matched_watch_provider_ids"] = [
            int(provider["provider_id"])
            for key in ("flatrate", "rent", "buy")
            for provider in providers.get(key, [])
            if provider.get("provider_id")
        ]
    else:
        candidate["_matched_watch_provider_ids"] = []

    return candidate if rec.passes(candidate, filters) else None


def recommendations(
    egg_id: str,
    filters: dict,
    exclude_ids: set[str],
    count: int,
    lang: str,
) -> dict:
    egg = next((entry for entry in EASTER_EGGS if entry["id"] == egg_id), None)
    if not egg:
        raise EasterEggLookupError("Unknown easter-egg identifier")
    if rec.web_status() != "ok":
        raise EasterEggLookupError("TMDB is unavailable for hidden-door recommendations")

    target_movies = [_film_ids(target) for target in egg["targets"]]
    picks = []
    seen = set(exclude_ids)
    index = 0
    while len(picks) < count and any(index < len(items) for items in target_movies):
        for items in target_movies:
            if index >= len(items) or len(picks) >= count:
                continue
            movie_id = int(items[index]["id"])
            card_id = f"movie-{movie_id}"
            if card_id in seen or str(movie_id) in seen:
                continue
            candidate = _candidate(movie_id, filters)
            if candidate is None:
                continue
            candidate["why"] = (
                "Gizli kapının ardındaki film seçkisi."
                if lang == "Turkish" else
                "A film picked from behind the hidden cinema door."
            )
            candidate["synopsis"] = rec.first_sentences(candidate["overview"])
            picks.append(rec.card(candidate, len(picks), lang=lang))
            seen.add(card_id)
        index += 1

    return {
        "archetype": "The Hidden Door",
        "intro": "",
        "relaxed": False,
        "dropped": [],
        "used_web": True,
        "query": egg["id"],
        "picks": picks,
        "closest_picks": [],
        "ticket": {
            "date": datetime.date.today().isoformat(),
            "seat": "ROW: HIDDEN - SEAT: 42",
        },
    }
