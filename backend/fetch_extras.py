"""One-time download of posters, IMDb ids and age ratings from TMDB (internet + key).

    set TMDB_API_KEY=your_key
    python fetch_extras.py
Safe to re-run: finished titles are skipped. Restart the backend afterwards.
"""

import json
import os
import sys
import time

import chromadb
import requests

from config import CHROMA_DIR, COLLECTION, EXTRAS_PATH, POSTER_DIR

API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w342"
KEY = os.environ.get("TMDB_API_KEY", "").strip()


def certification(data: dict, kind: str) -> str:
    if kind == "movie":
        for c in data.get("release_dates", {}).get("results", []):
            if c.get("iso_3166_1") == "US":
                for r in c.get("release_dates", []):
                    if r.get("certification"):
                        return r["certification"]
    else:
        for c in data.get("content_ratings", {}).get("results", []):
            if c.get("iso_3166_1") == "US":
                return c.get("rating", "")
    return ""


def main() -> None:
    if not KEY:
        sys.exit("Set TMDB_API_KEY first.")
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    EXTRAS_PATH.parent.mkdir(parents=True, exist_ok=True)
    extras = json.loads(EXTRAS_PATH.read_text(encoding="utf-8")) if EXTRAS_PATH.exists() else {}

    col = chromadb.PersistentClient(path=CHROMA_DIR).get_collection(COLLECTION)
    res = col.get(include=["metadatas"])

    headers, params = {}, {}
    if KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {KEY}"
    else:
        params["api_key"] = KEY

    s = requests.Session()
    done = skipped = failed = 0
    for i, (cid, m) in enumerate(zip(res["ids"], res["metadatas"]), 1):
        tid = m.get("tmdb_id") or 0
        if not tid:
            failed += 1
            continue
        target = POSTER_DIR / f"{m['type']}-{tid}.jpg"
        if target.exists() and cid in extras:
            skipped += 1
            continue
        kind = "tv" if m["type"] == "tv" else "movie"
        append = "release_dates" if kind == "movie" else "content_ratings"
        try:
            r = s.get(f"{API}/{kind}/{tid}", params={**params, "append_to_response": append},
                      headers=headers, timeout=15)
            if r.status_code == 429:
                time.sleep(2)
                r = s.get(f"{API}/{kind}/{tid}", params={**params, "append_to_response": append},
                          headers=headers, timeout=15)
            r.raise_for_status()
            data = r.json()
            extras[cid] = {"imdb_id": data.get("imdb_id") or "", "cert": certification(data, kind)}
            path = data.get("poster_path")
            if path and not target.exists():
                img = s.get(IMG + path, timeout=30)
                img.raise_for_status()
                target.write_bytes(img.content)
            done += 1
        except Exception as err:  # noqa: BLE001
            failed += 1
            print(f"  {m.get('title')} ({tid}): {err}")
        if i % 100 == 0:
            EXTRAS_PATH.write_text(json.dumps(extras), encoding="utf-8")
            print(f"{i}/{len(res['ids'])}  new={done} skipped={skipped} failed={failed}")
        time.sleep(0.05)
    EXTRAS_PATH.write_text(json.dumps(extras), encoding="utf-8")
    print(f"Finished: new={done} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    main()