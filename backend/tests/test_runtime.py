
import unittest
from unittest.mock import patch

import chat
import recommender as rec
import vibes


class TestRuntimeParsing(unittest.TestCase):

    def test_under_100_minutes(self):
        result = chat.parse_text("Under 100 minutes.", [])
        self.assertEqual(result["filters"]["max_runtime"], 99)

    def test_less_than_90_minutes(self):
        result = chat.parse_text("Less than 90 minutes.", [])
        self.assertEqual(result["filters"]["max_runtime"], 89)

    def test_at_most_100_minutes(self):
        result = chat.parse_text("At most 100 minutes.", [])
        self.assertEqual(result["filters"]["max_runtime"], 100)

    def test_maximum_120_minutes(self):
        result = chat.parse_text("Maximum 120 minutes.", [])
        self.assertEqual(result["filters"]["max_runtime"], 120)

    def test_under_two_hours(self):
        result = chat.parse_text("Under 2 hours.", [])
        self.assertEqual(result["filters"]["max_runtime"], 119)

    def test_turkish_strict_runtime(self):
        result = chat.parse_text("100 dakikadan kısa.", [])
        self.assertEqual(result["filters"]["max_runtime"], 99)

    def test_turkish_inclusive_runtime(self):
        result = chat.parse_text("En fazla 100 dakika.", [])
        self.assertEqual(result["filters"]["max_runtime"], 100)

    def test_turkish_decimal_hours(self):
        result = chat.parse_text("1.5 saatten kısa.", [])
        self.assertEqual(result["filters"]["max_runtime"], 89)

    def test_short_movie(self):
        result = chat.parse_text("I want a short movie.", [])
        self.assertEqual(result["filters"]["max_runtime"], 100)

    def test_runtime_state_update(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "Under 100 minutes.",
            "", [], True
        )

        self.assertEqual(state["filters"]["max_runtime"], 99)

        chat.absorb(
            state,
            "Less than 90 minutes.",
            "", [], True
        )

        self.assertEqual(state["filters"]["max_runtime"], 89)

    def test_runtime_preserves_other_filters(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "I want American comedy movies released after 2010.",
            "", ["Comedy"], True
        )

        chat.absorb(
            state,
            "Rating at least 7.",
            "", ["Comedy"], True
        )

        chat.absorb(
            state,
            "Under 100 minutes.",
            "", ["Comedy"], True
        )

        self.assertEqual(state["filters"]["country"], "US")
        self.assertEqual(state["filters"]["min_year"], 2011)
        self.assertEqual(state["filters"]["min_rating"], 7.0)
        self.assertIn("Comedy", state["filters"]["genres"])
        self.assertEqual(state["filters"]["max_runtime"], 99)


class TestRuntimeFiltering(unittest.TestCase):

    def setUp(self):
        self.filters = {"max_runtime": 99}

    def test_below_limit(self):
        self.assertTrue(
            rec.passes({"runtime": 85}, self.filters)
        )

    def test_exact_limit(self):
        self.assertTrue(
            rec.passes({"runtime": 99}, self.filters)
        )

    def test_above_limit(self):
        self.assertFalse(
            rec.passes({"runtime": 100}, self.filters)
        )

    def test_unknown_runtime(self):
        self.assertFalse(
            rec.passes({"runtime": 0}, self.filters)
        )

    def test_missing_runtime(self):
        self.assertFalse(
            rec.passes({}, self.filters)
        )

    def test_web_valid_runtime(self):
        self.assertTrue(
            rec.passes(
                {"runtime": 99, "source": "web"},
                self.filters
            )
        )

    def test_web_invalid_runtime(self):
        self.assertFalse(
            rec.passes(
                {"runtime": 100, "source": "web"},
                self.filters
            )
        )

    def test_web_unknown_runtime(self):
        self.assertFalse(
            rec.passes(
                {"runtime": 0, "source": "web"},
                self.filters
            )
        )

    def test_web_missing_runtime(self):
        self.assertFalse(
            rec.passes(
                {"source": "web"},
                self.filters
            )
        )

    def test_no_runtime_limit(self):
        self.assertTrue(
            rec.passes({"source": "web"}, {})
        )

    def test_runtime_is_hard_filter(self):
        self.assertIn("max_runtime", rec.HARD)

    def test_runtime_is_not_soft_filter(self):
        self.assertNotIn("max_runtime", rec.SOFT)

    @patch.object(rec, "search", return_value=[])
    def test_runtime_is_never_relaxed(self, mock_search):
        candidates, dropped, _, _ = rec.gather(
            None,
            self.filters,
            set(),
            set(),
            3,
            False
        )

        self.assertEqual(candidates, [])
        self.assertEqual(dropped, [])
        self.assertEqual(mock_search.call_count, 1)


class TestQuizRuntime(unittest.TestCase):

    def test_short_quiz_runtime(self):
        _, filters, _ = vibes.from_test({"time": "short"})
        self.assertEqual(filters["max_runtime"], 99)

    def test_medium_quiz_runtime(self):
        _, filters, _ = vibes.from_test({"time": "medium"})
        self.assertEqual(filters["max_runtime"], 130)

    def test_long_quiz_runtime(self):
        _, filters, _ = vibes.from_test({"time": "long"})
        self.assertEqual(filters, {})


if __name__ == "__main__":
    unittest.main()
