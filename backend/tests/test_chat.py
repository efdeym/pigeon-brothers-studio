
import unittest
from unittest.mock import patch

import chat
import recommender as rec


# ==========================================
# FIX-01: Country Preference Tests
# ==========================================

class TestCountryPreferences(unittest.TestCase):

    def test_turkish_country(self):
        result = chat.parse_text(
            "Only Turkish movies, please.", []
        )
        self.assertEqual(result["filters"]["country"], "TR")

    def test_american_country(self):
        result = chat.parse_text(
            "I want American movies.", []
        )
        self.assertEqual(result["filters"]["country"], "US")

    def test_country_replacement_english(self):
        result = chat.parse_text(
            "Now I prefer American movies instead of Turkish movies.",
            []
        )
        self.assertEqual(result["filters"]["country"], "US")

    def test_country_replacement_turkish(self):
        result = chat.parse_text(
            "Türk filmleri yerine Amerikan filmleri istiyorum.",
            []
        )
        self.assertEqual(result["filters"]["country"], "US")

    def test_country_state_update(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "Only Turkish movies, please.",
            "", [], True
        )

        self.assertEqual(state["filters"]["country"], "TR")

        chat.absorb(
            state,
            "Now I prefer American movies instead of Turkish movies.",
            "", [], True
        )

        self.assertEqual(state["filters"]["country"], "US")

    def test_country_change_preserves_genre(self):
        state = chat.new_state("normal")
        genres = ["Comedy", "Romance", "Drama"]

        chat.absorb(
            state,
            "I want a comedy movie from Turkey.",
            "", genres, True
        )

        chat.absorb(
            state,
            "Now I prefer American movies instead of Turkish movies.",
            "", genres, True
        )

        self.assertEqual(state["filters"]["country"], "US")
        self.assertIn("Comedy", state["filters"]["genres"])


class TestInitialQuestion(unittest.TestCase):
    def test_empty_start_returns_mood_question(self):
        with patch.object(rec, "facets", return_value={"genres": ["Comedy"]}):
            result = chat.run("start", "", "", {}, "English", {}, "normal")

        self.assertEqual("mood", result["state"]["slot"])
        self.assertEqual("What mood are you in tonight?", result["reply"])

    def test_rule_complete_mood_message_skips_structured_llm_parse(self):
        with patch.object(rec, "pick_model") as pick_model, patch.object(
            chat.filter_parser, "extract"
        ) as extract:
            result = chat.parse_user_message(
                "I am in a funny mood and want comedy",
                ["Comedy"],
                chat.new_state("normal"),
                strict=True,
            )

        pick_model.assert_not_called()
        extract.assert_not_called()
        self.assertEqual(["Comedy"], result["filters"]["genres"])
        self.assertTrue(result["moods"])

    def test_initial_message_with_mood_skips_mood_question(self):
        text = "I am in a funny mood and want comedy"
        parsed = chat.parse_text(text, ["Comedy"])
        parsed["language"] = "English"
        parsed["structured"] = {}
        with patch.object(rec, "facets", return_value={"genres": ["Comedy"]}), patch.object(
            chat, "parse_user_message", return_value=parsed
        ):
            result = chat.run(
                "start", text, "", {}, "English", {}, "normal",
                strict_structured=True,
            )

        self.assertEqual("age", result["state"]["slot"])
        self.assertTrue(result["reply"].endswith("What age rating is OK?"))
        self.assertIn("laugh", result["state"]["moods"][0])


# ==========================================
# FIX-02: Year Preference Tests
# ==========================================

