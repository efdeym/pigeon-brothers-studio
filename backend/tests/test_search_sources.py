import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import call, patch

from test_recommender_passes import rec


def candidate(title_id, score=0.9, source=None, genres="Comedy"):
    item = {
        "id": title_id,
        "tmdb_id": int(title_id.split("-")[-1]) if title_id.split("-")[-1].isdigit() else 0,
        "title": title_id,
        "year": 2020,
        "type": "movie",
        "rating": 7.0,
        "runtime": 100,
        "genres": genres,
        "countries": "US",
        "country_names": "United States",
        "cert": "PG",
        "director": "",
        "cast": "",
        "imdb_id": "",
        "overview": "A sufficiently long overview for deterministic candidate tests.",
        "score": score,
    }
    if source is not None:
        item["source"] = source
    return item


class SearchSourceTests(unittest.TestCase):
    @staticmethod
    def _mock_local_index(tmdb_ids):
        ids = [f"movie-{tid}" for tid in tmdb_ids]
        metas = [
            {
                "id": f"movie-{tid}",
                "tmdb_id": tid,
                "title": f"Local Film {tid}",
                "year": 2020,
                "genres": "Comedy",
                "cast": "",
                "director": "",
                "countries": "US",
                "country_names": "United States",
                "collection_id": 0,
                "collection_name": "",
                "_p": "",
                "_t": f"local film {tid}",
                "_o": "",
            }
            for tid in tmdb_ids
        ]
        docs = ["" for _ in tmdb_ids]
        mat = rec.np.ones((len(tmdb_ids), 2), dtype=rec.np.float32)
        pos = {mid: i for i, mid in enumerate(ids)}
        return rec.Index(ids, metas, docs, mat, pos)

    def setUp(self):
        self.old_index = rec._index
        self.old_imdb = rec._imdb
        self.addCleanup(setattr, rec, "_index", self.old_index)
        self.addCleanup(setattr, rec, "_imdb", self.old_imdb)
        rec._index = self._mock_local_index([1, 2, 42, 43, 44, 61, 62, 63, 71, 72, 88, 671, 910])
        rec._holiday_keyword_ids.cache_clear()
        self.addCleanup(rec._holiday_keyword_ids.cache_clear)
        rec._halloween_keyword_id.cache_clear()
        self.addCleanup(rec._halloween_keyword_id.cache_clear)
        rec._violence_keyword_ids.cache_clear()
        self.addCleanup(rec._violence_keyword_ids.cache_clear)
        rec._superhero_keyword_id.cache_clear()
        self.addCleanup(rec._superhero_keyword_id.cache_clear)
        rec._resolve_collection_movie_ids.cache_clear()
        self.addCleanup(rec._resolve_collection_movie_ids.cache_clear)
        rec._local_collection_movie_ids.cache_clear()
        self.addCleanup(rec._local_collection_movie_ids.cache_clear)
        rec._imdb = None

    def local_index(self, *movies):
        ids = [movie["id"] for movie in movies]
        metas = [{**movie, "id": movie["id"], "source": "local"} for movie in movies]
        overviews = [movie["overview"] for movie in movies]
        positions = {movie_id: index for index, movie_id in enumerate(ids)}
        return rec.Index(
            ids,
            metas,
            overviews,
            rec.np.zeros((len(ids), 1), dtype=rec.np.float32),
            positions,
        )

    def test_language_detection_handles_ascii_turkish_and_english_requests(self):
        self.assertEqual("Turkish", rec.detect_lang("romantik komedi"))
        self.assertEqual("English", rec.detect_lang("I want a romantic comedy"))

    def test_explicit_person_lookup_queries_tmdb_search_person(self):
        output = io.StringIO()

        def tmdb_response(path, **params):
            self.assertEqual("/search/person", path)
            self.assertEqual("Emma Watsn", params["query"])
            return {"results": [{"id": 1, "name": "Emma Watson"}]}

        with redirect_stdout(output), patch.object(
            rec, "web_status", return_value="ok"
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response):
            names = rec.search_person("Emma Watsn", 8)

        self.assertEqual(["Emma Watson"], names)
        self.assertIn('TMDB /search/person {"query": "Emma Watsn"}', output.getvalue())

    def test_sufficient_local_results_skip_web_and_card_as_local(self):
        local = [candidate("movie-1"), candidate("movie-2", score=0.8)]
        with patch.object(rec, "search", return_value=local), patch.object(
            rec, "web_ranked"
        ) as web:
            found, dropped, used_web, note = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )
        self.assertEqual(["movie-1", "movie-2"], [item["id"] for item in found])
        self.assertEqual([], dropped)
        self.assertFalse(used_web)
        self.assertEqual("skipped", note)
        web.assert_not_called()
        self.assertEqual("local", rec.card(found[0], 0)["source"])

    def test_local_and_web_results_are_combined_and_sources_preserved(self):
        local = candidate("movie-1", score=0.9)
        web = candidate("movie-2", score=0.8, source="web")
        catalog = self.local_index(local, web)
        with patch.object(rec, "index", return_value=catalog), patch.object(
            rec, "search", return_value=[local]
        ), patch.object(
            rec, "web_ranked", return_value=([web], "ok")
        ):
            found, dropped, used_web, note = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )
        self.assertEqual(["movie-1", "movie-2"], [item["id"] for item in found])
        self.assertEqual([], dropped)
        self.assertTrue(used_web)
        self.assertEqual("ok", note)
        self.assertEqual("local", rec.card(found[0], 0)["source"])
        self.assertEqual("local", rec.card(found[1], 1)["source"])
        self.assertEqual("local", found[1]["source"])

    def test_duplicate_local_and_web_id_is_returned_once(self):
        local = candidate("movie-1", score=0.9)
        web = candidate("movie-1", score=0.7, source="web")
        catalog = self.local_index(local)
        with patch.object(rec, "index", return_value=catalog), patch.object(
            rec, "search", return_value=[local]
        ), patch.object(
            rec, "web_ranked", return_value=([web], "ok")
        ) as web_search:
            found, _, used_web, _ = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )
        self.assertEqual(1, len(found))
        self.assertEqual("movie-1", found[0]["id"])
        self.assertEqual({"movie-1"}, web_search.call_args.args[2])
        self.assertTrue(used_web)
        self.assertEqual("local", rec.card(found[0], 0)["source"])

    def test_web_only_movie_outside_local_catalog_is_discarded(self):
        local = candidate("movie-1", score=0.9)
        outside = candidate("movie-999", score=0.8, source="web")
        catalog = self.local_index(local)
        with patch.object(rec, "index", return_value=catalog), patch.object(
            rec, "search", return_value=[local]
        ), patch.object(rec, "web_ranked", return_value=([outside], "ok")):
            found, _, used_web, _ = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )
        self.assertEqual(["movie-1"], [movie["id"] for movie in found])
        self.assertFalse(used_web)

    def test_tmdb_verified_excluded_actor_movies_leave_local_candidate_pool(self):
        excluded = candidate("movie-777")
        allowed = candidate("movie-778")
        rec._index = self.local_index(excluded, allowed)

        found = rec.search(
            rec.np.array([1.0], dtype=rec.np.float32),
            {
                "exclude_persons": ["Zendaya"],
                "exclude_person_movie_ids": [777],
            },
            set(),
            k=8,
        )

        self.assertEqual(["movie-778"], [movie["id"] for movie in found])

    def test_collection_metadata_maps_all_local_parts_without_tmdb(self):
        first = {
            **candidate("movie-8966"),
            "collection_id": 123,
            "collection_name": "The Twilight Saga Collection",
        }
        second = {
            **candidate("movie-18239"),
            "collection_id": 123,
            "collection_name": "The Twilight Saga Collection",
            "title": "The Twilight Saga: New Moon",
        }
        rec._index = self.local_index(first, second)
        with patch.object(rec, "web_status", return_value="no_key"), patch.object(
            rec, "tmdb_get"
        ) as tmdb:
            ids = rec._collection_movie_ids("Twilight saga")

        self.assertEqual((8966, 18239), ids)
        tmdb.assert_not_called()

    def test_empty_local_catalog_without_web_returns_no_candidates(self):
        with patch.object(rec, "search", return_value=[]), patch.object(
            rec, "web_ranked"
        ) as web:
            found, dropped, used_web, note = rec.gather(
                [0.0], {}, set(), set(), need=3, use_web=False
            )
        self.assertEqual([], found)
        self.assertEqual([], dropped)
        self.assertFalse(used_web)
        self.assertEqual("off", note)
        web.assert_not_called()

    def test_web_pool_reports_missing_api_key_without_request(self):
        with patch.object(rec, "TMDB_API_KEY", ""), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "tmdb_get") as request:
            found, note = rec.web_pool({}, set())
        self.assertEqual([], found)
        self.assertEqual("no_key", note)
        request.assert_not_called()

    def test_web_pool_reports_offline_without_request(self):
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=False
        ), patch.object(rec, "tmdb_get") as request:
            found, note = rec.web_pool({}, set())
        self.assertEqual([], found)
        self.assertEqual("offline", note)
        request.assert_not_called()

    def test_collection_filter_fails_explicitly_without_tmdb(self):
        with patch.object(rec, "_index", None), patch.object(rec, "TMDB_API_KEY", ""), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "tmdb_get") as request:
            with self.assertRaisesRegex(rec.CollectionLookupError, "cannot safely exclude"):
                rec._collection_movie_ids("Harry Potter")
        request.assert_not_called()

    def test_excluded_person_resolves_tmdb_filmography_when_not_in_local_index(self):
        rec.excluded_person_movie_ids.cache_clear()
        with patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec,
            "tmdb_get",
            side_effect=[
                {"results": [{"id": 1234, "name": "Zendaya"}]},
                {"cast": [{"id": 777}, {"id": 778}]},
            ],
        ) as request:
            person, movie_ids = rec.excluded_person_movie_ids("Zendaya")

        self.assertEqual("Zendaya", person)
        self.assertEqual((777, 778), movie_ids)
        self.assertEqual(
            [
                call("/search/person", query="Zendaya"),
                call("/person/1234/movie_credits"),
            ],
            request.call_args_list,
        )
        rec.excluded_person_movie_ids.cache_clear()

    def test_excluded_person_resolution_fails_closed_without_tmdb(self):
        rec.excluded_person_movie_ids.cache_clear()
        with patch.object(rec, "web_status", return_value="no_key"), patch.object(
            rec, "tmdb_get"
        ) as request:
            with self.assertRaisesRegex(rec.PersonLookupError, "cannot safely verify"):
                rec.excluded_person_movie_ids("Zendaya")
        request.assert_not_called()
        rec.excluded_person_movie_ids.cache_clear()

    def test_unknown_collection_is_logged_and_returns_no_exclusions(self):
        output = io.StringIO()
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "tmdb_get", return_value={"results": [{"id": 5, "name": "Other Collection"}]}
        ), redirect_stdout(output):
            self.assertEqual((), rec._collection_movie_ids("Unknown Series"))
        self.assertIn("no TMDB collection match", output.getvalue())

    def test_invalid_key_request_failure_is_reported_as_web_error(self):
        with patch.object(rec, "TMDB_API_KEY", "invalid-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "_genres", None), patch.object(
            rec, "tmdb_get", side_effect=RuntimeError("401 unauthorized")
        ):
            found, note = rec.web_pool({}, set())
        self.assertEqual([], found)
        self.assertIn("error:", note)
        self.assertIn("401", note)

    def test_tmdb_empty_result_is_empty_pool_with_ok_note(self):
        empty_page = {"results": [], "total_pages": 1}
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "genre_maps", return_value=({}, {})), patch.object(
            rec, "tmdb_get", return_value=empty_page
        ):
            found, note = rec.web_pool({}, set())
        self.assertEqual([], found)
        self.assertEqual("ok", note)

    def test_tmdb_pool_marks_candidates_as_web(self):
        movie = {
            "id": 42,
            "title": "Mock TMDB Movie",
            "release_date": "2022-05-01",
            "genre_ids": [35],
            "overview": "A sufficiently long mocked overview for this TMDB movie.",
            "vote_average": 7.4,
        }
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(
            rec, "tmdb_get", return_value={"results": [movie], "total_pages": 1}
        ):
            found, note = rec.web_pool({}, set())
        self.assertEqual("ok", note)
        self.assertEqual(1, len(found))
        self.assertEqual("web", found[0]["source"])
        self.assertEqual("movie-42", found[0]["id"])

    def test_multiple_countries_are_sent_as_tmdb_or_filter(self):
        movie = {
            "id": 42,
            "title": "Mock Japanese Movie",
            "release_date": "2022-05-01",
            "origin_country": ["JP"],
            "genre_ids": [35],
            "overview": "A sufficiently long mocked overview for this TMDB movie.",
            "vote_average": 7.4,
        }

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(
            rec, "tmdb_get", return_value={"results": [movie], "total_pages": 1}
        ) as request:
            found, note = rec.web_pool({"countries": ["US", "JP"]}, set())

        self.assertEqual("ok", note)
        self.assertEqual(["JP"], found[0]["countries"].split("|"))
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("US|JP", discover.kwargs["with_origin_country"])

    def test_excluded_country_is_verified_for_tmdb_candidates(self):
        movies = [
            {
                "id": 42,
                "title": "Turkish Movie",
                "release_date": "2022-05-01",
                "origin_country": ["TR"],
                "genre_ids": [35],
                "overview": "A sufficiently long mocked overview for this TMDB movie.",
                "vote_average": 7.4,
            },
            {
                "id": 43,
                "title": "Unknown Origin Movie",
                "release_date": "2022-05-01",
                "genre_ids": [35],
                "overview": "A sufficiently long mocked overview for this TMDB movie.",
                "vote_average": 7.4,
            },
        ]

        def tmdb_response(path, **params):
            if path == "/discover/movie":
                return {"results": movies, "total_pages": 1}
            if path == "/movie/43":
                return {"production_countries": [{"iso_3166_1": "TR"}]}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool({"exclude_countries": ["TR"]}, set())

        self.assertEqual("ok", note)
        self.assertEqual([], found)
        request.assert_any_call("/movie/43")

    def test_holiday_theme_sends_or_keywords_and_and_genres_to_tmdb(self):
        movie = {
            "id": 42,
            "title": "Holiday Romance",
            "release_date": "2022-12-20",
            "genre_ids": [35, 10749],
            "overview": "A winter story without holiday keywords.",
            "vote_average": 7.4,
        }

        def tmdb_response(path, **params):
            if path == "/search/keyword":
                keyword_id = 207317 if params["query"] == "christmas" else 613
                name = "Christmas" if params["query"] == "christmas" else "New Year's Eve"
                return {"results": [{"id": keyword_id, "name": name}]}
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            self.fail(f"Unexpected TMDB path: {path}")

        output = io.StringIO()
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=(
                {"comedy": 35, "romance": 10749, "horror": 27},
                {35: "Comedy", 10749: "Romance", 27: "Horror"},
            )
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            with redirect_stdout(output):
                found, note = rec.web_pool(
                    {
                        "genres": ["Comedy", "Romance"],
                        "genres_all": True,
                        "exclude_genres": ["Horror", "Romance"],
                        "required_themes": ["yilbasi"],
                    },
                    set(),
                )

        self.assertEqual("ok", note)
        self.assertEqual(["yilbasi"], found[0]["_matched_themes"])
        request.assert_any_call("/search/keyword", query="christmas")
        request.assert_any_call("/search/keyword", query="new year's eve")
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("35,10749", discover.kwargs["with_genres"])
        self.assertEqual("27,10749", discover.kwargs["without_genres"])
        self.assertEqual("207317|613", discover.kwargs["with_keywords"])
        self.assertNotIn("with_origin_country", discover.kwargs)
        self.assertIn('"with_genres": "35,10749"', output.getvalue())
        self.assertIn('"without_genres": "27,10749"', output.getvalue())
        self.assertIn('"with_keywords": "207317|613"', output.getvalue())
        self.assertNotIn("with_origin_country", output.getvalue())

    def test_halloween_animation_and_violence_limits_reach_tmdb(self):
        movie = {
            "id": 43,
            "title": "Halloween Animation",
            "release_date": "2022-10-28",
            "genre_ids": [16],
            "overview": "An animated Halloween story.",
            "vote_average": 7.4,
        }

        def tmdb_response(path, **params):
            if path == "/search/keyword":
                names = {
                    "halloween": (3338, "Halloween"),
                    "violence": (10937, "violence"),
                    "gore": (12339, "gore"),
                }
                keyword_id, name = names[params["query"]]
                return {"results": [{"id": keyword_id, "name": name}]}
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=(
                {"animation": 16, "horror": 27},
                {16: "Animation", 27: "Horror"},
            )
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool(
                {
                    "genres": ["Animation"],
                    "required_themes": ["halloween"],
                    "max_cert": "PG-13",
                    "exclude_themes": ["gore"],
                },
                set(),
            )

        self.assertEqual("ok", note)
        self.assertEqual(["Animation"], [found[0]["genres"]])
        self.assertEqual(["halloween"], found[0]["_matched_themes"])
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("16", discover.kwargs["with_genres"])
        self.assertEqual("3338", discover.kwargs["with_keywords"])
        self.assertEqual("10937|12339", discover.kwargs["without_keywords"])
        self.assertEqual("PG-13", discover.kwargs["certification.lte"])
        self.assertEqual("US", discover.kwargs["certification_country"])

    def test_arthouse_discover_excludes_family_and_sets_rating_vote_limits(self):
        movie = {
            "id": 88,
            "title": "Small Festival Film",
            "release_date": "2021-05-01",
            "genre_ids": [18],
            "overview": "An independent story long enough for the recommendation test.",
            "vote_average": 8.1,
            "vote_count": 120,
            "popularity": 14.0,
        }

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=(
                {"drama": 18, "animation": 16, "family": 10751},
                {18: "Drama", 16: "Animation", 10751: "Family"},
            )
        ), patch.object(
            rec, "_local_tmdb_ids", return_value={1, 2, 3}
        ), patch.object(
            rec, "tmdb_get", return_value={"results": [movie], "total_pages": 1}
        ) as request:
            found, note = rec.web_pool({"arthouse": True}, set())

        self.assertEqual("ok", note)
        self.assertEqual(1, len(found))
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("vote_average.desc", discover.kwargs["sort_by"])
        self.assertEqual(7.0, discover.kwargs["vote_average.gte"])
        self.assertEqual(50, discover.kwargs["vote_count.gte"])
        self.assertEqual(5000, discover.kwargs["vote_count.lte"])
        self.assertEqual("18", discover.kwargs["with_genres"])
        self.assertEqual("16,10751", discover.kwargs["without_genres"])
        self.assertEqual(120, found[0]["vote_count"])
        self.assertEqual(14.0, found[0]["popularity"])
        self.assertEqual("web", found[0]["source"])

    def test_arthouse_discovery_scans_past_page_five_and_logs_each_filter_stage(self):
        movies = {
            page: {
                "id": 100 + page,
                "title": f"Arthouse {page}",
                "release_date": "2021-05-01",
                "genre_ids": [18],
                "overview": "An independent story long enough for the recommendation test.",
                "vote_average": 8.0,
                "vote_count": 120,
                "popularity": 80.0 if page < 6 else 12.0,
            }
            for page in range(1, 7)
        }

        def tmdb_response(path, **params):
            if path != "/discover/movie":
                self.fail(f"Unexpected TMDB path: {path}")
            page = params["page"]
            return {"results": [movies[page]], "total_pages": 6}

        output = io.StringIO()
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=(
                {"drama": 18, "animation": 16, "family": 10751},
                {18: "Drama", 16: "Animation", 10751: "Family"},
            )
        ), patch.object(
            rec, "_local_tmdb_ids", return_value=set()
        ), patch.object(
            rec, "tmdb_get", side_effect=tmdb_response
        ) as request, redirect_stdout(output):
            found, note = rec.web_pool({"arthouse": True}, set())

        self.assertEqual("ok", note)
        self.assertEqual(["movie-106"], [item["id"] for item in found])
        self.assertEqual(
            {1, 2, 3, 4, 5, 6},
            {
                call.kwargs["page"]
                for call in request.call_args_list
                if call.args[0] == "/discover/movie"
            },
        )
        self.assertIn('"source": "TMDB /discover/movie"', output.getvalue())
        self.assertIn('"pages_fetched": 6', output.getvalue())
        self.assertIn('"pages_scanned": 6', output.getvalue())
        self.assertIn('"starting_pool": 6', output.getvalue())
        self.assertIn('"after_rating": 6', output.getvalue())
        self.assertIn('"after_vote_range": 6', output.getvalue())
        self.assertIn('"after_popularity": 1', output.getvalue())
        self.assertIn('"after_family_mainstream_exclusion": 1', output.getvalue())

    def test_arthouse_relaxation_options_only_include_conditions_that_find_results(self):
        def mocked_web_pool(filters, _exclude, **_kwargs):
            has_results = filters.get("arthouse_relaxed") == ["votes"]
            return ([{"id": "movie-1"}] if has_results else [], "ok")

        with patch.object(rec, "web_pool", side_effect=mocked_web_pool):
            choices = rec.arthouse_relaxation_options({"arthouse": True})

        self.assertEqual(["votes"], choices)

    def test_platform_discovery_uses_region_or_providers_and_existing_filters(self):
        movie = {
            "id": 42,
            "title": "Streaming Comedy",
            "release_date": "2021-05-01",
            "genre_ids": [35],
            "origin_country": ["TR"],
            "overview": "A sufficiently long overview for the platform filter test.",
            "vote_average": 7.4,
            "vote_count": 250,
            "popularity": 22.0,
        }

        def tmdb_response(path, **params):
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            if path == "/movie/42/watch/providers":
                return {"results": {"TR": {"flatrate": [
                    {"provider_id": 8, "provider_name": "Netflix"},
                ]}}}
            self.fail(f"Unexpected TMDB path: {path}")

        filters = {
            "watch_providers": [8, 119],
            "countries": ["TR"],
            "genres": ["Comedy"],
            "min_year": 2020,
            "max_year": 2022,
        }
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "_local_tmdb_ids", return_value={42}), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool(filters, set())

        self.assertEqual("ok", note)
        self.assertEqual(1, len(found))
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("TR", discover.kwargs["watch_region"])
        self.assertEqual("8|119", discover.kwargs["with_watch_providers"])
        self.assertEqual("flatrate", discover.kwargs["with_watch_monetization_types"])
        self.assertEqual("35", discover.kwargs["with_genres"])
        self.assertEqual("2020-01-01", discover.kwargs["primary_release_date.gte"])
        self.assertEqual("2022-12-31", discover.kwargs["primary_release_date.lte"])
        self.assertEqual([8], found[0]["_matched_watch_provider_ids"])
        self.assertEqual(["Netflix"], found[0]["providers"])

    def test_company_discovery_uses_or_companies_and_verifies_production_company(self):
        movie = {
            "id": 43,
            "title": "Studio Film",
            "release_date": "2022-05-01",
            "genre_ids": [18],
            "overview": "A sufficiently long overview for the company filter test.",
            "vote_average": 7.4,
            "vote_count": 250,
            "popularity": 22.0,
        }

        def tmdb_response(path, **params):
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            if path == "/movie/43":
                return {"production_companies": [{"id": 2, "name": "Pixar"}]}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(rec, "_local_tmdb_ids", return_value={43}), patch.object(
            rec, "genre_maps", return_value=({"drama": 18}, {18: "Drama"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool({"companies": [2, 3]}, set())

        self.assertEqual("ok", note)
        self.assertEqual(1, len(found))
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("2|3", discover.kwargs["with_companies"])
        self.assertEqual([2], found[0]["_matched_company_ids"])

    def test_platform_filter_skips_unverified_local_results_and_uses_discovery(self):
        local = candidate("movie-42")
        discovered = candidate("movie-42", source="web")
        discovered.update({
            "_matched_watch_provider_ids": [8],
            "_matched_company_ids": [],
            "providers": ["Netflix"],
        })
        catalog = self.local_index(local)
        with patch.object(rec, "index", return_value=catalog), patch.object(
            rec, "search", return_value=[local]
        ), patch.object(
            rec, "web_ranked", return_value=([discovered], "ok")
        ) as discovery:
            found, _, used_web, note = rec.gather(
                [0.0], {"watch_providers": [8]}, set(), set(),
                need=1, use_web=True,
            )

        self.assertEqual("ok", note)
        self.assertTrue(used_web)
        self.assertEqual(["movie-42"], [item["id"] for item in found])
        self.assertEqual(["Netflix"], found[0]["providers"])
        discovery.assert_called_once()

    def test_holiday_theme_skips_web_when_local_results_are_sufficient(self):
        local = [candidate("local-1"), candidate("local-2")]
        with patch.object(rec, "search", return_value=local), patch.object(
            rec, "web_ranked", return_value=([], "ok")
        ) as web:
            rec.gather(
                [0.0], {"required_themes": ["yilbasi"]}, set(), set(),
                need=2, use_web=True,
            )
        web.assert_not_called()

    def test_superhero_theme_uses_tmdb_keyword_search(self):
        movie = {
            "id": 43,
            "title": "Mock Superhero",
            "release_date": "2022-05-01",
            "genre_ids": [28],
            "overview": "A story from the city.",
            "vote_average": 7.4,
        }

        def tmdb_response(path, **params):
            if path == "/search/keyword":
                self.assertEqual("superhero", params["query"])
                return {"results": [{"id": 42, "name": "Superhero"}]}
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"action": 28}, {28: "Action"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool(
                {"required_themes": ["superkahraman"]},
                set(),
            )

        self.assertEqual("ok", note)
        self.assertEqual(["superkahraman"], found[0]["_matched_themes"])
        discover = next(call for call in request.call_args_list if call.args[0] == "/discover/movie")
        self.assertEqual("42", discover.kwargs["with_keywords"])

    def test_actor_filter_verifies_tmdb_cast_before_returning_candidates(self):
        movies = [
            {
                "id": 43,
                "title": "Cem Cast Movie",
                "release_date": "2022-05-01",
                "genre_ids": [35],
                "overview": "A sufficiently long overview for the actor movie.",
                "vote_average": 7.4,
            },
            {
                "id": 44,
                "title": "Cem Director Only",
                "release_date": "2021-05-01",
                "genre_ids": [35],
                "overview": "A sufficiently long overview for the director movie.",
                "vote_average": 7.4,
            },
        ]
        credits = {
            43: {
                "cast": [
                    {"name": f"Actor {number}"} for number in range(5)
                ] + [{"name": "Cem Yılmaz"}],
                "crew": [],
            },
            44: {
                "cast": [{"name": "Different Actor"}],
                "crew": [{"name": "Cem Yılmaz", "job": "Director"}],
            },
        }

        def tmdb_response(path, **params):
            if path == "/search/person":
                return {"results": [{"id": 100, "name": "Cem Yılmaz"}]}
            if path == "/discover/movie":
                self.assertEqual("100", params["with_people"])
                return {"results": movies, "total_pages": 1}
            if path.endswith("/credits"):
                return credits[int(path.split("/")[-2])]
            self.fail(f"Unexpected TMDB path: {path}")

        output = io.StringIO()
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            with redirect_stdout(output):
                found, note = rec.web_pool(
                    {"person": "Cem Yılmaz", "person_role": "cast"},
                    set(),
                )

        self.assertEqual("ok", note)
        self.assertEqual(["movie-43"], [item["id"] for item in found])
        self.assertTrue(rec.passes(found[0], {"person": "Cem Yılmaz", "person_role": "cast"}))
        card = rec.card(found[0], 0, required_actor="Cem Yılmaz")
        self.assertEqual("Cem Yılmaz", card["cast"][0])
        self.assertTrue(any(call.args[0] == "/movie/43/credits" for call in request.call_args_list))
        self.assertTrue(any(call.args[0] == "/movie/44/credits" for call in request.call_args_list))
        self.assertIn('"with_people": "100"', output.getvalue())
        self.assertIn('"person_role": "cast"', output.getvalue())

    def test_multiple_actor_filters_use_tmdb_with_cast_and_verify_credits(self):
        movies = [
            {
                "id": 61 + i,
                "title": f"Mock Actor Movie {i}",
                "release_date": "2022-05-01",
                "genre_ids": [35],
                "overview": "A sufficiently long overview for actor filter tests.",
                "vote_average": 7.4,
            }
            for i in range(3)
        ]
        credits = {
            61: ["Cem Yılmaz", "Yılmaz Erdoğan"],
            62: ["Cem Yılmaz"],
            63: ["Yılmaz Erdoğan"],
        }
        filters = {
            "persons": ["Cem Yılmaz", "Yılmaz Erdoğan"],
            "persons_all": True,
            "person_role": "cast",
        }

        def tmdb_response(path, **params):
            if path == "/search/person":
                person = params["query"]
                actor_id = 100 if person == "Cem Yılmaz" else 200
                return {"results": [{"id": actor_id, "name": person}]}
            if path == "/discover/movie":
                expected = "100,200" if filters["persons_all"] else "100|200"
                self.assertEqual(expected, params["with_cast"])
                return {"results": movies, "total_pages": 1}
            if path.endswith("/credits"):
                movie_id = int(path.split("/")[-2])
                return {
                    "cast": [{"name": name} for name in credits[movie_id]],
                    "crew": [],
                }
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            found, note = rec.web_pool(filters, set())

            self.assertEqual("ok", note)
            self.assertEqual(["movie-61"], [item["id"] for item in found])
            self.assertTrue(rec.passes(found[0], filters))
            card = rec.card(
                found[0],
                0,
                required_actors=filters["persons"],
            )
            self.assertEqual(
                ["Cem Yılmaz", "Yılmaz Erdoğan"],
                card["cast"][:2],
            )
            self.assertEqual(
                ["Cem Yılmaz", "Yılmaz Erdoğan"],
                [
                    call.kwargs["query"] for call in request.call_args_list
                    if call.args[0] == "/search/person"
                ],
            )

            filters["persons_all"] = False
            found, note = rec.web_pool(filters, set())

        self.assertEqual("ok", note)
        self.assertEqual(["movie-61", "movie-62", "movie-63"], [item["id"] for item in found])
        self.assertTrue(any(
            call.args[0] == "/discover/movie" and call.kwargs["with_cast"] == "100|200"
            for call in request.call_args_list
        ))

    def test_actor_and_director_filters_are_both_sent_and_verified(self):
        movies = [
            {
                "id": 71 + i,
                "title": f"Mock Credit Movie {i}",
                "release_date": "2022-05-01",
                "genre_ids": [35],
                "overview": "A sufficiently long overview for credit verification.",
                "vote_average": 7.4,
            }
            for i in range(2)
        ]
        filters = {
            "persons": ["Cem Yılmaz", "Yılmaz Erdoğan"],
            "persons_all": True,
            "directors": ["Christopher Nolan"],
        }

        def tmdb_response(path, **params):
            if path == "/search/person":
                person_ids = {
                    "Cem Yılmaz": 100,
                    "Yılmaz Erdoğan": 200,
                    "Christopher Nolan": 300,
                }
                person = params["query"]
                return {"results": [{"id": person_ids[person], "name": person}]}
            if path == "/discover/movie":
                self.assertEqual("100,200", params["with_cast"])
                self.assertEqual("300", params["with_crew"])
                return {"results": movies, "total_pages": 1}
            if path.endswith("/credits"):
                movie_id = int(path.split("/")[-2])
                director = "Christopher Nolan" if movie_id == 71 else "Different Director"
                return {
                    "cast": [{"name": "Cem Yılmaz"}, {"name": "Yılmaz Erdoğan"}],
                    "crew": [{"name": director, "job": "Director"}],
                }
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"comedy": 35}, {35: "Comedy"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response):
            found, note = rec.web_pool(filters, set())

        self.assertEqual("ok", note)
        self.assertEqual(["movie-71"], [item["id"] for item in found])
        self.assertTrue(rec.passes(found[0], filters))

    def test_collection_exclusion_uses_tmdb_parts_and_keeps_actor_filter(self):
        movies = [
            {
                "id": 671,
                "title": "Harry Potter and the Philosopher's Stone",
                "release_date": "2001-11-16",
                "genre_ids": [12],
                "overview": "Harry Potter discovers his magical heritage.",
                "vote_average": 7.9,
            },
            {
                "id": 910,
                "title": "Beauty and the Beast",
                "release_date": "2017-03-16",
                "genre_ids": [10749],
                "overview": "A young woman finds adventure in a magical castle.",
                "vote_average": 7.1,
            },
        ]

        def tmdb_response(path, **params):
            if path == "/search/collection":
                self.assertEqual("harry potter", params["query"])
                return {"results": [{"id": 1241, "name": "Harry Potter Collection"}]}
            if path == "/collection/1241":
                return {"parts": [{"id": 671}, {"id": 672}, {"id": 673}]}
            if path == "/search/person":
                self.assertEqual("Emma Watson", params["query"])
                return {"results": [{"id":  actor_id, "name": "Emma Watson"}]}
            if path == "/discover/movie":
                self.assertEqual(str(actor_id), params["with_people"])
                return {"results": movies, "total_pages": 1}
            if path == "/movie/910/credits":
                return {"cast": [{"name": "Emma Watson"}], "crew": []}
            self.fail(f"Unexpected TMDB path: {path}")

        actor_id = 1235
        output = io.StringIO()
        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({"romance": 10749}, {10749: "Romance"})
        ), patch.object(rec, "tmdb_get", side_effect=tmdb_response) as request:
            with redirect_stdout(output):
                found, note = rec.web_pool(
                    {
                        "person": "Emma Watson",
                        "person_role": "cast",
                        "exclude_collections": ["harry potter"],
                    },
                    set(),
                )

        self.assertEqual("ok", note)
        self.assertEqual(["movie-910"], [item["id"] for item in found])
        self.assertEqual(["Emma Watson"], found[0]["cast"].split("|")[:1])
        self.assertTrue(any(call.args[0] == "/search/collection" for call in request.call_args_list))
        self.assertTrue(any(call.args[0] == "/collection/1241" for call in request.call_args_list))
        self.assertFalse(any(call.args[0] == "/movie/671/credits" for call in request.call_args_list))
        self.assertTrue(any(call.args[0] == "/movie/910/credits" for call in request.call_args_list))
        self.assertIn('"movie_ids": [671, 672, 673]', output.getvalue())

    def test_web_pool_drops_excluded_actor_before_ranking(self):
        movie = {
            "id": 910,
            "title": "A Local Movie",
            "release_date": "2020-01-01",
            "genre_ids": [],
            "overview": "An overview long enough to make this a viable web candidate.",
            "vote_average": 7.0,
            "vote_count": 100,
            "popularity": 10,
        }

        def tmdb_response(path, **params):
            if path == "/discover/movie":
                return {"results": [movie], "total_pages": 1}
            if path == "/movie/910/credits":
                return {"cast": [{"name": "Zendaya"}], "crew": []}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "TMDB_API_KEY", "fake-key"), patch.object(
            rec, "is_online", return_value=True
        ), patch.object(
            rec, "genre_maps", return_value=({}, {})
        ), patch.object(
            rec, "tmdb_get", side_effect=tmdb_response
        ) as request:
            found, note = rec.web_pool({"exclude_persons": ["Zendaya"]}, set())

        self.assertEqual("ok", note)
        self.assertEqual([], found)
        self.assertTrue(any(call.args[0] == "/movie/910/credits" for call in request.call_args_list))

    def test_local_results_survive_web_search_error(self):
        local = candidate("movie-1")
        with patch.object(rec, "search", return_value=[local]), patch.object(
            rec, "web_ranked", return_value=([], "error: 401")
        ):
            found, dropped, used_web, note = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True
            )
        self.assertEqual(["movie-1"], [item["id"] for item in found])
        self.assertEqual([], dropped)
        self.assertFalse(used_web)
        self.assertEqual("error: 401", note)

    def test_local_search_exception_propagates_from_gather(self):
        with patch.object(rec, "search", side_effect=RuntimeError("index unavailable")):
            with self.assertRaisesRegex(RuntimeError, "index unavailable"):
                rec.gather([0.0], {}, set(), set(), need=1, use_web=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
