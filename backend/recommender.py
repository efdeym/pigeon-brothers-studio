"""Local search (numpy) + optional TMDB web search. Metadata templates explain picks."""

from __future__ import annotations
from functools import lru_cache

from contextvars import ContextVar, Token, copy_context
import json
import math
import re
import socket
import time
from urllib.parse import urlparse
import atexit
import unicodedata
import csv
from pathlib import Path
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock, RLock

import chromadb
import numpy as np
import ollama
import requests

from config import (
    CHAT_MODELS, CHROMA_DIR, COLLECTION, EMBED_MODEL, EXTRAS_PATH, IMDB_CACHE_PATH,
    KEEP_ALIVE, OMDB_API_KEY, POSTER_DIR, TMDB_API_KEY,
)
try:
    import config as _config
    DATA_DIR = getattr(_config, "DATA_DIR", Path(__file__).resolve().parent / "data")
except ImportError:
    DATA_DIR = Path(__file__).resolve().parent / "data"

TRANSLATION_CACHE_PATH = IMDB_CACHE_PATH.with_name("translations.json")
_translation_lock = RLock()
_perf_timings: ContextVar[dict[str, float] | None] = ContextVar(
    "recommendation_perf_timings", default=None
)
_perf_lock = Lock()


def start_performance() -> tuple[dict[str, float], Token[dict[str, float] | None]]:
    timings: dict[str, float] = {}
    return timings, _perf_timings.set(timings)


def stop_performance(token: Token[dict[str, float] | None]) -> None:
    _perf_timings.reset(token)


def record_performance(stage: str, elapsed: float) -> None:
    timings = _perf_timings.get()
    if timings is not None:
        with _perf_lock:
            timings[stage] = timings.get(stage, 0.0) + elapsed
    print(f"[PERF] {stage}: {elapsed:.2f}s", flush=True)

try:
    from ddgs import DDGS
except ImportError:  # older package name
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None

CERT_ORDER = ["G", "PG", "PG-13", "R", "NC-17"]
TV_CERTS = {"TV-Y": "G", "TV-Y7": "G", "TV-G": "G", "TV-PG": "PG", "TV-14": "PG-13", "TV-MA": "R"}
RISKY = {"horror", "crime", "thriller", "war"}


ARTHOUSE_MIN_RATING = 7.0
ARTHOUSE_MIN_VOTES = 50
ARTHOUSE_MAX_VOTES = 5000
ARTHOUSE_MAX_POPULARITY = 50.0
ARTHOUSE_RANKING_CANDIDATES = 60
ARTHOUSE_COUNTRY_RANKING_CANDIDATES = 20
DRAMA_GENRE_ID = 18
ANIMATION_GENRE_ID = 16
FAMILY_GENRE_ID = 10751

HARD = {
    "mood_genres",
    "max_cert",
    "country",
    "countries",
    "exclude_countries",
    "person",
    "persons",
    "exclude_persons",
    "exclude_person_movie_ids",
    "directors",
    "exclude_people",
    "exclude_genres",
    "exclude_themes",
    "exclude_collections",
    "include_movie_ids",
    "movie_query",
    "required_themes",
    "arthouse",
    "min_rating",
    "max_runtime",
    "watch_providers",
    "companies",
}

# Filters are only relaxed after an explicit user choice.
SOFT = []

FRANCHISE_ALIASES = {
    "alacakaranlik": "twilight",
    "yuzuklerin efendisi": "lord of the rings",
    "yildiz savaslari": "star wars",
    "hizli ve ofkeli": "fast and furious",
    "karayip korsanlari": "pirates of the caribbean",
    "aclik oyunlari": "hunger games",
    "orumcek adam": "spider-man",
    "kara sovalye": "dark knight",
    "buz devri": "ice age",
    "oyuncak hikayesi": "toy story",
    "demir adam": "iron man",
    "yenilmezler": "avengers",
    "jurasik park": "jurassic park",
    "gelecege donus": "back to the future",
    "gorevimiz tehlike": "mission impossible",
}

GENRE_ALIASES = {
    "Action": ("aksiyon",),
    "Adventure": ("macera",),
    "Animation": ("animasyon", "cartoon", "çizgi film"),
    "Comedy": ("komedi",),
    "Crime": ("suç",),
    "Documentary": ("belgesel",),
    "Drama": ("dram",),
    "Family": ("aile",),
    "Fantasy": ("fantastik",),
    "History": ("tarih",),
    "Horror": ("korku",),
    "Music": ("müzik", "musical"),
    "Mystery": ("gizem",),
    "Romance": ("romantik",),
    "Science Fiction": ("sci-fi", "sci fi", "scifi", "bilim kurgu", "bilimkurgu"),
    "TV Movie": ("television movie", "televizyon filmi"),
    "Thriller": ("gerilim",),
    "War": ("savaş",),
    "Western": ("vahşi batı",),
}
GENRE_TURKISH = {
    "Action": "Aksiyon", "Adventure": "Macera", "Animation": "Animasyon",
    "Comedy": "Komedi", "Crime": "Suç", "Documentary": "Belgesel",
    "Drama": "Dram", "Family": "Aile", "Fantasy": "Fantastik", "History": "Tarih",
    "Horror": "Korku", "Music": "Müzik", "Mystery": "Gizem", "Romance": "Romantik",
    "Science Fiction": "Bilim kurgu", "TV Movie": "TV filmi", "Thriller": "Gerilim",
    "War": "Savaş", "Western": "Vahşi Batı",
}

_GHOST = r"\b(ghosts?|spirits?|haunt\w*|possess\w*|poltergeist\w*|specters?|spectres?|ruh\w*|hayalet\w*)\b"
_DEMON = r"\b(demons?|demonic|devil|satan\w*|exorcis\w*|iblis\w*|seytan\w*)\b"
# anahtar: (kullanıcının yazdığı kelime regex'i [aksansız], film özetinde aranacak regex)
THEMES = {
    "cin": (r"\bcin(?:ler\w*|li)?\b", r"\b(jinns?|djinns?|genies?|cin|cinler\w*)\b"),
    "ruh": (r"\bruh(?!\s*hal)\w*", _GHOST),
    "hayalet": (r"\bhayalet\w*|\bghosts?\b", _GHOST),
    "iblis": (r"\b(iblis\w*|seytan\w*|demons?|devil)\b", _DEMON),
    "zombi": (r"\b(zombi\w*|zombies?)\b", r"\b(zombi\w*|zombies?)\b"),
    "vampir": (r"\b(vampir\w*|vampires?)\b", r"\bvampir\w*"),
    "cadi": (
        r"\b(cadi(?!lar\s+bayrami)\w*|witch\w*)\b",
        r"\b(witch\w*|cadi(?!lar\s+bayrami)\w*)\b",
    ),
    "halloween": (
        r"\b(halloween|cadilar\s+bayrami)\b",
        r"\b(halloween|cadilar\s+bayrami)\b",
    ),
    "dogaustu": (r"\b(dogaustu\w*|paranormal|supernatural)\b",
             r"\b(paranormal|supernatural|ghosts?|spirits?|haunt\w*|possess\w*|demons?|exorcis\w*)\b"),
    "yilbasi": (r"\b(yilbasi\w*|christmas|xmas|new\s*year\w*|noel\w*)\b",
            r"\b(christmas|xmas|santa|new year\w*|noel)\b"),
    "superkahraman": (
        r"\b(super[\s-]*hero(?:es|s)?|super[\s-]*kahraman\w*)\b",
        r"\bsuper[\s-]*hero(?:es|s)?\b|\bsuper[\s-]*kahraman\w*\b",
    ),
    "arkadaslik": (r"\b(arkadaslik\w*|friendship)\b",
                   r"\b(friends?|friendship|best friends?|buddy|buddies|pals?)\b"),
    "uzay": (r"\b(uzay\w*|outer\s*space|space|astronaut\w*)\b",
             r"\b(outer space|spaceships?|spacecraft|space station|astronauts?|galax\w+|interstellar|planets?)\b"),
    "gore": (
        r"\b(kanli\w*|gore|gory|bloody|splatter|violent\w*|violence|graphic)\b",
        r"\b(gore|gory|bloody|blood|splatter|slasher|massacre|mutilat\w*|brutal\w*|"
        r"violent\w*|violence|graphic violence)\b",
    ),
}

# Tema seçilince embedding sorgusuna eklenecek İngilizce zevk cümlesi
THEME_TASTE = {
    "yilbasi": "a Christmas holiday story",
    "halloween": "a Halloween story",
    "superkahraman": "a superhero story",
    "arkadaslik": "a story about friendship",
    "uzay": "a story set in outer space",
    "zombi": "a zombie story",
    "vampir": "a vampire story",
}
# Temanın tipik türü (çelişki uyarısı için)
THEME_GENRE = {
    "uzay": "Science Fiction", "zombi": "Horror", "vampir": "Horror",
    "iblis": "Horror", "ruh": "Horror", "hayalet": "Horror", "cin": "Horror",
}

COUNTRY_NAMES = {
    "US": "United States of America", "GB": "United Kingdom", "FR": "France", "DE": "Germany",
    "IT": "Italy", "ES": "Spain", "TR": "Turkey", "JP": "Japan", "KR": "South Korea", "IN": "India",
    "CN": "China", "HK": "Hong Kong", "TW": "Taiwan", "RU": "Russia", "BR": "Brazil", "MX": "Mexico",
    "AR": "Argentina", "CA": "Canada", "AU": "Australia", "NZ": "New Zealand", "SE": "Sweden",
    "DK": "Denmark", "NO": "Norway", "FI": "Finland", "NL": "Netherlands", "BE": "Belgium",
    "CH": "Switzerland", "AT": "Austria", "PL": "Poland", "CZ": "Czech Republic", "GR": "Greece",
    "PT": "Portugal", "IE": "Ireland", "IR": "Iran", "IL": "Israel", "EG": "Egypt",
    "ZA": "South Africa", "TH": "Thailand", "ID": "Indonesia", "HU": "Hungary", "RO": "Romania",
    "UA": "Ukraine", "CL": "Chile", "CO": "Colombia", "IS": "Iceland",
}
COUNTRY_TR = {
    "US": "ABD", "GB": "İngiltere", "FR": "Fransa", "DE": "Almanya", "IT": "İtalya", "ES": "İspanya",
    "TR": "Türkiye", "JP": "Japonya", "KR": "Güney Kore", "IN": "Hindistan", "CN": "Çin",
    "RU": "Rusya", "BR": "Brezilya", "MX": "Meksika", "CA": "Kanada", "AU": "Avustralya",
    "AR": "Arjantin", "AT": "Avusturya", "BE": "Belçika", "CH": "İsviçre",
    "CL": "Şili", "CO": "Kolombiya", "CZ": "Çekya", "EG": "Mısır", "HK": "Hong Kong",
    "HU": "Macaristan", "ID": "Endonezya", "IE": "İrlanda", "IL": "İsrail",
    "IR": "İran", "IS": "İzlanda", "GR": "Yunanistan", "NL": "Hollanda",
    "NO": "Norveç", "NZ": "Yeni Zelanda", "PL": "Polonya", "PT": "Portekiz",
    "RO": "Romanya", "SE": "İsveç", "TH": "Tayland", "TW": "Tayvan",
    "UA": "Ukrayna", "ZA": "Güney Afrika", "DK": "Danimarka", "FI": "Finlandiya",
}

TR_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
TR_WORDS = {
    "selam", "merhaba", "naber", "istiyorum", "olsun", "evet", "hayır", "hayir",
    "dizi", "izlemek", "türk", "aile", "komik", "korku", "ben", "bana", "öner",
    "oner", "ne", "nasıl", "nasil", "romantik", "komedi", "yilbasi", "film",
    "filmi", "filmler", "bir", "ve", "temali", "guzel", "cok", "icin", "olan",
    "naptin", "oynasin", "oynadigi", "cadilar", "bayrami", "turkiye", "turk",
}
EN_WORDS = {
    "the", "is", "are", "what", "want", "movie", "movies", "film", "films",
    "something", "please", "hello", "hi", "yes", "no", "funny", "scary", "me",
    "my", "i", "like", "looking", "for", "romantic", "comedy", "christmas",
    "new", "year", "recommend", "watch", "with", "and", "a", "to", "do",
}
NON_ASCII = re.compile(r"[^\x00-\x7F]")
EN_STOP = {"the", "and", "with", "that", "this", "for", "you", "your", "because", "who", "his", "her",
           "from", "when", "into", "about", "which", "they", "their", "while", "are", "was", "has", "have"}
TR_STOP = {"ve", "bir", "bu", "ile", "için", "gibi", "olan", "daha", "ama", "çok"}


CHOOSE_PROMPT = """Select <<COUNT>> films matching the viewer.

Request: <<SAID>>
Taste: <<TASTE>>

Films:
<<CANDIDATES>>

Choose the <<COUNT>> best matches. Return JSON only:
{"picks": [{"id": "..."}]}

Use only candidate ids. Never invent facts."""

INTRO = {"Turkish": "Senin için seçtiklerim:", "English": "Here's tonight's programme:"}


@dataclass
class Index:
    ids: list[str]
    metas: list[dict]
    overviews: list[str]
    matrix: np.ndarray
    pos: dict[str, int]


_client = chromadb.PersistentClient(path=CHROMA_DIR)
_ollama_client = ollama.Client()

atexit.register(_ollama_client.close)
_index: Index | None = None
_facets: dict | None = None
_people: list | None = None
_people_by_first_word: dict[str, list[tuple[str, str, int]]] | None = None
_imdb: dict | None = None
_has_certs = False
_online = (0.0, False)
_genres: tuple[dict, dict] | None = None
_translations: dict | None = None
_catalog_keywords: dict[str, str] | None = None


