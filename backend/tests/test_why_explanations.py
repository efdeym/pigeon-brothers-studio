import json
import unittest
from unittest.mock import patch

from test_recommender_passes import rec


def candidate(title_id="movie-1", genres="Comedy|Drama"):
    return {
        "id": title_id,
        "title": "The Quiet Summer",
        "year": 2020,
        "genres": genres,
        "director": "Jane Doe",
        "cast": "Alex Actor",
        "overview": "A family returns home. They rebuild their old cinema together.",
        "source": "local",
        "score": 0.9,
    }


def llm_result(why, intro="Here's tonight's programme:", title_id="movie-1"):
    return {
        "message": {
            "content": json.dumps({
                "intro": intro,
                "picks": [{"id": title_id, "why": why}],
            }),
        },
    }


class WhyExplanationTests(unittest.TestCase):
    def test_synopsis_is_taken_from_the_candidate_overview(self):
        item = candidate()
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("A comedy and drama from 2020."),
            create=True,
        ):
            _, picks = rec.choose("a quiet family story", "", [item], "mock", "English", 1)

        self.assertEqual(rec.first_sentences(item["overview"]), picks[0]["synopsis"])

    def test_hallucinated_cast_and_director_claims_are_not_accepted(self):
        item = candidate()
        invented_why = "Directed by Christopher Nolan and starring Zendaya."
        with patch.object(
            rec.ollama, "chat", return_value=llm_result(invented_why), create=True
        ):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertNotIn("Christopher Nolan", picks[0]["why"])
        self.assertNotIn("Zendaya", picks[0]["why"])
        self.assertIn("Jane Doe", picks[0]["why"])

    def test_unverified_emotional_and_absolute_claims_are_not_accepted(self):
        item = candidate(genres="Romance")
        why = "This will make you laugh and is exactly what you wanted."
        with patch.object(rec.ollama, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose(
                "a quiet historical documentary", "", [item], "mock", "English", 1
            )

        self.assertNotIn("will make you laugh", picks[0]["why"])
        self.assertNotIn("exactly what you wanted", picks[0]["why"])

    def test_irrelevant_explanation_is_not_accepted_for_requested_genre(self):
        item = candidate(genres="Romance")
        why = "A romance about a family returning home."
        with patch.object(rec.ollama, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose(
                "I want a science fiction film", "science fiction", [item], "mock", "English", 1
            )

        self.assertIn("romance film", picks[0]["why"].casefold())
        self.assertIn("does not match your science fiction request", picks[0]["why"].casefold())

    def test_requested_matching_genre_is_prioritized_in_explanation(self):
        item = candidate(genres="Drama|Comedy|Science Fiction")
        with patch.object(rec.ollama, "chat", return_value=llm_result("A great film."), create=True):
            _, picks = rec.choose(
                "I want science fiction", "science fiction", [item], "mock", "English", 1
            )

        self.assertIn("science fiction", picks[0]["why"].casefold())

    def test_excluded_genre_is_not_reported_as_a_requested_genre(self):
        item = candidate(genres="Comedy")
        with patch.object(rec.ollama, "chat", return_value=llm_result("A comedy."), create=True):
            _, picks = rec.choose(
                "I want a comedy with no animation", "no animation", [item], "mock", "English", 1
            )

        self.assertIn("comedy film", picks[0]["why"].casefold())
        self.assertNotIn("animation request", picks[0]["why"].casefold())

    def test_unverified_plot_details_are_not_accepted(self):
        item = candidate()
        why = "The family travels to Mars and meets an alien king."
        with patch.object(rec.ollama, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertNotIn("Mars", picks[0]["why"])
        self.assertNotIn("alien king", picks[0]["why"])

    def test_mixed_language_llm_output_uses_english_fallback(self):
        item = candidate()
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("Bu film aileyi anlatıyor ve samimi bir hikâye sunuyor."),
            create=True,
        ):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertEqual(rec.template_why(item, "English"), picks[0]["why"])
        self.assertIn("A comedy", picks[0]["why"])

    def test_turkish_fallback_localizes_genre_names(self):
        item = candidate(genres="Comedy|Drama")
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("This is a comedy film that everyone remembers."),
            create=True,
        ):
            _, picks = rec.choose("neşeli bir şey", "", [item], "mock", "Turkish", 1)

        self.assertNotIn("Comedy", picks[0]["why"])
        self.assertNotIn("Drama", picks[0]["why"])
        self.assertIn("Komedi", picks[0]["why"])
        self.assertIn("Dram", picks[0]["why"])

    def test_turkish_why_discloses_a_nonmatching_genre(self):
        item = candidate(genres="Romance")
        with patch.object(rec.ollama, "chat", return_value=llm_result("Komedi filmi."), create=True):
            _, picks = rec.choose(
                "Bilim kurgu filmi istiyorum", "Bilim kurgu", [item], "mock", "Turkish", 1
            )

        self.assertIn("Romantik", picks[0]["why"])
        self.assertIn("Bilim kurgu isteğinle eşleşmiyor", picks[0]["why"])
        self.assertNotIn("Romance", picks[0]["why"])

    def test_invalid_llm_response_falls_back_to_candidate_template(self):
        item = candidate()
        with patch.object(
            rec.ollama, "chat", side_effect=ValueError("invalid JSON"), create=True
        ):
            intro, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertIn("Comedy / Drama", intro)
        self.assertIn("Jane Doe", intro)
        self.assertEqual(rec.template_why(item, "English"), picks[0]["why"])

    def test_prompt_echo_intro_uses_safe_fallback(self):
        item = candidate()
        echoed = "Choose from the following films: movie-802. Return JSON only."
        with patch.object(
            rec.ollama, "chat", return_value={"message": {"content": echoed}}, create=True
        ):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("Choose from the following films", intro)
        self.assertNotIn("movie-802", intro)

    def test_echoed_prompt_instructions_use_safe_fallback(self):
        item = candidate()
        echoed = "Keep film titles exactly as given; never invent facts."
        with patch.object(rec.ollama, "chat", return_value=llm_result("A comedy film.", echoed), create=True):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("Keep film titles exactly as given", intro)

    def test_internal_candidate_id_in_intro_uses_safe_fallback(self):
        item = candidate()
        with patch.object(
            rec.ollama, "chat", return_value=llm_result("A comedy film.", "Tonight's pick is movie-802."), create=True
        ):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("movie-802", intro)

    def test_turkish_intro_uses_candidate_metadata(self):
        item = candidate()
        intro_text = "Bu akşam için güzel bir seçim."
        with patch.object(rec.ollama, "chat", return_value=llm_result("Bir komedi filmi.", intro_text), create=True):
            intro, _ = rec.choose("komedi", "komedi", [item], "mock", "Turkish", 1)
        self.assertTrue(intro.startswith("Bu akşam için seçtiklerim:"))
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertIn("Komedi / Dram", intro)
        self.assertNotEqual(intro_text, intro)

    def test_english_intro_uses_candidate_metadata(self):
        item = candidate()
        intro_text = "A thoughtful choice for tonight."
        with patch.object(rec.ollama, "chat", return_value=llm_result("A comedy film.", intro_text), create=True):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertTrue(intro.startswith("Tonight's picks:"))
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertIn("Comedy / Drama", intro)
        self.assertNotEqual(intro_text, intro)

    def test_spanish_apartment_intro_does_not_invent_plot_details(self):
        item = candidate("title-spanish-apartment", "Comedy|Drama|Romance")
        item.update({
            "title": "The Spanish Apartment",
            "year": 2002,
            "director": "Cédric Klapisch",
            "overview": "A student moves to Barcelona. He shares an apartment with other students.",
        })
        unrelated_intro = (
            "A Paris detective uncovers a secret casino before the city is destroyed."
        )
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("A comedy film.", unrelated_intro, item["id"]),
            create=True,
        ):
            intro, _ = rec.choose("French comedy", "", [item], "mock", "English", 1)

        self.assertIn("The Spanish Apartment (2002)", intro)
        self.assertIn("Comedy / Drama", intro)
        self.assertIn("Cédric Klapisch", intro)
        self.assertNotIn("Paris", intro)
        self.assertNotIn("detective", intro)
        self.assertNotIn("casino", intro)

    def test_windfall_intro_does_not_show_another_film_or_its_details(self):
        item = candidate("title-windfall", "Crime|Thriller")
        item.update({
            "title": "Windfall",
            "year": 2022,
            "director": "Charlie McDowell",
            "cast": "Jesse Plemons|Lily Collins",
            "overview": "A man breaks into a tech billionaire's vacation home.",
        })
        unrelated_intro = (
            "The Spanish Apartment is a romantic comedy directed by Cédric Klapisch."
        )
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("A thriller.", unrelated_intro, item["id"]),
            create=True,
        ):
            intro, _ = rec.choose("a thriller", "", [item], "mock", "English", 1)

        self.assertIn("Windfall (2022)", intro)
        self.assertIn("Charlie McDowell", intro)
        self.assertNotIn("The Spanish Apartment", intro)
        self.assertNotIn("Cédric Klapisch", intro)
        self.assertNotIn("romantic comedy", intro)

    def test_unverified_actor_and_director_claims_are_not_in_intro(self):
        item = candidate()
        invented_intro = "Directed by Christopher Nolan and starring Zendaya."
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result("A comedy.", invented_intro),
            create=True,
        ):
            intro, _ = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertIn("Jane Doe", intro)
        self.assertNotIn("Christopher Nolan", intro)
        self.assertNotIn("Zendaya", intro)

    def test_multiple_pick_metadata_stays_with_its_own_film(self):
        spanish = candidate("title-spanish-apartment", "Comedy|Drama")
        spanish.update({
            "title": "The Spanish Apartment",
            "year": 2002,
            "director": "Cédric Klapisch",
        })
        windfall = candidate("title-windfall", "Crime|Thriller")
        windfall.update({
            "title": "Windfall",
            "year": 2022,
            "director": "Charlie McDowell",
        })
        response = {
            "message": {
                "content": json.dumps({
                    "intro": "The Spanish Apartment and Windfall have the same plot.",
                    "picks": [{"id": windfall["id"]}, {"id": spanish["id"]}],
                }),
            },
        }
        with patch.object(rec.ollama, "chat", return_value=response, create=True):
            intro, picks = rec.choose(
                "two films", "", [spanish, windfall], "mock", "English", 2
            )

        self.assertEqual(["Windfall", "The Spanish Apartment"], [p["title"] for p in picks])
        windfall_entry, spanish_entry = intro.split(": ", 1)[1].rstrip(".").split(" | ")
        self.assertIn("Windfall (2022)", windfall_entry)
        self.assertIn("Charlie McDowell", windfall_entry)
        self.assertNotIn("Cédric Klapisch", windfall_entry)
        self.assertIn("The Spanish Apartment (2002)", spanish_entry)
        self.assertIn("Cédric Klapisch", spanish_entry)
        self.assertNotIn("Charlie McDowell", spanish_entry)


if __name__ == "__main__":
    unittest.main(verbosity=2)
