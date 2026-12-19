import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def load_chat():
    chromadb = types.ModuleType("chromadb")
    chromadb.PersistentClient = lambda **kwargs: object()
    ollama = types.ModuleType("ollama")
    ollama.Client = lambda: types.SimpleNamespace(close=lambda: None)
    config = types.ModuleType("config")
    config.CHAT_MODELS = ()
    config.CHROMA_DIR = "unused-test-index"
    config.COLLECTION = "titles"
    config.EMBED_MODEL = "unused-test-model"
    config.EXTRAS_PATH = BACKEND_DIR / "unused-extras.json"
    config.IMDB_CACHE_PATH = BACKEND_DIR / "unused-imdb.json"
    config.KEEP_ALIVE = ""
    config.OMDB_API_KEY = ""
    config.POSTER_DIR = BACKEND_DIR / "unused-posters"
    config.TMDB_API_KEY = ""

    stubs = {"chromadb": chromadb, "ollama": ollama, "config": config}
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("recommender", None)
        sys.modules.pop("chat", None)
        importlib.import_module("recommender")
        return importlib.import_module("chat")


chat = load_chat()
GENRES = [
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary",
    "Drama", "Fantasy", "Horror", "Mystery", "Romance", "Science Fiction",
    "Thriller", "War", "Western", "Music", "Family", "History",
]


def state_for(slot):
    state = chat.new_state("normal")
    state["slot"] = slot
    return state


