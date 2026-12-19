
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
