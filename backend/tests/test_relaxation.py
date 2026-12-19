
import unittest
from unittest.mock import patch
import recommender as rec


class TestFilterRelaxation(unittest.TestCase):

    def setUp(self):
        self.filters = {
            "genres": ["Comedy"],
            "min_year": 2011,
            "max_year": 2020,
            "max_runtime": 99,
            "min_rating": 7.0
        }

    def test_locked_filters_no_results(self):
        with patch.object(rec, "search", return_value=[]) as search:
            candidates, dropped, _, _ = rec.gather(
                None, self.filters, set(self.filters),
                set(), 3, False
            )

            self.assertEqual(candidates, [])
            self.assertEqual(dropped, [])
            self.assertEqual(search.call_count, 1)

    def test_locked_filters_partial_results(self):
        film = {
            "id": "test-1",
            "source": "local",
            "score": 0.9
        }

        with patch.object(rec, "search", return_value=[film]) as search:
            candidates, dropped, _, _ = rec.gather(
                None, self.filters, set(self.filters),
                set(), 3, False
            )

            self.assertEqual(len(candidates), 1)
            self.assertEqual(dropped, [])
            self.assertEqual(search.call_count, 1)

    def test_preference_filters_are_not_automatically_relaxed(self):
        filters = {
            "genres": ["Comedy"],
            "min_year": 2011
        }

        with patch.object(rec, "search", return_value=[]) as search:
            candidates, dropped, _, _ = rec.gather(
                None, filters, set(), set(), 3, False
            )

            self.assertEqual(candidates, [])
            self.assertEqual(dropped, [])
            self.assertEqual(search.call_count, 1)
            self.assertEqual(filters, search.call_args.args[1])

    def test_mixed_filters_are_not_automatically_relaxed(self):
        filters = {
            "genres": ["Comedy"],
            "min_year": 2011,
            "max_runtime": 99,
            "min_rating": 7.0
        }

        locked = {"min_year", "max_runtime", "min_rating"}

        with patch.object(rec, "search", return_value=[]) as search:
            candidates, dropped, _, _ = rec.gather(
                None, filters, locked, set(), 3, False
            )

            self.assertEqual(candidates, [])
            self.assertEqual(dropped, [])
            self.assertEqual(search.call_count, 1)
            self.assertEqual(filters, search.call_args.args[1])

    def test_enough_results_no_relaxation(self):
        films = [
            {
                "id": f"test-{i}",
                "source": "local",
                "score": 0.9
            }
            for i in range(3)
        ]

        with patch.object(rec, "search", return_value=films) as search:
            candidates, dropped, _, _ = rec.gather(
                None, self.filters, set(),
                set(), 3, False
            )

            self.assertEqual(len(candidates), 3)
            self.assertEqual(dropped, [])
            self.assertEqual(search.call_count, 1)

    def test_original_filters_not_modified(self):
        filters = {
            "genres": ["Comedy"],
            "min_year": 2011
        }

        original = filters.copy()

        with patch.object(rec, "search", return_value=[]):
            rec.gather(
                None, filters, set(), set(), 3, False
            )

        self.assertEqual(filters, original)


if __name__ == "__main__":
    unittest.main()
