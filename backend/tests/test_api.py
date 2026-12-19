
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import db


class TestFilmAPI(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.test_db = (
            Path(self.temp_dir.name) / "test_api.db"
        )

        self.db_patch = patch.object(
            db, "DB_PATH", self.test_db
        )

        self.db_patch.start()

        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self.db_patch.stop)

        from main import app

        db.init()

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_web_candidates_are_allowed_only_for_explicit_movie_requests(self):
        from main import _candidate_source_allowed

        web_pick = {"source": "web"}
        self.assertTrue(
            _candidate_source_allowed(web_pick, {"movie_query": "spiderman"}, True)
        )
        self.assertFalse(_candidate_source_allowed(web_pick, {}, True))

    def test_easter_egg_match_endpoint_returns_localized_hidden_door_message(self):
        response = self.client.post(
            "/api/easter-egg/match",
            json={"text": "101", "lang": "Turkish"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["matched"])
        self.assertEqual("101-double-feature", body["id"])
        self.assertIn("benekli", body["message"])

    def test_easter_egg_match_endpoint_leaves_normal_text_unmatched(self):
        response = self.client.post(
            "/api/easter-egg/match",
            json={"text": "bu akşam 007 gibi bir film", "lang": "Turkish"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual({"matched": False}, response.json())

    def test_easter_egg_recommendations_keep_panel_and_watched_exclusions(self):
        from unittest.mock import patch

        with patch("main.easter_eggs.recommendations", return_value={"picks": []}) as lookup, patch(
            "main.db.excluded_ids", return_value={"movie-7"}
        ):
            response = self.client.post(
                "/api/easter-egg/recommend",
                json={
                    "egg_id": "the-matrix",
                    "filters": {"exclude_genres": ["Horror"]},
                    "exclude_ids": ["movie-8"],
                    "count": 3,
                    "lang": "English",
                },
            )

        self.assertEqual(response.status_code, 200)
        lookup.assert_called_once_with(
            "the-matrix",
            {"exclude_genres": ["Horror"]},
            {"movie-7", "movie-8"},
            3,
            "English",
        )

    def test_now_showing_is_fixed_to_turkey_and_applies_selected_filters(self):
        from unittest.mock import patch

        movie = {
            "id": 123,
            "title": "Örnek Film",
            "release_date": "2026-12-01",
            "vote_average": 7.5,
            "genre_ids": [35],
            "overview": "Türkçe özet.",
            "poster_path": "/poster.jpg",
        }
        with patch("main.rec.web_status", return_value="ok"), patch(
            "main.rec.tmdb_get", return_value={"results": [movie]}
        ) as tmdb_get:
            response = self.client.get(
                "/api/now-showing",
                params=[
                    ("genres", "Comedy"),
                    ("genres", "Drama"),
                    ("exclude_genres", "Horror"),
                    ("countries", "JP"),
                    ("watch_providers", "8"),
                    ("min_rating", "7"),
                    ("max_runtime", "120"),
                    ("max_cert", "PG-13"),
                    ("lang", "Turkish"),
                ],
            )
            response_all = self.client.get(
                "/api/now-showing",
                params=[
                    ("region", "US"),
                    ("genres", "Comedy"),
                    ("genres", "Drama"),
                    ("genres_all", "true"),
                    ("lang", "Turkish"),
                ],
            )
            response_en = self.client.get(
                "/api/now-showing",
                params={"lang": "English"},
            )

        self.assertEqual(response.status_code, 200)
        args, kwargs = tmdb_get.call_args_list[0]
        self.assertEqual(args, ("/discover/movie",))
        self.assertEqual(kwargs["region"], "TR")
        self.assertEqual(kwargs["with_genres"], "35|18")
        self.assertEqual(kwargs["without_genres"], "27")
        self.assertEqual(kwargs["with_release_type"], "2|3")
        self.assertEqual(kwargs["language"], "tr-TR")
        self.assertEqual(kwargs["with_origin_country"], "JP")
        self.assertEqual(kwargs["watch_region"], "TR")
        self.assertEqual(kwargs["with_watch_providers"], "8")
        self.assertEqual(kwargs["vote_average.gte"], 7)
        self.assertEqual(kwargs["with_runtime.lte"], 120)
        self.assertEqual(kwargs["certification.lte"], "PG-13")
        self.assertEqual(kwargs["certification_country"], "US")
        self.assertEqual(response.json()["picks"][0]["countries"], ["Türkiye"])
        self.assertEqual(response.json()["picks"][0]["synopsis"], "Türkçe özet.")
        self.assertEqual(response_all.status_code, 200)
        self.assertEqual(tmdb_get.call_args_list[1].kwargs["region"], "TR")
        self.assertEqual(tmdb_get.call_args_list[1].kwargs["with_genres"], "35,18")
        self.assertEqual(response_en.status_code, 200)
        self.assertEqual(tmdb_get.call_args_list[2].kwargs["language"], "en-US")
        self.assertEqual(response_en.json()["picks"][0]["why"], "Currently in cinemas in Turkey.")

    def test_now_showing_skips_tmdb_when_era_cannot_intersect_release_window(self):
        from unittest.mock import patch

        with patch("main.rec.web_status", return_value="ok"), patch(
            "main.rec.tmdb_get"
        ) as tmdb_get:
            response = self.client.get("/api/now-showing", params={"max_year": "2020"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"picks": []})
        tmdb_get.assert_not_called()

    def test_auto_generated_chat_title_updates_until_manually_renamed(self):
        db.save_chat("title-test", "Old first-message title", {"items": []})
        db.save_chat("title-test", "Kısa Türkçe başlık", {"items": []})
        self.assertEqual(db.get_chat("title-test")["title"], "Kısa Türkçe başlık")

        db.rename_chat("title-test", "Elle verilen başlık")
        db.save_chat("title-test", "Yeni model başlığı", {"items": []})
        self.assertEqual(db.get_chat("title-test")["title"], "Elle verilen başlık")

    def test_chat_title_is_generated_in_turkish(self):
        from unittest.mock import patch

        with patch("main.rec.pick_model", return_value="test-model"), patch(
            "main.ollama.chat",
            return_value={"message": {"content": "Tom Holland filmleri"}},
        ):
            response = self.client.post(
                "/api/chat-title",
                json={"text": "Recommend a movie starring Tom Holland"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"title": "Tom Holland filmleri"})

    def feedback(self, title_id, title, action):
        return self.client.post(
            "/api/feedback",
            json={
                "title_id": title_id,
                "title": title,
                "action": action
            }
        )

    def test_no_watched_movies(self):
        response = self.client.post(
            "/api/recommend",
            json={
                "mode": "watched",
                "count": 3,
                "lang": "English",
                "web": False
            }
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["detail"],
            "NO_WATCHED"
        )

    def test_add_watchlist(self):
        response = self.feedback(
            "tt001", "Inception", "watchlist"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(db.items("watchlist")), 1)

    def test_remove_watchlist(self):
        self.feedback(
            "tt001", "Inception", "watchlist"
        )

        response = self.feedback(
            "tt001", "Inception", "unwatchlist"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(db.items("watchlist"), [])

    def test_add_watched(self):
        response = self.feedback(
            "tt002", "Interstellar", "watched"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(db.items("watched")), 1)

    def test_remove_watched(self):
        self.feedback(
            "tt002", "Interstellar", "watched"
        )

        response = self.feedback(
            "tt002", "Interstellar", "unwatched"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(db.items("watched"), [])

    def test_watchlist_to_watched(self):
        self.feedback(
            "tt001", "Inception", "watchlist"
        )

        response = self.feedback(
            "tt001", "Inception", "watched"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(db.items("watchlist"), [])
        self.assertEqual(len(db.items("watched")), 1)

    def test_dislike(self):
        response = self.feedback(
            "tt003", "Film A", "dislike"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("tt003", db.excluded_ids())

    def test_swap(self):
        response = self.feedback(
            "tt004", "Film B", "swap"
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("tt004", db.excluded_ids())

    def test_duplicate_watchlist(self):
        self.feedback(
            "tt001", "Inception", "watchlist"
        )

        response = self.feedback(
            "tt001", "Inception", "watchlist"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(db.items("watchlist")), 1)

    def test_one_watched_movie(self):
        response = self.feedback(
            "tt001", "Inception", "watched"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(db.items("watched")), 1)

    def test_ten_watched_movies(self):
        for i in range(10):
            response = self.feedback(
                f"tt{i:03d}",
                f"Film {i}",
                "watched"
            )

            self.assertEqual(response.status_code, 200)

        self.assertEqual(len(db.items("watched")), 10)

    def test_empty_watchlist_endpoint(self):
        response = self.client.get("/api/watchlist")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_empty_watched_endpoint(self):
        response = self.client.get("/api/watched")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_missing_feedback_fields(self):
        response = self.client.post(
            "/api/feedback",
            json={}
        )

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
