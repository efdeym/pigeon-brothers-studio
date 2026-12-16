
import unittest
import tempfile
import sqlite3
from pathlib import Path
from unittest.mock import patch
from contextlib import closing

import db


class TestFilmDatabase(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.test_db = (
            Path(self.temp_dir.name) / "test_studio.db"
        )

        self.db_patch = patch.object(
            db, "DB_PATH", self.test_db
        )

        self.db_patch.start()

        self.addCleanup(self.temp_dir.cleanup)
        self.addCleanup(self.db_patch.stop)

        db.init()

    def test_database_creation(self):
        self.assertTrue(self.test_db.exists())

    def test_empty_watchlist(self):
        self.assertEqual(db.items("watchlist"), [])

    def test_empty_watched(self):
        self.assertEqual(db.items("watched"), [])

    def test_add_watchlist(self):
        db.add("tt001", "Inception", "watchlist")

        items = db.items("watchlist")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "tt001")
        self.assertEqual(items[0]["title"], "Inception")

    def test_remove_watchlist(self):
        db.add("tt001", "Inception", "watchlist")
        db.remove("tt001", "watchlist")

        self.assertEqual(db.items("watchlist"), [])

    def test_add_watched(self):
        db.add("tt002", "Interstellar", "watched")

        items = db.items("watched")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Interstellar")

    def test_remove_watched(self):
        db.add("tt002", "Interstellar", "watched")
        db.remove("tt002", "watched")

        self.assertEqual(db.items("watched"), [])

    def test_duplicate_watchlist(self):
        db.add("tt001", "Inception", "watchlist")
        db.add("tt001", "Inception", "watchlist")

        self.assertEqual(len(db.items("watchlist")), 1)

    def test_duplicate_watched(self):
        db.add("tt002", "Interstellar", "watched")
        db.add("tt002", "Interstellar", "watched")

        self.assertEqual(len(db.items("watched")), 1)

    def test_dislike(self):
        db.add("tt003", "Film A", "dislike")

        self.assertEqual(len(db.items("dislike")), 1)
        self.assertIn("tt003", db.excluded_ids())

    def test_swap(self):
        db.add("tt004", "Film B", "swap")

        self.assertEqual(len(db.items("swap")), 1)
        self.assertIn("tt004", db.excluded_ids())

    def test_excluded_films(self):
        db.add("tt001", "Film A", "watched")
        db.add("tt002", "Film B", "dislike")
        db.add("tt003", "Film C", "swap")
        db.add("tt004", "Film D", "watchlist")

        self.assertEqual(
            db.excluded_ids(),
            {"tt001", "tt002", "tt003"}
        )

    def test_removed_watched_exclusion(self):
        db.add("tt001", "Inception", "watched")
        db.remove("tt001", "watched")

        self.assertNotIn("tt001", db.excluded_ids())

    def test_watchlist_not_excluded(self):
        db.add("tt001", "Inception", "watchlist")

        self.assertNotIn("tt001", db.excluded_ids())

    def test_remove_nonexistent_film(self):
        db.remove("nonexistent", "watchlist")

        self.assertEqual(db.items("watchlist"), [])

    def test_payload_storage(self):
        payload = {
            "year": 2010,
            "rating": 8.8
        }

        db.add(
            "tt001",
            "Inception",
            "watchlist",
            payload
        )

        items = db.items("watchlist")

        self.assertEqual(items[0]["payload"], payload)

    def test_data_persistence(self):
        db.add("tt001", "Inception", "watchlist")
        db.add("tt002", "Interstellar", "watched")

        # Reinitialize the database
        db.init()

        # Open and properly close the database connection
        with closing(sqlite3.connect(self.test_db)) as conn:
            rows = conn.execute(
                "SELECT title_id, action FROM interactions"
            ).fetchall()

        self.assertIn(("tt001", "watchlist"), rows)
        self.assertIn(("tt002", "watched"), rows)

        self.assertEqual(len(db.items("watchlist")), 1)
        self.assertEqual(len(db.items("watched")), 1)

    def test_ten_watched_films(self):
        for i in range(10):
            db.add(
                f"tt{i:03d}",
                f"Film {i}",
                "watched"
            )

        self.assertEqual(len(db.items("watched")), 10)
        self.assertEqual(len(db.excluded_ids()), 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
