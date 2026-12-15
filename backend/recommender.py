"""Local search (numpy) + optional TMDB web search. The LLM only chooses and explains."""

from __future__ import annotations
from functools import lru_cache

import json
import re
import socket
import time
import atexit
import unicodedata
from collections import Counter
from dataclasses import dataclass

import chromadb
import numpy as np
import ollama
import requests

from config import (
    CHAT_MODELS, CHROMA_DIR, COLLECTION, EMBED_MODEL, EXTRAS_PATH, IMDB_CACHE_PATH,
    KEEP_ALIVE, OMDB_API_KEY, POSTER_DIR, TMDB_API_KEY,
)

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


SOFT = ["genres", "min_year", "max_year"]

HARD = {
    "max_cert",
    "country",
    "person",
    "exclude_genres",
    "exclude_themes",
    "min_rating",
    "max_runtime",
}

_GHOST = r"\b(ghosts?|spirits?|haunt\w*|possess\w*|poltergeist\w*|specters?|spectres?|ruh\w*|hayalet\w*)\b"
_DEMON = r"\b(demons?|demonic|devil|satan\w*|exorcis\w*|iblis\w*|seytan\w*)\b"
# anahtar: (kullanıcının yazdığı kelime regex'i [aksansız], film özetinde aranacak regex)
THEMES = {
    "cin": (r"\bcin(?:ler\w*|li)?\b", r"\b(jinns?|djinns?|genies?|cin|cinler\w*)\b"),
    "ruh": (r"\bruh(?!\s*hal)\w*", _GHOST),
    "hayalet": (r"\bhayalet\w*|\bghosts?\b", _GHOST),
    "iblis": (r"\b(iblis\w*|seytan\w*|demons?|devil)\b", _DEMON),
    "zombi": (r"\b(zombi\w*|zombies?)\b", r"\bzombi\w*"),
    "vampir": (r"\b(vampir\w*|vampires?)\b", r"\bvampir\w*"),
    "cadi": (r"\b(cadi\w*|witch\w*)\b", r"\b(witch\w*|cadi\w*)"),
    "dogaustu": (r"\b(dogaustu\w*|paranormal|supernatural)\b",
                 r"\b(paranormal|supernatural|ghosts?|spirits?|haunt\w*|possess\w*|demons?|exorcis\w*)\b"),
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
    "SE": "İsveç", "DK": "Danimarka", "IR": "İran", "GR": "Yunanistan", "PL": "Polonya",
}

TR_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
TR_WORDS = {"selam", "merhaba", "naber", "istiyorum", "olsun", "evet", "hayır", "hayir", "dizi", "izlemek",
            "türk", "aile", "komik", "korku", "ben", "bana", "öner", "oner", "ne", "nasıl"}
EN_WORDS = {"the", "is", "are", "what", "want", "movie", "something", "please", "hello", "hi", "yes",
            "no", "funny", "scary", "me", "my"}
NON_ASCII = re.compile(r"[^\x00-\x7F]")
EN_STOP = {"the", "and", "with", "that", "this", "for", "you", "your", "because", "who", "his", "her",
           "from", "when", "into", "about", "which", "they", "their", "while", "are", "was", "has", "have"}
TR_STOP = {"ve", "bir", "bu", "ile", "için", "gibi", "olan", "daha", "ama", "çok"}


CHOOSE_PROMPT = """Select <<COUNT>> films matching the viewer.

Request: <<SAID>>
Taste: <<TASTE>>

Films:
<<CANDIDATES>>

Return JSON only:
{"intro":"...","picks":[{"id":"...","why":"..."}]}

Rules:
- Write entirely in <<LANG>>.
- Select exactly <<COUNT>> unique film IDs.
- Use only IDs from the provided films.
- Intro: maximum 8 words.
- Each why: maximum 12 words.
- Write complete sentences ending with punctuation.
- Explain how each film matches the viewer's request.
- Use only facts provided in the film data.
- Never invent plot details, actors or directors.
- Do not mix languages.
- No spoilers.
"""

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
_imdb: dict | None = None
_has_certs = False
_online = (0.0, False)
_genres: tuple[dict, dict] | None = None


# ---------- small helpers ----------
def norm_text(s: str) -> str:
    """Lower-case, strip accents, Turkish dotless i -> i ('Yılmaz' -> 'yilmaz')."""
    s = unicodedata.normalize("NFKD", (s or "").replace("İ", "I").replace("ı", "i").casefold())
    return "".join(c for c in s if not unicodedata.combining(c))


