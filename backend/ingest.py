"""Build the local vector index from CSV files. Run: python ingest.py"""

import json
import re

import chromadb
import ollama
import pandas as pd

from config import CHROMA_DIR, COLLECTION, DATA_DIR, EMBED_MODEL

# One entry per CSV. "map": our column -> your column (None = not available).
SOURCES = [
    {
        "file": "tmdb_5000_movies.csv",
        "credits": "tmdb_5000_credits.csv",  # optional: adds director + cast
        "type": "movie",
        "limit": 3000,
        "query": None,  # optional pandas filter on the raw CSV
        "map": {
            "tmdb_id": "id",
            "title": "title",
            "year": "release_date",
            "genres": "genres",
            "keywords": "keywords",
            "overview": "overview",
            "rating": "vote_average",
            "votes": "vote_count",
            "popularity": "popularity",
            "runtime": "runtime",
            "language": "original_language",
            "countries": "production_countries",
            "country_names": "production_countries",
        },
    },
        {
        "file": "tr_movies.csv",
        "type": "movie",
        "limit": 800,
        "query": None,
        "map": {
            "tmdb_id": "id", "title": "title", "year": "release_date", "genres": "genres",
            "keywords": None, "overview": "overview", "rating": "vote_average",
            "votes": "vote_count", "popularity": None, "runtime": "runtime", "language": "original_language",
            "countries": "countries", "country_names": "country_names",
            "director": "director", "cast": "cast",
        },
    },
]


def to_names(value, key: str = "name", limit: int = 8) -> str:
    """JSON list of dicts, or 'A|B' / 'A, B' text -> 'A|B'."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    if text.startswith("["):
        try:
            items = json.loads(text)
        except ValueError:
            return ""
        names = [i.get(key, "") if isinstance(i, dict) else str(i) for i in items]
    else:
        names = [p.strip() for p in re.split(r"[|,;]", text)]
    return "|".join([n for n in names if n][:limit])


def load_credits(filename: str) -> pd.DataFrame:
    raw = pd.read_csv(DATA_DIR / filename)

    def director(crew) -> str:
        try:
            items = json.loads(crew)
        except (ValueError, TypeError):
            return ""
        return "|".join(i.get("name", "") for i in items if i.get("job") == "Director")

    out = pd.DataFrame(
        {
            "tmdb_id": pd.to_numeric(raw["movie_id"], errors="coerce").fillna(0).astype(int),
            "director": raw["crew"].map(director),
            "cast": raw["cast"].map(lambda v: to_names(v, "name", 8)),
        }
    )
    return out.drop_duplicates("tmdb_id")


def _extract_collection(raw: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Read optional collection_id/collection_name or belongs_to_collection JSON."""
    cids = pd.Series(0, index=raw.index, dtype=int)
    cnames = pd.Series("", index=raw.index, dtype=object)
    if "belongs_to_collection" in raw.columns:
        for idx, val in raw["belongs_to_collection"].items():
            if isinstance(val, str) and val.strip().startswith("{"):
                try:
                    obj = json.loads(val)
                    if isinstance(obj, dict):
                        cids.at[idx] = int(obj.get("id") or 0)
                        cnames.at[idx] = str(obj.get("name") or "").strip()
                except (ValueError, TypeError):
                    pass
    if "collection_id" in raw.columns:
        cids = pd.to_numeric(raw["collection_id"], errors="coerce").fillna(cids).astype(int)
    if "collection_name" in raw.columns:
        cnames = raw["collection_name"].fillna(cnames).astype(str).str.strip()
    return cids, cnames


def load_source(src: dict) -> pd.DataFrame:
    raw = pd.read_csv(DATA_DIR / src["file"])
    if src.get("query"):
        raw = raw.query(src["query"])
    out = pd.DataFrame(index=raw.index)
    for ours, theirs in src["map"].items():
        out[ours] = raw[theirs] if theirs else ""
    out["type"] = src["type"]
    out["tmdb_id"] = pd.to_numeric(out["tmdb_id"], errors="coerce").fillna(0).astype(int)
    out["year"] = pd.to_numeric(out["year"].astype(str).str.extract(r"(\d{4})")[0], errors="coerce")
    for col in ("rating", "votes", "popularity", "runtime"):
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0)
    out["genres"] = out["genres"].map(to_names)
    out["keywords"] = out["keywords"].map(to_names)
    out["countries"] = out["countries"].map(lambda v: to_names(v, "iso_3166_1", 6))
    out["country_names"] = out["country_names"].map(lambda v: to_names(v, "name", 6))
    out["language"] = out["language"].fillna("").astype(str)
    out["collection_id"], out["collection_name"] = _extract_collection(raw)
    if src.get("credits"):
        out = out.merge(load_credits(src["credits"]), on="tmdb_id", how="left")
    for col in ("director", "cast"):
        if col not in out:
            out[col] = ""
        out[col] = out[col].fillna("").astype(str)
    out["overview"] = out["overview"].fillna("").astype(str)
    out["title"] = out["title"].fillna("").astype(str).str.strip()
    out = out[(out["overview"].str.len() > 40) & (out["title"] != "") & out["year"].notna()]
    out = out.drop_duplicates(subset=["title", "year"])
    return out.sort_values("votes", ascending=False).head(src["limit"])


def doc_text(r) -> str:
    return (
        f"search_document: {r.title} ({int(r.year)}). {r.type}. "
        f"Genres: {r.genres.replace('|', ', ')}. Keywords: {r.keywords.replace('|', ', ')}. "
        f"Country: {r.country_names.replace('|', ', ')}. {r.overview} "
        f"Director: {r.director.replace('|', ', ')}. Cast: {r.cast.replace('|', ', ')}."
    )


def embed(texts: list[str]) -> list[list[float]]:
    return ollama.embed(model=EMBED_MODEL, input=texts)["embeddings"]


def main() -> None:
    df = pd.concat([load_source(s) for s in SOURCES], ignore_index=True)
    df = df[~(df.duplicated(["type", "tmdb_id"]) & (df["tmdb_id"] != 0))]  # same film in two files
    df = df.reset_index(drop=True)
    df["id"] = [
        f"{r.type}-{r.tmdb_id}" if r.tmdb_id else f"{r.type}-x{i}"
        for i, r in enumerate(df.itertuples())
    ]
    print(f"{len(df)} titles to index")

    client = chromadb.PersistentClient(path=CHROMA_DIR)
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # noqa: BLE001
        pass
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    rows = list(df.itertuples(index=False))
    batch = 64
    for start in range(0, len(rows), batch):
        chunk = rows[start : start + batch]
        col.add(
            ids=[r.id for r in chunk],
            embeddings=embed([doc_text(r) for r in chunk]),
            documents=[r.overview for r in chunk],
            metadatas=[
                {
                    "title": r.title,
                    "year": int(r.year),
                    "type": r.type,
                    "genres": r.genres,
                    "keywords": r.keywords,
                    "rating": float(r.rating),
                    "vote_count": int(r.votes),
                    "popularity": float(r.popularity),
                    "runtime": int(r.runtime),
                    "director": r.director,
                    "cast": r.cast,
                    "tmdb_id": int(r.tmdb_id),
                    "language": r.language,
                    "countries": r.countries,
                    "country_names": r.country_names,
                    "collection_id": int(getattr(r, "collection_id", 0) or 0),
                    "collection_name": str(getattr(r, "collection_name", "") or ""),
                }
                for r in chunk
            ],
        )
        print(f"  indexed {min(start + batch, len(rows))}/{len(rows)}")
    print("Done. Restart the backend.")


if __name__ == "__main__":
    main()