class ChatFilterTests(unittest.TestCase):
    def setUp(self):
        self.facets = patch.object(chat.rec, "facets", return_value={"genres": GENRES})
        self.facets.start()
        self.addCleanup(self.facets.stop)
        self.people = patch.object(chat.rec, "people_in_text", return_value=[])
        self.people.start()
        self.addCleanup(self.people.stop)
        self.person_role = patch.object(chat.rec, "person_role", return_value="cast")
        self.person_role.start()
        self.addCleanup(self.person_role.stop)

    def absorb(self, slot, text, state=None, refine=False):
        state = state or state_for(slot)
        state["slot"] = slot
        found = chat.absorb(state, text, "", GENRES, refine)
        return state, found

    def test_requested_genre_becomes_genre_filter(self):
        state, found = self.absorb("genre", "Bilim kurgu")
        self.assertTrue(found)
        self.assertEqual(["Science Fiction"], state["filters"]["genres"])

    def test_mood_genre_is_preserved_separately_from_selected_genre(self):
        state = state_for("mood")
        self.assertTrue(chat.absorb(state, "", "laugh", GENRES, False))
        self.assertEqual(["Comedy"], state["filters"]["mood_genres"])

        state["slot"] = "genre"
        self.assertTrue(chat.absorb(state, "Thriller", "", GENRES, False))
        self.assertEqual(["Comedy"], state["filters"]["mood_genres"])
        self.assertEqual(["Thriller"], state["filters"]["genres"])

    def test_avoided_genre_becomes_exclude_filter(self):
        state, found = self.absorb("genre", "Korku olmasın")
        self.assertTrue(found)
        self.assertEqual(["Horror"], state["filters"]["exclude_genres"])

    def test_year_after_phrase_is_exclusive(self):
        state, found = self.absorb("era", "2000 sonrası")
        self.assertTrue(found)
        self.assertEqual({"min_year": 2001}, state["filters"])

    def test_year_den_sonra_phrase_becomes_min_year(self):
        state, found = self.absorb("era", "2000'den sonra")
        self.assertTrue(found)
        self.assertEqual({"min_year": 2001}, state["filters"])

    def test_parse_text_extracts_multiple_filter_types(self):
        parsed = chat.parse_text("Bilim kurgu, Japonya, 2000'den sonra", GENRES)
        self.assertEqual(
            {
                "genres": ["Science Fiction"],
                "min_year": 2001,
                "country": "JP",
            },
            parsed["filters"],
        )

    def test_turkish_genre_inflections_and_country_adjectives_parse(self):
        cases = {
            "Fransız komedisi istiyorum.": {"country": "FR", "genres": ["Comedy"]},
            "2000 sonrası Fransız komedileri.": {
                "min_year": 2001, "country": "FR", "genres": ["Comedy"],
            },
            "2010 yılından sonra çıkan Japon korku filmleri.": {
                "min_year": 2011, "country": "JP", "genres": ["Horror"],
            },
            "Türkiye yapımı romantik komedi.": {
                "country": "TR", "genres": ["Comedy", "Romance"], "genres_all": True,
            },
            "Amerikan bilim kurgu filmleri.": {
                "country": "US", "genres": ["Science Fiction"],
            },
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(expected, chat.parse_text(phrase, GENRES)["filters"])

    def test_turkish_genre_nouns_accept_expected_inflections(self):
        cases = {
            "komedisi": ["Comedy"],
            "komedileri": ["Comedy"],
            "korkusu": ["Horror"],
            "korkuları": ["Horror"],
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    {"genres": expected},
                    chat.parse_text(phrase, GENRES)["filters"],
                )

    def test_language_preferences_do_not_become_country_filters(self):
        for phrase in ("Fransızca konuşulan film", "Fransızca yapımı film", "Turkish-language film"):
            with self.subTest(phrase=phrase):
                self.assertNotIn("country", chat.parse_text(phrase, GENRES)["filters"])
        self.assertEqual("FR", chat.parse_text("Fransız filmi istiyorum", GENRES)["filters"]["country"])

    def test_new_chat_state_does_not_carry_old_genre_or_country_into_actor_search(self):
        previous = chat.new_state("normal")
        previous["filters"] = chat.parse_text("Fantasy + USA", GENRES)["filters"]
        self.assertEqual(["Fantasy"], previous["filters"]["genres"])
        self.assertEqual("US", previous["filters"]["country"])

        fresh = chat.new_state("normal")
        with patch.object(chat.rec, "search_person", return_value=["Cem Yılmaz"]):
            result = chat.run(
                "refine", "Cem Yılmaz filmleri", "", fresh,
                "Turkish", {}, "normal",
            )

        self.assertEqual("Cem Yılmaz", result["filters"]["person"])
        self.assertEqual("cast", result["filters"]["person_role"])
        self.assertNotIn("genres", result["filters"])
        self.assertNotIn("country", result["filters"])

    def test_actor_request_excludes_named_series_in_turkish_and_english(self):
        requests = (
            "Emma Watson olsun ama Harry Potter olmasın",
            "Emma Watson filmleri Harry Potter hariç",
            "Emma Watson filmleri Harry Potter dışında",
            "Emma Watson olsun Harry Potter istemiyorum",
            "I want Emma Watson but no Harry Potter",
            "I want Emma Watson without Harry Potter",
            "Emma Watson except Harry Potter",
        )
        for text in requests:
            with self.subTest(text=text), patch.object(
                chat.rec, "people_in_text", return_value=["Emma Watson"]
            ), patch.object(
                chat.rec, "titles_search", return_value=[{"title": "Harry Potter"}]
            ):
                filters = chat.parse_text(text, GENRES)["filters"]
                self.assertEqual(["harry potter"], filters["exclude_collections"])
                self.assertEqual("Emma Watson", filters["person"])
                self.assertEqual("cast", filters["person_role"])

    def test_chat_negative_actor_and_series_constraints_are_separate(self):
        requests = (
            (
                "Recommend a movie starring Robert Pattinson, but one that doesn't feature Zendaya and isn't part of the Twilight series.",
                ["Robert Pattinson"],
            ),
            (
                "Robert Pattinson olsun ama Zendaya bulunmasın, Alacakaranlık serisi hariç.",
                ["Robert Pattinson"],
            ),
            (
                "A film with Robert Pattinson without Zendaya, exclude Twilight saga.",
                ["Robert Pattinson"],
            ),
            (
                "Robert Pattinson olsun ama Zendaya içermesin ve Alacakaranlık serisi olmasın.",
                ["Robert Pattinson"],
            ),
        )
        for text, people in requests:
            with self.subTest(text=text), patch.object(
                chat.rec, "people_in_text", return_value=people
            ), patch.object(chat.rec, "titles_search", return_value=[]):
                filters = chat.parse_text(text, GENRES)["filters"]
                self.assertEqual(["Zendaya"], filters["exclude_persons"])
                self.assertEqual("Robert Pattinson", filters["person"])
                expected_series = "alacakaranlik" if "Alacakaranlık" in text else "twilight"
                self.assertEqual([expected_series], filters["exclude_collections"])

    def test_structured_entities_remove_actor_leakage_and_duplicate_series(self):
        text = (
            "Recommend a movie starring Robert Pattinson, but one that doesn't "
            "feature Zendaya and isn't part of the Twilight series."
        )
        structured = {
            "actors": ["Robert Pattinson"],
            "exclude_actors": ["Zendaya"],
            "directors": [],
            "include_genres": [],
            "exclude_genres": [],
            "exclude_titles": ["Zendaya Twilight", "Twilight series", "The Twilight Saga"],
            "countries": [],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": [],
            "language": "English",
        }
        state = chat.new_state("normal")
        with patch.object(
            chat.rec, "people_in_text", return_value=["Robert Pattinson"]
        ), patch.object(
            chat.rec, "pick_model", return_value="mock-model"
        ), patch.object(
            chat.filter_parser, "extract", return_value=structured
        ):
            result = chat.parse_user_message(
                text, GENRES, state, model="mock-model"
            )

        filters = result["filters"]
        self.assertEqual(["Robert Pattinson"], filters["persons"])
        self.assertEqual(["Zendaya"], filters["exclude_persons"])
        self.assertEqual(1, len(filters["exclude_collections"]))
        self.assertEqual("twilight", chat.rec._collection_core(filters["exclude_collections"][0]))

    def test_multiple_filters_and_person_roles_parse_together(self):
        text = (
            "A comedy directed by Christopher Nolan starring Robert Pattinson, "
            "from Japan, between 1995-2010, under 100 minutes, minimum rating 7, "
            "PG-13 or lower, without Zendaya and not part of the Twilight saga."
        )
        people = ["Christopher Nolan", "Robert Pattinson", "Zendaya"]
        with patch.object(chat.rec, "people_in_text", return_value=people):
            filters = chat.parse_text(text, GENRES)["filters"]

        self.assertEqual(["Comedy"], filters["genres"])
        self.assertEqual("Christopher Nolan", filters["directors"][0])
        self.assertEqual("Robert Pattinson", filters["person"])
        self.assertEqual("cast", filters["person_role"])
        self.assertEqual("JP", filters["country"])
        self.assertEqual((1995, 2010), (filters["min_year"], filters["max_year"]))
        self.assertEqual(99, filters["max_runtime"])
        self.assertEqual(7.0, filters["min_rating"])
        self.assertEqual("PG-13", filters["max_cert"])
        self.assertEqual(["Zendaya"], filters["exclude_persons"])
        self.assertEqual(["twilight"], filters["exclude_collections"])

    def test_unrelated_actor_answer_does_not_complete_age_slot(self):
        state = chat.new_state("normal")
        with patch.object(chat.rec, "pick_model", return_value=None):
            first = chat.run(
                "start", "Bana komedi öner", "", state,
                "Turkish", {}, "normal",
            )
        self.assertEqual("age", first["state"]["slot"])
        self.assertFalse(first["ready"])

        with patch.object(chat.rec, "pick_model", return_value=None), patch.object(
            chat.rec, "people_in_text", return_value=["Ezgi Mola"]
        ), patch.object(
            chat.rec, "search_person", return_value=["Ezgi Mola"]
        ), patch.object(
            chat.rec, "person_role", return_value="cast"
        ):
            second = chat.run(
                "answer", "Ezgi Mola olsun içinde", "", first["state"],
                "Turkish", {}, "normal",
            )

        self.assertEqual("Ezgi Mola", second["filters"]["person"])
        self.assertNotIn("age", second["state"]["asked"])
        self.assertEqual("age", second["state"]["slot"])
        self.assertFalse(second["ready"])

    def test_no_preference_skips_only_the_current_slot_and_preserves_filters(self):
        state = chat.new_state("normal")
        state["slot"] = "age"
        state["filters"]["genres"] = ["Comedy"]

        self.assertTrue(chat.absorb(state, "Fark etmez", "", GENRES, False))

        self.assertIn("age", state["asked"])
        self.assertEqual(["Comedy"], state["filters"]["genres"])
        self.assertNotIn("max_cert", state["filters"])

    def test_series_extraction_does_not_treat_excluded_genres_as_collections(self):
        for text in ("No horror", "without comedy", "Drama olmasın", "No comedy anymore"):
            with self.subTest(text=text):
                self.assertNotIn(
                    "exclude_collections",
                    chat.parse_text(text, GENRES)["filters"],
                )

    def test_turkish_inflected_genres_keep_negation_as_exclusion(self):
        self.assertEqual(
            {"exclude_genres": ["Comedy"]},
            chat.parse_text("Komedi istemiyorum.", GENRES)["filters"],
        )
        self.assertEqual(
            {"exclude_genres": ["Horror"]},
            chat.parse_text("Korku olmasın.", GENRES)["filters"],
        )
        self.assertEqual(
            {"exclude_genres": ["Comedy"]},
            chat.parse_text("Komedileri istemiyorum.", GENRES)["filters"],
        )
        self.assertEqual(
            {"exclude_genres": ["Horror"]},
            chat.parse_text("Korkuları istemiyorum.", GENRES)["filters"],
        )

    def test_misspelled_negative_genre_is_excluded_not_treated_as_series(self):
        filters = chat.parse_text(
            "romaantik olmasın, komedi olsun", GENRES
        )["filters"]

        self.assertEqual(["Comedy"], filters["genres"])
        self.assertEqual(["Romance"], filters["exclude_genres"])
        self.assertNotIn("exclude_collections", filters)

    def test_viewing_companion_is_not_a_theme_or_filter(self):
        requests = (
            "Akşam kız arkadaşımla film izleyeceğiz.",
            "I want to watch with friends.",
            "Bu akşam ailemle film izleyeceğim.",
        )
        for text in requests:
            with self.subTest(text=text):
                filters = chat.parse_text(text, GENRES)["filters"]
                self.assertNotIn("required_themes", filters)
                self.assertNotIn("genres", filters)
                self.assertNotIn("max_cert", filters)
                self.assertNotIn("country", filters)

    def test_explicit_arthouse_request_is_summarized_before_search(self):
        text = (
            "Akşam kız arkadaşımla film izleyeceğiz, beni entelektüel "
            "gösterecek niş sanat filmleri öner"
        )
        parsed = chat.parse_text(text, GENRES)
        filters = parsed["filters"]

        self.assertTrue(filters["arthouse"])
        self.assertNotIn("required_themes", filters)
        self.assertNotIn("genres", filters)
        response = chat.run("refine", text, "", {}, "Turkish", {}, "normal")
        self.assertIn("niş sanat sineması", response["reply"])
        self.assertIn("50–5000 oy", response["reply"])

    def test_letterbox_request_is_arthouse_not_a_title_and_excludes_turkish_films(self):
        text = (
            "bana letterbox havalı gösterecek sanat filmlerini önerir misin "
            "yabancı olsun türk olmasın"
        )
        filters = chat.parse_text(text, GENRES)["filters"]

        self.assertTrue(filters["arthouse"])
        self.assertEqual(["TR"], filters["exclude_countries"])
        self.assertEqual("", chat._movie_request(text, []))
        self.assertNotIn("movie_query", filters)
        acknowledgement = chat.describe(filters, {}, True)
        self.assertIn("Türkiye filmleri olmasın", acknowledgement)
        self.assertEqual(1, acknowledgement.count("Türkiye"))
        letterboxd_text = "Letterboxd'da havalı sanat filmleri öner"
        self.assertTrue(chat.parse_text(letterboxd_text, GENRES)["filters"]["arthouse"])
        self.assertEqual("", chat._movie_request(letterboxd_text, []))
        self.assertEqual(
            ["TR"], chat.parse_text("yabancı olsun", GENRES)["filters"]["exclude_countries"]
        )

    def test_acknowledgement_lists_all_active_filters_once(self):
        filters = {
            "arthouse": True,
            "exclude_countries": ["TR"],
            "genres": ["Drama"],
            "max_runtime": 120,
            "min_year": 2000,
            "watch_providers": [8],
            "companies": [2],
        }

        acknowledgement = chat.describe(filters, {}, True)

        self.assertIn("niş sanat sineması", acknowledgement)
        self.assertIn("Türkiye filmleri olmasın", acknowledgement)
        self.assertEqual(1, acknowledgement.count("Türkiye"))
        self.assertIn("seçilen tür: Dram", acknowledgement)
        self.assertIn("en fazla 120 dk", acknowledgement)
        self.assertIn("2000 ve sonrası", acknowledgement)
        self.assertIn("platform kimlikleri: 8", acknowledgement)
        self.assertIn("stüdyo kimlikleri: 2", acknowledgement)

    def test_unmatched_movie_request_is_ignored_and_explained(self):
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "people_in_text", return_value=[]
        ), patch.object(chat.rec, "search_person", return_value=[]), patch.object(
            chat.rec, "pick_model", return_value=None
        ), patch.object(chat.rec, "resolve_movie_request", return_value=()), patch.object(
            chat.rec, "web_status", return_value="ok"
        ):
            result = chat.run(
                "refine", "bana Zorqblor filmi öner", "", {}, "Turkish", {}, "normal"
            )

        self.assertNotIn("movie_query", result["filters"])
        self.assertNotIn("include_movie_ids", result["filters"])
        self.assertIn("zorqblor", result["reply"].casefold())
        self.assertIn("yok saydım", result["reply"])

    def test_letterbox_request_only_sets_arthouse_and_country_filters(self):
        text = (
            "bana letterbox havalı gösterecek sanat filmlerini önerir misin "
            "yabancı olsun türk olmasın"
        )
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "people_in_text", return_value=[]
        ), patch.object(chat.rec, "search_person", return_value=[]), patch.object(
            chat.rec, "pick_model", return_value=None
        ), patch.object(chat.rec, "resolve_movie_request") as resolve_title:
            result = chat.run("refine", text, "", {}, "Turkish", {}, "normal")

        resolve_title.assert_not_called()
        self.assertTrue(result["filters"]["arthouse"])
        self.assertEqual(["TR"], result["filters"]["exclude_countries"])
        self.assertNotIn("movie_query", result["filters"])
        self.assertIn("niş sanat sineması", result["reply"])
        self.assertIn("Türkiye filmleri olmasın", result["reply"])

    def test_friendship_theme_requires_a_theme_expression(self):
        self.assertEqual(
            ["arkadaslik"],
            chat.parse_text("Arkadaşlık temalı bir film", GENRES)["filters"]["required_themes"],
        )
        for text in ("Arkadaşlarımla film izleyeceğim", "I will watch with friends"):
            with self.subTest(text=text):
                self.assertNotIn(
                    "required_themes", chat.parse_text(text, GENRES)["filters"]
                )

    def test_unrelated_words_do_not_match_turkish_genre_stems(self):
        for phrase in ("Korkuluk ve komedikal anlatım", "Korkunçluk üzerine bir metin"):
            with self.subTest(phrase=phrase):
                self.assertNotIn("genres", chat.parse_text(phrase, GENRES)["filters"])
                self.assertNotIn("exclude_genres", chat.parse_text(phrase, GENRES)["filters"])

    def test_compound_turkish_request_survives_absorb_and_run(self):
        cases = {
            "Fransız komedisi istiyorum.": {"country": "FR", "genres": ["Comedy"]},
            "2000 sonrası Fransız komedileri.": {
                "min_year": 2001, "country": "FR", "genres": ["Comedy"],
            },
            "2010 yılından sonra çıkan Japon korku filmleri.": {
                "min_year": 2011, "country": "JP", "genres": ["Horror"],
            },
            "Türkiye yapımı romantik komedi.": {
                "country": "TR", "genres": ["Comedy", "Romance"], "genres_all": True,
            },
            "Amerikan bilim kurgu filmleri.": {
                "country": "US", "genres": ["Science Fiction"],
            },
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                state = state_for("mood")
                self.assertTrue(chat.absorb(state, phrase, "", GENRES, refine=False))
                self.assertEqual(expected, state["filters"])

                result = chat.run("refine", phrase, "", state_for(""), "Turkish", {}, "normal")
                self.assertEqual(expected, result["filters"])
                self.assertTrue(result["reply"])

    def test_country_becomes_country_code(self):
        state, found = self.absorb("country", "Japonya")
        self.assertTrue(found)
        self.assertEqual("JP", state["filters"]["country"])
        self.assertEqual("IS", chat.parse_text("Iceland", GENRES)["filters"]["country"])
        self.assertEqual("IS", chat.parse_text("İzlanda", GENRES)["filters"]["country"])

    def test_turkish_country_negation_is_an_exclusion(self):
        parsed = chat.parse_text("türk olmasın", GENRES)
        self.assertEqual({"exclude_countries": ["TR"]}, parsed["filters"])
        self.assertNotIn("country", parsed["filters"])
        state = state_for("mood")
        self.assertTrue(chat.absorb(state, "türk olmasın", "", GENRES, refine=False))
        self.assertEqual(["TR"], state["filters"]["exclude_countries"])
        self.assertEqual([], state["moods"])

    def test_legacy_chat_state_without_moods_is_upgraded(self):
        state = {
            "flow": "normal",
            "slot": "mood",
            "asked": [],
            "filters": {},
            "said": [],
            "intent_checked": True,
        }
        result = chat.run("answer", "türk olmasın", "", state, "Turkish", {}, "normal")
        self.assertEqual(["TR"], result["filters"]["exclude_countries"])
        self.assertIn("moods", result["state"])

    def test_new_chat_does_not_inherit_country_from_previous_state(self):
        old_state = chat.new_state("normal")
        old_state["filters"]["country"] = "TR"
        result = chat.run("start", "Recommend me a film", "", old_state, "English", {}, "normal")
        self.assertNotIn("country", result["filters"])
        self.assertNotIn("countries", result["filters"])

    def test_merge_preserves_earlier_filters(self):
        merged = chat.merge(
            {"genres": ["Comedy"], "min_year": 1990},
            {"genres": ["Science Fiction"], "exclude_genres": ["Horror"], "country": "JP"},
        )
        self.assertEqual(
            {
                "genres": ["Comedy", "Science Fiction"],
                "exclude_genres": ["Horror"],
                "min_year": 1990,
                "country": "JP",
            },
            merged,
        )

    def test_country_and_countries_filters_replace_each_other(self):
        self.assertEqual(
            {"country": "TR"},
            chat.merge({"countries": ["US", "JP"]}, {"country": "TR"}),
        )
        self.assertEqual(
            {"countries": ["US", "JP"]},
            chat.merge({"country": "TR"}, {"countries": ["US", "JP"]}),
        )
        self.assertEqual({"country"}, chat.ui_slots({"countries": ["US", "JP"]}))

    def test_holiday_theme_survives_each_skipped_chat_question(self):
        phrase = "Romantik komedi, yılbaşı temalı"
        result = chat.run("start", phrase, "", {}, "Turkish", {}, "normal")
        self.assertIn("yılbaşı / Noel teması olsun", result["reply"])
        for slot in ("age", "person", "era", "country"):
            with self.subTest(slot=slot):
                self.assertEqual(slot, result["state"]["slot"])
                result = chat.run("answer", "", "skip", result["state"], "Turkish", {}, "normal")

        self.assertTrue(result["ready"])
        self.assertEqual(["Comedy", "Romance"], result["filters"]["genres"])
        self.assertTrue(result["filters"]["genres_all"])
        self.assertEqual(["yilbasi"], result["filters"]["required_themes"])
        self.assertNotIn("country", result["filters"])

    def test_holiday_phrases_parse_as_required_theme_and_all_genres(self):
        for phrase in (
            "Romantik komedi, yılbaşı temalı",
            "Romantik komedi, Noel",
            "Romantik komedi, Christmas",
            "Romantik komedi, New Year's Eve",
        ):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertEqual(["Comedy", "Romance"], filters["genres"])
                self.assertTrue(filters["genres_all"])
                self.assertEqual(["yilbasi"], filters["required_themes"])
                self.assertNotIn("country", filters)

    def test_halloween_animation_uses_halloween_theme_without_adding_horror(self):
        for phrase in (
            "cadılar bayramı temalı animasyon öner",
            "Halloween animation",
        ):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertEqual(["Animation"], filters["genres"])
                self.assertEqual(["halloween"], filters["required_themes"])
                self.assertNotIn("Horror", filters["genres"])
                self.assertNotIn("cadi", filters["required_themes"])

    def test_not_too_violent_sets_content_limits_not_series_exclusion(self):
        result = chat.parse_text("a short thriller, not too violent", GENRES)
        filters = result["filters"]

        self.assertEqual(["Thriller"], filters["genres"])
        self.assertEqual(100, filters["max_runtime"])
        self.assertEqual("PG-13", filters["max_cert"])
        self.assertEqual(["gore"], filters["exclude_themes"])
        self.assertNotIn("exclude_collections", filters)
        result = chat.run("start", "a short thriller, not too violent", "", {}, "English", {}, "normal")
        self.assertIn("age rating up to PG-13", result["reply"])
        self.assertIn("no: violence/gore", result["reply"])

    def test_user_can_remove_a_previously_required_holiday_theme(self):
        merged = chat.merge(
            {"required_themes": ["yilbasi"]},
            chat.parse_text("Yılbaşı teması olmasın", GENRES)["filters"],
        )
        self.assertNotIn("required_themes", merged)
        self.assertEqual(["yilbasi"], merged["exclude_themes"])

    def test_superhero_request_replaces_stale_holiday_filter_and_context(self):
        state = chat.new_state("normal")
        state["filters"] = {
            "genres": ["Comedy", "Romance"],
            "genres_all": True,
            "required_themes": ["yilbasi"],
        }
        state["moods"] = ["a Christmas holiday story", "romantik komedi, yılbaşı temalı"]
        state["said"] = ["romantik komedi, yılbaşı temalı"]

        result = chat.run(
            "refine", "Süperkahraman filmi öner", "", state, "Turkish", {}, "normal"
        )

        self.assertEqual(["superkahraman"], result["filters"]["required_themes"])
        self.assertNotIn("yilbasi", result["filters"]["required_themes"])
        self.assertNotIn("christmas", result["taste"].lower())
        self.assertNotIn("yılbaşı", result["said"].lower())

    def test_superhero_theme_accepts_turkish_and_english_spellings(self):
        for phrase in ("süperkahraman filmi", "süper kahraman filmi", "superhero movie", "super hero movie"):
            with self.subTest(phrase=phrase):
                self.assertEqual(
                    ["superkahraman"],
                    chat.parse_text(phrase, GENRES)["filters"]["required_themes"],
                )

    def test_actor_input_becomes_person_filter(self):
        with patch.object(chat.rec, "search_person", return_value=["Meryl Streep"]):
            state, found = self.absorb("person", "Meryl Streep")
        self.assertTrue(found)
        self.assertEqual("Meryl Streep", state["filters"]["person"])

    def test_director_input_becomes_person_filter(self):
        with patch.object(chat.rec, "search_person", return_value=["Christopher Nolan"]):
            state, found = self.absorb("person", "Christopher Nolan")
        self.assertTrue(found)
        self.assertEqual("Christopher Nolan", state["filters"]["person"])

    def test_age_15_becomes_pg13_cap(self):
        state, found = self.absorb("age", "15")
        self.assertTrue(found)
        self.assertEqual("PG-13", state["filters"]["max_cert"])

    def test_minimum_rating_is_parsed_into_filter(self):
        state, found = self.absorb("extra", "En az 7 puan olsun")
        self.assertTrue(found)
        self.assertEqual(7, state["filters"].get("min_rating"))
        self.assertNotIn("puan", " ".join(state["moods"]).lower())

    def test_unknown_answer_bilmiyorum_is_not_mood_or_filter(self):
        state, _ = self.absorb("mood", "Bilmiyorum")
        self.assertEqual({}, state["filters"])
        self.assertEqual([], state["moods"])

    def test_unknown_answer_fark_etmez_is_not_mood_or_filter(self):
        state, _ = self.absorb("mood", "Fark etmez")
        self.assertEqual({}, state["filters"])
        self.assertEqual([], state["moods"])

    def test_unknown_answer_onemli_degil_is_not_mood_or_filter(self):
        state, _ = self.absorb("mood", "Önemli değil")
        self.assertEqual({}, state["filters"])
        self.assertEqual([], state["moods"])

    def test_unknown_answer_sen_sec_is_not_mood_or_filter(self):
        state, _ = self.absorb("mood", "Sen seç")
        self.assertEqual({}, state["filters"])
        self.assertEqual([], state["moods"])

    def test_bilmiyorum_at_loved_slot_does_not_make_similar_to_query(self):
        with patch.object(chat.rec, "titles_search", return_value=[]):
            state, _ = self.absorb("loved", "Bilmiyorum")
        self.assertEqual({}, state["filters"])
        self.assertFalse(any("films similar to" in mood for mood in state["moods"]))

    def test_empty_answer_reasks_without_filter_or_taste_pollution(self):
        state = state_for("mood")
        result = chat.run("answer", "", "", state, "Turkish", {}, "normal")
        self.assertFalse(result["ready"])
        self.assertEqual({}, result["filters"])
        self.assertEqual("a well-loved, crowd-pleasing film", result["taste"])

    def test_initial_greeting_gets_friendly_reply_without_starting_filters(self):
        state = state_for("mood")
        result = chat.run(
            "answer", "naptın haciii", "", state, "Turkish", {}, "normal"
        )

        self.assertIn("İyiyim", result["reply"])
        self.assertIn("ne izlemek istersin", result["reply"].lower())
        self.assertFalse(result["ready"])
        self.assertEqual({}, result["filters"])
        self.assertEqual([], result["state"]["asked"])
        self.assertEqual("", result["state"]["slot"])
        self.assertNotIn("yaş", result["reply"].lower())

    def test_initial_off_topic_question_gets_scope_reply_without_filters(self):
        result = chat.run(
            "start", "Türkiye'nin başkenti neresi?", "", {},
            "Turkish", {}, "normal",
        )

        self.assertIn("yalnızca film ve dizi", result["reply"])
        self.assertFalse(result["ready"])
        self.assertEqual({}, result["filters"])
        self.assertEqual([], result["state"]["asked"])
        self.assertEqual("", result["state"]["slot"])
        self.assertNotIn("yaş", result["reply"].lower())

    def test_english_off_topic_question_gets_english_scope_reply(self):
        result = chat.run(
            "start", "What is the capital of France?", "", {},
            "English", {}, "normal",
        )

        self.assertIn("I can only help with movie and TV", result["reply"])
        self.assertEqual({}, result["filters"])
        self.assertEqual([], result["state"]["asked"])
        self.assertEqual("", result["state"]["slot"])

    def test_initial_film_request_enters_recommendation_flow(self):
        result = chat.run(
            "start", "Romantik komedi", "", {}, "Turkish", {}, "normal"
        )

        self.assertTrue(result["state"]["intent_checked"])
        self.assertEqual(["Comedy", "Romance"], result["filters"]["genres"])
        self.assertEqual("age", result["state"]["slot"])
        self.assertIn("Hangi yaş sınırı uygun?", result["reply"])

    def test_mood_only_kafa_dagitmak_is_retained_without_filter(self):
        state, found = self.absorb("mood", "Bugün biraz kafa dağıtmak istiyorum.")
        self.assertTrue(found)
        self.assertEqual({}, state["filters"])
        self.assertIn("kafa dağıtmak", " ".join(state["moods"]).lower())

    def test_mood_only_keyifli_is_retained_without_filter(self):
        state, found = self.absorb("mood", "Keyifli bir şey izlemek istiyorum.")
        self.assertTrue(found)
        self.assertEqual({}, state["filters"])
        self.assertIn("keyifli", " ".join(state["moods"]).lower())

    def test_mood_only_gerilim_is_not_converted_to_genre_only(self):
        state, found = self.absorb("mood", "Gerilimli bir şey olsun.")
        self.assertTrue(found)
        self.assertEqual({}, state["filters"])
        self.assertNotEqual("a well-loved, crowd-pleasing film", " ".join(state["moods"]))

    def test_skipping_every_question_uses_default_taste(self):
        result = chat.run("start", "", "", {}, "Turkish", {}, "normal")
        for _ in range(len(chat.FLOWS["normal"])):
            if result["ready"]:
                break
            result = chat.run("answer", "", "skip", result["state"], "Turkish", {}, "normal")
        self.assertTrue(result["ready"])
        self.assertEqual({}, result["filters"])
        self.assertEqual("a well-loved, crowd-pleasing film", result["taste"])

    def test_multiple_answers_preserve_filters_and_mood(self):
        state = chat.new_state("normal")
        answers = [
            ("genre", "Bilim kurgu"),
            ("genre", "Korku olmasın"),
            ("era", "2000 sonrası"),
            ("country", "Japonya"),
            ("mood", "Düşündürücü bir şey"),
        ]
        for slot, text in answers:
            state, found = self.absorb(slot, text, state)
            self.assertTrue(found, text)
        self.assertEqual(
            {
                "genres": ["Science Fiction"],
                "exclude_genres": ["Horror"],
                "min_year": 2001,
                "country": "JP",
            },
            state["filters"],
        )
        self.assertIn("Düşündürücü bir şey", state["moods"])

    def test_summary_mentions_filters_returned_for_recommendation(self):
        state = state_for("mood")
        result = chat.run(
            "refine",
            "Bilim kurgu, Japonya, 2000 sonrası",
            "",
            state,
            "Turkish",
            {},
            "normal",
        )
        self.assertEqual(
            {"genres": ["Science Fiction"], "min_year": 2001, "country": "JP"},
            result["filters"],
        )
        self.assertTrue(result["reply"].startswith("Anladım: "))
        self.assertIn("Bilim kurgu", result["reply"])
        self.assertIn("2001 ve sonrası", result["reply"])
        self.assertIn("Japonya", result["reply"])

    def test_acknowledgement_includes_active_ui_filters(self):
        state = state_for("mood")
        result = chat.run(
            "refine",
            "Japonya",
            "",
            state,
            "Turkish",
            {"min_year": 2000},
            "normal",
        )
        self.assertEqual({"min_year": 2000, "country": "JP"}, result["filters"])
        self.assertIn("2000", result["reply"])
        self.assertIn("Japonya", result["reply"])

    def test_all_skip_phrases_are_not_saved_in_mood_loved_or_person_slots(self):
        phrases = [
            "Bilmiyorum", "Yok", "Fark etmez", "Sen seç", "Aklıma gelmiyor", "Önemli değil",
            "I don't know", "None", "Doesn't matter", "You choose",
        ]
        for slot in ("mood", "why", "loved", "person"):
            for phrase in phrases:
                with self.subTest(slot=slot, phrase=phrase):
                    state = state_for(slot)
                    with patch.object(chat.rec, "titles_search") as title_search, patch.object(
                        chat.rec, "people_search"
                    ) as people_search:
                        found = chat.absorb(state, phrase, "", GENRES, refine=False)
                    self.assertTrue(found)
                    self.assertEqual({}, state["filters"])
                    self.assertEqual([], state["moods"])
                    self.assertEqual([], state["said"])
                    self.assertEqual([], state["seen"])
                    title_search.assert_not_called()
                    people_search.assert_not_called()

    def test_skip_chip_label_is_not_added_to_said(self):
        state = state_for("loved")
        self.assertTrue(chat.absorb(state, "Aklıma gelmiyor", "skip", GENRES, refine=False))
        self.assertEqual([], state["said"])
        self.assertEqual([], state["moods"])
        self.assertIn("why", state["skipped"])

    def test_undecided_flow_skips_why_when_loved_is_skipped(self):
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search"
        ) as title_search:
            first = chat.run("start", "", "", {}, "Turkish", {}, "undecided")
            self.assertEqual("loved", first["state"]["slot"])
            second = chat.run("answer", "I don't know", "", first["state"], "Turkish", {}, "undecided")
        self.assertEqual("mood", second["state"]["slot"])
        self.assertIn("why", second["state"]["skipped"])
        self.assertEqual([], second["state"]["moods"])
        self.assertEqual([], second["state"]["said"])
        title_search.assert_not_called()

    def test_normal_flow_skip_advances_without_saving_answer(self):
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}):
            first = chat.run("start", "", "", {}, "Turkish", {}, "normal")
            self.assertEqual("mood", first["state"]["slot"])
            second = chat.run("answer", "Bilmiyorum", "", first["state"], "Turkish", {}, "normal")
        self.assertEqual("age", second["state"]["slot"])
        self.assertEqual([], second["state"]["moods"])
        self.assertEqual([], second["state"]["said"])

    def test_invalid_loved_title_reasks_loved_without_saving_text(self):
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search", return_value=[]
        ):
            first = chat.run("start", "", "", {}, "English", {}, "undecided")
            result = chat.run("answer", "A made up title", "", first["state"], "English", {}, "undecided")
        self.assertFalse(result["ready"])
        self.assertEqual("loved", result["state"]["slot"])
        self.assertEqual([], result["state"]["moods"])
        self.assertEqual([], result["state"]["said"])

    def test_matched_loved_title_enables_why_question(self):
        title = {"id": "movie-1", "title": "Amelie"}
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search", return_value=[title]
        ), patch.object(chat.rec, "film_blurb", return_value="Amelie (2001): A Parisian story."):
            first = chat.run("start", "", "", {}, "English", {}, "undecided")
            result = chat.run("answer", "Amelie", "", first["state"], "English", {}, "undecided")
        self.assertTrue(result["state"]["loved_matched"])
        self.assertEqual("why", result["state"]["slot"])
        self.assertEqual(["movie-1"], result["exclude_ids"])
        self.assertTrue(any("films like Amelie" in mood for mood in result["state"]["moods"]))

    def test_action_favorite_uses_tmdb_genres_for_why_chips_and_records_choice(self):
        title = {"id": "movie-123", "title": "Iron Man"}
        profile = {
            "id": "movie-123",
            "title": "Iron Man",
            "year": 2008,
            "genres": ["Action", "Science Fiction"],
            "keywords": ["superhero", "technology"],
            "overview": "A technology entrepreneur builds an armored suit.",
        }
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search", return_value=[title]
        ), patch.object(
            chat.rec, "favorite_movie_profile", return_value=profile
        ):
            first = chat.run("start", "", "", {}, "English", {}, "undecided")
            loved = chat.run(
                "answer", "Iron Man", "", first["state"], "English", {}, "undecided"
            )
            labels = {chip["label"] for chip in loved["chips"]}
            self.assertIn("💥 Action scenes", labels)
            self.assertIn("🦸 The hero's charisma", labels)
            self.assertIn("✨ Visual effects", labels)
            self.assertIn("🤖 Technology", labels)
            self.assertIn("🤷 Doesn't matter", labels)
            self.assertIn("🎲 Choose for me", labels)

            selected = chat.run(
                "answer",
                "💥 Action scenes",
                "why:action-scenes",
                loved["state"],
                "English",
                {},
                "undecided",
            )
        self.assertIn(
            "action scenes, stunts, and fight choreography",
            selected["taste"],
        )

    def test_unknown_favorite_genre_keeps_general_why_options(self):
        title = {"id": "movie-unknown", "title": "Uncatalogued"}
        profile = {
            "id": "movie-unknown",
            "title": "Uncatalogued",
            "year": None,
            "genres": [],
            "keywords": [],
            "overview": "",
        }
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search", return_value=[title]
        ), patch.object(
            chat.rec, "favorite_movie_profile", return_value=profile
        ):
            first = chat.run("start", "", "", {}, "English", {}, "undecided")
            loved = chat.run(
                "answer", "Uncatalogued", "", first["state"], "English", {}, "undecided"
            )
        self.assertIn("💗 The emotions", {chip["label"] for chip in loved["chips"]})
        self.assertIn("🤷 Doesn't matter", {chip["label"] for chip in loved["chips"]})
        self.assertIn("🎲 Choose for me", {chip["label"] for chip in loved["chips"]})

    def test_favorite_movie_profile_uses_cached_tmdb_genres_and_keywords(self):
        chat.rec.favorite_movie_profile.cache_clear()
        self.addCleanup(chat.rec.favorite_movie_profile.cache_clear)
        with patch.object(chat.rec, "_index", None), patch.object(
            chat.rec, "web_status", return_value="ok"
        ), patch.object(
            chat.rec,
            "tmdb_get",
            side_effect=[
                {"results": [{"id": 123, "title": "Iron Man"}]},
                {
                    "id": 123,
                    "title": "Iron Man",
                    "release_date": "2008-05-02",
                    "genres": [{"name": "Action"}],
                    "keywords": {"keywords": [{"name": "superhero"}, {"name": "technology"}]},
                    "overview": "A technology entrepreneur builds an armored suit.",
                },
            ],
        ) as tmdb_get:
            profile = chat.rec.favorite_movie_profile("Iron Man")
        self.assertEqual(["Action"], profile["genres"])
        self.assertEqual(["superhero", "technology"], profile["keywords"])
        self.assertEqual(2008, profile["year"])
        tmdb_get.assert_any_call("/search/movie", query="Iron Man")
        tmdb_get.assert_any_call("/movie/123", append_to_response="keywords")

    def test_why_answer_after_matched_title_moves_to_mood(self):
        title = {"id": "movie-1", "title": "Amelie"}
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}), patch.object(
            chat.rec, "titles_search", return_value=[title]
        ), patch.object(chat.rec, "film_blurb", return_value="Amelie (2001): A Parisian story."):
            first = chat.run("start", "", "", {}, "English", {}, "undecided")
            loved = chat.run("answer", "Amelie", "", first["state"], "English", {}, "undecided")
            why = chat.run("answer", "The characters", "", loved["state"], "English", {}, "undecided")
        self.assertEqual("mood", why["state"]["slot"])
        self.assertTrue(any("The characters" in mood for mood in why["state"]["moods"]))

    def test_year_phrases_have_distinct_inclusive_and_exclusive_bounds(self):
        cases = {
            "2000 yılından sonra": {"min_year": 2001},
            "2000 sonrası": {"min_year": 2001},
            "2000 ve sonrası": {"min_year": 2000},
            "2000 yılından itibaren": {"min_year": 2000},
            "2000 yılında": {"min_year": 2000, "max_year": 2000},
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(expected, chat.parse_text(phrase, GENRES)["filters"])

    def test_decade_and_explicit_year_range_parsing_are_preserved(self):
        self.assertEqual(
            {"min_year": 1990, "max_year": 1999},
            chat.parse_text("90'lardan", GENRES)["filters"],
        )
        self.assertEqual(
            {"min_year": 1995, "max_year": 2010},
            chat.parse_text("1995-2010", GENRES)["filters"],
        )

    def test_minimum_rating_phrases_are_parsed(self):
        cases = [
            "En az 7 puan", "7 ve üzeri puan", "TMDB puanı en az 7", "Rating at least 7",
            "7+ rating", "Minimum rating 7",
        ]
        for phrase in cases:
            with self.subTest(phrase=phrase):
                result = chat.parse_text(phrase, GENRES)
                self.assertEqual(7.0, result["filters"].get("min_rating"))
                state, found = self.absorb("extra", phrase)
                self.assertTrue(found)
                self.assertEqual(7.0, state["filters"].get("min_rating"))
                self.assertFalse(any("rating" in mood.lower() or "puan" in mood.lower() for mood in state["moods"]))

    def test_invalid_minimum_ratings_are_not_accepted_or_stored_as_taste(self):
        for phrase in ("Minimum rating 11", "Rating -1", "Rating 10.5"):
            with self.subTest(phrase=phrase):
                state, found = self.absorb("extra", phrase)
                self.assertFalse(found)
                self.assertNotIn("min_rating", state["filters"])
                self.assertEqual([], state["moods"])
                self.assertEqual([], state["said"])

    def test_explicit_imdb_rating_is_unsupported_and_explained(self):
        phrase = "IMDb puanı en az 7 olsun."
        parsed = chat.parse_text(phrase, GENRES)
        self.assertNotIn("min_rating", parsed["filters"])
        self.assertEqual(["imdb_rating"], parsed["unsupported"])

        result = chat.run("refine", phrase, "", state_for(""), "Turkish", {}, "normal")
        self.assertNotIn("min_rating", result["filters"])
        self.assertIn("IMDb puanına göre filtreleme desteklenmiyor", result["reply"])
        self.assertIn("TMDB puanını kullanıyor", result["reply"])
        self.assertNotIn("..", result["reply"])

    def test_tmdb_and_providerless_rating_use_tmdb_and_acknowledge_source(self):
        cases = (
            "TMDB puanı en az 7 olsun.",
            "En az 7 puanlı filmler olsun.",
        )
        for phrase in cases:
            with self.subTest(phrase=phrase):
                parsed = chat.parse_text(phrase, GENRES)
                self.assertEqual(7.0, parsed["filters"].get("min_rating"))
                self.assertEqual("tmdb", parsed["rating_source"])
                result = chat.run("refine", phrase, "", state_for(""), "Turkish", {}, "normal")
                self.assertEqual(7.0, result["filters"].get("min_rating"))
                self.assertIn("TMDB puanı en az 7.0", result["reply"])

    def test_age_phrases_are_detected_in_initial_messages(self):
        expected = {
            "15": "PG-13", "onbeş": "PG-13", "on beş yaşındayım": "PG-13",
            "15 yaşındayım": "PG-13", "fifteen": "PG-13", "13+": "PG-13",
        }
        with patch.object(chat.rec, "facets", return_value={"genres": GENRES}):
            for phrase, cap in expected.items():
                with self.subTest(phrase=phrase):
                    result = chat.run("start", phrase, "", {}, "Turkish", {}, "normal")
                    self.assertEqual(cap, result["filters"].get("max_cert"))
                    self.assertIn("age", result["state"]["asked"])
            adult = chat.run("start", "18+", "", {}, "English", {}, "normal")
        self.assertNotIn("max_cert", adult["filters"])
        self.assertIn("age", adult["state"]["asked"])

    def test_bare_on_is_an_age_only_inside_the_age_question(self):
        self.assertNotIn("age", chat.parse_text("on", GENRES)["hits"])
        self.assertNotIn("max_cert", chat.parse_text("I watched this on TV", GENRES)["filters"])
        state, found = self.absorb("age", "on")
        self.assertTrue(found)
        self.assertEqual("PG", state["filters"]["max_cert"])
        unrelated, found = self.absorb("age", "I watch movies on TV")
        self.assertFalse(found)
        self.assertNotIn("max_cert", unrelated["filters"])

    def test_chin_and_cin_theme_are_disambiguated(self):
        jinn = chat.parse_text("Cin olmasın", GENRES)["filters"]
        self.assertEqual(["cin"], jinn.get("exclude_themes"))
        self.assertNotIn("country", jinn)

        china = chat.parse_text("Çin filmi istiyorum", GENRES)["filters"]
        self.assertEqual("CN", china.get("country"))

        jinn_adjective = chat.parse_text("Cinli film istemiyorum", GENRES)["filters"]
        self.assertEqual(["cin"], jinn_adjective.get("exclude_themes"))
        self.assertNotIn("country", jinn_adjective)

    def test_cin_haric_and_cin_iceren_filmler_are_jinn_exclusions(self):
        for phrase in (
            "Cin hariç",
            "Cin olmasın",
            "Cin içeren film istemiyorum",
        ):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertEqual(["cin"], filters.get("exclude_themes"))
                self.assertNotIn("country", filters)

    def test_china_country_uses_country_filter_not_jinn_theme(self):
        for phrase in ("Çin filmi istiyorum", "Çin yapımı filmler"):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertEqual("CN", filters.get("country"))
                self.assertNotIn("exclude_themes", filters)

    def test_romantic_comedy_variants_include_both_genres(self):
        for phrase in (
            "Romantik komedi istiyorum",
            "Rom-com",
            "romantic comedy",
        ):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertEqual(["Comedy", "Romance"], filters["genres"])

    def test_romance_and_comedy_parse_as_separate_single_genres(self):
        romance = chat.parse_text("Romantik filmler", GENRES)["filters"]
        comedy = chat.parse_text("Komedi filmleri", GENRES)["filters"]
        self.assertEqual(["Romance"], romance["genres"])
        self.assertNotIn("genres_all", romance)
        self.assertEqual(["Comedy"], comedy["genres"])
        self.assertNotIn("genres_all", comedy)

    def test_turkish_violence_aversion_sets_supported_gore_exclusion(self):
        for phrase in ("Şiddet istemiyorum", "Şiddet olmasın", "Kanlı sahneler olmasın"):
            with self.subTest(phrase=phrase):
                filters = chat.parse_text(phrase, GENRES)["filters"]
                self.assertIn("gore", filters.get("exclude_themes", []))

    def test_panel_removed_genre_is_not_restored_by_chat_state(self):
        state = chat.new_state("normal")
        state["filters"] = {"genres": ["Comedy", "Romance"], "genres_all": True}
        state["ui_filter_keys"] = ["genres"]

        result = chat.run(
            "answer",
            "",
            "",
            state,
            "English",
            {"genres": ["Comedy"]},
            "normal",
        )

        self.assertEqual(["Comedy"], result["filters"]["genres"])

    def test_romantic_comedy_with_new_year_theme_does_not_raise(self):
        phrase = "ben romantik komedi olup hem de yılbaşı teması olsun istiyorum"
        parsed = chat.parse_text(phrase, GENRES)
        result = chat.run("start", phrase, "", {}, "Turkish", {}, "normal")

        self.assertEqual(["Comedy", "Romance"], parsed["filters"]["genres"])
        self.assertNotIn("Horror", parsed["filters"]["genres"])
        self.assertEqual(["yilbasi"], parsed["filters"]["required_themes"])
        self.assertEqual(["Comedy", "Romance"], result["filters"]["genres"])
        self.assertTrue(result["filters"]["genres_all"])
        self.assertEqual(["yilbasi"], result["filters"]["required_themes"])
        self.assertIn("Komedi + Romantik", result["reply"])
        self.assertNotIn("Korku", result["reply"])

    def test_english_and_turkish_genre_negation_stays_an_exclusion(self):
        self.assertEqual(["Animation"], chat.parse_text("No animation", GENRES)["filters"]["exclude_genres"])
        self.assertEqual(
            ["Animation"],
            chat.parse_text("Animation istemiyorum", GENRES)["filters"]["exclude_genres"],
        )

    def test_country_and_era_clear_phrases_remove_existing_filters(self):
        country_state = state_for("country")
        country_state["filters"] = {
            "country": "JP",
            "countries": ["JP"],
            "exclude_countries": ["TR"],
        }
        self.assertTrue(chat.absorb(country_state, "Ülke seçmedim", "", GENRES, refine=False))
        self.assertNotIn("country", country_state["filters"])
        self.assertNotIn("countries", country_state["filters"])
        self.assertNotIn("exclude_countries", country_state["filters"])
        self.assertEqual([], country_state["said"])

        era_state = state_for("era")
        era_state["filters"] = {"min_year": 1990, "max_year": 1999}
        self.assertTrue(chat.absorb(era_state, "Dönem fark etmez", "", GENRES, refine=False))
        self.assertNotIn("min_year", era_state["filters"])
        self.assertNotIn("max_year", era_state["filters"])
        self.assertEqual([], era_state["said"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