def split(s) -> list[str]:
    return [x for x in (s or "").split("|") if x]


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
    if TR_CHARS.search(text):
        return "Turkish"
    words = re.findall(r"[a-zçğıöşü]+", text.lower())
    tr = sum(w in TR_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    return "Turkish" if tr > en else "English" if en else None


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


# ---------- index ----------
def index() -> Index:
    global _index, _has_certs
    if _index is None:
        res = _client.get_collection(COLLECTION).get(include=["embeddings", "metadatas", "documents"])
        mat = np.asarray(res["embeddings"], dtype=np.float32)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True) + 1e-9
        extras = _read_json(EXTRAS_PATH)
        metas = []
        for tid, m, doc in zip(res["ids"], res["metadatas"], res["documents"]):
            e = extras.get(tid, {})
            metas.append({
                **m, "id": tid, "imdb_id": e.get("imdb_id", ""), "cert": norm_cert(e.get("cert", "")),
                "_p": norm_text(f"{m.get('director', '')}|{m.get('cast', '')}"),
                "_t": norm_text(m.get("title", "")),
                "_o": norm_text(doc or ""),
            })
        _has_certs = any(m["cert"] for m in metas)
        ids = list(res["ids"])
        _index = Index(ids, metas, list(res["documents"]), mat, {t: i for i, t in enumerate(ids)})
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
def tmdb_get(path: str, **params):
    headers, p = {}, {"language": "en-US", **params}
    if TMDB_API_KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {TMDB_API_KEY}"
    else:
        p["api_key"] = TMDB_API_KEY
    r = requests.get(f"https://api.themoviedb.org/3{path}", params=p, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def web_status() -> str:
    if not TMDB_API_KEY:
        return "no_key"
    if not is_online():
        return "offline"
    return "ok"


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

def web_pool(f: dict, exclude: set[str]) -> tuple[list[dict], str]:
    """Extra candidates from TMDB discover. Returns (candidates, note)."""
    st = web_status()
    if st != "ok":
        return [], st
    try:
        by_name, by_id = genre_maps()
        p: dict = {"sort_by": "vote_count.desc", "include_adult": "false",
                   "vote_count.gte": 10 if f.get("country") else 30}
        if f.get("country"):
            p["with_origin_country"] = f["country"]
        if f.get("min_year"):
            p["primary_release_date.gte"] = f"{f['min_year']}-01-01"
        if f.get("max_year"):
            p["primary_release_date.lte"] = f"{f['max_year']}-12-31"
        inc = [str(by_name[g.lower()]) for g in f.get("genres", []) if g.lower() in by_name]
        exc = [str(by_name[g.lower()]) for g in f.get("exclude_genres", []) if g.lower() in by_name]
        if inc:
            p["with_genres"] = "|".join(inc)
        if exc:
            p["without_genres"] = ",".join(exc)
        if f.get("max_runtime"):
            p["with_runtime.lte"] = f["max_runtime"]
        if f.get("min_rating"):
            p["vote_average.gte"] = f["min_rating"]
        if f.get("max_cert") in CERT_ORDER:
            p["certification_country"] = "US"
            p["certification.lte"] = f["max_cert"]
        if f.get("person"):
            found = tmdb_get("/search/person", query=f["person"]).get("results", [])
            if not found:
                return [], "ok"
            p["with_people"] = str(found[0]["id"])
        out = []
        for page in (1, 2):
            data = tmdb_get("/discover/movie", page=page, **p)
            for m in data.get("results", []):
                cid = f"movie-{m['id']}"
                date = m.get("release_date") or ""
                if cid in exclude or len(date) < 4:
                    continue
                runtime = 0

                if f.get("max_runtime"):
                    try:
                        details = tmdb_get(f"/movie/{m['id']}")
                        runtime = details.get("runtime") or 0
                    except Exception:
                        continue

                    if runtime <= 0 or runtime > f["max_runtime"]:
                        continue

                ov = (m.get("overview") or "").strip()
                out.append({
                    "id": cid, "tmdb_id": m["id"], "title": m.get("title", ""), "year": int(date[:4]),
                    "type": "movie", "genres": "|".join(by_id[g] for g in m.get("genre_ids", []) if g in by_id),
                    "rating": m.get("vote_average", 0), "runtime": runtime, "director": "", "cast": "",
                    "countries": f.get("country", ""), "country_names": country_name(f["country"]) if f.get("country") else "",
                    "overview": ov if len(ov) > 40 else "No English synopsis available.",
                    "_emb": ov if len(ov) > 40 else "", "imdb_id": "", "cert": "", "source": "web",
                })
            if page >= data.get("total_pages", 1):
                break
        return out, "ok"
    except Exception as err:  # noqa: BLE001
        print(f"[web_pool] {err}")
        return [], f"error: {err}"


def web_ranked(vec: np.ndarray, f: dict, exclude: set[str]) -> tuple[list[dict], str]:
    pool, note = web_pool(f, exclude)
    if not pool:
        return [], note
    docs = embed_docs([f"{p['title']} ({p['year']}). {p['genres'].replace('|', ', ')}. {p['_emb']}" for p in pool])
    for p, s in zip(pool, docs @ vec):
        p["score"] = float(s)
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
    global _people
    if _people is None:
        c = Counter()
        for m in index().metas:
            for p in split(m.get("director")) + split(m.get("cast")):
                c[p] += 1
        _people = [(n, norm_text(n), k) for n, k in c.items()]
    return _people


def people_search(q: str, limit: int = 8) -> list[str]:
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
    names = [n for _, _, n in scored[:limit]]
    if len(names) < limit and len(nq) >= 2 and web_status() == "ok":
        try:
            for p in tmdb_get("/search/person", query=q.strip()).get("results", [])[:limit]:
                if p.get("name") and p["name"] not in names:
                    names.append(p["name"])
        except Exception:  # noqa: BLE001
            pass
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


def film_blurb(title_id: str) -> str:
    ix = index()
    k = ix.pos[title_id]
    m = ix.metas[k]
    return f"{m['title']} ({m['year']}): {first_sentences(ix.overviews[k], 2)}"


# ---------- search ----------
def passes(m: dict, f: dict) -> bool:
    web = m.get("source") == "web"
    if m.get("type") == "tv":  # films only
        return False
    
    if f.get("max_runtime"):
        runtime = m.get("runtime") or 0

        if runtime <= 0 or runtime > f["max_runtime"]:
            return False

    y = m.get("year", 0)
    if f.get("min_year") and y < f["min_year"]:
        return False
    if f.get("max_year") and y > f["max_year"]:
        return False
    if f.get("min_rating") and m.get("rating", 0) < f["min_rating"]:
        return False
    genres = {g.lower() for g in split(m.get("genres"))}
    if f.get("genres") and not genres & {g.lower() for g in f["genres"]}:
        return False
    if f.get("exclude_genres") and genres & {g.lower() for g in f["exclude_genres"]}:
        return False
    themes = f.get("exclude_themes")
    if themes:
        txt = m.get("_o") or norm_text(m.get("overview", ""))
        if any(re.search(THEMES[t][1], txt) for t in themes if t in THEMES):
            return False
    if web:  # country, person and age rating were already applied by TMDB
        return True
    if f.get("country") and f["country"] not in split(m.get("countries")):
        return False
    if f.get("person") and norm_text(f["person"]) not in m.get("_p", ""):
        return False
    cap = f.get("max_cert")
    if cap in CERT_ORDER[:3]:
        cert = m.get("cert", "")
        if cert:
            if CERT_ORDER.index(cert) > CERT_ORDER.index(cap):
                return False
        elif _has_certs or genres & RISKY:  # unknown rating: be careful with families
            return False
    return True


def search(vec: np.ndarray, filters: dict, exclude: set[str], k: int = 8) -> list[dict]:
    ix = index()
    sims = ix.matrix @ vec
    out = []
    for i in np.argsort(-sims):
        m = ix.metas[i]
        if m["id"] in exclude or not passes(m, filters):
            continue
        out.append({**m, "overview": ix.overviews[i], "score": float(sims[i])})
        if len(out) == k:
            break
    return out


def _wants_web(f: dict, local: list, need: int) -> bool:
    return len(local) < need


def gather(vec, filters: dict, locked: set[str], exclude: set[str], need: int, use_web: bool = True, k: int = 8):
    """Local + optional web candidates. Only unlocked SOFT filters are loosened.
    Returns (candidates, dropped_filters, used_web, web_note)."""
    f, dropped, note = dict(filters), [], ("off" if not use_web else "skipped")
    while True:
        local = search(vec, f, exclude, k)
        cands = local
        if use_web and _wants_web(f, local, need):
            pool, note = web_ranked(vec, f, exclude | {c["id"] for c in local})
            merged = {c["id"]: c for c in local + [w for w in pool if passes(w, f)]}
            cands = sorted(merged.values(), key=lambda c: -c["score"])[:k]
        if len(cands) >= need:
            break
        key = next((x for x in SOFT if x in f and x not in locked), None)
        if key is None:
            break
        f.pop(key)
        dropped.append(key)
    return cands, dropped, any(c.get("source") == "web" for c in cands), note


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



GENRES_TR = {
    "action": "aksiyon",
    "adventure": "macera",
    "animation": "animasyon",
    "comedy": "komedi",
    "crime": "suç",
    "documentary": "belgesel",
    "drama": "dram",
    "family": "aile",
    "fantasy": "fantastik",
    "history": "tarih",
    "horror": "korku",
    "music": "müzik",
    "mystery": "gizem",
    "romance": "romantik",
    "science fiction": "bilim kurgu",
    "thriller": "gerilim",
    "war": "savaş",
    "western": "western",
}


def template_why(p: dict, lang: str) -> str:
    genres = split(p.get("genres"))[:2]
    director = split(p.get("director"))[:1]
    year = p.get("year")

    if lang == "Turkish":
        translated = [
            GENRES_TR[g.lower()]
            for g in genres
            if g.lower() in GENRES_TR
        ]

        genre_text = " ve ".join(translated)

        base = f"{year} yapımı" if year else "Bir film"

        if genre_text:
            base += f", {genre_text} türünde bir film"
        elif year:
            base += " bir film"

        if director:
            base += f"; yönetmeni {director[0]}"

        return base + "."

    genre_text = " and ".join(g.lower() for g in genres)

    base = f"A {genre_text} film" if genre_text else "A film"

    if year:
        base += f" from {year}"

    if director:
        base += f", directed by {director[0]}"

    return base + "."

def valid_explanation(text: str, lang: str, film: dict) -> bool:
    if not isinstance(text, str):
        return False

    text = text.strip()

    # Empty or excessively long explanation
    if not text or len(text) > 250:
        return False

    # Incomplete sentence
    if not text.endswith((".", "!", "?")):
        return False

    if text.endswith(("...", "…")):
        return False

    # Invalid or placeholder content
    if text.rstrip(".!?").lower() in {"none", "null", "n/a", "unknown"}:
        return False

    # Mixed languages
    if mixed(text, lang, film.get("title", "")):
        return False

    # Check explicit metadata claims conservatively.
    clean = norm_text(text)
    title = norm_text(film.get("title", ""))
    if title:
        clean = re.sub(re.escape(title), " ", clean)
    years = re.findall(r"\b(?:19|20)\d{2}\b", clean)
    if years and (not film.get("year") or any(int(y) != int(film["year"]) for y in years)):
        return False

    genres = {norm_text(g) for g in split(film.get("genres"))}
    for en, tr in GENRES_TR.items():
        aliases = {norm_text(en), norm_text(tr)}
        if any(re.search(r"\b" + re.escape(alias) + r"\b", clean) for alias in aliases):
            if norm_text(en) not in genres:
                return False

    for value in re.findall(r"\b(\d+)\s*[- ]?\s*(?:minutes?|mins?|dakika|dk)\b", clean):
        if not film.get("runtime") or int(value) != film["runtime"]:
            return False

    for value in re.findall(r"\b(\d+(?:[.,]\d+)?)\s*/\s*10\b", clean):
        if not film.get("rating") or abs(float(value.replace(",", ".")) - film["rating"]) > 0.05:
            return False

    # Explicit cast/director claims are replaced with trusted metadata.
    # Free-form plot statements cannot be fully verified by these checks.
    if re.search(r"\b(?:directed by|director|starring|stars|cast|yonetmen\w*|basrol\w*|oyuncu\w*)\b", clean):
        return False

    return True


def valid_intro(text: str, lang: str) -> bool:
    return bool(
        isinstance(text, str) and text.strip()
        and len(text.split()) <= 8 and len(text) <= 100
        and text.endswith((".", "!", "?", ":"))
        and not text.endswith(("...", "…"))
        and text.strip().rstrip(".!?:").lower() not in {"none", "null", "unknown", "n/a"}
        and not mixed(text, lang, "")
    )


def choose(taste: str, said: str, cands: list[dict], model: str, lang: str, count: int = 3):
    by_id = {c["id"]: c for c in cands}
    count = min(count, len(by_id))

    if count <= 0:
        return "", []
    prompt = (CHOOSE_PROMPT.replace("<<SAID>>", said or taste).replace("<<TASTE>>", taste)
              .replace("<<CANDIDATES>>", "\n".join(_line(c) for c in cands))
              .replace("<<COUNT>>", str(count)).replace("<<LANG>>", lang))
    intro, picks = "", []
    try:
        out = _ollama_client.chat(
            model=model, messages=[{"role": "user", "content": prompt}], format="json", keep_alive=KEEP_ALIVE,
            options={
                "temperature": 0.2,
                "num_ctx": 4096,
                "num_predict": 80 + 60 * count,
            },
        )
       
        data = json.loads(out["message"]["content"])

        if not isinstance(data, dict):
            raise ValueError("Invalid AI response format")

        raw_intro = data.get("intro", "")
        intro = raw_intro.strip() if isinstance(raw_intro, str) else ""

        raw_picks = data.get("picks", [])

        if not isinstance(raw_picks, list):
            raw_picks = []

        selected_ids = set()

        for p in raw_picks:
            if len(picks) >= count:
                break

            if not isinstance(p, dict):
                continue

            pid = p.get("id")

            if not isinstance(pid, str):
                continue

            if pid not in by_id or pid in selected_ids:
                continue

            why = p.get("why", "")
            why = why.strip() if isinstance(why, str) else ""

            picks.append({
                **by_id[pid],
                "why": why,
            })

            selected_ids.add(pid)
    except Exception as err:  # noqa: BLE001
        print(f"[choose] LLM step failed: {err}")
    for c in cands:  # top up from the ranking
        if len(picks) >= count:
            break
        if c["id"] not in {x["id"] for x in picks}:
            picks.append({**c, "why": ""})
    for p in picks:
        if not valid_explanation(p.get("why", ""), lang, p):
            p["why"] = template_why(p, lang)

        p["synopsis"] = first_sentences(p.get("overview") or "")
    if not valid_intro(intro, lang):
        intro = INTRO.get(lang, INTRO["English"])
    return intro, picks[:count]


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


def card(p: dict, i: int) -> dict:
    imdb_id = p.get("imdb_id", "")
    return {
        "id": p["id"], "tmdb_id": p.get("tmdb_id", 0), "title": p["title"], "year": p["year"],
        "rating": p.get("rating", 0), "runtime": p.get("runtime", 0),
        "genres": split(p.get("genres")), "countries": split(p.get("country_names")),
        "cert": p.get("cert", ""),
        "director": ", ".join(split(p.get("director"))), "cast": split(p.get("cast"))[:4],
        "imdb_id": imdb_id, "imdb_rating": (_imdb_cache().get(imdb_id) or None) if imdb_id else None,
        "why": p.get("why", ""), "synopsis": p.get("synopsis", ""), "overview": p.get("overview", ""),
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


# ---------- web summary (always English: the sources are English) ----------
def buzz(title: str, year: int, model: str) -> dict:
    if DDGS is None:
        raise RuntimeError("the 'ddgs' package is not installed (pip install ddgs)")
    hits = list(DDGS().text(f"{title} {year} film reviews", max_results=6) or [])
    if not hits:
        return {"summary": "", "sources": []}
    snippets = "\n".join(f"- {h.get('title', '')}: {h.get('body', '')}" for h in hits)
    prompt = (f"Summarize in 2-3 plain English sentences what critics and viewers say about the film "
              f"'{title}' ({year}), using ONLY these web snippets. If they do not say, say you could not "
              f"find opinions. No spoilers.\n\n{snippets}")
    out = _ollama_client.chat(model=model, messages=[{"role": "user", "content": prompt}],
                      options={"temperature": 0.2, "num_predict": 250}, keep_alive=KEEP_ALIVE)
    return {
        "summary": out["message"]["content"].strip(),
        "sources": [{"title": h.get("title", ""), "href": h.get("href", "")} for h in hits[:3]],
    }