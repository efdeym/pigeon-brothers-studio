"""Download a supplementary CSV of films from one country/language (internet + TMDB key).

    set TMDB_API_KEY=your_key
    python fetch_country_csv.py --language tr --country TR --country-name Turkey --pages 40 --out tr_movies.csv
Then enable the tr_movies.csv entry in SOURCES (ingest.py) and run ingest.py again.
Only films with an English overview can be indexed; the script reports how many.
"""

import argparse
import os
import sys
import time

import pandas as pd
import requests

from config import DATA_DIR

API = "https://api.themoviedb.org/3"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--language", required=True)
    ap.add_argument("--country", required=True)
    ap.add_argument("--country-name", default="")
    ap.add_argument("--pages", type=int, default=30, help="20 films per page")
    ap.add_argument("--min-votes", type=int, default=10)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    key = os.environ.get("TMDB_API_KEY", "").strip()
    if not key:
        sys.exit("Set TMDB_API_KEY first.")
    headers, params = {}, {"language": "en-US"}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key

    s = requests.Session()
    genres = {g["id"]: g["name"] for g in
              s.get(f"{API}/genre/movie/list", params=params, headers=headers, timeout=15).json()["genres"]}

    rows, skipped = [], 0
    for page in range(1, a.pages + 1):
        r = s.get(f"{API}/discover/movie",
                  params={**params, "with_original_language": a.language, "with_origin_country": a.country,
                          "sort_by": "vote_count.desc", "vote_count.gte": a.min_votes, "page": page},
                  headers=headers, timeout=15)
        r.raise_for_status()
        data = r.json()
        for m in data.get("results", []):
            if len(m.get("overview") or "") <= 40:
                skipped += 1
                continue
            try:  # details: runtime, countries, director, cast
                d = s.get(f"{API}/movie/{m['id']}", params={**params, "append_to_response": "credits"},
                          headers=headers, timeout=15).json()
            except Exception:  # noqa: BLE001
                d = {}
            credits = d.get("credits", {})
            countries = d.get("production_countries", [])
            rows.append({
                "id": m["id"], "title": m.get("title", ""), "release_date": m.get("release_date", ""),
                "genres": "|".join(genres.get(g, "") for g in m.get("genre_ids", [])),
                "overview": m["overview"], "vote_average": m.get("vote_average", 0),
                "vote_count": m.get("vote_count", 0), "runtime": d.get("runtime") or 0,
                "original_language": m.get("original_language", a.language),
                "countries": "|".join(c["iso_3166_1"] for c in countries) or a.country,
                "country_names": "|".join(c["name"] for c in countries) or a.country_name or a.country,
                "director": "|".join(c["name"] for c in credits.get("crew", []) if c.get("job") == "Director"),
                "cast": "|".join(c["name"] for c in credits.get("cast", [])[:8]),
            })
            time.sleep(0.05)
        if page >= data.get("total_pages", 1):
            break
    pd.DataFrame(rows).to_csv(DATA_DIR / a.out, index=False)
    print(f"Saved {len(rows)} films to data/{a.out} ({skipped} skipped: no English overview).")


if __name__ == "__main__":
    main()