# ---------- small helpers ----------
def norm_text(s: str) -> str:
    """Lower-case, strip accents, Turkish dotless i -> i ('Yılmaz' -> 'yilmaz')."""
    s = unicodedata.normalize("NFKD", (s or "").replace("İ", "I").replace("ı", "i").casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


def split(s) -> list[str]:
    return [x for x in (s or "").split("|") if x]


def _catalog_keyword_text(tmdb_id) -> str:
    global _catalog_keywords
    if _catalog_keywords is None:
        mapping = {}
        for name in ("tmdb_5000_movies.csv", "tr_movies.csv"):
            path = DATA_DIR / name
            if not path.exists():
                continue
            try:
                with path.open("r", encoding="utf-8", newline="") as handle:
                    for row in csv.DictReader(handle):
                        try:
                            mid = str(int(float(row.get("id", 0))))
                        except (TypeError, ValueError):
                            continue
                        raw = row.get("keywords", "")
                        try:
                            values = json.loads(raw) if raw.startswith("[") else []
                        except (json.JSONDecodeError, TypeError):
                            values = []
                        keywords = "|".join(
                            str(item.get("name", ""))
                            for item in values
                            if isinstance(item, dict)
                        )
                        if keywords:
                            mapping[mid] = norm_text(keywords)
            except OSError:
                continue
        _catalog_keywords = mapping
    try:
        key = str(int(float(tmdb_id)))
    except (TypeError, ValueError):
        key = ""
    return _catalog_keywords.get(key, "")


def content_tags(m: dict) -> set[str]:
    explicit = m.get("_content_tags")
    if explicit:
        if isinstance(explicit, str):
            return {norm_text(x) for x in explicit.split("|") if x}
        if isinstance(explicit, (list, tuple, set)):
            return {norm_text(str(x)) for x in explicit if x}

    genres = {norm_text(g) for g in split(m.get("genres"))}
    keywords = norm_text(
        " ".join(filter(None, (
            str(m.get("keywords") or ""),
            str(m.get("_k") or ""),
        )))
    )
    tags = set()
    if "horror" in genres:
        tags.add("horror")
    if re.search(
        r"\b(ghost|witch|curse|demon|zombie|vampire|paranormal|supernatural|possessed?|haunted)\b",
        keywords,
    ):
        tags.add("horror")
    if re.search(
        r"\b(gore|gory|bloody|blood|splatter|slasher|massacre|mutilat\w*|brutal\w*|"
        r"violent\w*|violence|graphic violence)\b",
        keywords,
    ):
        tags.add("gore")
    return tags


def norm_cert(c: str) -> str:
    c = (c or "").strip().upper()
    c = TV_CERTS.get(c, c)
    return c if c in CERT_ORDER else ""


def _read_json(path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def is_online() -> bool:
    global _online
    if time.time() - _online[0] < 20:
        return _online[1]
    ok = False
    for host, port in (("api.themoviedb.org", 443), ("duckduckgo.com", 443), ("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            socket.create_connection((host, port), timeout=2.5).close()
            ok = True
            break
        except OSError:
            continue
    _online = (time.time(), ok)
    return ok


def detect_lang(text: str) -> str | None:
    words = [
        norm_text(word)
        for word in re.findall(r"[a-zçğıöşü]+", text.lower())
    ]
    tr_words = {norm_text(word) for word in TR_WORDS}
    en_words = {norm_text(word) for word in EN_WORDS}
    tr = sum(word in tr_words for word in words)
    en = sum(word in en_words for word in words)
    return "Turkish" if tr > en else "English" if en > tr and en else None


def chat_models() -> list[str]:
    try:
        return [m.model for m in _ollama_client.list().models if "embed" not in m.model.lower()]
    except Exception:  # noqa: BLE001
        return []


def pick_model(preferred: str | None = None) -> str | None:
    names = chat_models()
    if preferred and preferred in names:
        return preferred
    for pref in CHAT_MODELS:
        for name in names:
            if name.startswith(pref):
                return name
    return None

@lru_cache(maxsize=256)
def to_english(text: str, model: str, force: bool = False) -> str:
    """The embedding model is English-focused. Translate when the chat is Turkish or text has accents."""
    if not (force or NON_ASCII.search(text)):
        return text
    try:
        out = _ollama_client.chat(
            model=model,
            messages=[{"role": "user", "content": "Translate to English. Output only the translation.\n\n" + text}],
            options={"temperature": 0, "num_predict": 160},
            keep_alive=KEEP_ALIVE,
        )
        return out["message"]["content"].strip() or text
    except Exception:  # noqa: BLE001
        return text


def _translation_cache() -> dict:
    global _translations
    with _translation_lock:
        if _translations is None:
            _translations = _read_json(TRANSLATION_CACHE_PATH)
        return _translations


def _store_translation(key: str, value) -> None:
    with _translation_lock:
        cache = _translation_cache()
        cache[key] = value
        try:
            TRANSLATION_CACHE_PATH.write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as err:
            print(f"[LOCALIZATION] translation cache write failed: {err}", flush=True)


def _translate_to_turkish(
    text: str, model: str, preserve_names: list[str] | None = None
) -> str:
    masked = text
    tokens = []
    for i, name in enumerate(sorted(set(preserve_names or []), key=len, reverse=True)):
        if not name.strip():
            continue
        token = f"ZXQNAME{i}QXZ"
        masked, count = re.subn(re.escape(name), token, masked, flags=re.I)
        if count:
            tokens.append((token, name))
    prompt = (
        "Translate this film text into natural Turkish. Preserve every placeholder "
        "exactly and do not translate film titles or people's names. Do not add facts. "
        "Output only the translation.\n\n" + masked
    )
    try:
        response = _ollama_client.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0, "num_predict": 500},
            keep_alive=KEEP_ALIVE,
        )
        translated = response["message"]["content"].strip()
        if not translated:
            raise ValueError("Ollama returned an empty Turkish translation")
        for token, name in tokens:
            if token.casefold() not in translated.casefold():
                raise ValueError("Ollama did not preserve a protected name token")
            translated = re.sub(
                re.escape(token), lambda _: name, translated, flags=re.I
            )
        return translated
    except Exception as err:  # noqa: BLE001
        print(f"[LOCALIZATION] Turkish translation failed: {err}", flush=True)
        raise RuntimeError("Turkish text translation failed") from err


def _cached_turkish_translation(
    film_id: str, kind: str, text: str, model: str, preserve_names: list[str] | None = None
) -> str:
    key = f"{film_id}:tr-TR:{kind}"
    cached = _translation_cache().get(key)
    if isinstance(cached, str) and cached:
        return cached
    translated = _translate_to_turkish(text, model, preserve_names)
    _store_translation(key, translated)
    return translated


def localize_picks(picks: list[dict], lang: str, model: str) -> list[dict]:
    if lang != "Turkish":
        return picks

    def localize_one(pick: dict) -> dict:
        item = dict(pick)
        film_id = str(item.get("tmdb_id") or item.get("id") or "")
        cache_key = f"{film_id}:tr-TR:overview"
        overview = _translation_cache().get(cache_key)
        if not isinstance(overview, str) or not overview:
            turkish_overview = ""
            tmdb_id = item.get("tmdb_id")
            if tmdb_id and web_status() == "ok":
                try:
                    print(
                        "[LOCALIZATION] TMDB movie overview "
                        + json.dumps(
                            {"movie_id": tmdb_id, "language": "tr-TR"},
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
                    details = tmdb_get(f"/movie/{int(tmdb_id)}", language="tr-TR")
                    turkish_overview = str(details.get("overview") or "").strip()
                except Exception as err:  # noqa: BLE001
                    print(f"[LOCALIZATION] TMDB Turkish overview lookup failed: {err}", flush=True)

            if turkish_overview:
                overview = turkish_overview
                _store_translation(cache_key, overview)
            else:
                english = str(item.get("overview") or item.get("synopsis") or "").strip()
                if norm_text(english) == "no english synopsis available":
                    english = ""
                if english:
                    preserve_names = [
                        str(item.get("title") or ""),
                        *split(item.get("director")),
                        *split(item.get("cast")),
                    ]
                    overview = _cached_turkish_translation(
                        film_id, "overview", english, model, preserve_names
                    )
                else:
                    overview = "Türkçe özet bulunamadı."

        item["overview"] = overview
        item["synopsis"] = first_sentences(overview)
        return item

    if len(picks) < 2:
        return [localize_one(pick) for pick in picks]
    with ThreadPoolExecutor(max_workers=min(3, len(picks))) as executor:
        return list(executor.map(localize_one, picks))


# ---------- index ----------
def index() -> Index:
    global _index, _has_certs
    if _index is None:
        started = time.perf_counter()
        res = _client.get_collection(COLLECTION).get(include=["embeddings", "metadatas", "documents"])
        mat = np.asarray(res["embeddings"], dtype=np.float32)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9
        extras = _read_json(EXTRAS_PATH)
        metas = []
        for tid, m, doc in zip(res["ids"], res["metadatas"], res["documents"]):
            e = extras.get(tid, {})
            keyword_text = norm_text(str(m.get("keywords") or "")) or _catalog_keyword_text(m.get("tmdb_id"))
            explicit_tags = norm_text(str(m.get("content_tags") or ""))
            metas.append({
                **m, "id": tid, "imdb_id": e.get("imdb_id", ""), "cert": norm_cert(e.get("cert", "")),
                "collection_id": int(m.get("collection_id") or e.get("collection_id") or 0),
                "collection_name": str(m.get("collection_name") or e.get("collection_name") or ""),
                "_p": norm_text(f"{m.get('director', '')}|{m.get('cast', '')}"),
                "_t": norm_text(m.get("title", "")),
                "_o": norm_text(doc or ""),
                "_k": keyword_text,
                "_content_tags": explicit_tags,
            })
        _has_certs = any(m["cert"] for m in metas)
        ids = list(res["ids"])
        _index = Index(ids, metas, list(res["documents"]), mat, {t: i for i, t in enumerate(ids)})
        record_performance("index_load", time.perf_counter() - started)
    return _index


def index_size() -> int:
    return len(index().ids)


def has_certs() -> bool:
    index()
    return _has_certs


def index_stats() -> dict:
    ms = index().metas
    return {
        "titles": len(ms),
        "with_country": sum(1 for m in ms if m.get("countries")),
        "turkish": sum(1 for m in ms if "TR" in split(m.get("countries"))),
        "with_cert": sum(1 for m in ms if m.get("cert")),
    }


def poster_count() -> int:
    return len(list(POSTER_DIR.glob("*.jpg"))) if POSTER_DIR.exists() else 0


def facets() -> dict:
    """Countries come from a fixed list (so the menu always works) plus counts from the local index."""
    global _facets
    if _facets is None:
        counts, names, genres, years = Counter(), dict(COUNTRY_NAMES), Counter(), []
        for m in index().metas:
            codes = split(m.get("countries"))
            for code, name in zip(codes, split(m.get("country_names"))):
                names.setdefault(code, name)
            for code in codes:
                counts[code] += 1
            for g in split(m.get("genres")):
                genres[g] += 1
            if m.get("year"):
                years.append(m["year"])
        rows = [{"code": c, "name": n, "count": counts.get(c, 0)} for c, n in names.items()]
        rows.sort(key=lambda r: r["name"])
        _facets = {
            "countries": rows,
            "genres": sorted(genres),
            "years": {"min": min(years, default=1920), "max": max(years, default=2020)},
        }
    return _facets


def country_name(code: str, tr: bool = False) -> str:
    if tr and code in COUNTRY_TR:
        return COUNTRY_TR[code]
    return COUNTRY_NAMES.get(code, code)


# ---------- TMDB (optional, internet) ----------
@lru_cache(maxsize=512)
def tmdb_get(path: str, **params):
    started = time.perf_counter()
    headers, p = {}, {"language": "en-US", **params}
    if TMDB_API_KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {TMDB_API_KEY}"
    else:
        p["api_key"] = TMDB_API_KEY
    try:
        r = requests.get(f"https://api.themoviedb.org/3{path}", params=p, headers=headers, timeout=10)
        r.raise_for_status()
        return r.json()
    finally:
        record_performance("tmdb_request", time.perf_counter() - started)


def web_status() -> str:
    if not TMDB_API_KEY:
        return "no_key"
    if not is_online():
        return "offline"
    return "ok"


class CollectionLookupError(RuntimeError):
    pass


class PersonLookupError(RuntimeError):
    pass


@lru_cache(maxsize=256)
def excluded_person_movie_ids(person_name: str) -> tuple[str, tuple[int, ...]]:
    query = person_name.strip()
    if not query:
        raise PersonLookupError("Excluded actor name is empty")
    status = web_status()
    if status != "ok":
        raise PersonLookupError(
            f"TMDB is {status}; cannot safely verify excluded actor {query!r}"
        )

    try:
        results = tmdb_get("/search/person", query=query).get("results", [])
        matches = [
            person for person in results
            if person.get("id") is not None
            and norm_text(str(person.get("name") or "")) == norm_text(query)
        ]
        if not matches:
            raise PersonLookupError(
                f"TMDB could not identify excluded actor {query!r}"
            )

        movie_ids = set()
        for person in matches:
            credits = tmdb_get(f"/person/{int(person['id'])}/movie_credits")
            cast = credits.get("cast")
            if not isinstance(cast, list):
                raise PersonLookupError(
                    f"TMDB returned invalid movie credits for {query!r}"
                )
            movie_ids.update(
                int(movie["id"])
                for movie in cast
                if isinstance(movie, dict)
                and movie.get("id") is not None
                and str(movie["id"]).isdigit()
            )
    except requests.RequestException as err:
        raise PersonLookupError(
            f"Could not verify excluded actor {query!r}: {err}"
        ) from err

    return str(matches[0]["name"]), tuple(sorted(movie_ids))


_COLLECTION_SUFFIXES = {
    "collection", "collections", "film", "films", "movie", "movies",
    "franchise", "saga", "series", "seri", "serisi", "serileri",
    "dizi", "dizisi", "dizileri",
}


def _collection_core(value: str) -> str:
    words = re.findall(r"[a-z0-9]+", norm_text(value))
    words = [word for word in words if word not in _COLLECTION_SUFFIXES]
    if words and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def _same_collection_name(left: str, right: str) -> bool:
    left_core = _collection_core(left)
    right_core = _collection_core(right)
    return left_core == right_core or left_core.replace(" ", "") == right_core.replace(" ", "")



@lru_cache(maxsize=128)
def _resolve_collection_movie_ids(collection_name: str) -> tuple[int, ...]:
    query = collection_name.strip()
    core = _collection_core(query)
    if not core:
        return ()
    status = web_status()
    if status != "ok":
        raise CollectionLookupError(
            f"TMDB is {status}; cannot safely exclude series {query!r}"
        )

    print(
        "[FILTERS] TMDB /search/collection "
        + json.dumps({"query": query, "core": core}, ensure_ascii=False, sort_keys=True),
        flush=True,
    )
    try:
        collection = None
        queries = list(dict.fromkeys((query, core)))
        for search_query in queries:
            results = tmdb_get(
                "/search/collection", query=search_query
            ).get("results", [])
            collection = next(
                (
                    item for item in results
                    if item.get("id") is not None
                    and _same_collection_name(str(item.get("name", "")), core)
                ),
                None,
            )
            if collection:
                break

        if not collection:
            for search_query in queries:
                results = tmdb_get(
                    "/search/collection", query=search_query, language="tr-TR"
                ).get("results", [])
                collection = next(
                    (
                        item for item in results
                        if item.get("id") is not None
                        and _same_collection_name(str(item.get("name", "")), core)
                    ),
                    None,
                )
                if collection:
                    break

        if not collection:
            for search_query in queries:
                results = tmdb_get(
                    "/search/movie", query=search_query
                ).get("results", [])
                movie = next(
                    (
                        item for item in results
                        if item.get("id") is not None
                        and _same_collection_name(str(item.get("title", "")), core)
                    ),
                    None,
                )
                if movie:
                    details = tmdb_get(f"/movie/{int(movie['id'])}")
                    collection = details.get("belongs_to_collection")
                    if collection:
                        break
        if not collection:
            for search_query in queries:
                results = tmdb_get(
                    "/search/movie", query=search_query, language="tr-TR"
                ).get("results", [])
                movie = next(
                    (
                        item for item in results
                        if item.get("id") is not None
                        and _same_collection_name(str(item.get("title", "")), core)
                    ),
                    None,
                )
                if movie:
                    details = tmdb_get(f"/movie/{int(movie['id'])}")
                    collection = details.get("belongs_to_collection")
                    if collection:
                        break
        if not collection:
            print(
                "[FILTERS] no TMDB collection match "
                + json.dumps({"query": query}, ensure_ascii=False, sort_keys=True),
                flush=True,
            )
            return ()

        collection_id = int(collection["id"])
        parts = tmdb_get(f"/collection/{collection_id}").get("parts", [])
    except requests.RequestException as err:
        raise CollectionLookupError(
            f"Could not resolve excluded series {query!r}: {err}"
        ) from err

    movie_ids = tuple(sorted({
        int(part["id"])
        for part in parts
        if part.get("id") is not None and str(part["id"]).isdigit()
    }))
    if not movie_ids:
        print(
            "[FILTERS] TMDB collection has no movie parts "
            + json.dumps({"query": query, "collection_id": collection_id}, ensure_ascii=False, sort_keys=True),
            flush=True,
        )
        return ()
    print(
        "[FILTERS] TMDB collection exclusion "
        + json.dumps(
            {"query": query, "collection_id": collection_id, "movie_ids": movie_ids},
            ensure_ascii=False,
            sort_keys=True,
        ),
        flush=True,
    )
    return movie_ids


_SERIES_NOISE = {
    "the", "series", "saga", "franchise", "collection", "trilogy", "universe",
    "movies", "films", "movie", "film", "serisi", "serisinden", "serisinin",
    "filmleri", "filmlerinden", "evreni", "part", "of", "from", "in",
}
_SEQUEL_NEXT_WORDS = {
    "2", "3", "4", "5", "6", "7", "8", "ii", "iii", "iv", "v", "vi",
    "part", "chapter", "saga", "returns", "reloaded", "revolutions",
    "resurrections", "begins", "rises", "forever", "legacy", "origins",
    "eclipse", "new", "breaking", "dawn", "awakens", "strikes", "beyond",
}


def _normalize_collection_query(name: str) -> str:
    tokens = [
        tok for tok in re.findall(r"[a-z0-9-]+", norm_text(name))
        if tok not in _SERIES_NOISE
    ]
    cleaned = " ".join(tokens).strip()
    if not cleaned:
        cleaned = norm_text(name).strip()
    return FRANCHISE_ALIASES.get(cleaned, cleaned)


def _local_tmdb_ids() -> set[int] | None:
    try:
        ix = index()
    except Exception:  # noqa: BLE001
        return None
    ids = set()
    for m in ix.metas:
        tid = _finite_number(m.get("tmdb_id"))
        if tid is not None and tid > 0 and tid.is_integer():
            ids.add(int(tid))
    return ids


def is_in_local_catalog(movie: dict) -> bool:
    try:
        ix = index()
    except Exception:  # noqa: BLE001
        return False
    mid = str(movie.get("id") or "")
    if mid and mid in ix.pos:
        return True
    tid = _finite_number(movie.get("tmdb_id"))
    if tid is not None and tid > 0 and tid.is_integer():
        local_ids = _local_tmdb_ids()
        return bool(local_ids and int(tid) in local_ids)
    return False


@lru_cache(maxsize=128)
def _local_collection_movie_ids(collection_name: str) -> tuple[int, ...]:
    """Resolve franchise/series films from the local catalog using collection metadata,
    canonical title/saga patterns, and shared lead-cast + director/keyword clustering."""
    q = _normalize_collection_query(collection_name)
    if not q:
        return ()
    try:
        metas = index().metas
    except Exception:  # noqa: BLE001
        return ()

    seed_indices: set[int] = set()
    matched_cids: set[int] = set()
    matched_cnames: set[str] = set()

    for idx, m in enumerate(metas):
        cname = norm_text(str(m.get("collection_name") or "")).strip()
        cname_core = _normalize_collection_query(cname) if cname else ""
        cid = int(m.get("collection_id") or 0)
        if cname and (cname == q or cname_core == q or q in cname or (cname_core and cname_core in q)):
            seed_indices.add(idx)
            if cid > 0:
                matched_cids.add(cid)
            matched_cnames.add(cname)

    if matched_cids or matched_cnames:
        for idx, m in enumerate(metas):
            cid = int(m.get("collection_id") or 0)
            cname = norm_text(str(m.get("collection_name") or "")).strip()
            if (cid > 0 and cid in matched_cids) or (cname and cname in matched_cnames):
                seed_indices.add(idx)

    multi_word = len(q.split()) >= 2
    for idx, m in enumerate(metas):
        mt = norm_text(str(m.get("title") or m.get("_t") or "")).strip()
        mt_core = re.sub(r"^the\s+", "", mt).strip()
        if not mt_core:
            continue
        if (
            mt == q
            or mt_core == q
            or mt_core.startswith(f"{q} saga")
            or mt_core.startswith(f"{q}:")
            or mt_core.startswith(f"{q} -")
        ):
            seed_indices.add(idx)
            continue
        if mt_core.startswith(q + " ") or mt.startswith(q + " "):
            if multi_word:
                seed_indices.add(idx)
            else:
                rem = mt_core[len(q):].strip() if mt_core.startswith(q + " ") else mt[len(q):].strip()
                first_word = (re.findall(r"[a-z0-9]+", rem) or [""])[0]
                if first_word in _SEQUEL_NEXT_WORDS:
                    seed_indices.add(idx)

    if not seed_indices:
        return ()

    # General franchise expansion: catch sequels whose title lacks the series name
    # (e.g. "The Dark Knight" after "Batman Begins") via shared lead cast + director/keyword.
    expanded = set(seed_indices)
    seed_profiles = []
    for sidx in seed_indices:
        sm = metas[sidx]
        seed_profiles.append((
            {norm_text(x) for x in split(sm.get("cast"))[:5] if x},
            {norm_text(x) for x in split(sm.get("director")) if x},
        ))

    for idx, m in enumerate(metas):
        if idx in expanded:
            continue
        m_cast = {norm_text(x) for x in split(m.get("cast"))[:5] if x}
        m_dirs = {norm_text(x) for x in split(m.get("director")) if x}
        for s_cast, s_dirs in seed_profiles:
            if len(m_cast & s_cast) >= 2 and (m_dirs & s_dirs):
                expanded.add(idx)
                break

    out = set()
    for idx in expanded:
        tid = _finite_number(metas[idx].get("tmdb_id"))
        if tid is not None and tid > 0 and tid.is_integer():
            out.add(int(tid))
    return tuple(sorted(out))


def _collection_movie_ids(collection_name: str) -> tuple[int, ...]:
    query = collection_name.strip()
    if not query:
        return ()
    local_ids = _local_collection_movie_ids(query)
    status = web_status()
    if status != "ok":
        if local_ids:
            return local_ids
        try:
            index()
            return ()
        except Exception as err:  # noqa: BLE001
            raise CollectionLookupError(
                f"TMDB is {status}; cannot safely exclude series {query!r}"
            ) from err
    tmdb_ids = _resolve_collection_movie_ids(_normalize_collection_query(query) or query)
    return tuple(sorted(set(local_ids) | set(tmdb_ids)))


def resolve_movie_request(query: str) -> tuple[int, ...]:
    """Resolve a requested title or franchise to TMDB movie IDs."""
    query = query.strip()
    if not query:
        return ()
    if web_status() != "ok":
        return ()

    normalized_query = re.sub(r"[^a-z0-9]", "", norm_text(query))
    if not normalized_query:
        return ()

    def is_similar_title(title: str) -> bool:
        normalized_title = re.sub(r"[^a-z0-9]", "", norm_text(title))
        if not normalized_title:
            return False
        if normalized_query == normalized_title:
            return True
        if len(normalized_query) >= 6 and normalized_query in normalized_title:
            return True
        return (
            len(normalized_query) >= 6
            and SequenceMatcher(None, normalized_query, normalized_title, autojunk=False).ratio() >= 0.82
        )

    try:
        results = tmdb_get("/search/movie", query=query).get("results", [])
    except requests.RequestException as err:
        raise CollectionLookupError(f"Could not search movie title {query!r}: {err}") from err
    matching_ids = {
        int(movie["id"])
        for movie in results
        if movie.get("id") is not None
        and is_similar_title(str(movie.get("title") or ""))
    }
    try:
        collection_ids = _resolve_collection_movie_ids(query)
    except CollectionLookupError as err:
        if not matching_ids:
            raise
        logger.warning("Could not search TMDB collections for %r: %s", query, err)
        collection_ids = ()
    return tuple(sorted(matching_ids | set(collection_ids)))


def _collection_title_matches(movie: dict, collection_name: str) -> bool:
    q = _normalize_collection_query(collection_name)
    if not q:
        return False
    title = norm_text(str(movie.get("title") or movie.get("_t") or "")).strip()
    title_core = re.sub(r"^the\s+", "", title).strip()
    metadata_name = norm_text(str(movie.get("collection_name") or "")).strip()
    metadata_core = _normalize_collection_query(metadata_name) if metadata_name else ""
    if metadata_name and (metadata_name == q or metadata_core == q or q in metadata_name):
        return True
    if (
        title == q
        or title_core == q
        or title_core.startswith(f"{q} saga")
        or title_core.startswith(f"{q}:")
        or title_core.startswith(f"{q} -")
    ):
        return True
    if title_core.startswith(q + " ") or title.startswith(q + " "):
        if len(q.split()) >= 2:
            return True
        rem = title_core[len(q):].strip() if title_core.startswith(q + " ") else title[len(q):].strip()
        first_word = (re.findall(r"[a-z0-9]+", rem) or [""])[0]
        return first_word in _SEQUEL_NEXT_WORDS
    return False


def tmdb_test() -> tuple[bool, str]:
    if not TMDB_API_KEY:
        return False, "No TMDB key in the backend. Put it in keys.bat and start with run_backend.bat."
    try:
        t = time.time()
        tmdb_get("/configuration")
        return True, f"TMDB internet search works ({int((time.time() - t) * 1000)} ms)"
    except Exception as err:  # noqa: BLE001
        return False, f"TMDB request failed: {err}"


def genre_maps() -> tuple[dict, dict]:
    global _genres
    if _genres is None:
        lst = tmdb_get("/genre/movie/list")["genres"]
        _genres = ({g["name"].lower(): g["id"] for g in lst}, {g["id"]: g["name"] for g in lst})
    return _genres


def _keyword_name(value: str) -> str:
    value = norm_text(value).replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


@lru_cache(maxsize=1)
def _holiday_keyword_ids() -> tuple[str, str]:
    queries = (
        ("christmas", {"christmas"}),
        ("new year's eve", {"new years eve"}),
    )
    ids = []
    for query, exact_names in queries:
        results = tmdb_get("/search/keyword", query=query).get("results", [])
        keyword = next(
            (item for item in results if _keyword_name(item.get("name", "")) in exact_names),
            None,
        )
        if not keyword or keyword.get("id") is None:
            raise RuntimeError(f"TMDB holiday keyword not found: {query}")
        ids.append(str(keyword["id"]))
    return ids[0], ids[1]


@lru_cache(maxsize=1)
def _superhero_keyword_id() -> str:
    results = tmdb_get("/search/keyword", query="superhero").get("results", [])
    keyword = next(
        (item for item in results if _keyword_name(item.get("name", "")) in {"superhero", "superheroes"}),
        None,
    )
    if not keyword or keyword.get("id") is None:
        raise RuntimeError("TMDB superhero keyword not found")
    return str(keyword["id"])


@lru_cache(maxsize=1)
def _halloween_keyword_id() -> str:
    results = tmdb_get("/search/keyword", query="halloween").get("results", [])
    keyword = next(
        (item for item in results if _keyword_name(item.get("name", "")) == "halloween"),
        None,
    )
    if not keyword or keyword.get("id") is None:
        raise RuntimeError("TMDB Halloween keyword not found")
    return str(keyword["id"])


@lru_cache(maxsize=1)
def _violence_keyword_ids() -> tuple[str, str]:
    ids = []
    for query in ("violence", "gore"):
        results = tmdb_get("/search/keyword", query=query).get("results", [])
        keyword = next(
            (item for item in results if _keyword_name(item.get("name", "")) == query),
            None,
        )
        if not keyword or keyword.get("id") is None:
            raise RuntimeError(f"TMDB violence keyword not found: {query}")
        ids.append(str(keyword["id"]))
    return ids[0], ids[1]


def embed_docs(texts: list[str]) -> np.ndarray:
    arr = np.asarray(
        _ollama_client.embed(model=EMBED_MODEL, input=[f"search_document: {t}" for t in texts], keep_alive=KEEP_ALIVE)["embeddings"],
        dtype=np.float32,
    )
    return arr / (np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9)


@lru_cache(maxsize=256)
def embed_query(text: str) -> np.ndarray:
    v = np.asarray(
       _ollama_client.embed(
            model=EMBED_MODEL,
            input=f"search_query: {text}",
            keep_alive=KEEP_ALIVE
        )["embeddings"][0],
        dtype=np.float32,
    )
    return v / (np.linalg.norm(v) + 1e-9)


def _selected_countries(f: dict) -> list[str]:
    countries = list(f.get("countries") or [])
    if f.get("country"):
        countries.append(f["country"])
    return list(dict.fromkeys(countries))


def _web_pool(
    f: dict,
    exclude: set[str],
    candidate_limit: int = 3,
    page_limit: int = 500,
) -> tuple[list[dict], str]:
    """Fetch additional candidates from TMDB discover."""
    st = web_status()
    if st != "ok":
        return [], st
    local_tmdb_ids = _local_tmdb_ids()
    if local_tmdb_ids is None and not f.get("arthouse"):
        return [], "no_local_index"
    try:
        by_name, by_id = genre_maps()
        selected_countries = _selected_countries(f)
        selected_provider_ids = {int(provider_id) for provider_id in f.get("watch_providers", [])}
        selected_company_ids = {int(company_id) for company_id in f.get("companies", [])}
        watch_region = (selected_countries or ["TR"])[0]

        def verify_discovery_filters(movie_id: int, movie: dict) -> dict | None:
            metadata = {
                "_matched_watch_provider_ids": [],
                "_matched_company_ids": [],
                "providers": [],
            }
            if selected_provider_ids:
                region_data = tmdb_get(
                    f"/movie/{movie_id}/watch/providers"
                ).get("results", {}).get(watch_region, {})
                matched_providers = [
                    provider for provider in region_data.get("flatrate", [])
                    if provider.get("provider_id") in selected_provider_ids
                ]
                if not matched_providers:
                    return None
                metadata["_matched_watch_provider_ids"] = [
                    provider["provider_id"] for provider in matched_providers
                ]
                metadata["providers"] = [
                    provider["provider_name"] for provider in matched_providers
                    if provider.get("provider_name")
                ]
            if selected_company_ids:
                details = movie
                if not details.get("production_companies"):
                    details = tmdb_get(f"/movie/{movie_id}")
                matched_company_ids = [
                    company["id"] for company in details.get("production_companies", [])
                    if company.get("id") in selected_company_ids
                ]
                if not matched_company_ids:
                    return None
                metadata["_matched_company_ids"] = matched_company_ids
            return metadata

        if f.get("movie_query"):
            out = []
            for movie_id in f.get("include_movie_ids", []):
                if not str(movie_id).isdigit():
                    continue
                movie = tmdb_get(f"/movie/{int(movie_id)}")
                credits = tmdb_get(f"/movie/{int(movie_id)}/credits")
                date = str(movie.get("release_date") or "")
                if len(date) < 4:
                    continue
                cast = [
                    person["name"] for person in credits.get("cast", [])
                    if person.get("name")
                ]
                directors = [
                    person["name"] for person in credits.get("crew", [])
                    if person.get("name") and person.get("job") == "Director"
                ]
                countries = [
                    country.get("iso_3166_1")
                    for country in movie.get("production_countries", [])
                    if country.get("iso_3166_1")
                ]
                candidate = {
                    "id": f"movie-{int(movie_id)}",
                    "tmdb_id": int(movie_id),
                    "title": movie.get("title", ""),
                    "year": int(date[:4]),
                    "type": "movie",
                    "genres": "|".join(
                        genre.get("name", "") for genre in movie.get("genres", [])
                        if genre.get("name")
                    ),
                    "rating": movie.get("vote_average", 0),
                    "runtime": movie.get("runtime", 0),
                    "vote_count": movie.get("vote_count", 0),
                    "popularity": movie.get("popularity", 0),
                    "director": "|".join(directors),
                    "cast": "|".join(cast),
                    "countries": "|".join(countries),
                    "country_names": ", ".join(country_name(code) for code in countries),
                    "overview": movie.get("overview", "") or "No English synopsis available.",
                    "_emb": movie.get("overview", ""),
                    "imdb_id": movie.get("imdb_id", ""),
                    "cert": "",
                    "source": "web",
                }
                discovery_metadata = verify_discovery_filters(int(movie_id), movie)
                if discovery_metadata is None:
                    continue
                candidate.update(discovery_metadata)
                if candidate["id"] not in exclude and passes(candidate, f):
                    out.append(candidate)
            return out, "ok"
        excluded_collection_ids = {
            movie_id
            for name in f.get("exclude_collections", [])
            for movie_id in _collection_movie_ids(name)
        }
        excluded_people = {norm_text(p) for p in f.get("exclude_people", []) if norm_text(p)}
        p: dict = {"sort_by": "vote_count.desc", "include_adult": "false"}
        if f.get("arthouse"):
            p["sort_by"] = "vote_average.desc"
            relaxed = set(f.get("arthouse_relaxed", []))
            if "rating" not in relaxed:
                p["vote_average.gte"] = ARTHOUSE_MIN_RATING
            if "votes" not in relaxed:
                p["vote_count.gte"] = ARTHOUSE_MIN_VOTES
                p["vote_count.lte"] = ARTHOUSE_MAX_VOTES
        else:
            p["vote_count.gte"] = 10 if selected_countries else 30
        if selected_provider_ids:
            p.update({
                "watch_region": watch_region,
                "with_watch_providers": "|".join(
                    str(provider_id) for provider_id in sorted(selected_provider_ids)
                ),
                "with_watch_monetization_types": "flatrate",
            })
        if selected_company_ids:
            p["with_companies"] = "|".join(
                str(company_id) for company_id in sorted(selected_company_ids)
            )
        if selected_countries:
            p["with_origin_country"] = "|".join(selected_countries)
        if f.get("min_year"):
            p["primary_release_date.gte"] = f"{f['min_year']}-01-01"
        if f.get("max_year"):
            p["primary_release_date.lte"] = f"{f['max_year']}-12-31"
        inc = [str(by_name[g.lower()]) for g in f.get("genres", []) if g.lower() in by_name]
        exc = [str(by_name[g.lower()]) for g in f.get("exclude_genres", []) if g.lower() in by_name]
        if f.get("arthouse"):
            drama_id = by_name.get("drama", DRAMA_GENRE_ID)
            if str(drama_id) not in inc:
                inc.append(str(drama_id))
            relaxed = set(f.get("arthouse_relaxed", []))
            if "family" not in relaxed:
                exc.append(str(by_name.get("family", FAMILY_GENRE_ID)))
                exc.append(str(by_name.get("animation", ANIMATION_GENRE_ID)))
        if inc:
            p["with_genres"] = ("," if f.get("genres_all") else "|").join(inc)
        if exc:
            p["without_genres"] = ",".join(sorted(set(exc), key=int))
        if f.get("max_runtime"):
            p["with_runtime.lte"] = f["max_runtime"]
        if f.get("min_rating"):
            p["vote_average.gte"] = f["min_rating"]
        if f.get("max_cert") in CERT_ORDER:
            p["certification_country"] = "US"
            p["certification.lte"] = f["max_cert"]
        requested_people = f.get("persons", [])
        requested_directors = f.get("directors", [])
        excluded_people |= {norm_text(name) for name in f.get("exclude_persons", [])}
        if requested_people or requested_directors or excluded_people:
            for names, parameter in (
                (requested_people, "with_cast"),
                (requested_directors, "with_crew"),
            ):
                if not names:
                    continue
                person_ids = []
                for person_name in names:
                    results = tmdb_get("/search/person", query=person_name).get("results", [])
                    match = next(
                        (
                            person for person in results
                            if norm_text(person.get("name", "")) == norm_text(person_name)
                        ),
                        None,
                    )
                    if not match:
                        return [], "ok"
                    person_ids.append(str(match["id"]))
                separator = (
                    "|" if parameter == "with_cast" and not f.get("persons_all", True)
                    else ","
                )
                p[parameter] = separator.join(person_ids)
        elif f.get("person"):
            found = tmdb_get("/search/person", query=f["person"]).get("results", [])
            if not found:
                return [], "ok"
            p["with_people"] = str(found[0]["id"])
        required_themes = set(f.get("required_themes", []))
        keyword_groups = []
        if "yilbasi" in required_themes:
            keyword_groups.append(_holiday_keyword_ids())
        if "superkahraman" in required_themes:
            keyword_groups.append((_superhero_keyword_id(),))
        if "halloween" in required_themes:
            keyword_groups.append((_halloween_keyword_id(),))
        if keyword_groups:
            p["with_keywords"] = ",".join("|".join(group) for group in keyword_groups)
        if "gore" in f.get("exclude_themes", []):
            p["without_keywords"] = "|".join(_violence_keyword_ids())
        print(
            "[FILTERS] TMDB /discover/movie "
            + json.dumps(p, ensure_ascii=False, sort_keys=True),
            flush=True,
        )
        out = []
        total_pages = 1
        total_pages_to_scan = 1
        pages_fetched = 0
        pages_scanned = 0
        arthouse_counts = {
            "pool": 0,
            "rating": 0,
            "votes": 0,
            "popularity": 0,
            "family_mainstream": 0,
        }
        country_excluded = 0

        def fetch_page(page: int) -> dict:
            return tmdb_get("/discover/movie", page=page, **p)

        def fetch_country_details(movies: list[dict]) -> tuple[dict[int, dict], set[int]]:
            missing = [
                int(movie["id"])
                for movie in movies
                if f.get("exclude_countries")
                and not movie.get("origin_country")
            ]
            if not missing:
                return {}, set()
            details_by_id = {}
            failed_ids = set()
            with ThreadPoolExecutor(max_workers=min(8, len(missing))) as executor:
                futures = {}
                for movie_id in missing:
                    context = copy_context()
                    futures[executor.submit(
                        context.run, tmdb_get, f"/movie/{movie_id}"
                    )] = movie_id
                for future in as_completed(futures):
                    movie_id = futures[future]
                    try:
                        details_by_id[movie_id] = future.result()
                    except Exception as err:
                        print(
                            f"[FILTERS] country exclusion verification failed for movie {movie_id}: {err}",
                            flush=True,
                        )
                        failed_ids.add(movie_id)
            return details_by_id, failed_ids

        page_number = 1
        while page_number <= total_pages_to_scan and len(out) < candidate_limit:
            batch_end = (
                min(page_number + 3, total_pages_to_scan)
                if pages_fetched else page_number
            )
            page_numbers = list(range(page_number, batch_end + 1))
            if len(page_numbers) == 1:
                pages_by_number = {page_number: fetch_page(page_number)}
            else:
                with ThreadPoolExecutor(max_workers=min(4, len(page_numbers))) as executor:
                    futures = {}
                    for page in page_numbers:
                        context = copy_context()
                        futures[executor.submit(context.run, fetch_page, page)] = page
                    pages_by_number = {}
                    for future in as_completed(futures):
                        fetched_page = futures[future]
                        pages_by_number[fetched_page] = future.result()

            pages_fetched += len(pages_by_number)
            first_response = pages_by_number.get(1)
            if first_response:
                total_pages = max(int(first_response.get("total_pages", 1)), 1)
                total_pages_to_scan = min(total_pages, page_limit)
            for current_page in page_numbers:
                data = pages_by_number[current_page]
                pages_scanned += 1
                movies = data.get("results", [])
                if f.get("arthouse"):
                    arthouse_counts["pool"] += len(movies)
                    for item in movies:
                        rating = _finite_number(item.get("vote_average"))
                        if rating is None or rating < ARTHOUSE_MIN_RATING:
                            continue
                        arthouse_counts["rating"] += 1
                        vote_count = _finite_number(item.get("vote_count"))
                        if vote_count is None or not (
                            ARTHOUSE_MIN_VOTES <= vote_count <= ARTHOUSE_MAX_VOTES
                        ):
                            continue
                        arthouse_counts["votes"] += 1
                        popularity = _finite_number(item.get("popularity"))
                        if popularity is None or popularity > ARTHOUSE_MAX_POPULARITY:
                            continue
                        arthouse_counts["popularity"] += 1
                        genre_ids = set(item.get("genre_ids", []))
                        if (
                            "family" not in set(f.get("arthouse_relaxed", []))
                            and genre_ids & {FAMILY_GENRE_ID, ANIMATION_GENRE_ID}
                        ):
                            continue
                        arthouse_counts["family_mainstream"] += 1

                country_details, failed_country_ids = fetch_country_details(movies)
                for m in movies:
                    cid = f"movie-{m['id']}"
                    date = m.get("release_date") or ""
                    if cid in exclude or len(date) < 4:
                        continue
                    if (
                        local_tmdb_ids is not None
                        and not f.get("arthouse")
                        and int(m["id"]) not in local_tmdb_ids
                    ):
                        continue
                    details = country_details.get(int(m["id"]))
                    movie_countries = m.get("origin_country")
                    if not isinstance(movie_countries, list):
                        movie_countries = []
                    if f.get("exclude_countries") and not movie_countries:
                        if int(m["id"]) in failed_country_ids:
                            continue
                        movie_countries = [
                            country.get("iso_3166_1")
                            for country in (details or {}).get("production_countries", [])
                            if country.get("iso_3166_1")
                        ]
                    if set(movie_countries) & set(f.get("exclude_countries", [])):
                        if f.get("arthouse"):
                            country_excluded += 1
                        continue
                    if (
                        int(m["id"]) in excluded_collection_ids
                        or any(_collection_title_matches(m, name) for name in f.get("exclude_collections", []))
                    ):
                        continue
                    cast_names = []
                    director_names = []
                    if requested_people or requested_directors:
                        print(
                            "[FILTERS] TMDB credit verification "
                            + json.dumps(
                                {
                                    "movie_id": m["id"],
                                    "actors": requested_people,
                                    "directors": requested_directors,
                                    "persons_all": f.get("persons_all", True),
                                },
                                ensure_ascii=False,
                                sort_keys=True,
                            ),
                            flush=True,
                        )
                        credits = tmdb_get(f"/movie/{m['id']}/credits")
                        cast_names = [
                            person["name"] for person in credits.get("cast", [])
                            if person.get("name")
                        ]
                        cast_keys = {norm_text(name) for name in cast_names}
                        matched_actors = [
                            name for name in requested_people if norm_text(name) in cast_keys
                        ]
                        if requested_people and f.get("persons_all", True):
                            if len(matched_actors) != len(requested_people):
                                continue
                        elif requested_people and not matched_actors:
                            continue
                        director_names = [
                            person["name"] for person in credits.get("crew", [])
                            if person.get("name") and person.get("job") == "Director"
                        ]
                        director_keys = {norm_text(name) for name in director_names}
                        if excluded_people & (cast_keys | director_keys):
                            continue
                        if any(norm_text(name) not in director_keys for name in requested_directors):
                            continue
                        matched_keys = {norm_text(name) for name in matched_actors}
                        cast_names = [
                            next(name for name in cast_names if norm_text(name) == norm_text(actor))
                            for actor in matched_actors
                        ] + [
                            name for name in cast_names if norm_text(name) not in matched_keys
                        ]
                    elif (f.get("person") and f.get("person_role") in ("cast", "director")) or bool(excluded_people):
                        print(
                            "[FILTERS] TMDB credit verification "
                            + json.dumps(
                                {
                                    "movie_id": m["id"],
                                    "person": f.get("person"),
                                    "person_role": f.get("person_role"),
                                    "exclude_people": sorted(excluded_people),
                                },
                                ensure_ascii=False,
                                sort_keys=True,
                            ),
                            flush=True,
                        )
                        credits = tmdb_get(f"/movie/{m['id']}/credits")
                        cast_names = [
                            person["name"] for person in credits.get("cast", [])
                            if person.get("name")
                        ]
                        director_names = [
                            person["name"] for person in credits.get("crew", [])
                            if person.get("name") and person.get("job") == "Director"
                        ]
                        all_credit_norm = {norm_text(name) for name in cast_names + director_names}
                        if excluded_people & all_credit_norm:
                            continue
                        if f.get("person") and f.get("person_role") in ("cast", "director"):
                            credit_names = cast_names if f["person_role"] == "cast" else director_names
                            if norm_text(f["person"]) not in {norm_text(name) for name in credit_names}:
                                continue
                            if f["person_role"] == "cast":
                                matched_actor = next(
                                    name for name in cast_names
                                    if norm_text(name) == norm_text(f["person"])
                                )
                                cast_names = [matched_actor] + [
                                    name for name in cast_names
                                    if norm_text(name) != norm_text(matched_actor)
                                ]
                    runtime = 0

                    if f.get("max_runtime"):
                        try:
                            if details is None:
                                details = tmdb_get(f"/movie/{m['id']}")
                            runtime = details.get("runtime") or 0
                        except Exception:
                            continue

                        if runtime <= 0 or runtime > f["max_runtime"]:
                            continue

                    ov = (m.get("overview") or "").strip()
                    vote_count = int(m.get("vote_count") or 0)
                    popularity = float(m.get("popularity") or 0)
                    if f.get("arthouse") and not _is_arthouse_eligible({
                        "genres": "|".join(
                            by_id[g] for g in m.get("genre_ids", []) if g in by_id
                        ),
                        "vote_count": vote_count,
                        "popularity": popularity,
                        "rating": m.get("vote_average"),
                    }, f.get("arthouse_relaxed", [])):
                        continue
                    discovery_metadata = verify_discovery_filters(int(m["id"]), m)
                    if discovery_metadata is None:
                        continue
                    movie_countries = movie_countries or selected_countries
                    out.append({
                        "id": cid, "tmdb_id": m["id"], "title": m.get("title", ""), "year": int(date[:4]),
                        "type": "movie", "genres": "|".join(by_id[g] for g in m.get("genre_ids", []) if g in by_id),
                        "rating": m.get("vote_average", 0), "runtime": runtime,
                        "vote_count": vote_count, "popularity": popularity,
                        "director": "|".join(director_names), "cast": "|".join(cast_names),
                        "countries": "|".join(movie_countries),
                        "country_names": ", ".join(country_name(code) for code in movie_countries),
                        "overview": ov if len(ov) > 40 else "No English synopsis available.",
                        "_emb": ov if len(ov) > 40 else "", "imdb_id": "", "cert": "", "source": "web",
                        "_matched_themes": [
                            theme for theme in ("yilbasi", "superkahraman", "halloween")
                            if theme in required_themes
                        ],
                        **discovery_metadata,
                    })
                    if len(out) >= candidate_limit:
                        break
                if len(out) >= candidate_limit:
                    break
            page_number = batch_end + 1

        if f.get("arthouse"):
            eliminated = {
                "rating": arthouse_counts["pool"] - arthouse_counts["rating"],
                "votes": arthouse_counts["rating"] - arthouse_counts["votes"],
                "popularity": arthouse_counts["votes"] - arthouse_counts["popularity"],
                "family_mainstream": (
                    arthouse_counts["popularity"] - arthouse_counts["family_mainstream"]
                ),
                "country": country_excluded,
            }
            print(
                "[FILTERS] arthouse discovery counts "
                + json.dumps(
                    {
                        "source": "TMDB /discover/movie",
                        "pages_fetched": pages_fetched,
                        "pages_scanned": pages_scanned,
                        "total_pages": total_pages,
                        "scan_limit": total_pages_to_scan,
                        "starting_pool": arthouse_counts["pool"],
                        "after_rating": arthouse_counts["rating"],
                        "after_vote_range": arthouse_counts["votes"],
                        "after_popularity": arthouse_counts["popularity"],
                        "after_family_mainstream_exclusion": (
                            arthouse_counts["family_mainstream"]
                        ),
                        "candidates_returned": len(out),
                        "country_excluded": country_excluded,
                        "eliminated_by": eliminated,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                flush=True,
            )
        return out, "ok"
    except Exception as err:  # noqa: BLE001
        print(f"[web_pool] {err}")
        return [], f"error: {err}"


def web_pool(
    f: dict,
    exclude: set[str],
    candidate_limit: int = 3,
    page_limit: int = 500,
) -> tuple[list[dict], str]:
    started = time.perf_counter()
    result = _web_pool(f, exclude, candidate_limit, page_limit)
    record_performance("tmdb_discovery", time.perf_counter() - started)
    return result


def arthouse_relaxation_options(filters: dict) -> list[str]:
    """Return only arthouse criteria whose individual removal finds TMDB candidates."""
    relaxed = set(filters.get("arthouse_relaxed", []))
    groups = ("rating", "votes", "popularity", "family")
    candidates = [group for group in groups if group not in relaxed]

    def search_without(group: str) -> tuple[str, bool]:
        variant = {
            **filters,
            "arthouse_relaxed": sorted(relaxed | {group}),
        }
        pool, _ = web_pool(variant, set(), candidate_limit=1)
        return group, bool(pool)

    with ThreadPoolExecutor(max_workers=min(4, len(candidates) or 1)) as executor:
        futures = {
            executor.submit(search_without, group): group for group in candidates
        }
        results = {
            futures[future]: has_results
            for future in as_completed(futures)
            for _, has_results in [future.result()]
        }
    found = [group for group in candidates if results.get(group)]
    print(
        "[FILTERS] arthouse relaxation diagnosis "
        + json.dumps({"available": found}, ensure_ascii=False, sort_keys=True),
        flush=True,
    )
    return found


def web_ranked(vec: np.ndarray, f: dict, exclude: set[str]) -> tuple[list[dict], str]:
    started = time.perf_counter()
    candidate_limit = 3
    if f.get("arthouse"):
        candidate_limit = (
            ARTHOUSE_COUNTRY_RANKING_CANDIDATES
            if f.get("exclude_countries")
            else ARTHOUSE_RANKING_CANDIDATES
        )
    pool, note = web_pool(f, exclude, candidate_limit=candidate_limit)
    if not pool:
        record_performance("web_search", time.perf_counter() - started)
        return [], note
    if f.get("arthouse"):
        for movie in pool:
            movie["score"] = float(movie.get("rating") or 0) / 10
    else:
        docs = embed_docs([f"{p['title']} ({p['year']}). {p['genres'].replace('|', ', ')}. {p['_emb']}" for p in pool])
        for p, score in zip(pool, docs @ vec):
            p["score"] = float(score)
    record_performance("web_search", time.perf_counter() - started)
    return pool, note


def ensure_poster(title_id: str):
    """Local poster path; downloads it from TMDB first if needed (online + key)."""
    m = re.fullmatch(r"(movie|tv)-(\d+)", title_id)
    if not m:
        return None
    path = POSTER_DIR / f"{title_id}.jpg"
    if path.exists():
        return path
    if web_status() != "ok":
        return None
    try:
        pp = tmdb_get(f"/{m.group(1)}/{m.group(2)}").get("poster_path")
        if not pp:
            return None
        img = requests.get(f"https://image.tmdb.org/t/p/w342{pp}", timeout=15)
        img.raise_for_status()
        POSTER_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(img.content)
        return path
    except Exception:  # noqa: BLE001
        return None


# ---------- autocomplete ----------
def _people_list() -> list:
    global _people, _people_by_first_word
    if _people is None:
        c = Counter()
        for m in index().metas:
            for p in split(m.get("director")) + split(m.get("cast")):
                c[p] += 1
        _people = [(n, norm_text(n), k) for n, k in c.items()]
        _people_by_first_word = None
        _people_in_normalized_text.cache_clear()
    return _people


_TR_PERSON_SUFFIX = r"(?:['’][a-z]{1,4}|(?:nin|nun|in|un|yi|yu|ya|ye|da|de|ta|te|dan|den|tan|ten|la|le|yla|yle))?"


def people_in_text(text: str) -> list[str]:
    normalized = norm_text(text)
    return list(_people_in_normalized_text(normalized))


@lru_cache(maxsize=1024)
def _people_in_normalized_text(normalized: str) -> tuple[str, ...]:
    global _people_by_first_word
    people = _people_list()
    if _people_by_first_word is None:
        first_word_index: dict[str, list[tuple[str, str, int]]] = {}
        for person in people:
            name, normalized_name, _ = person
            first_word = normalized_name.split(" ", 1)[0]
            if first_word:
                first_word_index.setdefault(first_word, []).append(person)
        _people_by_first_word = first_word_index

    text_words = set(re.findall(r"[a-z0-9]+", normalized))
    candidates = {
        person
        for word in text_words
        for person in _people_by_first_word.get(word, [])
    }
    matches = set()
    for name, normalized_name, _ in candidates:
        if not normalized_name:
            continue
        sfx = _TR_PERSON_SUFFIX if (" " in normalized_name or len(normalized_name) >= 5) else ""
        if re.search(rf"(?<![a-z0-9]){re.escape(normalized_name)}{sfx}(?![a-z0-9])", normalized):
            matches.add(name)
    normalized_matches = {name: norm_text(name) for name in matches}
    filtered = [
        name for name in matches
        if not any(
            name != other
            and len(normalized_matches[other]) > len(normalized_matches[name])
            and f" {normalized_matches[name]} " in f" {normalized_matches[other]} "
            for other in matches
        )
    ]
    return tuple(sorted(
        filtered,
        key=lambda name: (-len(normalized_matches[name]), normalized_matches[name]),
    ))


def local_person_match(query: str) -> str | None:
    normalized_query = norm_text(query).strip()
    if not normalized_query:
        return None
    names = [name for name, _, _ in _people_list()]
    exact = next((name for name in names if norm_text(name) == normalized_query), None)
    if exact:
        return exact
    if " " in normalized_query:
        return None
    partial = [
        name for name in names
        if normalized_query in {word for word in norm_text(name).split()}
    ]
    return partial[0] if len(partial) == 1 else None


_NON_PERSON_WORDS = {
    "know", "matter", "mind", "care", "want", "like", "have", "need", "think",
    "see", "get", "make", "anything", "something", "nothing", "everything",
    "none", "any", "all", "some", "more", "most", "other", "another",
    "sure", "okay", "ok", "yes", "no", "hi", "hello", "bir", "sey",
}


def resolve_excluded_person(name: str) -> dict:
    """Resolve an excluded actor/director against the local catalog (and TMDB if available)."""
    nq = norm_text(name).strip()
    if not nq:
        return {"status": "unresolved"}
    try:
        plist = _people_list()
    except Exception:  # noqa: BLE001
        plist = []

    by_norm = {nn: real for real, nn, _ in plist if nn}
    if nq in by_norm:
        return {"status": "local", "canonical": by_norm[nq]}

    if len(nq.split()) >= 2:
        partial = [real for real, nn, _ in plist if nq in nn]
        if len(partial) == 1:
            return {"status": "local", "canonical": partial[0]}

    close = get_close_matches(nq, list(by_norm), n=1, cutoff=0.80)
    if close:
        return {"status": "ambiguous", "suggestion": by_norm[close[0]]}

    if web_status() == "ok":
        try:
            hits = tmdb_get("/search/person", query=name.strip()).get("results", [])
            exact = next((p["name"] for p in hits if norm_text(p.get("name", "")) == nq), None)
            if exact:
                return {"status": "absent_local", "canonical": exact}
            if hits and hits[0].get("name"):
                return {"status": "ambiguous", "suggestion": hits[0]["name"]}
            return {"status": "unresolved"}
        except Exception:  # noqa: BLE001
            pass

    words = re.findall(r"[a-z]+", nq)
    if (
        plist
        and 1 <= len(words) <= 4
        and all(len(w) >= 2 and re.search(r"[aeiouy]", w) and w not in _NON_PERSON_WORDS for w in words)
        and not re.search(r"\d", nq)
    ):
        raw_clean = name.strip()
        canon = " ".join(w.capitalize() for w in raw_clean.split()) if raw_clean.islower() else raw_clean
        return {"status": "absent_local", "canonical": canon}
    return {"status": "unresolved"}


def person_role(name: str) -> str | None:
    wanted = norm_text(name)
    has_cast = False
    has_director = False
    for movie in index().metas:
        has_cast |= wanted in {norm_text(person) for person in split(movie.get("cast"))}
        has_director |= wanted in {norm_text(person) for person in split(movie.get("director"))}
        if has_cast and has_director:
            return "cast"
    if has_cast:
        return "cast"
    if has_director:
        return "director"
    return None


def _local_people_search(q: str, limit: int) -> list[str]:
    nq = norm_text(q.strip())
    if not nq:
        return []
    scored = []
    for name, nn, k in _people_list():
        if nn.startswith(nq):
            rank = 0
        elif any(w.startswith(nq) for w in nn.split()):
            rank = 1
        elif nq in nn:
            rank = 2
        else:
            continue
        scored.append((rank, -k, name))
    scored.sort()
    return [n for _, _, n in scored[:limit]]


def people_search(q: str, limit: int = 8) -> list[str]:
    nq = norm_text(q.strip())
    if not nq:
        return []
    names = _local_people_search(q, limit)
    if len(names) < limit and len(nq) >= 2 and web_status() == "ok":
        try:
            for p in tmdb_get("/search/person", query=q.strip()).get("results", [])[:limit]:
                if p.get("name") and p["name"] not in names:
                    names.append(p["name"])
        except Exception:  # noqa: BLE001
            pass
    return names[:limit]


def search_person(q: str, limit: int = 8) -> list[str]:
    """Search TMDB person records for explicit chat filter validation."""
    query = q.strip()
    if len(norm_text(query)) < 2:
        return []

    names = []
    if web_status() == "ok":
        print(
            "[FILTERS] TMDB /search/person "
            + json.dumps({"query": query}, ensure_ascii=False),
            flush=True,
        )
        try:
            people = tmdb_get("/search/person", query=query).get("results", [])
            names.extend(p["name"] for p in people[:limit] if p.get("name"))
        except Exception as err:  # noqa: BLE001
            print(f"[FILTERS] TMDB person search failed: {err}", flush=True)

    return names[:limit]


def titles_search(q: str, limit: int = 8) -> list[dict]:
    nq = norm_text(q.strip())
    if not nq:
        return []
    starts, inside = [], []
    for m in index().metas:
        if m["_t"].startswith(nq):
            starts.append(m)
        elif nq in m["_t"]:
            inside.append(m)
    return [{"id": m["id"], "title": m["title"], "year": m["year"]} for m in (starts + inside)[:limit]]


@lru_cache(maxsize=256)
def favorite_movie_profile(query: str, local_id: str = "") -> dict | None:
    local_movie = None
    local_overview = ""
    ix = _index
    if ix is not None and local_id in ix.pos:
        position = ix.pos[local_id]
        local_movie = ix.metas[position]
        local_overview = ix.overviews[position]

    tmdb_movie = None
    if web_status() == "ok":
        try:
            if local_movie and local_movie.get("tmdb_id"):
                movie_id = int(local_movie["tmdb_id"])
            else:
                results = tmdb_get("/search/movie", query=query).get("results", [])
                if not results:
                    return None
                normalized_query = norm_text(query)
                result = next(
                    (
                        item for item in results
                        if norm_text(item.get("title", "")) == normalized_query
                    ),
                    results[0],
                )
                movie_id = int(result["id"])
            tmdb_movie = tmdb_get(
                f"/movie/{movie_id}", append_to_response="keywords"
            )
        except requests.RequestException as err:
            print(f"[CHAT] TMDB favorite-film lookup failed: {err}", flush=True)

    if not local_movie and not tmdb_movie:
        return None

    tmdb_genres = [
        item["name"] for item in ((tmdb_movie or {}).get("genres") or [])
        if item.get("name")
    ]
    keyword_data = (tmdb_movie or {}).get("keywords") or {}
    tmdb_keywords = [
        item["name"] for item in (keyword_data.get("keywords") or [])
        if item.get("name")
    ]
    genres = tmdb_genres or split(local_movie.get("genres") if local_movie else "")
    title = (
        (tmdb_movie or {}).get("title")
        or (local_movie or {}).get("title")
    )
    release_date = (tmdb_movie or {}).get("release_date") or ""
    year = _year_number(
        release_date[:4] if isinstance(release_date, str) else None
    ) or _year_number((local_movie or {}).get("year"))
    overview = (tmdb_movie or {}).get("overview") or local_overview
    tmdb_id = (tmdb_movie or {}).get("id") or (local_movie or {}).get("tmdb_id")
    movie_id = (
        str(local_movie["id"]) if local_movie else f"movie-{tmdb_id}"
    )
    return {
        "id": movie_id,
        "tmdb_id": tmdb_id,
        "title": title or query,
        "year": year,
        "genres": genres,
        "keywords": tmdb_keywords,
        "overview": overview,
    }


def film_blurb(title_id: str) -> str:
    ix = index()
    k = ix.pos[title_id]
    m = ix.metas[k]
    return f"{m['title']} ({m['year']}): {first_sentences(ix.overviews[k], 2)}"


# ---------- search ----------
def _finite_number(value):
    """Return a finite numeric value, or None for missing/invalid metadata."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _year_number(value):
    number = _finite_number(value)
    if number is None or number <= 0 or not number.is_integer():
        return None
    return int(number)


def _is_arthouse_eligible(movie: dict, relaxed: list[str] | tuple[str, ...] = ()) -> bool:
    relaxed = set(relaxed)
    genres = {genre.lower() for genre in split(movie.get("genres"))}
    rating = _finite_number(movie.get("rating"))
    vote_count = _finite_number(movie.get("vote_count", movie.get("votes")))
    popularity = _finite_number(movie.get("popularity"))
    return bool(
        "drama" in genres
        and (
            "family" in relaxed
            or not genres.intersection({"family", "animation"})
        )
        and (
            "rating" in relaxed
            or (rating is not None and rating >= ARTHOUSE_MIN_RATING)
        )
        and (
            "votes" in relaxed
            or (
                vote_count is not None
                and ARTHOUSE_MIN_VOTES <= vote_count <= ARTHOUSE_MAX_VOTES
            )
        )
        and (
            "popularity" in relaxed
            or (popularity is not None and popularity <= ARTHOUSE_MAX_POPULARITY)
        )
    )


def _catalog_auteur_directors(movies: list[dict]) -> set[str]:
    ratings_by_director: dict[str, list[float]] = {}
    for movie in movies:
        if not _is_arthouse_eligible(movie):
            continue
        rating = _finite_number(movie.get("rating"))
        if rating is None:
            continue
        for director in split(movie.get("director")):
            ratings_by_director.setdefault(norm_text(director), []).append(rating)
    return {
        director
        for director, ratings in ratings_by_director.items()
        if len(ratings) >= 3 and sum(ratings) / len(ratings) >= 7.5
    }


def _festival_signal(movie: dict) -> bool:
    text = norm_text(" ".join(filter(None, (
        str(movie.get("keywords") or ""),
        str(movie.get("_o") or ""),
        str(movie.get("overview") or ""),
    ))))
    return bool(re.search(
        r"\b(film festival|festival|cannes|sundance|berlinale|venice film|"
        r"palme d or|golden bear|golden lion|grand jury prize)\b",
        text,
    ))


def _arthouse_rank_key(movie: dict, auteur_directors: set[str]) -> tuple:
    rating = _finite_number(movie.get("rating")) or 0
    vote_count = _finite_number(movie.get("vote_count", movie.get("votes"))) or 0
    rating_confidence = vote_count / (vote_count + 250)
    confidence_adjusted_rating = (
        rating_confidence * rating + (1 - rating_confidence) * ARTHOUSE_MIN_RATING
    )
    popularity = _finite_number(movie.get("popularity"))
    if popularity is None or popularity <= 0:
        popularity = _finite_number(movie.get("vote_count", movie.get("votes"))) or float("inf")
    is_festival_film = _festival_signal(movie)
    is_auteur_film = any(
        norm_text(director) in auteur_directors
        for director in split(movie.get("director"))
    )
    boost = (0.35 if is_festival_film else 0) + (0.2 if is_auteur_film else 0)
    return (
        -(confidence_adjusted_rating + boost),
        -vote_count,
        popularity,
        -rating,
        -_finite_number(movie.get("score")) if _finite_number(movie.get("score")) is not None else 0,
    )


def passes(
    m: dict,
    f: dict,
    _collection_sets: dict[str, set[int]] | None = None,
) -> bool:
    web = m.get("source") == "web"
    if m.get("type") == "tv":  # films only
        return False
    if f.get("watch_providers") and not (
        set(f["watch_providers"]) & set(m.get("_matched_watch_provider_ids", []))
    ):
        return False
    if f.get("companies") and not (
        set(f["companies"]) & set(m.get("_matched_company_ids", []))
    ):
        return False
    tmdb_id = _finite_number(m.get("tmdb_id"))
    requested_movie_ids = {
        int(movie_id) for movie_id in f.get("include_movie_ids", [])
        if str(movie_id).isdigit()
    }
    if f.get("movie_query") and (
        tmdb_id is None or not tmdb_id.is_integer() or int(tmdb_id) not in requested_movie_ids
    ):
        return False
    excluded_person_movie_ids = {
        int(movie_id)
        for movie_id in f.get("exclude_person_movie_ids", [])
        if str(movie_id).isdigit()
    }
    if tmdb_id is not None and tmdb_id.is_integer() and int(tmdb_id) in excluded_person_movie_ids:
        return False
    for collection_name in f.get("exclude_collections", []):
        col_ids = (
            _collection_sets[collection_name]
            if (_collection_sets is not None and collection_name in _collection_sets)
            else _collection_movie_ids(collection_name)
        )
        if (
            (tmdb_id is not None and tmdb_id in col_ids)
            or _collection_title_matches(m, collection_name)
        ):
            return False
    if "max_runtime" in f and f["max_runtime"] is not None:
        runtime = _finite_number(m.get("runtime"))
        max_runtime = _finite_number(f["max_runtime"])
        if runtime is None or runtime <= 0 or max_runtime is None or runtime > max_runtime:
            return False
    year_filtered = any(f.get(key) is not None for key in ("min_year", "max_year"))
    year = _year_number(m.get("year")) if year_filtered else None
    if year_filtered and year is None:
        return False
    if f.get("min_year") is not None:
        min_year = _year_number(f["min_year"])
        if min_year is None or year < min_year:
            return False
    if f.get("max_year") is not None:
        max_year = _year_number(f["max_year"])
        if max_year is None or year > max_year:
            return False
    if "min_rating" in f and f["min_rating"] is not None:
        rating = _finite_number(m.get("rating"))
        min_rating = _finite_number(f["min_rating"])
        if rating is None or not 0 <= rating <= 10 or min_rating is None or rating < min_rating:
            return False
    genres = {g.lower() for g in split(m.get("genres"))}
    mood_genres = {g.lower() for g in f.get("mood_genres", [])}
    if mood_genres and not mood_genres.intersection(genres):
        return False
    wanted = {g.lower() for g in f.get("genres", [])}
    if wanted:
        if f.get("genres_all"):
            if not wanted <= genres:      # "hem korku hem komedi": hepsi şart
                return False
        elif not genres & wanted:         # varsayılan: biri yeter
            return False
    excluded_genres = {g.lower() for g in f.get("exclude_genres", [])}
    tags = content_tags(m)
    if "horror" in excluded_genres and ("horror" in tags or "horror" in genres):
        return False
    if excluded_genres & genres:
        return False
    if f.get("arthouse") and not _is_arthouse_eligible(
        m, f.get("arthouse_relaxed", [])
    ):
        return False

    txt = norm_text(" ".join(filter(None, (
        str(m.get("keywords") or ""),
        str(m.get("_o") or ""),
        str(m.get("overview") or ""),
    ))))

    required_themes = f.get("required_themes", [])
    matched_themes = set(m.get("_matched_themes", []))
    if required_themes and not all(
        theme in matched_themes
        or (theme in THEMES and re.search(THEMES[theme][1], txt))
        for theme in required_themes
    ):
        return False

    excluded_themes = f.get("exclude_themes", [])
    if excluded_themes and any(
        ("gore" in tags if t == "gore" else t in THEMES and re.search(THEMES[t][1], txt))
        for t in excluded_themes
    ):
        return False

    if f.get("persons"):
        wanted_people = {norm_text(person) for person in f["persons"]}
        cast_people = {norm_text(person) for person in split(m.get("cast"))}
        if f.get("persons_all", True):
            if not wanted_people <= cast_people:
                return False
        elif not wanted_people & cast_people:
            return False
    if f.get("exclude_persons"):
        excluded_people = {norm_text(person) for person in f["exclude_persons"]}
        cast_people = {norm_text(person) for person in split(m.get("cast"))}
        if excluded_people & cast_people:
            return False
    if f.get("directors"):
        wanted_directors = {norm_text(person) for person in f["directors"]}
        movie_directors = {norm_text(person) for person in split(m.get("director"))}
        if not wanted_directors <= movie_directors:
            return False
    if f.get("person") and (not web or f.get("person_role")):
        wanted_person = norm_text(f["person"])
        role = f.get("person_role")
        people = split(m.get("cast")) if role == "cast" else (
            split(m.get("director")) if role == "director"
            else split(m.get("cast")) + split(m.get("director"))
        )
        if wanted_person not in {norm_text(person) for person in people}:
            return False

    excluded_people = {norm_text(p) for p in f.get("exclude_people", []) if norm_text(p)}
    if excluded_people:
        all_people = {norm_text(p) for p in split(m.get("cast")) + split(m.get("director"))}
        if excluded_people & all_people:
            return False

    selected_countries = set(_selected_countries(f))
    if selected_countries and not selected_countries.intersection(split(m.get("countries"))):
        return False
    excluded_countries = set(f.get("exclude_countries", []))
    if excluded_countries.intersection(split(m.get("countries"))):
        return False
    if web:  # age rating was already applied by TMDB
        return True
    cap = f.get("max_cert")
    if cap in CERT_ORDER:
        raw_cert = m.get("cert")
        cert = norm_cert(raw_cert) if isinstance(raw_cert, str) else ""
        if not cert:
            # A missing certification does not prove that a film is suitable.
            return False
        if CERT_ORDER.index(cert) > CERT_ORDER.index(cap):
            return False
    return True


RELAXABLE_FILTER_GROUPS = {
    "runtime": ("max_runtime",),
    "rating": ("min_rating",),
    "theme": ("required_themes",),
}


def _filter_is_active(value) -> bool:
    return value is not None and value is not False and not (
        isinstance(value, (list, tuple, set, dict, str)) and not value
    )


def active_relaxable_filters(filters: dict) -> dict[str, tuple[str, ...]]:
    return {
        group: tuple(
            key for key in keys
            if key in filters and _filter_is_active(filters[key])
        )
        for group, keys in RELAXABLE_FILTER_GROUPS.items()
        if any(
            key in filters and _filter_is_active(filters[key])
            for key in keys
        )
    }


def filters_without_relaxations(filters: dict, groups: list[str] | set[str]) -> dict:
    relaxed = dict(filters)
    for group in groups:
        for key in RELAXABLE_FILTER_GROUPS.get(group, ()):
            relaxed.pop(key, None)
    return relaxed


def _identity_text(value) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", norm_text(value)).strip()


def _tmdb_identity(movie: dict) -> tuple[str, str] | None:
    value = _finite_number(movie.get("tmdb_id"))
    if value is not None and value > 0 and value.is_integer():
        media_type = str(movie.get("type") or "movie").casefold()
        return media_type, str(int(value))

    # Production local/web IDs are generated directly from the TMDB movie ID.
    match = re.fullmatch(r"movie-(\d+)", str(movie.get("id") or movie.get("title_id") or ""), re.I)
    return ("movie", match.group(1)) if match else None


def _imdb_identity(movie: dict) -> str:
    value = _identity_text(str(movie.get("imdb_id") or ""))
    return "" if value in {"", "n a", "none", "unknown"} else value.replace(" ", "")


def _metadata_names(value) -> set[str]:
    if isinstance(value, str):
        values = split(value)
    elif isinstance(value, (list, tuple, set)):
        values = value
    else:
        values = []
    return {name for item in values if (name := _identity_text(str(item)))}


def _overview_similarity(left: dict, right: dict) -> float:
    a = _identity_text(left.get("overview") or left.get("_o") or "")
    b = _identity_text(right.get("overview") or right.get("_o") or "")
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _metadata_same_movie(left: dict, right: dict) -> bool:
    left_titles = {
        key for key in (
            _identity_text(left.get("title")),
            _identity_text(left.get("original_title")),
            _identity_text(left.get("original_name")),
        ) if key
    }
    right_titles = {
        key for key in (
            _identity_text(right.get("title")),
            _identity_text(right.get("original_title")),
            _identity_text(right.get("original_name")),
        ) if key
    }
    left_year, right_year = _year_number(left.get("year")), _year_number(right.get("year"))
    if not left_titles & right_titles or left_year is None or left_year != right_year:
        return False

    directors_left = _metadata_names(left.get("director"))
    directors_right = _metadata_names(right.get("director"))
    cast_left = _metadata_names(left.get("cast"))
    cast_right = _metadata_names(right.get("cast"))
    shared_cast = len(cast_left & cast_right)
    runtime_left, runtime_right = _finite_number(left.get("runtime")), _finite_number(right.get("runtime"))
    same_runtime = (
        runtime_left is not None and runtime_right is not None
        and runtime_left > 0 and runtime_right > 0
        and abs(runtime_left - runtime_right) <= 3
    )
    overview_match = _overview_similarity(left, right) >= 0.92

    shared_director = bool(directors_left and directors_right and directors_left & directors_right)
    if directors_left and directors_right and not shared_director:
        return False
    if shared_director:
        # A shared title/year/director can still describe separate films. Require
        # at least two independent corroborating metadata fields before merging.
        return sum((shared_cast >= 1, same_runtime, overview_match)) >= 2

    # Without a shared director, require several independent metadata signals.
    return shared_cast >= 2 and same_runtime and overview_match


def same_movie(left: dict, right: dict) -> bool:
    """Compare movie identity conservatively, preferring shared external IDs."""
    left_id = str(left.get("id") or left.get("title_id") or "")
    right_id = str(right.get("id") or right.get("title_id") or "")
    if left_id and left_id == right_id:
        return True

    left_tmdb, right_tmdb = _tmdb_identity(left), _tmdb_identity(right)
    left_imdb, right_imdb = _imdb_identity(left), _imdb_identity(right)
    if left_tmdb and right_tmdb and left_tmdb == right_tmdb:
        return True
    if left_imdb and right_imdb and left_imdb == right_imdb:
        return True

    # Conflicting IDs of the same provider are evidence for distinct records.
    if left_tmdb and right_tmdb:
        return False
    if left_imdb and right_imdb:
        return False
    return _metadata_same_movie(left, right)


def search(
    vec: np.ndarray,
    filters: dict,
    exclude: set[str],
    k: int = 8,
    excluded_movies: list[dict] | None = None,
) -> list[dict]:
    search_started = time.perf_counter()
    ix = index()
    pre_collections = {
        name: set(_collection_movie_ids(name))
        for name in filters.get("exclude_collections", [])
    }
    validation_started = time.perf_counter()
    eligible = [
        i for i, m in enumerate(ix.metas)
        if m["id"] not in exclude and passes(m, filters, _collection_sets=pre_collections)
    ]
    record_performance("filter_validation", time.perf_counter() - validation_started)
    if not eligible:
        record_performance("local_index_search", time.perf_counter() - search_started)
        return []
    sims = ix.matrix[eligible] @ vec
    out = []
    seen = list(excluded_movies or [])
    for order_idx in np.argsort(-sims):
        i = eligible[int(order_idx)]
        m = ix.metas[i]
        if any(same_movie(m, other) for other in seen):
            continue
        out.append({**m, "overview": ix.overviews[i], "score": float(sims[int(order_idx)])})
        seen.append(out[-1])
        if len(out) == k:
            break
    record_performance("local_index_search", time.perf_counter() - search_started)
    return out


def search_near_matches(
    vec: np.ndarray,
    filters: dict,
    exclude: set[str],
    count: int,
    excluded_movies: list[dict] | None = None,
    strict_candidates: list[dict] | None = None,
) -> list[dict]:
    if count <= 0 or vec is None:
        return []

    groups = active_relaxable_filters(filters)
    if not groups:
        return []

    started = time.perf_counter()
    ix = index()
    strict_filters = filters_without_relaxations(filters, set(groups))
    collection_sets = {
        name: set(_collection_movie_ids(name))
        for name in strict_filters.get("exclude_collections", [])
    }
    blocked = list(excluded_movies or []) + list(strict_candidates or [])
    blocked_ids = set(exclude)
    for movie in blocked:
        if movie.get("id"):
            blocked_ids.add(str(movie["id"]))

    scoring = np.asarray(ix.matrix @ np.asarray(vec), dtype=float)
    near = []
    for position, movie in enumerate(ix.metas):
        if movie.get("id") in blocked_ids:
            continue
        if not passes(movie, strict_filters, _collection_sets=collection_sets):
            continue

        failed_groups = []
        for group, keys in groups.items():
            group_filters = {
                **strict_filters,
                **{key: filters[key] for key in keys},
            }
            if not passes(movie, group_filters, _collection_sets=collection_sets):
                failed_groups.append(group)
        if not failed_groups:
            continue

        candidate_filters = filters_without_relaxations(filters, failed_groups)
        if not passes(movie, candidate_filters, _collection_sets=collection_sets):
            continue
        near.append({
            **movie,
            "overview": ix.overviews[position],
            "score": float(scoring[position]),
            "_relaxed_filters": failed_groups,
        })

    near.sort(key=lambda movie: (len(movie["_relaxed_filters"]), -movie["score"]))
    unique, seen = [], list(blocked)
    for movie in near:
        if any(same_movie(movie, previous) for previous in seen):
            continue
        unique.append(movie)
        seen.append(movie)
        if len(unique) >= count:
            break
    record_performance("near_match_search", time.perf_counter() - started)
    return unique


def _wants_web(f: dict, local: list, need: int) -> bool:
    return len(local) < need


def gather(
    vec,
    filters: dict,
    locked: set[str],
    exclude: set[str],
    need: int,
    use_web: bool = True,
    k: int = 8,
    excluded_movies: list[dict] | None = None,
):
    """Return exact candidates first, then labeled near matches if needed.
    Returns (candidates, dropped_filters, used_web, web_note)."""
    f, note = dict(filters), ("off" if not use_web else "skipped")
    web_used_for_ranking = False
    excluded_movies = excluded_movies or []
    auteur_directors = _catalog_auteur_directors(index().metas) if f.get("arthouse") else set()
    for collection_name in f.get("exclude_collections", []):
        _collection_movie_ids(collection_name)
    print(
        "[FILTERS] local catalog search "
        + json.dumps(f, ensure_ascii=False, sort_keys=True),
        flush=True,
    )
    if excluded_movies:
        local = search(vec, f, exclude, k, excluded_movies=excluded_movies)
    else:
        local = search(vec, f, exclude, k)
    if f.get("arthouse"):
        print(
            "[FILTERS] arthouse discovery counts "
            + json.dumps(
                {
                    "source": "local index",
                    "index_movies": len(index().metas),
                    "eligible_candidates": len(local),
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            flush=True,
        )
    discovery_filters = bool(f.get("watch_providers") or f.get("companies"))
    if discovery_filters:
        local = []
    if f.get("arthouse"):
        local = sorted(local, key=lambda movie: _arthouse_rank_key(movie, auteur_directors))
    cands = local
    should_search_web = use_web and (
        f.get("arthouse") or discovery_filters or _wants_web(f, local, need)
    )
    if should_search_web:
        pool, note = web_ranked(vec, f, exclude | {c["id"] for c in local})
        ix = index()
        local_by_id = {
            movie_id: {**ix.metas[position], "overview": ix.overviews[position]}
            for movie_id, position in ix.pos.items()
        }
        web_candidates = []
        for web_movie in pool:
            local_movie = local_by_id.get(web_movie.get("id"))
            if f.get("arthouse"):
                web_candidates.append(web_movie)
                continue
            if local_movie is None and f.get("movie_query"):
                if not any(same_movie(web_movie, excluded) for excluded in excluded_movies):
                    web_candidates.append(web_movie)
                continue
            local_filters = {
                key: value for key, value in f.items()
                if key not in {"watch_providers", "companies"}
            }
            if (local_movie is None or not passes(local_movie, local_filters)
                    or any(same_movie(local_movie, excluded) for excluded in excluded_movies)):
                continue
            web_candidates.append({
                **local_movie,
                "score": web_movie.get("score", 0.0),
                "_matched_watch_provider_ids": web_movie.get("_matched_watch_provider_ids", []),
                "_matched_company_ids": web_movie.get("_matched_company_ids", []),
                "providers": web_movie.get("providers", []),
            })
        web_used_for_ranking = bool(web_candidates)
        merged = {c["id"]: c for c in local + web_candidates}
        unique, seen = [], []
        for candidate in merged.values():
            if any(same_movie(candidate, previous) for previous in seen):
                continue
            unique.append(candidate)
            seen.append(candidate)
        if f.get("arthouse"):
            cands = sorted(
                unique, key=lambda movie: _arthouse_rank_key(movie, auteur_directors)
            )[:k]
        else:
            cands = sorted(unique, key=lambda c: -c["score"])[:k]
    else:
        record_performance("tmdb_discovery", 0.0)
        record_performance("web_search", 0.0)

    dropped = []
    if len(cands) < need:
        near = search_near_matches(
            vec,
            f,
            exclude | {candidate["id"] for candidate in cands},
            need - len(cands),
            excluded_movies=excluded_movies,
            strict_candidates=cands,
        )
        cands.extend(near)
        dropped = sorted({
            group
            for candidate in near
            for group in candidate.get("_relaxed_filters", [])
        })
    return cands, dropped, web_used_for_ranking, note


def watched_vector(entries: list[dict]):
    ix = index()
    vecs, names = [], []
    for e in entries:
        names.append(e["title"])
        if e["id"] in ix.pos:
            vecs.append(ix.matrix[ix.pos[e["id"]]])
        elif e.get("payload") and e["payload"].get("overview"):
            pl = e["payload"]
            vecs.append(embed_docs([f"{pl.get('title', '')}. {pl['overview']}"])[0])
    if not vecs:
        return None, names
    v = np.mean(vecs, axis=0)
    return v / (np.linalg.norm(v) + 1e-9), names


# ---------- LLM choice ----------
def first_sentences(text: str, n: int = 2) -> str:
    return " ".join(re.split(r"(?<=[.!?])\s+", text.strip())[:n])


def _line(c: dict) -> str:
    cast = ", ".join(split(c.get("cast"))[:2]) or "?"
    director = ", ".join(split(c.get("director"))) or "?"
    genres = ", ".join(split(c.get("genres")))
    overview = (c.get("overview") or "")[:150]

    return (
        f"[{c['id']}] {c['title']} ({c['year']}) | "
        f"{genres} | dir: {director} | cast: {cast} | "
        f"{overview}"
    )

def mixed(text: str, lang: str, title: str) -> bool:
    """True if the text mixes languages (so we do not show it)."""
    t = re.sub(re.escape(title), " ", text, flags=re.I) if title else text
    words = re.findall(r"[a-zçğıöşüİı']+", t.lower())
    if lang == "Turkish":
        return sum(w in EN_STOP for w in words) >= 2
    return bool(TR_CHARS.search(t)) or sum(w in TR_STOP for w in words) >= 2


def _canonical_genre(value: str) -> str:
    normalized = norm_text(value)
    for canonical, aliases in GENRE_ALIASES.items():
        if normalized == norm_text(canonical) or any(
            normalized == norm_text(alias) for alias in aliases
        ):
            return canonical
    return value.strip()


def _requested_genres(*texts: str) -> set[str]:
    normalized_texts = [norm_text(part) for part in texts if part]
    found = set()
    for canonical, aliases in GENRE_ALIASES.items():
        for term in (canonical, *aliases):
            normalized = norm_text(term)
            pattern = r"(?<!\w)" + re.escape(normalized).replace(r"\ ", r"\s+") + r"(?!\w)"
            for part in normalized_texts:
                for match in re.finditer(pattern, part):
                    if canonical == "Family" and not (
                        part.strip() in {"family", "aile"}
                        or re.search(
                            r"(?<!\w)(family[-\s]+(film|films|movie|movies|genre|friendly)|"
                            r"aile\s+(film|filmi|filmleri|turu))(?!\w)",
                            part,
                        )
                    ):
                        continue
                    before = part[max(0, match.start() - 48):match.start()]
                    after = part[match.end():match.end() + 40]
                    if re.search(
                        r"(?:\bno\b|\bnot\b|\bwithout\b|\bexclude\w*\b|\bavoid\w*\b|"
                        r"\bdon'?t\s+(?:want|like)\b|\bdo\s+not\s+(?:want|like)\b|"
                        r"\bnot\s+interested\s+in\b)(?:\s+(?:a|an|any|genre|film|movie))*\s*$",
                        before,
                    ):
                        continue
                    if re.match(
                        r"\s*(?:(?:film(?:i)?|movie)\s+)?(?:olmasin|istemiyorum|istemem|istemiyoruz|degil|yok|"
                        r"is\s+not|isn'?t|does\s+not\s+fit)\b",
                        after,
                    ):
                        continue
                    found.add(canonical)
                    break
                if canonical in found:
                    break
            if canonical in found:
                break
    return found


def _genre_label(value: str, lang: str) -> str:
    canonical = _canonical_genre(value)
    if lang == "Turkish":
        return GENRE_TURKISH.get(canonical, value.strip())
    return canonical


def _why_year_range(filters: dict) -> tuple[int | None, int | None]:
    return _year_number(filters.get("min_year")), _year_number(filters.get("max_year"))


def _why_user_aspect(said: str, lang: str) -> str:
    normalized = norm_text(said)
    aspects = (
        (("emotion", "feeling", "duygu", "his"), "emotions", "duygular"),
        (("character", "karakter"), "characters", "karakterler"),
        (("relationship", "romance", "iliski", "romantik"), "relationships", "ilişkiler"),
        (("atmosphere", "mood", "atmosfer"), "atmosphere", "atmosfer"),
        (("humor", "humour", "mizah", "komedi"), "humor", "mizah"),
        (("visual", "cinematography", "gorsel", "görüntü"), "visuals", "görsellik"),
        (("twist", "surprise", "surpriz"), "plot twists", "sürprizler"),
        (("action scene", "aksiyon sahnesi"), "action scenes", "aksiyon sahneleri"),
        (("hero", "kahraman"), "the hero", "kahraman"),
        (("technology", "tech", "teknoloji"), "technology", "teknoloji"),
    )
    for terms, english, turkish in aspects:
        if any(norm_text(term) in normalized for term in terms):
            return turkish if lang == "Turkish" else english
    return ""


def _why_context_text(context: dict, lang: str) -> str:
    if context.get("zodiac_label") and context.get("zodiac_taste"):
        if lang == "Turkish":
            return (
                f"{context['zodiac_label']} burcu için seçtiğin "
                f"{context['zodiac_taste']} vibe'ını kullandım"
            )
        return (
            f"I used the {context['zodiac_taste']} vibe you chose for "
            f"{context['zodiac_label']}"
        )
    if context.get("vibe_description"):
        if lang == "Turkish":
            return f"Vibe testinde {context['vibe_description']} seçtin"
        return f"In the vibe test, you chose {context['vibe_description']}"
    return ""


def template_why(
    p: dict,
    lang: str,
    taste: str = "",
    said: str = "",
    filters: dict | None = None,
    context: dict | None = None,
) -> str:
    filters = filters or {}
    all_genres = [
        genre for genre in split(p.get("genres"))
        if norm_text(genre.strip()) not in {"?", "unknown", "n a"}
    ]
    actual_genres = {_canonical_genre(genre) for genre in all_genres}
    request_text = f"{said} {taste}".strip()
    requested_genres = {
        _canonical_genre(genre)
        for genre in [*filters.get("genres", []), *filters.get("mood_genres", [])]
    } | _requested_genres(request_text)
    matching_genres = sorted(actual_genres & requested_genres)
    genre_text = " / ".join(_genre_label(genre, lang) for genre in all_genres)
    year = _year_number(p.get("year"))
    min_year, max_year = _why_year_range(filters)
    year_matches = year is not None and (
        min_year is None or year >= min_year
    ) and (
        max_year is None or year <= max_year
    )
    cast = split(p.get("cast"))
    directors = split(p.get("director"))

    facts = []
    actor_requests = list(filters.get("persons", []))
    director_requests = list(filters.get("directors", []))
    if filters.get("person"):
        if filters.get("person_role") == "director":
            director_requests.append(filters["person"])
        else:
            actor_requests.append(filters["person"])
    cast_keys = {norm_text(person) for person in cast}
    director_keys = {norm_text(person) for person in directors}
    matched_actors = [name for name in actor_requests if norm_text(name) in cast_keys]
    matched_directors = [
        name for name in director_requests if norm_text(name) in director_keys
    ]

    if matched_actors:
        names = " ve ".join(matched_actors) if lang == "Turkish" else " and ".join(matched_actors)
        facts.append(
            f"Aradığın oyuncu {names} filmde oynuyor"
            if lang == "Turkish" else
            f"The requested actor {names} is in the cast"
        )
    if genre_text:
        if lang == "Turkish":
            genre_fact = f"Türleri {genre_text}"
            if requested_genres and not matching_genres:
                genre_fact += f"; istediğin {' / '.join(_genre_label(genre, lang) for genre in sorted(requested_genres))} türüyle eşleşmiyor"
            elif matching_genres:
                genre_fact += f"; seçtiğin {' / '.join(_genre_label(genre, lang) for genre in matching_genres)} türüyle eşleşiyor"
            facts.append(genre_fact)
        else:
            first_genre = genre_text.split(" / ", 1)[0].lower()
            article = "an" if first_genre[:1] in "aeiou" else "a"
            genre_fact = f"{article.capitalize()} {genre_text.lower()} film"
            if requested_genres and not matching_genres:
                genre_fact += f"; it does not match your {' / '.join(_genre_label(genre, lang).lower() for genre in sorted(requested_genres))} request"
            elif matching_genres:
                genre_fact += f", matching your requested {' / '.join(_genre_label(genre, lang).lower() for genre in matching_genres)} genre"
            facts.append(genre_fact)
    if year is not None and (min_year is not None or max_year is not None) and year_matches:
        year_range = f"{min_year or '…'}–{max_year or '…'}"
        facts.append(
            f"{year} yapımı; istediğin {year_range} yıl aralığına uyuyor"
            if lang == "Turkish" else
            f"It was released in {year}, within your {year_range} year range"
        )
    if matched_directors:
        facts.append(
            f"İstediğin yönetmen {', '.join(matched_directors)}"
            if lang == "Turkish" else
            f"Your requested director is {', '.join(matched_directors)}"
        )

    if facts and lang != "Turkish":
        facts[0] = facts[0][0].upper() + facts[0][1:]
    first = (
        ("; ".join(facts) + ".") if facts else
        (
            f"Türleri {genre_text}."
            if genre_text and lang == "Turkish" else
            f"Its listed genres are {genre_text}."
            if genre_text else
            "Mevcut film verilerinde eşleşen bir öneri."
            if lang == "Turkish" else
            "A recommendation from the available film data."
        )
    )

    favorite = re.search(r"\bfilms? like (.+?)(?::|$)", taste, re.I)
    favorite_title = favorite.group(1).split(" (", 1)[0].strip() if favorite else ""
    selected_aspect = _why_user_aspect(said, lang)
    second = ""
    context_text = _why_context_text(context or {}, lang)
    if context_text:
        second = context_text
    elif selected_aspect and favorite_title:
        second = (
            f"{favorite_title} filminde {selected_aspect} beğendiğini söyledin."
            if lang == "Turkish" else
            f"You said you liked {selected_aspect} in {favorite_title}."
        )
    return " ".join(part for part in (first, second) if part)[:500]


def explanation_for_candidate(
    p: dict,
    lang: str,
    taste: str = "",
    said: str = "",
    filters: dict | None = None,
    context: dict | None = None,
) -> str:
    filters = filters or {}
    context = context or {}
    facts = {
        "film": {
            key: p.get(key)
            for key in ("id", "title", "year", "genres", "cast", "director", "runtime", "rating", "countries")
        },
        "relaxed_filters": p.get("_relaxed_filters", []),
        "filters": filters,
        "user_selection": {
            "taste": taste,
            "said": said,
            **context,
        },
    }
    print("[WHY] explanation inputs " + json.dumps(facts, ensure_ascii=False, sort_keys=True), flush=True)
    return template_why(p, lang, taste, said, filters, context)


def intro_for_picks(picks: list[dict], lang: str) -> str:
    entries = []
    for pick in picks:
        title = str(pick.get("title") or "").strip()
        if not title:
            continue

        details = [title]
        year = _year_number(pick.get("year"))
        if year is not None:
            details[0] += f" ({year})"

        genres = [
            _genre_label(genre, lang)
            for genre in split(pick.get("genres"))
            if norm_text(genre.strip()) not in {"?", "unknown", "n a"}
        ][:2]
        director = [
            name for name in split(pick.get("director"))
            if norm_text(name.strip()) not in {"?", "unknown", "n a"}
        ][:1]

        if genres:
            details.append(" / ".join(genres))
        if director:
            if lang == "Turkish":
                details.append(f"yönetmen: {director[0]}")
            else:
                details.append(f"directed by {director[0]}")
        entries.append(" — ".join(details))

    if not entries:
        return INTRO.get(lang, INTRO["English"])
    if lang == "Turkish":
        return "Bu akşam için seçtiklerim: " + " | ".join(entries) + "."
    return "Tonight's picks: " + " | ".join(entries) + "."


def choose(
    taste: str,
    said: str,
    cands: list[dict],
    model: str,
    lang: str,
    count: int = 3,
    filters: dict | None = None,
    context: dict | None = None,
):
    started = time.perf_counter()
    picks = []
    for candidate in cands:
        if len(picks) >= count:
            break
        if any(same_movie(candidate, chosen) for chosen in picks):
            continue
        picks.append({**candidate, "why": ""})
    for p in picks:
        p["why"] = explanation_for_candidate(
            p, lang, taste, said, filters, context
        )
        p["synopsis"] = first_sentences(p.get("overview") or "")
    selected = picks[:count]
    record_performance("explanation_generation", time.perf_counter() - started)
    return intro_for_picks(selected, lang), selected


# ---------- cards, ratings ----------
def poster_url(p: dict) -> str | None:
    tid = p.get("tmdb_id") or 0
    if not tid:
        return None
    return f"/posters/{p['id']}.jpg" if (POSTER_DIR / f"{p['id']}.jpg").exists() else f"/api/poster/{p['id']}"


def _imdb_cache() -> dict:
    global _imdb
    if _imdb is None:
        _imdb = _read_json(IMDB_CACHE_PATH)
    return _imdb


def imdb_rating(imdb_id: str) -> float | None:
    cache = _imdb_cache()
    if imdb_id in cache:
        return cache[imdb_id] or None
    if not (OMDB_API_KEY and imdb_id):
        return None
    try:
        r = requests.get("https://www.omdbapi.com/", params={"apikey": OMDB_API_KEY, "i": imdb_id}, timeout=8)
        val = r.json().get("imdbRating", "N/A")
        rating = float(val) if val not in ("N/A", "", None) else 0.0
    except Exception:  # noqa: BLE001
        return None
    cache[imdb_id] = rating
    try:
        IMDB_CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
    except OSError:
        pass
    return rating or None


def card(
    p: dict,
    i: int,
    required_actor: str | None = None,
    lang: str = "English",
    required_actors: list[str] | None = None,
) -> dict:
    imdb_id = p.get("imdb_id", "")
    cast = split(p.get("cast"))
    actors = list(required_actors or [])
    if required_actor and required_actor not in actors:
        actors.append(required_actor)
    if actors:
        matched_actors = []
        for actor in actors:
            matched_actor = next(
                (person for person in cast if norm_text(person) == norm_text(actor)),
                None,
            )
            if not matched_actor:
                raise ValueError(f"Selected movie does not include required actor: {actor}")
            matched_actors.append(matched_actor)
        matched_keys = {norm_text(person) for person in matched_actors}
        cast = matched_actors + [
            person for person in cast if norm_text(person) not in matched_keys
        ]
    countries = split(p.get("countries"))
    if countries:
        countries = [
            COUNTRY_TR.get(code, code) if lang == "Turkish" else country_name(code)
            for code in countries
        ]
    else:
        countries = split(p.get("country_names"))
    return {
        "id": p["id"], "tmdb_id": p.get("tmdb_id", 0), "title": p["title"], "year": p["year"],
        "rating": p.get("rating", 0), "runtime": p.get("runtime", 0),
        "genres": [_genre_label(genre, lang) for genre in split(p.get("genres"))],
        "countries": countries,
        "cert": p.get("cert", ""),
        "director": ", ".join(split(p.get("director"))), "cast": cast[:4],
        "imdb_id": imdb_id, "imdb_rating": (_imdb_cache().get(imdb_id) or None) if imdb_id else None,
        "why": p.get("why", ""), "synopsis": p.get("synopsis", ""), "overview": p.get("overview", ""),
        "relaxed_filters": p.get("_relaxed_filters", []),
        "poster_slot": i % 3 + 1, "poster": poster_url(p), "source": p.get("source", "local"),
    }


def cards_from_entries(entries: list[dict]) -> list[dict]:
    ix = index()
    out = []
    for n, e in enumerate(entries):
        if e["id"] in ix.pos:
            k = ix.pos[e["id"]]
            out.append(card({**ix.metas[k], "overview": ix.overviews[k],
                             "synopsis": first_sentences(ix.overviews[k])}, n))
        elif e.get("payload"):
            out.append(e["payload"])
    return out


# ---------- web summary ----------
def buzz(
    title: str,
    year: int,
    model: str,
    lang: str = "English",
    tmdb_id: int = 0,
    people: list[str] | None = None,
) -> dict:
    film_id = str(tmdb_id or f"{title}:{year}")
    result_key = f"{film_id}:tr-TR:buzz"
    if lang == "Turkish":
        cached = _translation_cache().get(result_key)
        if isinstance(cached, dict):
            return cached
    if DDGS is None:
        raise RuntimeError("the 'ddgs' package is not installed (pip install ddgs)")
    raw_hits = list(DDGS().text(f"{title} {year} film reviews", max_results=6) or [])
    hits = []
    for hit in raw_hits:
        body = str(hit.get("body") or "").strip()
        href = str(hit.get("href") or "").strip()
        parsed_url = urlparse(href)
        if not body:
            continue
        if parsed_url.scheme not in {"http", "https"} or parsed_url.hostname in {
            "localhost", "127.0.0.1", "::1",
        }:
            hit = {**hit, "href": ""}
        hits.append({**hit, "body": body})
    if not hits:
        return {
            "summary": "Yorum bulunamadı." if lang == "Turkish" else "No reviews found.",
            "sources": [],
        }
    snippets = "\n".join(f"- {h['body']}" for h in hits)
    prompt = (f"Summarize in 2-3 plain sentences what the supplied review texts say about "
              f"'{title}' ({year}). Use only claims explicitly stated in the review texts; "
              f"do not add outside facts or invent opinions. If the texts contain no opinions, "
              f"say that no reviews were found. No spoilers.\n\n{snippets}")
    out = _ollama_client.chat(model=model, messages=[{"role": "user", "content": prompt}],
                      options={"temperature": 0.2, "num_predict": 250}, keep_alive=KEEP_ALIVE)
    summary = out["message"]["content"].strip()
    sources = [
        {"title": h.get("title", ""), "href": h.get("href", "")}
        for h in hits[:3] if h.get("href")
    ]
    if lang == "Turkish":
        preserve_names = [title, *(people or [])]
        summary = _cached_turkish_translation(
            film_id, "buzz-summary", summary, model, preserve_names
        )
        sources = [
            {
                **source,
                "title": _cached_turkish_translation(
                    film_id,
                    f"buzz-source-{i}",
                    source["title"],
                    model,
                    preserve_names,
                ) if source["title"] else "",
            }
            for i, source in enumerate(sources)
        ]
    result = {
        "summary": summary,
        "sources": sources,
    }
    if lang == "Turkish":
        _store_translation(result_key, result)
    return result
