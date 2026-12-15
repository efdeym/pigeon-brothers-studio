import unittest
from unittest.mock import patch

import chat


class TestPersonPreference(unittest.TestCase):

    def setUp(self):
        self.state = chat.new_state("normal")
        self.state["slot"] = "person"
        self.genres = ["Comedy", "Drama", "Romance"]

    def apply_text(self, text, people=None):
        with patch.object(
            chat.rec,
            "people_search",
            return_value=people or []
        ):
            return chat.absorb(
                self.state,
                text,
                "",
                self.genres,
                refine=False
            )

    def test_valid_actor(self):
        self.apply_text(
            "Leonardo DiCaprio",
            ["Leonardo DiCaprio"]
        )
        self.assertEqual(
            self.state["filters"]["person"],
            "Leonardo DiCaprio"
        )

    def test_valid_director(self):
        self.apply_text(
            "Christopher Nolan",
            ["Christopher Nolan"]
        )
        self.assertEqual(
            self.state["filters"]["person"],
            "Christopher Nolan"
        )

    def test_turkish_no_preference(self):
        found = self.apply_text(
            "Belirli bir oyuncu veya yönetmen tercihim yok."
        )
        self.assertTrue(found)
        self.assertNotIn("person", self.state["filters"])

    def test_original_bug(self):
        found = self.apply_text(
            "Belirli bir oyuncu veya yönetmen tercihim yok. "
            "Bundan sonra Türkçe devam edelim."
        )
        self.assertTrue(found)
        self.assertNotIn("person", self.state["filters"])

    def test_turkish_indifferent(self):
        found = self.apply_text("Oyuncu fark etmez.")
        self.assertTrue(found)
        self.assertNotIn("person", self.state["filters"])

    def test_english_no_preference(self):
        found = self.apply_text("No preference.")
        self.assertTrue(found)
        self.assertNotIn("person", self.state["filters"])

    def test_language_change(self):
        self.apply_text("Bundan sonra Türkçe devam edelim.")
        self.assertNotIn("person", self.state["filters"])

    def test_invalid_person(self):
        self.apply_text("This is not a person name.")
        self.assertNotIn("person", self.state["filters"])

    def test_remove_previous_person(self):
        self.state["filters"]["person"] = "Tom Hanks"

        self.apply_text("Oyuncu tercihim yok.")

        self.assertNotIn("person", self.state["filters"])

    def test_preserve_other_filters(self):
        self.state["filters"] = {
            "genres": ["Comedy"],
            "country": "US",
            "max_runtime": 99,
            "min_rating": 7
        }

        previous = dict(self.state["filters"])

        self.apply_text("No preference.")

        self.assertEqual(self.state["filters"], previous)

    def test_unique_partial_name(self):
        self.apply_text(
            "DiCaprio",
            ["Leonardo DiCaprio"]
        )
        self.assertEqual(
            self.state["filters"]["person"],
            "Leonardo DiCaprio"
        )

    def test_ambiguous_name(self):
        self.apply_text(
            "Tom",
            ["Tom Hanks", "Tom Cruise"]
        )
        self.assertNotIn("person", self.state["filters"])


if __name__ == "__main__":
    unittest.main()