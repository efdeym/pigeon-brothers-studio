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

    def test_watch_provider_proxy_uses_tmdb_region_and_priority(self):
        providers = [
            {"provider_id": 8, "provider_name": "Netflix", "display_priority": 1},
            {"provider_id": 119, "provider_name": "Prime Video", "display_priority": 2},
        ]
        with patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", return_value={"results": providers}
        ) as tmdb_get:
            result = main.watch_providers("TR")

        self.assertEqual(providers, result)
        tmdb_get.assert_called_once_with(
            "/watch/providers/movie", watch_region="TR", language="tr-TR"
        )

    def test_company_proxy_uses_tmdb_company_search(self):
        companies = [{"id": 3, "name": "Pixar", "logo_path": "/pixar.png"}]
        with patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", return_value={"results": companies}
        ) as tmdb_get:
            result = main.companies("Pixar")

        self.assertEqual(companies, result)
        tmdb_get.assert_called_once_with("/search/company", query="Pixar")

    def test_sufficient_candidates_do_not_relax_filters(self):
        titles = [candidate("movie-1", genres="Science Fiction"),
                  candidate("movie-2", genres="Science Fiction")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, used_web, _ = rec.gather(
                [0.0], {"genres": ["Science Fiction"]}, set(), set(),
                need=2, use_web=False,
            )
        self.assertEqual(["movie-1", "movie-2"], [item["id"] for item in found])
        self.assertEqual([], dropped)
        self.assertFalse(used_web)

    def test_gather_fills_shortage_with_only_explicitly_relaxed_soft_filters(self):
        titles = [candidate("movie-1")]
        near = candidate("movie-2")
        near["_relaxed_filters"] = ["runtime"]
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
        with patch.object(rec, "search", side_effect=search), patch.object(
            rec, "search_near_matches", return_value=[near]
        ) as near_search:
            found, dropped, _, _ = rec.gather(
                [0.0], filters, {"min_rating", "min_year"}, set(),
                need=2, use_web=False,
            )
        self.assertEqual(["movie-1", "movie-2"], [item["id"] for item in found])
        self.assertEqual(["runtime"], dropped)
        self.assertEqual(
            [filters],
            observed_filters,
        )
        self.assertEqual({"movie-1"}, near_search.call_args.args[2])

    def test_gather_returns_at_least_three_when_safe_near_matches_exist(self):
        strict = [candidate("movie-1"), candidate("movie-2")]
        near = candidate("movie-3")
        near["_relaxed_filters"] = ["rating"]
        with patch.object(rec, "search", return_value=strict), patch.object(
            rec, "search_near_matches", return_value=[near]
        ):
            found, dropped, _, _ = rec.gather(
                [0.0], {"min_rating": 8}, set(), set(),
                need=3, use_web=False,
            )
        self.assertEqual(3, len(found))
        self.assertEqual(["rating"], dropped)
        self.assertEqual(["movie-1", "movie-2", "movie-3"], [item["id"] for item in found])

    def test_chat_genre_request_stays_active_when_no_matches_exist(self):
        titles = [candidate("movie-comedy", genres="Comedy")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0], {"genres": ["Science Fiction"]}, set(), set(),
                need=1, use_web=False,
            )
        self.assertEqual([], dropped)
        self.assertEqual([], found)

    def test_panel_runtime_relaxation_is_labeled_as_a_near_match(self):
        titles = [candidate("movie-long", genres="Comedy")]
        titles[0]["runtime"] = 120
        titles[0]["_relaxed_filters"] = ["runtime"]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)), patch.object(
            rec, "search_near_matches", return_value=titles
        ):
            found, dropped, _, _ = rec.gather(
                [0.0], {"max_runtime": 90}, {"max_runtime"}, set(),
                need=1, use_web=False,
            )
        self.assertEqual(["movie-long"], [item["id"] for item in found])
        self.assertEqual(["runtime"], dropped)

    def test_panel_locked_genre_is_not_relaxed(self):
        titles = [candidate("movie-comedy", genres="Comedy")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0], {"genres": ["Science Fiction"]}, {"genres"}, set(),
                need=1, use_web=False,
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_country_filter_is_not_relaxed(self):
        titles = [candidate("movie-france", country="FR")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0], {"country": "JP"}, {"country"}, set(),
                need=1, use_web=False,
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_age_filter_is_not_relaxed(self):
        titles = [candidate("movie-r", cert="R")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0], {"max_cert": "PG-13"}, {"max_cert"}, set(),
                need=1, use_web=False,
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_person_filter_is_not_relaxed(self):
        titles = [candidate("movie-other-person", person="Other Person")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0], {"person": "Requested Person"}, {"person"}, set(),
                need=1, use_web=False,
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_excluded_horror_and_requested_genre_stay_active(self):
        titles = [candidate("movie-horror", genres="Horror")]
        with patch.object(rec, "search", side_effect=self.catalog_search(titles)):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {"genres": ["Science Fiction"], "exclude_genres": ["Horror"]},
                set(),
                set(),
                need=1,
                use_web=False,
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)

    def test_near_matches_preserve_genre_era_country_actor_and_exclusions(self):
        safe = candidate("movie-safe", genres="Science Fiction", country="JP")
        safe.update({
            "tmdb_id": 1,
            "year": 1995,
            "runtime": 120,
            "rating": 6.0,
            "cast": "Robert Pattinson",
        })
        wrong_year = {**safe, "id": "movie-old", "year": 1989, "tmdb_id": 2}
        wrong_country = {**safe, "id": "movie-country", "countries": "FR", "tmdb_id": 3}
        wrong_actor = {**safe, "id": "movie-actor", "cast": "Other Actor", "tmdb_id": 4}
        wrong_genre = {**safe, "id": "movie-genre", "genres": "Comedy", "tmdb_id": 5}
        excluded_actor = {**safe, "id": "movie-excluded-actor", "cast": "Excluded Actor", "tmdb_id": 6}
        excluded_series = {**safe, "id": "movie-excluded-series", "tmdb_id": 999}
        excluded_genre = {
            **safe, "id": "movie-excluded-genre",
            "genres": "Science Fiction|Horror", "tmdb_id": 7,
        }
        movies = [
            safe, wrong_year, wrong_country, wrong_actor, wrong_genre,
            excluded_actor, excluded_series, excluded_genre,
        ]
        ix = types.SimpleNamespace(
            metas=movies,
            overviews=[movie["overview"] for movie in movies],
            matrix=rec.np.eye(len(movies), dtype=float),
            pos={movie["id"]: i for i, movie in enumerate(movies)},
        )
        filters = {
            "genres": ["Science Fiction"],
            "exclude_genres": ["Horror"],
            "min_year": 1990,
            "max_year": 1999,
            "country": "JP",
            "person": "Robert Pattinson",
            "person_role": "cast",
            "exclude_persons": ["Excluded Actor"],
            "exclude_collections": ["Saga"],
            "exclude_person_movie_ids": [777],
            "max_runtime": 100,
            "min_rating": 7.0,
        }
        with patch.object(rec, "index", return_value=ix), patch.object(
            rec, "_collection_movie_ids", return_value={999}
        ):
            found = rec.search_near_matches(
                rec.np.array([1.0] + [0.0] * (len(movies) - 1)),
                filters, set(), 3,
            )
        self.assertEqual(["movie-safe"], [movie["id"] for movie in found])
        self.assertEqual(["runtime", "rating"], found[0]["_relaxed_filters"])

    def recommend_with_mocked_pipeline(self, body, gather_result):
        chosen = list(gather_result[0][:1])
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "gather", return_value=gather_result
        ) as gather, patch.object(
            rec, "choose", return_value=("Intro", chosen)
        ) as choose, patch.object(
            rec, "localize_picks", side_effect=lambda picks, _lang, _model: picks
        ) as localize, patch.object(
            rec, "card", side_effect=lambda item, _i, required_actor=None, lang="English": {
                "id": item["id"],
                "source": item.get("source", "local"),
            },
        ) as card:
            self.last_choose = choose
            self.last_localize = localize
            self.last_card = card
            result = main.recommend(body)
        return result, gather

    def test_api_separates_labeled_near_matches_from_exact_picks(self):
        body = main.RecommendIn(
            mode="mood",
            text="test taste",
            count=1,
            filters=main.Filters(genres=["Comedy"], min_year=2000, max_runtime=80),
        )
        near = candidate("movie-1")
        near["runtime"] = 100
        near["_relaxed_filters"] = ["runtime"]
        result, _ = self.recommend_with_mocked_pipeline(
            body, ([near], ["runtime"], False, "off")
        )
        self.assertEqual([], result["picks"])
        self.assertEqual(["movie-1"], [item["id"] for item in result["closest_picks"]])
        self.assertEqual(
            ["runtime limit (80 min)"],
            result["closest_picks"][0]["relaxed_filters"],
        )
        self.assertTrue(result["relaxed"])

    def test_api_does_not_claim_relaxation_when_no_filters_dropped(self):
        body = main.RecommendIn(mode="mood", text="test taste", count=1)
        result, _ = self.recommend_with_mocked_pipeline(
            body, ([candidate("movie-1")], [], False, "off")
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
            body, ([candidate("movie-1")], [], False, "off")
        )

        self.assertEqual("Turkish", self.last_choose.call_args.args[4])
        self.last_localize.assert_not_called()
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
            body, ([candidate("movie-1")], [], False, "off")
        )

        self.assertEqual({}, gather.call_args.args[1])

    def test_chat_endpoint_hides_internal_state_errors_and_logs_them(self):
        body = main.ChatIn(text="türk olmasın", lang="Turkish")
        with self.assertLogs(main.logger, level="ERROR"), patch.object(
            main.chat, "run", side_effect=KeyError("moods")
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.chat_endpoint(body)

        self.assertEqual(500, raised.exception.status_code)
        self.assertNotIn("moods", raised.exception.detail)
        self.assertNotIn("Film index not ready", raised.exception.detail)

    def test_chat_endpoint_requires_structured_filter_parsing(self):
        body = main.ChatIn(text="recommend a comedy", lang="English")
        with self.assertLogs(main.logger, level="ERROR"), patch.object(
            main.chat,
            "run",
            side_effect=main.chat.StructuredFilterError("internal parser detail"),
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
            body, ([candidate("movie-1")], [], False, "off")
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
            body, ([candidate("movie-1", country="JP", cert="PG-13")], [], False, "off")
        )
        args = gather.call_args.args
        effective_filters, locked_keys = args[1], args[2]
        self.assertEqual(["Comedy"], effective_filters["genres"])
        self.assertEqual(2000, effective_filters["min_year"])
        self.assertEqual(100, effective_filters["max_runtime"])
        self.assertEqual("JP", effective_filters["country"])
        self.assertEqual("PG-13", effective_filters["max_cert"])
        self.assertTrue({"genres", "country", "max_cert"}.issubset(locked_keys))
        self.assertEqual([], result["dropped"])

    def test_only_filter_panel_values_are_locked_against_near_match_relaxation(self):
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
        matching = candidate("movie-1", genres="Comedy|Romance", country="US", person="Emma Watson")
        matching["cast"] = "Emma Watson"
        matching["_matched_themes"] = ["yilbasi"]
        _, gather = self.recommend_with_mocked_pipeline(
            body, ([matching], [], False, "off")
        )

        self.assertEqual(set(), gather.call_args.args[2])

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
                body, ([matching], [], False, "off")
            )

        effective = gather.call_args.args[1]
        self.assertEqual("Cem Yılmaz", effective["person"])
        self.assertEqual("cast", effective["person_role"])
        self.assertEqual(["Harry Potter"], effective["exclude_collections"])
        self.assertEqual(1, len(result["picks"]))
        self.assertIn("One Cem Yılmaz Film", result["intro"])
        self.assertIn('"person": "Cem Yılmaz"', output.getvalue())
        self.assertIn('"person_role": "cast"', output.getvalue())
        self.assertIn('"exclude_collections": ["Harry Potter"]', output.getvalue())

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
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "_collection_movie_ids", return_value=()
        ), patch.object(rec, "gather") as gather:
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual("UNRESOLVED_EXCLUSIONS", raised.exception.detail["code"])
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
            filters=main.Filters(exclude_persons=["Unlisted Actor"]),
        )
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "local_person_match", return_value=None
        ), patch.object(rec, "gather") as gather:
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual(["Unlisted Actor"], raised.exception.detail["unresolved_people"])
        gather.assert_not_called()

    def test_tmdb_resolves_excluded_actor_missing_from_local_metadata(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(exclude_persons=["Zendaya"]),
        )
        local_candidate = candidate("movie-local")
        local_candidate["tmdb_id"] = 778
        with patch.object(rec, "local_person_match", return_value=None), patch.object(
            rec,
            "excluded_person_movie_ids",
            return_value=("Zendaya", (777,)),
            create=True,
        ):
            result, gather = self.recommend_with_mocked_pipeline(
                body, ([local_candidate], [], False, "off")
            )

        self.assertEqual(["movie-local"], [pick["id"] for pick in result["picks"]])
        effective_filters = gather.call_args.args[1]
        self.assertEqual(["Zendaya"], effective_filters["exclude_persons"])
        self.assertEqual([777], effective_filters["exclude_person_movie_ids"])

    def test_swap_final_check_drops_excluded_actor_even_if_gather_returns_it(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            fast_swap=True,
            filters=main.Filters(exclude_persons=["Zendaya"]),
        )
        contradictory = candidate("movie-123")
        contradictory["cast"] = "Robert Pattinson|Zendaya"
        with patch.object(rec, "local_person_match", return_value="Zendaya"), patch.object(
            rec, "_collection_movie_ids", return_value=()
        ):
            with self.assertRaises(main.HTTPException) as raised:
                self.recommend_with_mocked_pipeline(
                    body, ([contradictory], [], False, "off")
                )

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("NO_MATCH", raised.exception.detail["code"])

    def test_tmdb_web_source_is_never_returned_even_in_fast_swap(self):
        body = main.RecommendIn(
            mode="mood", text="comedy", count=1, fast_swap=True
        )
        outside_catalog = candidate("movie-123")
        outside_catalog["source"] = "web"
        with self.assertRaises(main.HTTPException) as raised:
            self.recommend_with_mocked_pipeline(
                body, ([outside_catalog], [], True, "ok")
            )

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("NO_MATCH", raised.exception.detail["code"])

    def test_series_lookup_error_is_logged_but_not_exposed(self):
        body = main.RecommendIn(
            mode="mood",
            text="comedy",
            count=1,
            filters=main.Filters(exclude_collections=["Harry Potter"]),
        )
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="comedy"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec,
            "_collection_movie_ids",
            side_effect=rec.CollectionLookupError("private TMDB failure detail"),
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(422, raised.exception.status_code)
        self.assertEqual(
            "UNRESOLVED_EXCLUSIONS", raised.exception.detail["code"]
        )
        self.assertNotIn("private TMDB failure detail", raised.exception.detail)

    def test_empty_candidates_map_to_no_match_api_error(self):
        body = main.RecommendIn(mode="mood", text="test taste", count=1)
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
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
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="films featuring both actors"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "gather", return_value=([], [], False, "ok")
        ) as gather:
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("ACTORS_NO_COMMON_MOVIES", raised.exception.detail["code"])
        self.assertEqual(actors, raised.exception.detail["actors"])
        self.assertEqual(actors, gather.call_args.args[1]["persons"])
        self.assertTrue(gather.call_args.args[1]["persons_all"])

    def test_theme_no_match_only_offers_safe_filters_for_relaxation(self):
        body = main.RecommendIn(
            mode="mood",
            text="romantic comedy Christmas",
            lang="Turkish",
            count=1,
            filters=main.Filters(
                genres=["Comedy", "Romance"],
                genres_all=True,
                required_themes=["yilbasi"],
                min_year=1990,
                country="US",
                person="Robert Pattinson",
                person_role="cast",
            ),
        )
        output = io.StringIO()
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value=body.text
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "gather", return_value=([], [], False, "ok")
        ) as gather, redirect_stdout(output):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        effective = gather.call_args.args[1]
        self.assertEqual("US", effective["country"])
        self.assertEqual("Robert Pattinson", effective["person"])
        self.assertEqual(["yilbasi"], effective["required_themes"])
        self.assertEqual(["Comedy", "Romance"], effective["genres"])
        self.assertEqual("THEME_NO_MATCH", raised.exception.detail["code"])
        self.assertEqual(["required_themes"], raised.exception.detail["relaxable"])
        self.assertNotIn("country", raised.exception.detail["relaxable"])
        self.assertNotIn("person", raised.exception.detail["relaxable"])
        self.assertIn('"required_themes": ["yilbasi"]', output.getvalue())
        self.assertIn('"country": "US"', output.getvalue())
        self.assertIn('"person": "Robert Pattinson"', output.getvalue())

    def test_local_search_failure_maps_to_service_unavailable(self):
        body = main.RecommendIn(mode="mood", text="test taste", count=1)
        with patch.object(rec, "pick_model", return_value="mock-model"), patch.object(
            rec, "to_english", return_value="test taste"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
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
        with patch.object(rec, "index_size", return_value=0), patch.object(
            rec, "has_certs", return_value=False
        ), patch.object(rec, "pick_model", return_value=None), patch.object(
            rec, "web_status", return_value="no_key"
        ):
            result = main.health()
        self.assertEqual("no_key", result.get("web_reason"))
        self.assertFalse(result["web_ready"])
        self.assertEqual({"model", "titles", "has_certs", "web_ready", "web_reason"}, set(result))

    def test_health_reports_ready_and_offline_without_claiming_false_readiness(self):
        with patch.object(rec, "index_size", return_value=10), patch.object(
            rec, "has_certs", return_value=True
        ), patch.object(rec, "pick_model", return_value="test-model"):
            with patch.object(rec, "web_status", return_value="ok"):
                ready = main.health()
            with patch.object(rec, "web_status", return_value="offline"):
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
