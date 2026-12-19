import json
import re
import tempfile
import unittest
from pathlib import Path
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
            rec._ollama_client,
            "chat",
            return_value=llm_result("A comedy and drama from 2020."),
            create=True,
        ):
            _, picks = rec.choose("a quiet family story", "", [item], "mock", "English", 1)

        self.assertEqual(rec.first_sentences(item["overview"]), picks[0]["synopsis"])

    def test_why_uses_verified_selected_filters_in_at_most_two_sentences(self):
        item = candidate(genres="Action")
        item.update({
            "year": 2009,
            "runtime": 98,
            "rating": 7.4,
            "countries": "US",
            "cast": "Robert Pattinson",
        })
        filters = {
            "genres": ["Action"],
            "min_year": 2009,
            "max_year": 2010,
            "max_runtime": 100,
            "min_rating": 7.0,
            "country": "US",
            "person": "Robert Pattinson",
            "person_role": "cast",
        }
        why = rec.template_why(item, "English", filters=filters)
        self.assertIn("an action film", why.casefold())
        self.assertIn("2009–2010", why)
        self.assertIn("Robert Pattinson", why)
        self.assertNotIn("runtime", why.casefold())
        self.assertNotIn("rating", why.casefold())
        self.assertNotIn("country", why.casefold())
        self.assertLessEqual(len(re.findall(r"[.!?](?:\s|$)", why)), 2)

        turkish = rec.template_why(item, "Turkish", filters=filters)
        self.assertIn("Aksiyon", turkish)
        self.assertIn("2009–2010", turkish)

    def test_requested_director_and_all_actual_genres_are_used(self):
        item = candidate(genres="Drama|Thriller|Crime")
        item["director"] = "Jane Doe"
        why = rec.template_why(
            item, "Turkish", filters={"directors": ["Jane Doe"]}
        )

        self.assertIn("Türleri Dram / Gerilim / Suç", why)
        self.assertIn("İstediğin yönetmen Jane Doe", why)
    def test_why_references_liked_movie_aspect_and_selected_zodiac_vibe(self):
        item = candidate(genres="Drama")
        taste = "films like Amelie (2001; genres: Comedy)"
        said = "Amelie ; The characters"
        why = rec.template_why(item, "English", taste, said)
        self.assertIn("Amelie", why)
        self.assertIn("characters", why)

        context = {
            "zodiac_label": "Boğa",
            "zodiac_taste": "rahat ve duyusal",
        }
        zodiac_why = rec.template_why(item, "Turkish", context=context)
        self.assertIn("Boğa burcu", zodiac_why)
        self.assertIn("rahat ve duyusal", zodiac_why)
        self.assertIn("Dram", zodiac_why)

    def test_turkish_overview_uses_tmdb_locale_then_caches_ollama_translation(self):
        item = candidate()
        item.update({
            "id": "movie-123",
            "tmdb_id": 123,
            "overview": "Jane Doe visits The Quiet Summer with Alex Actor.",
            "synopsis": "Jane Doe visits The Quiet Summer with Alex Actor.",
        })
        prompts = []

        def translate(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            prompts.append(prompt)
            tokens = re.findall(r"ZXQNAME\d+QXZ", prompt)
            return {
                "message": {
                    "content": " ".join(tokens) + " sıcak ve samimi bir hikâye anlatıyor."
                }
            }

        with patch.object(rec, "_translations", {}), patch.object(
            rec, "_store_translation", side_effect=lambda key, value: rec._translations.__setitem__(key, value)
        ), patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec,
            "tmdb_get",
            return_value={"overview": ""},
        ) as tmdb_get, patch.object(
            rec._ollama_client, "chat", side_effect=translate, create=True
        ):
            first = rec.localize_picks([item], "Turkish", "mock")[0]
            second = rec.localize_picks([item], "Turkish", "mock")[0]

        tmdb_get.assert_called_once_with("/movie/123", language="tr-TR")
        self.assertEqual(first["synopsis"], second["synopsis"])
        self.assertIn("The Quiet Summer", first["synopsis"])
        self.assertIn("Jane Doe", first["synopsis"])
        self.assertIn("Alex Actor", first["synopsis"])
        self.assertNotIn("The Quiet Summer", prompts[0])
        self.assertNotIn("Jane Doe", prompts[0])
        self.assertEqual(1, len(prompts))

    def test_turkish_tmdb_overview_is_preferred_without_llm_translation(self):
        item = candidate()
        item.update({"tmdb_id": 456, "overview": "English fallback synopsis."})
        with patch.object(rec, "_translations", {}), patch.object(
            rec, "_store_translation", side_effect=lambda key, value: rec._translations.__setitem__(key, value)
        ), patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", return_value={"overview": "Türkçe TMDB özeti."}
        ) as tmdb_get, patch.object(
            rec._ollama_client, "chat", create=True
        ) as ollama_chat:
            localized = rec.localize_picks([item], "Turkish", "mock")[0]

        self.assertEqual("Türkçe TMDB özeti.", localized["synopsis"])
        tmdb_get.assert_called_once_with("/movie/456", language="tr-TR")
        ollama_chat.assert_not_called()

    def test_english_overview_does_not_read_turkish_translation_cache(self):
        item = candidate()
        item.update({"id": "movie-654", "overview": "English overview."})
        with patch.object(
            rec, "_translations", {"movie-654:tr-TR:overview": "Türkçe özet."}
        ), patch.object(rec, "tmdb_get") as tmdb_get:
            localized = rec.localize_picks([item], "English", "mock")[0]

        self.assertIs(item, localized)
        self.assertEqual("English overview.", localized["overview"])
        tmdb_get.assert_not_called()

    def test_english_review_request_does_not_read_turkish_buzz_cache(self):
        cached_turkish = {"summary": "Türkçe yorum özeti.", "sources": []}
        with patch.object(
            rec,
            "_translations",
            {"321:tr-TR:buzz": cached_turkish},
        ), patch.object(rec, "DDGS") as ddgs:
            ddgs.return_value.text.return_value = []
            result = rec.buzz(
                "The Quiet Summer", 2020, "mock", "English", 321
            )

        self.assertEqual({"summary": "No reviews found.", "sources": []}, result)

    def test_turkish_card_localizes_genres_and_country_but_preserves_names(self):
        item = candidate()
        item.update({
            "tmdb_id": 321,
            "countries": "US|TR",
            "country_names": "United States|Turkey",
        })
        card = rec.card(item, 0, lang="Turkish")

        self.assertEqual(["Komedi", "Dram"], card["genres"])
        self.assertEqual(["ABD", "Türkiye"], card["countries"])
        self.assertEqual("Jane Doe", card["director"])
        self.assertEqual(["Alex Actor"], card["cast"])

    def test_translation_cache_persists_by_film_and_language(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            rec, "TRANSLATION_CACHE_PATH", Path(directory) / "translations.json"
        ), patch.object(rec, "_translations", None):
            rec._store_translation("321:tr-TR:overview", "Türkçe özet.")
            rec._translations = None

            self.assertEqual(
                "Türkçe özet.",
                rec._translation_cache()["321:tr-TR:overview"],
            )

    def test_turkish_review_summary_and_sources_are_translated_and_cached(self):
        item = candidate()
        prompts = []

        def summarize_or_translate(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            prompts.append(prompt)
            if prompt.startswith("Summarize"):
                return {"message": {"content": "Critics praise The Quiet Summer and Jane Doe."}}
            tokens = re.findall(r"ZXQNAME\d+QXZ", prompt)
            return {"message": {"content": "Eleştirmenler övüyor. " + " ".join(tokens)}}

        with patch.object(rec, "_translations", {}), patch.object(
            rec, "_store_translation", side_effect=lambda key, value: rec._translations.__setitem__(key, value)
        ), patch.object(
            rec, "DDGS"
        ) as ddgs, patch.object(
            rec._ollama_client, "chat", side_effect=summarize_or_translate, create=True
        ):
            ddgs.return_value.text.return_value = [{
                "title": "The Quiet Summer review by Jane Doe",
                "body": "A warm and gentle film.",
                "href": "https://example.test/review",
            }, {
                "title": "Local development page",
                "body": "This is not a review.",
                "href": "http://localhost:5173/review",
            }]
            first = rec.buzz(
                item["title"], item["year"], "mock", "Turkish", 789, ["Jane Doe"]
            )
            second = rec.buzz(
                item["title"], item["year"], "mock", "Turkish", 789, ["Jane Doe"]
            )

        self.assertEqual(first, second)
        self.assertIn("Eleştirmenler", first["summary"])
        self.assertIn("Jane Doe", first["summary"])
        self.assertIn("Eleştirmenler", first["sources"][0]["title"])
        self.assertIn("Jane Doe", first["sources"][0]["title"])
        self.assertEqual("https://example.test/review", first["sources"][0]["href"])
        self.assertEqual(1, len(first["sources"]))
        ddgs.return_value.text.assert_called_once()
        self.assertEqual(3, len(prompts))
        self.assertIn("A warm and gentle film.", prompts[0])
        self.assertNotIn("The Quiet Summer review by Jane Doe", prompts[0])
        self.assertNotIn("localhost", prompts[0])
        self.assertNotIn("Jane Doe", prompts[1])
        self.assertNotIn("Jane Doe", prompts[2])

    def test_missing_review_text_returns_explicit_turkish_no_reviews_message(self):
        with patch.object(rec, "DDGS") as ddgs, patch.object(
            rec._ollama_client, "chat", create=True
        ) as ollama_chat:
            ddgs.return_value.text.return_value = [{
                "title": "Review result without review text",
                "body": "",
                "href": "https://example.test/review",
            }]
            result = rec.buzz("The Quiet Summer", 2020, "mock", "Turkish", 789)

        self.assertEqual("Yorum bulunamadı.", result["summary"])
        self.assertEqual([], result["sources"])
        ollama_chat.assert_not_called()

    def test_hallucinated_cast_and_director_claims_are_not_accepted(self):
        item = candidate()
        invented_why = "Directed by Christopher Nolan and starring Zendaya."
        with patch.object(
            rec._ollama_client, "chat", return_value=llm_result(invented_why), create=True
        ):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertNotIn("Christopher Nolan", picks[0]["why"])
        self.assertNotIn("Zendaya", picks[0]["why"])
        self.assertNotIn("Jane Doe", picks[0]["why"])

    def test_unverified_emotional_and_absolute_claims_are_not_accepted(self):
        item = candidate(genres="Romance")
        why = "This will make you laugh and is exactly what you wanted."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose(
                "a quiet historical documentary", "", [item], "mock", "English", 1
            )

        self.assertNotIn("will make you laugh", picks[0]["why"])
        self.assertNotIn("exactly what you wanted", picks[0]["why"])

    def test_irrelevant_explanation_is_not_accepted_for_requested_genre(self):
        item = candidate(genres="Romance")
        why = "A romance about a family returning home."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose(
                "I want a science fiction film", "science fiction", [item], "mock", "English", 1
            )

        self.assertIn("romance film", picks[0]["why"].casefold())
        self.assertIn("does not match your science fiction request", picks[0]["why"].casefold())

    def test_requested_matching_genre_is_prioritized_in_explanation(self):
        item = candidate(genres="Drama|Comedy|Science Fiction")
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("A great film."), create=True):
            _, picks = rec.choose(
                "I want science fiction", "science fiction", [item], "mock", "English", 1
            )

        self.assertIn("science fiction", picks[0]["why"].casefold())

    def test_excluded_genre_is_not_reported_as_a_requested_genre(self):
        item = candidate(genres="Comedy")
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("A comedy."), create=True):
            _, picks = rec.choose(
                "I want a comedy with no animation", "no animation", [item], "mock", "English", 1
            )

        self.assertIn("comedy film", picks[0]["why"].casefold())
        self.assertNotIn("animation request", picks[0]["why"].casefold())

    def test_unverified_plot_details_are_not_accepted(self):
        item = candidate()
        why = "The family travels to Mars and meets an alien king."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result(why), create=True):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertNotIn("Mars", picks[0]["why"])
        self.assertNotIn("alien king", picks[0]["why"])

    def test_mixed_language_llm_output_uses_english_fallback(self):
        item = candidate()
        with patch.object(
            rec._ollama_client,
            "chat",
            return_value=llm_result("Bu film aileyi anlatıyor ve samimi bir hikâye sunuyor."),
            create=True,
        ):
            _, picks = rec.choose("a family story", "", [item], "mock", "English", 1)

        self.assertEqual(rec.template_why(item, "English"), picks[0]["why"])
        self.assertIn("comedy", picks[0]["why"].casefold())
        self.assertIn("drama", picks[0]["why"].casefold())

    def test_turkish_fallback_localizes_genre_names(self):
        item = candidate(genres="Comedy|Drama")
        with patch.object(
            rec._ollama_client,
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
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("Komedi filmi."), create=True):
            _, picks = rec.choose(
                "Bilim kurgu filmi istiyorum", "Bilim kurgu", [item], "mock", "Turkish", 1
            )

        self.assertIn("Romantik", picks[0]["why"])
        self.assertIn("istediğin Bilim kurgu türüyle eşleşmiyor", picks[0]["why"])
        self.assertNotIn("Romance", picks[0]["why"])

    def test_invalid_llm_response_falls_back_to_candidate_template(self):
        item = candidate()
        with patch.object(
            rec._ollama_client, "chat", side_effect=ValueError("invalid JSON"), create=True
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
            rec._ollama_client, "chat", return_value={"message": {"content": echoed}}, create=True
        ):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("Choose from the following films", intro)
        self.assertNotIn("movie-802", intro)

    def test_echoed_prompt_instructions_use_safe_fallback(self):
        item = candidate()
        echoed = "Keep film titles exactly as given; never invent facts."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("A comedy film.", echoed), create=True):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("Keep film titles exactly as given", intro)

    def test_internal_candidate_id_in_intro_uses_safe_fallback(self):
        item = candidate()
        with patch.object(
            rec._ollama_client, "chat", return_value=llm_result("A comedy film.", "Tonight's pick is movie-802."), create=True
        ):
            intro, _ = rec.choose("a comedy", "a comedy", [item], "mock", "English", 1)
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertNotIn("movie-802", intro)

    def test_turkish_intro_uses_candidate_metadata(self):
        item = candidate()
        intro_text = "Bu akşam için güzel bir seçim."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("Bir komedi filmi.", intro_text), create=True):
            intro, _ = rec.choose("komedi", "komedi", [item], "mock", "Turkish", 1)
        self.assertTrue(intro.startswith("Bu akşam için seçtiklerim:"))
        self.assertIn("The Quiet Summer (2020)", intro)
        self.assertIn("Komedi / Dram", intro)
        self.assertNotEqual(intro_text, intro)

    def test_english_intro_uses_candidate_metadata(self):
        item = candidate()
        intro_text = "A thoughtful choice for tonight."
        with patch.object(rec._ollama_client, "chat", return_value=llm_result("A comedy film.", intro_text), create=True):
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
            rec._ollama_client,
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
            rec._ollama_client,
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
            rec._ollama_client,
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
        with patch.object(rec._ollama_client, "chat", return_value=response, create=True):
            intro, picks = rec.choose(
                "two films", "", [spanish, windfall], "mock", "English", 2
            )

        self.assertEqual(["The Spanish Apartment", "Windfall"], [p["title"] for p in picks])
        spanish_entry, windfall_entry = intro.split(": ", 1)[1].rstrip(".").split(" | ")
        self.assertIn("Windfall (2022)", windfall_entry)
        self.assertIn("Charlie McDowell", windfall_entry)
        self.assertNotIn("Cédric Klapisch", windfall_entry)
        self.assertIn("The Spanish Apartment (2002)", spanish_entry)
        self.assertIn("Cédric Klapisch", spanish_entry)
        self.assertNotIn("Charlie McDowell", spanish_entry)


if __name__ == "__main__":
    unittest.main(verbosity=2)
