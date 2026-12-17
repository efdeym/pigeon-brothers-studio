```python
import io
import importlib
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_recommender_passes import rec


BACKEND_DIR = Path(__file__).resolve().parents[1]


def candidate(title_id, genres="Comedy", country="US", cert="PG", person=""):
    return {
        "id": title_id,
        "tmdb_id": 1,
        "title": title_id,
        "year": 2020,
        "type": "movie",
        "rating": 7.0,
        "runtime": 90,
        "genres": genres,
        "countries": country,
        "country_names": country,
        "director": "",
        "cast": "",
        "_p": rec.norm_text(person),
        "cert": cert,
        "overview": "An overview long enough for a deterministic filter test.",
        "score": 0.9,
    }


def load_main_without_database_side_effects():
    db = types.ModuleType("db")
    db.init = lambda: None
    db.excluded_ids = lambda: set()
    db.items = lambda action: []

    ollama = types.ModuleType("ollama")

    config = types.ModuleType("config")
    config.EMBED_MODEL = "unused-test-model"
    config.KEEP_ALIVE = ""
    config.OMDB_API_KEY = ""
    config.TMDB_API_KEY = ""

    stubs = {
        "config": config,
        "db": db,
        "ollama": ollama,
        "numpy": rec.np,
        "recommender": rec,
    }

    with patch.dict(sys.modules, stubs):
        sys.modules.pop("main", None)
        return importlib.import_module("main")


main = load_main_without_database_side_effects()


class FilterRelaxationTests(unittest.TestCase):

    def setUp(self):
        self.old_has_certs = rec._has_certs
        rec._has_certs = True
        self.addCleanup(setattr, rec, "_has_certs", self.old_has_certs)

    def catalog_search(self, titles):
        def search(_vec, filters, exclude, k):
            return [
                title for title in titles
                if title["id"] not in exclude and rec.passes(title, filters)
            ][:k]

        return search

    def test_sufficient_candidates_do_not_relax_filters(self):
        titles = [
            candidate("movie-1", genres="Science Fiction"),
            candidate("movie-2", genres="Science Fiction"),
        ]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, used_web, _ = rec.gather(
                [0.0],
                {"genres": ["Science Fiction"]},
                set(),
                set(),
                need=2,
                use_web=False,
            )

        self.assertEqual(
            ["movie-1", "movie-2"],
            [item["id"] for item in found],
        )
        self.assertEqual([], dropped)
        self.assertFalse(used_web)

    def test_soft_relaxation_uses_declared_order_and_dropped_names(self):
        titles = [candidate("movie-1")]
        observed_filters = []

        def search(_vec, filters, _exclude, _k):
            observed_filters.append(dict(filters))

            if "max_year" in filters:
                return [titles[0]]

            return [titles[0], candidate("movie-2")]

        filters = {
            "genres": ["Science Fiction"],
            "min_rating": 8,
            "max_runtime": 90,
            "min_year": 2010,
            "max_year": 2020,
        }

        with patch.object(rec, "search", side_effect=search):
            found, dropped, _, _ = rec.gather(
                [0.0],
                filters,
                {"min_rating", "min_year"},
                set(),
                need=2,
                use_web=False,
            )

        self.assertEqual(["genres", "max_year"], dropped)
        self.assertEqual(
            ["movie-1", "movie-2"],
            [item["id"] for item in found],
        )
        self.assertEqual(
            ["genres", "min_year", "max_year"],
            [key for key in rec.SOFT],
        )
        self.assertEqual(
            {"min_rating", "max_runtime", "min_year"},
            set(observed_filters[-1]),
        )

    def test_chat_genre_request_relaxes_when_no_matches_exist(self):
        titles = [candidate("movie-comedy", genres="Comedy")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"genres": ["Science Fiction"]},
                set(),
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual(["genres"], dropped)
        self.assertEqual(["movie-comedy"], [item["id"] for item in found])

    def test_panel_locked_runtime_is_not_relaxed(self):
        titles = [candidate("movie-long", genres="Comedy")]
        titles[0]["runtime"] = 120

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"max_runtime": 90},
                {"max_runtime"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_panel_locked_genre_is_not_relaxed(self):
        titles = [candidate("movie-comedy", genres="Comedy")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"genres": ["Science Fiction"]},
                {"genres"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_country_filter_is_not_relaxed(self):
        titles = [candidate("movie-france", country="FR")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"country": "JP"},
                {"country"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_age_filter_is_not_relaxed(self):
        titles = [candidate("movie-r", cert="R")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"max_cert": "PG-13"},
                {"max_cert"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_person_filter_is_not_relaxed(self):
        titles = [candidate("movie-other-person", person="Other Person")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"person": "Requested Person"},
                {"person"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_excluded_horror_never_returns_when_soft_filters_relax(self):
        titles = [candidate("movie-horror", genres="Horror")]

        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {
                    "genres": ["Science Fiction"],
                    "exclude_genres": ["Horror"],
                },
                set(),
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual([], found)
        self.assertEqual(["genres"], dropped)

    def recommend_with_mocked_pipeline(self, body, gather_result):
        chosen = list(gather_result[0][:1])

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "gather", return_value=gather_result
        ) as gather, patch.object(
            rec, "choose", return_value=("Intro", chosen)
        ) as choose, patch.object(
            rec,
            "localize_picks",
            side_effect=lambda picks, _lang, _model: picks,
        ) as localize, patch.object(
            rec,
            "card",
            side_effect=lambda item, _i, required_actor=None, lang="English": {
                "id": item["id"],
                "source": item.get("source", "local"),
            },
        ) as card:

            self.last_choose = choose
            self.last_localize = localize
            self.last_card = card

            result = main.recommend(body)

        return result, gather

    def test_api_relaxed_and_dropped_match_gather_output(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
        )

        candidate_result = candidate("movie-1")

        result, _ = self.recommend_with_mocked_pipeline(
            body,
            ([candidate_result], ["genres", "min_year"], False, "off"),
        )

        self.assertTrue(result["relaxed"])
        self.assertEqual(["genres", "min_year"], result["dropped"])

    def test_api_does_not_claim_relaxation_when_no_filters_dropped(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
        )

        result, _ = self.recommend_with_mocked_pipeline(
            body,
            ([candidate("movie-1")], [], False, "off"),
        )

        self.assertFalse(result["relaxed"])
        self.assertEqual([], result["dropped"])

    def test_latest_user_language_controls_display_not_search_filters(self):
        body = main.RecommendIn(
            mode="mood",
            text="romantic comedy",
            said="romantik komedi",
            lang="English",
            count=1,
        )

        _, gather = self.recommend_with_mocked_pipeline(
            body,
            ([candidate("movie-1")], [], False, "off"),
        )

        self.assertEqual("Turkish", self.last_choose.call_args.args[4])
        self.assertEqual("Turkish", self.last_localize.call_args.args[1])
        self.assertEqual("Turkish", self.last_card.call_args.kwargs["lang"])
        self.assertEqual({}, gather.call_args.args[1])
        self.assertNotIn("country", gather.call_args.args[1])
        self.assertNotIn("original_language", gather.call_args.args[1])

    def test_plain_english_request_has_no_country_filter_when_ui_language_is_turkish(self):
        body = main.RecommendIn(
            mode="mood",
            text="Recommend me a film",
            lang="Turkish",
            count=1,
        )

        _, gather = self.recommend_with_mocked_pipeline(
            body,
            ([candidate("movie-1")], [], False, "off"),
        )

        self.assertEqual({}, gather.call_args.args[1])

    def test_chat_endpoint_hides_internal_state_errors_and_logs_them(self):
        body = main.ChatIn(
            text="türk olmasın",
            lang="Turkish",
        )

        with self.assertLogs(main.logger, level="ERROR"), patch.object(
            main.chat,
            "run",
            side_effect=KeyError("moods"),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.chat_endpoint(body)

        self.assertEqual(500, raised.exception.status_code)
        self.assertNotIn("moods", raised.exception.detail)
        self.assertNotIn("Film index not ready", raised.exception.detail)

    def test_chat_endpoint_requires_structured_filter_parsing(self):
        body = main.ChatIn(
            text="recommend a comedy",
            lang="English",
        )

        with self.assertLogs(main.logger, level="ERROR"), patch.object(
            main.chat,
            "run",
            side_effect=main.chat.StructuredFilterError(
                "internal parser detail"
            ),
        ) as run:
            with self.assertRaises(main.HTTPException) as raised:
                main.chat_endpoint(body)

        self.assertEqual(503, raised.exception.status_code)
        self.assertNotIn("internal parser detail", raised.exception.detail)
        self.assertTrue(run.call_args.kwargs["strict_structured"])

    def test_old_turkish_transcript_does_not_override_undetected_new_message(self):
        body = main.RecommendIn(
            mode="mood",
            text="adventure",
            said="romantik komedi ; adventure",
            count=1,
        )

        self.recommend_with_mocked_pipeline(
            body,
            ([candidate("movie-1")], [], False, "off"),
        )

        self.assertEqual("English", self.last_choose.call_args.args[4])

    def test_panel_locked_filters_override_chat_values_and_remain_locked(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
            filters=main.Filters(
                genres=["Science Fiction"],
                min_year=2000,
                max_runtime=100,
            ),
            locked=main.Filters(
                genres=["Comedy"],
                country="JP",
                max_cert="PG-13",
            ),
        )

        result, gather = self.recommend_with_mocked_pipeline(
            body,
            ([candidate("movie-1", country="JP", cert="PG-13")], [], False, "off"),
        )

        args = gather.call_args.args
        effective_filters, locked_keys = args[1], args[2]

        self.assertEqual(["Comedy"], effective_filters["genres"])
        self.assertEqual(2000, effective_filters["min_year"])
        self.assertEqual(100, effective_filters["max_runtime"])
        self.assertEqual("JP", effective_filters["country"])
        self.assertEqual("PG-13", effective_filters["max_cert"])

        self.assertTrue(
            {"genres", "country", "max_cert"}.issubset(locked_keys)
        )
        self.assertEqual([], result["dropped"])

    def test_chat_requested_filters_are_locked_from_automatic_relaxation(self):
        body = main.RecommendIn(
            mode="mood",
            text="romantic comedy, Christmas, Emma Watson",
            count=1,
            filters=main.Filters(
                genres=["Comedy", "Romance"],
                country="US",
                required_themes=["yilbasi"],
                person="Emma Watson",
                person_role="cast",
            ),
        )

        matching = candidate(
            "movie-1",
            genres="Comedy|Romance",
            country="US",
            person="Emma Watson",
        )
        matching["cast"] = "Emma Watson"
        matching["_matched_themes"] = ["yilbasi"]

        _, gather = self.recommend_with_mocked_pipeline(
            body,
            ([matching], [], False, "off"),
        )

        locked_keys = gather.call_args.args[2]

        self.assertTrue(
            {
                "genres",
                "country",
                "required_themes",
                "person",
                "person_role",
            }.issubset(locked_keys)
        )

    def test_fast_swap_keeps_actor_filter_and_returns_only_available_matches(self):
        body = main.RecommendIn(
            mode="mood",
            text="Cem Yılmaz filmleri",
            count=3,
            fast_swap=True,
            filters=main.Filters(
                person="Cem Yılmaz",
                person_role="cast",
                exclude_collections=["Harry Potter"],
            ),
        )

        matching = candidate("movie-cem", person="Cem Yılmaz")
        matching["title"] = "One Cem Yılmaz Film"
        matching["cast"] = "Cem Yılmaz|Another Actor"

        output = io.StringIO()

        with redirect_stdout(output), patch.object(
            rec, "_collection_movie_ids", return_value=(999,)
        ):
            result, gather = self.recommend_with_mocked_pipeline(
                body,
                ([matching], [], False, "off"),
            )

        effective = gather.call_args.args[1]

        self.assertEqual("Cem Yılmaz", effective["person"])
        self.assertEqual("cast", effective["person_role"])
        self.assertEqual(
            ["Harry Potter"],
            effective["exclude_collections"],
        )
        self.assertEqual(1, len(result["picks"]))
        self.assertIn("One Cem Yılmaz Film", result["intro"])
        self.assertIn('"person": "Cem Yılmaz"', output.getvalue())
        self.assertIn('"person_role": "cast"', output.getvalue())
        self.assertIn(
            '"exclude_collections": ["Harry Potter"]',
            output.getvalue(),
        )

    def test_unknown_series_exclusion_stops_search_and_requests_clarification(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(
                genres=["Comedy"],
                exclude_collections=["unfamiliar phrase"],
            ),
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "_collection_movie_ids", return_value=()
        ), patch.object(
            rec, "gather"
        ) as gather:

            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual(
            "UNRESOLVED_EXCLUSIONS",
            raised.exception.detail["code"],
        )
        self.assertEqual(
            ["unfamiliar phrase"],
            raised.exception.detail["unresolved_exclusions"],
        )
        gather.assert_not_called()

    def test_unknown_excluded_actor_stops_search_and_requests_clarification(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(
                exclude_persons=["Unlisted Actor"],
            ),
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "local_person_match", return_value=None
        ), patch.object(
            rec, "gather"
        ) as gather:

            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual(
            ["Unlisted Actor"],
            raised.exception.detail["unresolved_people"],
        )
        gather.assert_not_called()

    def test_tmdb_resolves_excluded_actor_missing_from_local_metadata(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(
                exclude_persons=["Zendaya"],
            ),
        )

        local_candidate = candidate("movie-local")
        local_candidate["tmdb_id"] = 778

        with patch.object(
            rec, "local_person_match", return_value=None
        ), patch.object(
            rec,
            "excluded_person_movie_ids",
            return_value=("Zendaya", (777,)),
            create=True,
        ):
            result, gather = self.recommend_with_mocked_pipeline(
                body,
                ([local_candidate], [], False, "off"),
            )

        self.assertEqual(
            ["movie-local"],
            [pick["id"] for pick in result["picks"]],
        )

        effective_filters = gather.call_args.args[1]

        self.assertEqual(
            ["Zendaya"],
            effective_filters["exclude_persons"],
        )
        self.assertEqual(
            [777],
            effective_filters["exclude_person_movie_ids"],
        )

    def test_swap_final_check_drops_excluded_actor_even_if_gather_returns_it(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            fast_swap=True,
            filters=main.Filters(
                exclude_persons=["Zendaya"],
            ),
        )

        contradictory = candidate("movie-123")
        contradictory["cast"] = "Robert Pattinson|Zendaya"

        with patch.object(
            rec, "local_person_match", return_value="Zendaya"
        ), patch.object(
            rec, "_collection_movie_ids", return_value=()
        ):
            with self.assertRaises(main.HTTPException) as raised:
                self.recommend_with_mocked_pipeline(
                    body,
                    ([contradictory], [], False, "off"),
                )

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("NO_MATCH", raised.exception.detail["code"])

    def test_tmdb_web_source_is_never_returned_even_in_fast_swap(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            fast_swap=True,
        )

        outside_catalog = candidate("movie-123")
        outside_catalog["source"] = "web"

        with self.assertRaises(main.HTTPException) as raised:
            self.recommend_with_mocked_pipeline(
                body,
                ([outside_catalog], [], True, "ok"),
            )

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("NO_MATCH", raised.exception.detail["code"])

    def test_series_lookup_error_is_logged_but_not_exposed(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(
                exclude_collections=["Harry Potter"],
            ),
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec,
            "_collection_movie_ids",
            side_effect=rec.CollectionLookupError(
                "private TMDB failure detail"
            ),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual(
            "UNRESOLVED_EXCLUSIONS",
            raised.exception.detail["code"],
        )
        self.assertNotIn(
            "private TMDB failure detail",
            raised.exception.detail,
        )

    def test_empty_candidates_map_to_no_match_api_error(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "gather", return_value=([], [], False, "off")
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual(
            {
                "code": "NO_MATCH",
                "web": "off",
                "relaxed": False,
                "dropped": [],
            },
            raised.exception.detail,
        )

    def test_no_shared_actor_movie_returns_explicit_error_without_dropping_filter(self):
        actors = ["Cem Yılmaz", "Yılmaz Erdoğan"]

        body = main.RecommendIn(
            mode="mood",
            text="films featuring both actors",
            count=1,
            filters=main.Filters(
                persons=actors,
                persons_all=True,
                person_role="cast",
            ),
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="films featuring both actors"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec,
            "gather",
            return_value=([], [], False, "ok"),
        ) as gather:

            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual(
            "ACTORS_NO_COMMON_MOVIES",
            raised.exception.detail["code"],
        )
        self.assertEqual(actors, raised.exception.detail["actors"])
        self.assertEqual(actors, gather.call_args.args[1]["persons"])
        self.assertTrue(gather.call_args.args[1]["persons_all"])

    def test_turkish_response_language_does_not_add_country_and_theme_no_match_is_explicit(self):
        body = main.RecommendIn(
            mode="mood",
            text="romantic comedy Christmas",
            lang="Turkish",
            count=1,
            filters=main.Filters(
                genres=["Comedy", "Romance"],
                genres_all=True,
                required_themes=["yilbasi"],
            ),
        )

        output = io.StringIO()

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value=body.text
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec,
            "gather",
            return_value=([], [], False, "ok"),
        ) as gather, redirect_stdout(output):

            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        effective = gather.call_args.args[1]

        self.assertNotIn("country", effective)
        self.assertEqual(
            ["yilbasi"],
            effective["required_themes"],
        )
        self.assertEqual(
            ["Comedy", "Romance"],
            effective["genres"],
        )
        self.assertEqual(
            "THEME_NO_MATCH",
            raised.exception.detail["code"],
        )
        self.assertIn(
            "genres",
            raised.exception.detail["relaxable"],
        )
        self.assertIn(
            '"required_themes": ["yilbasi"]',
            output.getvalue(),
        )
        self.assertNotIn('"country"', output.getvalue())

    def test_local_search_failure_maps_to_service_unavailable(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
        )

        with patch.object(
            rec, "pick_model", return_value="mock-model"
        ), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "gather", side_effect=RuntimeError("index unavailable")
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(503, raised.exception.status_code)
        self.assertEqual(
            "I couldn't access the film library just now. Please try again.",
            raised.exception.detail,
        )

    def test_health_exposes_web_reason_expected_by_frontend(self):
        with patch.object(
            rec, "index_size", return_value=0
        ), patch.object(
            rec, "has_certs", return_value=False
        ), patch.object(
            rec, "pick_model", return_value=None
        ), patch.object(
            rec, "web_status", return_value="no_key"
        ):
            result = main.health()

        self.assertEqual("no_key", result.get("web_reason"))
        self.assertFalse(result["web_ready"])
        self.assertEqual(
            {
                "model",
                "titles",
                "has_certs",
                "web_ready",
                "web_reason",
            },
            set(result),
        )

    def test_health_reports_ready_and_offline_without_claiming_false_readiness(self):
        with patch.object(
            rec, "index_size", return_value=10
        ), patch.object(
            rec, "has_certs", return_value=True
        ), patch.object(
            rec, "pick_model", return_value="test-model"
        ):
            with patch.object(
                rec, "web_status", return_value="ok"
            ):
                ready = main.health()

            with patch.object(
                rec, "web_status", return_value="offline"
            ):
                offline = main.health()

        self.assertEqual("ok", ready["web_reason"])
        self.assertTrue(ready["web_ready"])

        self.assertEqual("offline", offline["web_reason"])
        self.assertFalse(offline["web_ready"])

        for result in (ready, offline):
            self.assertEqual("test-model", result["model"])
            self.assertEqual(10, result["titles"])
            self.assertTrue(result["has_certs"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
```
