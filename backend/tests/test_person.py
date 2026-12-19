import unittest
from unittest.mock import patch

import chat


class TestPersonPreference(unittest.TestCase):

    def setUp(self):
        self.state = chat.new_state("normal")
        self.state["slot"] = "person"
        self.genres = ["Comedy", "Drama", "Romance"]
        model = patch.object(chat.rec, "pick_model", return_value=None)
        model.start()
        self.addCleanup(model.stop)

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

    def test_turkish_having_phrase_resolves_actor_or_reports_no_match(self):
        phrase = "bana içinde hakan altunun olduğu bir film öner"
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "search_person", return_value=[]
        ), patch.object(chat.rec, "people_in_text", return_value=[]), patch.object(
            chat.rec, "pick_model", return_value=None
        ):
            result = chat.run("start", phrase, "", {}, "Turkish", {}, "normal")

        self.assertIn("Bu isimde bir oyuncu bulamadım", result["reply"])
        self.assertEqual("hakan altun", result["state"]["pending_person"]["query"])
        self.assertNotIn("persons", result["filters"])

    def test_bare_unknown_person_name_is_checked_instead_of_recommended(self):
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "search_person", return_value=[]
        ), patch.object(chat.rec, "people_in_text", return_value=[]), patch.object(
            chat.rec, "pick_model", return_value=None
        ):
            result = chat.run("start", "hakan altun", "", {}, "Turkish", {}, "normal")

        self.assertIn("Bu isimde bir oyuncu bulamadım", result["reply"])
        self.assertFalse(result["ready"])

    def test_actor_and_movie_series_are_combined_and_mood_is_deferred(self):
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "people_in_text", return_value=["Tom Holland"]
        ), patch.object(
            chat.rec, "search_person", return_value=["Tom Holland"]
        ), patch.object(
            chat.rec, "resolve_movie_request", return_value=(1, 2, 3)
        ) as resolve_title, patch.object(chat.rec, "pick_model", return_value=None):
            result = chat.run(
                "start", "tom holland spiderman filmi öner", "", {}, "Turkish", {}, "normal"
            )

        self.assertEqual("spiderman", resolve_title.call_args.args[0])
        self.assertEqual("Tom Holland", result["filters"]["person"])
        self.assertEqual([1, 2, 3], result["filters"]["include_movie_ids"])
        self.assertEqual("spiderman", result["filters"]["movie_query"])
        self.assertIn("Tom Holland", result["reply"])
        self.assertIn("film/seri: spiderman", result["reply"])
        self.assertEqual("mood", result["state"]["slot"])
        self.assertNotIn("mood", result["state"]["asked"])

    def test_initial_film_request_waits_for_mood_but_explicit_mood_advances(self):
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "pick_model", return_value=None
        ):
            request = chat.run("start", "bana film öner", "", {}, "Turkish", {}, "normal")
            self.assertEqual("mood", request["state"]["slot"])
            self.assertNotIn("mood", request["state"]["asked"])
            self.assertEqual("Bu akşam nasıl bir ruh halindesin?", request["reply"])
            skipped = chat.run(
                "answer", "Fark etmez", "", request["state"], "Turkish", {}, "normal"
            )
            explicit = chat.run("start", "bana romantik film öner", "", {}, "Turkish", {}, "normal")

        self.assertEqual("age", skipped["state"]["slot"])
        self.assertIn("mood", skipped["state"]["skipped"])
        self.assertEqual("age", explicit["state"]["slot"])
        self.assertIn("mood", explicit["state"]["asked"])

    def test_two_named_actors_are_resolved_separately_and_confirmed_together(self):
        state = chat.new_state("normal")
        people = ["Cem Yılmaz", "Yılmaz Erdoğan"]
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "people_in_text", return_value=people
        ), patch.object(
            chat.rec,
            "search_person",
            side_effect=lambda query, limit: [query],
        ) as search_person:
            result = chat.run(
                "start",
                "bana sadece türk film öner Cem Yılmaz ve Yılmaz Erdoğan oynasın",
                "",
                state,
                "Turkish",
                {},
                "normal",
            )

        self.assertEqual(
            [("Cem Yılmaz", 8), ("Yılmaz Erdoğan", 8)],
            [call.args for call in search_person.call_args_list],
        )
        self.assertEqual(2, search_person.call_count)
        self.assertEqual(["Cem Yılmaz", "Yılmaz Erdoğan"], result["filters"]["persons"])
        self.assertTrue(result["filters"]["persons_all"])
        self.assertEqual("TR", result["filters"]["country"])
        self.assertIn("ülke: Türkiye", result["reply"])
        self.assertIn("Cem Yılmaz ve Yılmaz Erdoğan", result["reply"])

    def test_structured_filters_preserve_multiple_actors_directors_and_country(self):
        payload = {
            "actors": ["Cem Yılmaz", "Yılmaz Erdoğan"],
            "exclude_actors": [],
            "directors": ["Christopher Nolan"],
            "include_genres": ["Comedy"],
            "exclude_genres": [],
            "exclude_titles": [],
            "countries": ["TR"],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": [],
            "language": "Turkish",
        }
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "pick_model", return_value="test-model"
        ), patch.object(
            chat.filter_parser, "extract", return_value=payload
        ), patch.object(
            chat.rec, "search_person", side_effect=lambda query, limit: [query]
        ) as search_person:
            result = chat.run(
                "start",
                "bana sadece türk film öner komedi olsun Cem Yılmaz ve Yılmaz Erdoğan oynasın "
                "Christopher Nolan yönetsin",
                "",
                {},
                "Turkish",
                {},
                "normal",
            )

        self.assertEqual(3, search_person.call_count)
        self.assertEqual(["Cem Yılmaz", "Yılmaz Erdoğan"], result["filters"]["persons"])
        self.assertEqual(["Christopher Nolan"], result["filters"]["directors"])
        self.assertEqual("TR", result["filters"]["country"])
        self.assertEqual(["Comedy"], result["filters"]["genres"])

    def test_structured_or_actor_request_preserves_any_match_semantics(self):
        payload = {
            "actors": ["Cem Yılmaz", "Yılmaz Erdoğan"],
            "exclude_actors": [],
            "directors": [],
            "include_genres": [],
            "exclude_genres": [],
            "exclude_titles": [],
            "countries": [],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": [],
            "language": "Turkish",
        }
        with patch.object(chat.rec, "pick_model", return_value="test-model"), patch.object(
            chat.filter_parser, "extract", return_value=payload
        ), patch.object(chat.rec, "people_in_text", return_value=[]):
            parsed = chat.parse_user_message(
                "Cem Yılmaz veya Yılmaz Erdoğan oyuncuları",
                self.genres,
                chat.new_state("normal"),
            )

        self.assertEqual(["Cem Yılmaz", "Yılmaz Erdoğan"], parsed["filters"]["persons"])
        self.assertFalse(parsed["filters"]["persons_all"])

    def test_structured_genres_survive_when_rule_parser_only_finds_one_alias(self):
        payload = {
            "actors": [],
            "directors": [],
            "include_genres": ["Comedy", "Romance"],
            "exclude_genres": [],
            "exclude_titles": [],
            "countries": [],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": [],
            "language": "English",
        }
        with patch.object(chat.rec, "pick_model", return_value="test-model"), patch.object(
            chat.filter_parser, "extract", return_value=payload
        ), patch.object(chat.rec, "people_in_text", return_value=[]):
            parsed = chat.parse_user_message(
                "comdey or romantic", self.genres, chat.new_state("normal")
            )

        self.assertEqual(["Comedy", "Romance"], parsed["filters"]["genres"])
        self.assertFalse(parsed["filters"]["genres_all"])

    def test_follow_up_actor_is_added_without_changing_reply_language(self):
        payload = {
            "actors": ["Zendaya"],
            "directors": [],
            "include_genres": [],
            "exclude_genres": [],
            "exclude_titles": [],
            "countries": [],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": [],
            "language": "unknown",
        }
        state = chat.new_state("normal")
        state.update({
            "slot": "mood",
            "filters": {
                "persons": ["Emma Watson"],
                "persons_all": True,
                "person_role": "cast",
            },
            "intent_checked": True,
            "asked": ["mood"],
        })
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "pick_model", return_value="test-model"
        ), patch.object(
            chat.filter_parser, "extract", return_value=payload
        ), patch.object(
            chat.rec, "search_person", return_value=["Zendaya"]
        ):
            result = chat.run(
                "answer", "zendaya nın", "", state, "English", {}, "normal"
            )

        self.assertEqual(["Emma Watson", "Zendaya"], result["filters"]["persons"])
        self.assertIn("actors", result["reply"])
        self.assertNotIn("oyuncular", result["reply"])

    def test_multiple_actor_or_request_sets_any_match(self):
        people = ["Cem Yılmaz", "Yılmaz Erdoğan"]
        with patch.object(chat.rec, "people_in_text", return_value=people):
            filters = chat.parse_text(
                "Cem Yılmaz veya Yılmaz Erdoğan olsun",
                self.genres,
            )["filters"]

        self.assertEqual(people, filters["persons"])
        self.assertFalse(filters["persons_all"])

    def test_unresolved_actor_holds_the_entire_multi_actor_filter(self):
        state = chat.new_state("normal")
        people = ["Cem Yılmaz", "Yılmaz Erdoğan"]
        with patch.object(chat.rec, "facets", return_value={"genres": self.genres}), patch.object(
            chat.rec, "people_in_text", return_value=people
        ), patch.object(
            chat.rec,
            "search_person",
            side_effect=[[], ["Yılmaz Erdoğan"], ["Cem Yılmaz"]],
        ), patch.object(
            chat.rec, "local_person_match", return_value=None
        ):
            prompt = chat.run(
                "start",
                "bana sadece türk film öner Cem Yılmaz ve Yılmaz Erdoğan oynasın",
                "",
                state,
                "Turkish",
                {},
                "normal",
            )
            accepted = chat.run(
                "answer",
                "Cem Yılmaz",
                "",
                prompt["state"],
                "Turkish",
                {},
                "normal",
            )

        self.assertFalse(prompt["ready"])
        self.assertNotIn("persons", prompt["filters"])
        self.assertIn("Cem Yılmaz", prompt["reply"])
        self.assertEqual(people, accepted["filters"]["persons"])
        self.assertEqual("TR", accepted["filters"]["country"])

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