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
            "search_person",
            return_value=people or []
        ), patch.object(
            chat.rec,
            "people_in_text",
            return_value=[],
        ), patch.object(
            chat.rec,
            "person_role",
            return_value="cast",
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

    def test_actor_in_first_message_becomes_a_cast_filter(self):
        for phrase in ("Cem Yılmaz'ın filmleri", "Cem Yılmaz oynadığı filmleri seviyorum"):
            with self.subTest(phrase=phrase):
                state = chat.new_state("normal")
                with patch.object(chat.rec, "search_person", return_value=["Cem Yılmaz"]):
                    chat.absorb(state, phrase, "", self.genres, refine=False)

                self.assertEqual("Cem Yılmaz", state["filters"]["person"])
                self.assertEqual("cast", state["filters"]["person_role"])

    def test_explicit_actor_request_searches_tmdb_query_and_holds_recommendation(self):
        state = chat.new_state("normal")
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "search_person", return_value=[]
        ) as search_person:
            result = chat.run(
                "start",
                "Romantik komedi, yılbaşı temalı, ABD, asdfgh qwerty oynadığı filmler",
                "",
                state,
                "Turkish",
                {},
                "normal",
            )

        search_person.assert_called_once_with("asdfgh qwerty", 8)
        self.assertFalse(result["ready"])
        self.assertIn("asdfgh qwerty", result["reply"])
        self.assertEqual(["Comedy", "Romance"], result["filters"]["genres"])
        self.assertEqual("US", result["filters"]["country"])
        self.assertEqual(["yilbasi"], result["filters"]["required_themes"])
        self.assertNotIn("person", result["filters"])

    def test_close_actor_name_requires_confirmation_before_filtering(self):
        state = chat.new_state("normal")
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "search_person", return_value=["Emma Watson"]
        ):
            prompt = chat.run(
                "start", "emma watsn filmleri", "", state, "Turkish", {}, "normal"
            )
            accepted = chat.run(
                "answer", "", "person:confirm", prompt["state"], "Turkish", {}, "normal"
            )

        self.assertFalse(prompt["ready"])
        self.assertIn("Emma Watson mı demek istedin?", prompt["reply"])
        self.assertEqual("Emma Watson", accepted["filters"]["person"])
        self.assertEqual("cast", accepted["filters"]["person_role"])

    def test_explicit_director_request_keeps_director_role(self):
        state = chat.new_state("normal")
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "search_person", return_value=["Christopher Nolan"]
        ):
            result = chat.run(
                "refine",
                "Christopher Nolan'ın yönettiği filmler",
                "",
                state,
                "Turkish",
                {},
                "normal",
            )

        self.assertTrue(result["ready"])
        self.assertEqual("Christopher Nolan", result["filters"]["person"])
        self.assertEqual("director", result["filters"]["person_role"])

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
        self.assertNotIn("person_role", self.state["filters"])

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