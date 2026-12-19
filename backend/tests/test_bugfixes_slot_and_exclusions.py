import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTS_DIR.parent
for p in (str(TESTS_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_filter_relaxation import main, rec  # noqa: E402
chat = main.chat


GENRES = [
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary",
    "Drama", "Family", "Fantasy", "History", "Horror", "Music", "Mystery",
    "Romance", "Science Fiction", "Thriller", "War", "Western",
]


def _make_index(records):
    ids = [r["id"] for r in records]
    metas = []
    overviews = []
    for r in records:
        ov = r.get("overview", "A sufficiently long film overview for local index testing.")
        overviews.append(ov)
        metas.append({
            "id": r["id"],
            "tmdb_id": r["tmdb_id"],
            "title": r["title"],
            "year": r.get("year", 2010),
            "type": "movie",
            "genres": r.get("genres", "Drama"),
            "keywords": r.get("keywords", ""),
            "rating": r.get("rating", 7.2),
            "vote_count": r.get("vote_count", 500),
            "popularity": r.get("popularity", 20.0),
            "runtime": r.get("runtime", 110),
            "director": r.get("director", ""),
            "cast": r.get("cast", ""),
            "countries": r.get("countries", "US"),
            "country_names": r.get("country_names", "United States of America"),
            "imdb_id": "",
            "cert": r.get("cert", "PG-13"),
            "collection_id": r.get("collection_id", 0),
            "collection_name": r.get("collection_name", ""),
            "_p": rec.norm_text(f"{r.get('director', '')}|{r.get('cast', '')}"),
            "_t": rec.norm_text(r["title"]),
            "_o": rec.norm_text(ov),
        })
    mat = np.ones((len(records), 4), dtype=np.float32) * 0.5
    pos = {tid: i for i, tid in enumerate(ids)}
    return rec.Index(ids, metas, overviews, mat, pos)


class SlotFillingAndEntityTests(unittest.TestCase):
    def setUp(self):
        self.old_index = rec._index
        self.old_people = rec._people
        self.addCleanup(setattr, rec, "_index", self.old_index)
        self.addCleanup(setattr, rec, "_people", self.old_people)

        rec._index = _make_index([
            {
                "id": "movie-161808",
                "tmdb_id": 161808,
                "title": "Celal and Ceren",
                "year": 2013,
                "genres": "Comedy|Romance",
                "cast": "Şahan Gökbakar|Ezgi Mola",
                "countries": "TR",
                "country_names": "Turkey",
            },
            {
                "id": "movie-23169",
                "tmdb_id": 23169,
                "title": "Remember Me",
                "year": 2010,
                "genres": "Drama|Romance",
                "cast": "Robert Pattinson|Emilie de Ravin",
            },
        ])
        rec._people = None

    def test_ezgi_mola_during_age_prompt_keeps_age_unanswered_and_no_early_search(self):
        with patch.object(rec, "facets", return_value={"genres": GENRES, "countries": [], "years": {"min": 1920, "max": 2025}}):
            s1 = chat.run("start", "Bana komedi öner", "", {}, "Turkish", {}, "normal")
            self.assertFalse(s1["ready"])
            self.assertEqual("age", s1["state"]["slot"])
            self.assertEqual(["Comedy"], s1["filters"]["genres"])

            s2 = chat.run("answer", "Ezgi Mola olsun içinde", "", s1["state"], "Turkish", {}, "normal")
            self.assertFalse(s2["ready"])
            self.assertEqual("age", s2["state"]["slot"])
            self.assertEqual("Ezgi Mola", s2["filters"]["person"])
            self.assertEqual("cast", s2["filters"]["person_role"])
            self.assertNotIn("required_themes", s2["filters"])
            self.assertNotIn("exclude_themes", s2["filters"])
            self.assertNotIn("exclude_collections", s2["filters"])
            self.assertIn("Ezgi Mola ile", s2["reply"])
            self.assertIn("yaş", s2["reply"].lower())

            # Flexible preference moves past age without triggering search prematurely
            s3 = chat.run("answer", "fark etmez", "", s2["state"], "Turkish", {}, "normal")
            self.assertFalse(s3["ready"])
            self.assertEqual("era", s3["state"]["slot"])
            self.assertEqual(["Comedy"], s3["filters"]["genres"])
            self.assertEqual("Ezgi Mola", s3["filters"]["person"])

    def test_out_of_order_multi_filter_update_and_invalid_vs_flexible(self):
        with patch.object(rec, "facets", return_value={"genres": GENRES, "countries": [], "years": {"min": 1920, "max": 2025}}):
            s1 = chat.run(
                "start",
                "1995-2005 arası, en fazla 110 dk, puan en az 7, Fransa yapımı, korku olmasın, 13+",
                "",
                {},
                "Turkish",
                {},
                "normal",
            )
            f = s1["filters"]
            self.assertEqual(1995, f["min_year"])
            self.assertEqual(2005, f["max_year"])
            self.assertEqual(110, f["max_runtime"])
            self.assertEqual(7.0, f["min_rating"])
            self.assertEqual("FR", f["country"])
            self.assertEqual(["Horror"], f["exclude_genres"])
            self.assertEqual("PG-13", f["max_cert"])
            self.assertFalse(s1["ready"])

            # Invalid/irrelevant reply to mood should re-ask mood, not treat as flexible skip
            s2 = chat.run("answer", "ab", "", s1["state"], "Turkish", {}, "normal")
            self.assertFalse(s2["ready"])
            self.assertEqual("mood", s2["state"]["slot"])
            self.assertIn("Tam anlayamadım", s2["reply"])

            # Update country & clear era preference
            s3 = chat.run("answer", "ülke ABD olsun, dönem fark etmez", "", s2["state"], "Turkish", {}, "normal")
            self.assertEqual("US", s3["filters"]["country"])
            self.assertNotIn("min_year", s3["filters"])
            self.assertNotIn("max_year", s3["filters"])


class NegativeConstraintsAndFranchiseTests(unittest.TestCase):
    def setUp(self):
        self.old_index = rec._index
        self.old_people = rec._people
        self.old_has_certs = rec._has_certs
        self.addCleanup(setattr, rec, "_index", self.old_index)
        self.addCleanup(setattr, rec, "_people", self.old_people)
        self.addCleanup(setattr, rec, "_has_certs", self.old_has_certs)
        rec._has_certs = True
        rec._resolve_collection_movie_ids.cache_clear()
        self.addCleanup(rec._resolve_collection_movie_ids.cache_clear)

        rec._index = _make_index([
            {
                "id": "movie-8966",
                "tmdb_id": 8966,
                "title": "Twilight",
                "year": 2008,
                "genres": "Adventure|Fantasy|Drama|Romance",
                "cast": "Kristen Stewart|Robert Pattinson|Taylor Lautner",
                "collection_id": 33514,
                "collection_name": "The Twilight Collection",
            },
            {
                "id": "movie-18239",
                "tmdb_id": 18239,
                "title": "The Twilight Saga: New Moon",
                "year": 2009,
                "genres": "Adventure|Fantasy|Drama|Romance",
                "cast": "Kristen Stewart|Robert Pattinson|Taylor Lautner",
            },
            {
                "id": "movie-24021",
                "tmdb_id": 24021,
                "title": "The Twilight Saga: Eclipse",
                "year": 2010,
                "genres": "Adventure|Fantasy|Drama|Romance",
                "cast": "Kristen Stewart|Robert Pattinson|Taylor Lautner",
            },
            {
                "id": "movie-50620",
                "tmdb_id": 50620,
                "title": "The Twilight Saga: Breaking Dawn - Part 2",
                "year": 2012,
                "genres": "Adventure|Fantasy|Drama|Romance",
                "cast": "Kristen Stewart|Robert Pattinson|Taylor Lautner",
            },
            {
                "id": "movie-999001",
                "tmdb_id": 999001,
                "title": "Future Co-Star Project",
                "year": 2024,
                "genres": "Drama",
                "cast": "Robert Pattinson|Zendaya",
            },
            {
                "id": "movie-55787",
                "tmdb_id": 55787,
                "title": "Water for Elephants",
                "year": 2011,
                "genres": "Drama|Romance",
                "cast": "Robert Pattinson|Reese Witherspoon|Christoph Waltz",
            },
            {
                "id": "movie-23169",
                "tmdb_id": 23169,
                "title": "Remember Me",
                "year": 2010,
                "genres": "Drama|Romance",
                "cast": "Robert Pattinson|Emilie de Ravin",
            },
            {
                "id": "movie-15301",
                "tmdb_id": 15301,
                "title": "Twilight Zone: The Movie",
                "year": 1983,
                "genres": "Horror|Science Fiction",
                "cast": "Albert Brooks|Vic Morrow",
            },
            {
                "id": "movie-272",
                "tmdb_id": 272,
                "title": "Batman Begins",
                "year": 2005,
                "genres": "Action|Crime|Drama",
                "director": "Christopher Nolan",
                "cast": "Christian Bale|Michael Caine|Liam Neeson|Katie Holmes|Gary Oldman",
            },
            {
                "id": "movie-155",
                "tmdb_id": 155,
                "title": "The Dark Knight",
                "year": 2008,
                "genres": "Drama|Action|Crime|Thriller",
                "director": "Christopher Nolan",
                "cast": "Christian Bale|Heath Ledger|Aaron Eckhart|Michael Caine|Gary Oldman",
            },
            {
                "id": "movie-7001",
                "tmdb_id": 7001,
                "title": "Alpha Chapter One",
                "year": 2010,
                "collection_id": 777,
                "collection_name": "Secret Franchise",
            },
            {
                "id": "movie-7002",
                "tmdb_id": 7002,
                "title": "Completely Unrelated Subtitle",
                "year": 2012,
                "collection_id": 777,
                "collection_name": "Secret Franchise",
            },
        ])
        rec._people = None

    def test_pattinson_without_zendaya_and_twilight_end_to_end_and_fast_swap(self):
        prompt = (
            "Recommend a movie starring Robert Pattinson, but one that doesn't feature Zendaya "
            "and isn't part of the Twilight series."
        )
        parsed = chat.parse_text(prompt, GENRES)
        f = parsed["filters"]
        self.assertEqual("Robert Pattinson", f["person"])
        self.assertEqual("cast", f["person_role"])
        self.assertEqual(["Zendaya"], f["exclude_people"])
        self.assertEqual(["twilight"], f["exclude_collections"])
        self.assertNotIn("exclude_genres", f)

        # Recommend & fast_swap (Swap Title) must never score or return Twilight or Zendaya films
        for fast_swap in (False, True):
            body = main.RecommendIn(
                mode="mood",
                text="dramatic movie",
                lang="English",
                count=3,
                web=False,
                fast_swap=fast_swap,
                filters=main.Filters(**f),
            )
            with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
                rec, "to_english", return_value="dramatic movie"
            ), patch.object(rec, "embed_query", return_value=np.ones(4, dtype=np.float32) * 0.5), patch.object(
                rec, "choose",
                side_effect=lambda taste, said, cands, m, lang, cnt, *_: ("", cands[:cnt]),
            ):
                res = main.recommend(body)
            titles = {p["title"] for p in res["picks"]}
            self.assertEqual({"Water for Elephants", "Remember Me"}, titles)

        # Conversation start flow also preserves all positive/negative entities without dropping age/mood
        with patch.object(rec, "facets", return_value={"genres": GENRES, "countries": [], "years": {"min": 1920, "max": 2025}}):
            turn = chat.run("start", prompt, "", {}, "English", {}, "normal")
        tf = turn["filters"]
        self.assertEqual("Robert Pattinson", tf.get("person"))
        self.assertEqual(["Zendaya"], tf.get("exclude_people"))
        self.assertEqual(["twilight"], tf.get("exclude_collections"))
        self.assertFalse(turn["ready"])

    def test_negative_phrasing_and_franchise_variations_tr_en(self):
        cases = [
            "Robert Pattinson olsun, Zendaya bulunmasın, Alacakaranlık serisi hariç",
            "Robert Pattinson filmleri, Zendaya içermesin ve Twilight saga olmasın",
            "Starring Robert Pattinson, not starring Zendaya, exclude Twilight movies",
            "Movies with Robert Pattinson, do not include Zendaya, Twilight franchise olmasın",
            "Robert Pattinson oynasın, Zendaya istemiyorum, Twilight serisi olmasın",
        ]
        for text in cases:
            with self.subTest(text=text):
                f = chat.parse_text(text, GENRES)["filters"]
                self.assertEqual("Robert Pattinson", f.get("person"))
                self.assertEqual(["Zendaya"], f.get("exclude_people"))
                self.assertTrue(f.get("exclude_collections"))
                # Both Turkish 'alacakaranlik' and 'twilight' resolve to all 4 Twilight IDs locally
                ids = rec._collection_movie_ids(f["exclude_collections"][0])
                self.assertEqual({8966, 18239, 24021, 50620}, set(ids))

    def test_general_franchise_clustering_and_no_false_positive_on_twilight_zone(self):
        # Twilight Zone: The Movie (15301) must NOT be excluded when excluding Twilight
        tw_ids = set(rec._collection_movie_ids("twilight"))
        self.assertNotIn(15301, tw_ids)
        self.assertEqual({8966, 18239, 24021, 50620}, tw_ids)

        # Untitled sequel clustering: excluding "batman begins" also catches "The Dark Knight"
        bat_ids = set(rec._collection_movie_ids("batman begins"))
        self.assertEqual({272, 155}, bat_ids)

        # Collection ID metadata grouping: catches unrelated sequel title sharing collection_id
        sec_ids = set(rec._collection_movie_ids("Secret Franchise"))
        self.assertEqual({7001, 7002}, sec_ids)

    def test_unresolved_exclusion_raises_422_instead_of_silently_continuing(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            lang="English",
            web=False,
            filters=main.Filters(exclude_collections=["Nonexistent Mystery Saga"]),
        )
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(rec, "embed_query", return_value=np.ones(4, dtype=np.float32) * 0.5):
            with self.assertRaises(main.HTTPException) as ctx:
                main.recommend(body)
        self.assertEqual(422, ctx.exception.status_code)
        self.assertEqual("UNRESOLVED_EXCLUSIONS", ctx.exception.detail["code"])
        self.assertEqual(["Nonexistent Mystery Saga"], ctx.exception.detail["unresolved_collections"])

        # Ambiguous typo on local person exclusion also requests clarification instead of silently continuing
        body_typo = main.RecommendIn(
            mode="mood",
            text="drama",
            lang="Turkish",
            web=False,
            filters=main.Filters(exclude_people=["Kristen Stwart"]),
        )
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="drama"
        ), patch.object(rec, "embed_query", return_value=np.ones(4, dtype=np.float32) * 0.5):
            with self.assertRaises(main.HTTPException) as ctx2:
                main.recommend(body_typo)
        self.assertEqual(422, ctx2.exception.status_code)
        self.assertEqual("UNRESOLVED_EXCLUSIONS", ctx2.exception.detail["code"])
        self.assertEqual("Kristen Stewart", ctx2.exception.detail["suggestions"]["Kristen Stwart"])

    def test_tmdb_never_recommends_movies_outside_local_dataset(self):
        tmdb_movies = [
            {
                "id": 55787,  # present in local index
                "title": "Water for Elephants",
                "release_date": "2011-04-22",
                "genre_ids": [18],
                "overview": "A local dataset film returned by TMDB discover.",
                "vote_average": 7.0,
            },
            {
                "id": 888888,  # NOT in local index
                "title": "External Only Film",
                "release_date": "2024-01-01",
                "genre_ids": [18],
                "overview": "An external movie outside the local CSV dataset.",
                "vote_average": 8.5,
            },
        ]
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"drama": 18}, {18: "Drama"})
        ), patch.object(
            rec, "tmdb_get", return_value={"results": tmdb_movies, "total_pages": 1}
        ):
            pool, note = rec.web_pool({"genres": ["Drama"]}, set())
        self.assertEqual("ok", note)
        self.assertEqual(["movie-55787"], [m["id"] for m in pool])

    def test_final_validation_blocks_sneaked_excluded_person_or_series(self):
        body = main.RecommendIn(
            mode="mood",
            text="drama",
            lang="English",
            count=2,
            web=False,
            filters=main.Filters(
                person="Robert Pattinson",
                exclude_people=["Zendaya"],
                exclude_collections=["twilight"],
            ),
        )
        sneaky_cands = [
            {**rec.index().metas[0], "overview": "Sneaky Twilight film.", "score": 0.99},
            {**rec.index().metas[4], "overview": "Sneaky Zendaya film.", "score": 0.98},
            {**rec.index().metas[5], "overview": "Valid local film.", "score": 0.90},
        ]
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="drama"
        ), patch.object(rec, "embed_query", return_value=np.ones(4, dtype=np.float32) * 0.5), patch.object(
            rec, "gather", return_value=(sneaky_cands, [], False, "off")
        ), patch.object(
            rec, "choose", return_value=("", sneaky_cands)
        ):
            res = main.recommend(body)
        self.assertEqual(["Water for Elephants"], [p["title"] for p in res["picks"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