class TestYearPreferences(unittest.TestCase):

    def test_before_year(self):
        result = chat.parse_text(
            "Only movies released before 2000.", []
        )
        self.assertEqual(result["filters"]["max_year"], 1999)

    def test_after_year(self):
        result = chat.parse_text(
            "Movies released after 2010 instead.", []
        )
        self.assertEqual(result["filters"]["min_year"], 2011)

    def test_from_year_inclusive(self):
        result = chat.parse_text(
            "Movies from 2010.", []
        )
        self.assertEqual(result["filters"]["min_year"], 2010)

    def test_until_year_inclusive(self):
        result = chat.parse_text(
            "Movies released until 2000.", []
        )
        self.assertEqual(result["filters"]["max_year"], 2000)

    def test_remove_conflicting_max_year(self):
        result = chat.merge(
            {"max_year": 1999},
            {"min_year": 2011}
        )
        self.assertEqual(result, {"min_year": 2011})

    def test_remove_conflicting_min_year(self):
        result = chat.merge(
            {"min_year": 2011},
            {"max_year": 1999}
        )
        self.assertEqual(result, {"max_year": 1999})

    def test_preserve_valid_year_range(self):
        result = chat.merge(
            {"min_year": 1990},
            {"max_year": 2010}
        )
        self.assertEqual(
            result,
            {"min_year": 1990, "max_year": 2010}
        )

    def test_year_change_preserves_other_filters(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "I want American comedy movies released before 2000.",
            "", ["Comedy"], True
        )

        self.assertEqual(state["filters"]["max_year"], 1999)

        chat.absorb(
            state,
            "Movies released after 2010 instead.",
            "", ["Comedy"], True
        )

        self.assertEqual(state["filters"]["min_year"], 2011)
        self.assertNotIn("max_year", state["filters"])
        self.assertEqual(state["filters"]["country"], "US")
        self.assertIn("Comedy", state["filters"]["genres"])


# ==========================================
# FIX-03: Minimum Rating Tests
# ==========================================

class TestRatingPreferences(unittest.TestCase):

    def test_rating_above_six(self):
        result = chat.parse_text(
            "I prefer movies with a rating above 6.", []
        )
        self.assertAlmostEqual(
            result["filters"]["min_rating"], 6.000001
        )
        self.assertGreater(
            result["filters"]["min_rating"], 6
        )

    def test_rating_at_least_seven(self):
        result = chat.parse_text(
            "Rating at least 7.", []
        )
        self.assertEqual(result["filters"]["min_rating"], 7.0)

    def test_decimal_rating(self):
        result = chat.parse_text(
            "Rating above 7.5.", []
        )
        self.assertAlmostEqual(
            result["filters"]["min_rating"], 7.500001
        )

    def test_turkish_inclusive_rating(self):
        result = chat.parse_text(
            "Puanı 8 ve üzeri olsun.", []
        )
        self.assertEqual(result["filters"]["min_rating"], 8.0)

    def test_turkish_strict_rating(self):
        result = chat.parse_text(
            "Puanı 6 dan yüksek olsun.", []
        )
        self.assertAlmostEqual(
            result["filters"]["min_rating"], 6.000001
        )

    def test_invalid_rating(self):
        result = chat.parse_text(
            "Rating above 11.", []
        )
        self.assertNotIn("min_rating", result["filters"])

    def test_rating_is_hard_filter(self):
        self.assertIn("min_rating", rec.HARD)

    def test_rating_is_not_soft_filter(self):
        self.assertNotIn("min_rating", rec.SOFT)

    def test_rating_state_update(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "Rating above 6.",
            "", [], True
        )

        self.assertAlmostEqual(
            state["filters"]["min_rating"], 6.000001
        )

        chat.absorb(
            state,
            "Rating at least 7.",
            "", [], True
        )

        self.assertEqual(
            state["filters"]["min_rating"], 7.0
        )

    def test_rating_preserves_other_filters(self):
        state = chat.new_state("normal")

        chat.absorb(
            state,
            "I want American comedy movies released after 2010.",
            "", ["Comedy"], True
        )

        chat.absorb(
            state,
            "Rating above 6.",
            "", ["Comedy"], True
        )

        chat.absorb(
            state,
            "Rating at least 7.",
            "", ["Comedy"], True
        )

        self.assertEqual(state["filters"]["country"], "US")
        self.assertEqual(state["filters"]["min_year"], 2011)
        self.assertIn("Comedy", state["filters"]["genres"])
        self.assertEqual(state["filters"]["min_rating"], 7.0)

    def test_rating_acknowledgement_english(self):
        result = chat.describe(
            {"min_rating": 6.000001},
            {},
            False
        )
        self.assertIn("rating above 6", result)

    def test_rating_acknowledgement_turkish(self):
        result = chat.describe(
            {"min_rating": 7.0},
            {},
            True
        )
        self.assertIn("puanı en az 7", result)


# ==========================================
# Run Tests
# ==========================================

if __name__ == "__main__":
    unittest.main()
