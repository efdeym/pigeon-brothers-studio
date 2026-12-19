import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def load_recommender():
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
        import recommender

    return recommender


rec = load_recommender()


def movie(**overrides):
    result = {
        "id": "movie-1",
        "type": "movie",
        "year": 2020,
        "runtime": 100,
        "rating": 7.5,
        "genres": "Comedy|Drama",
        "countries": "US|GB",
        "director": "Jane Doe",
        "cast": "Alex Actor",
        "_p": rec.norm_text("Jane Doe|Alex Actor"),
        "cert": "PG-13",
    }
    result.update(overrides)
    return result


class PassesFilterTests(unittest.TestCase):
    def setUp(self):
        self.original_has_certs = rec._has_certs
        rec._has_certs = True

    def tearDown(self):
        rec._has_certs = self.original_has_certs

    def check_passes(self, expected, metadata, filters, has_certs=None):
        if has_certs is not None:
            rec._has_certs = has_certs
        try:
            actual = rec.passes(metadata, filters)
        except (TypeError, ValueError) as err:
            self.fail(f"passes raised {type(err).__name__}: {err}")
        self.assertEqual(expected, actual)

    def test_genre_match_passes_case_insensitively(self):
        self.check_passes(True, movie(), {"genres": ["comedy"]})

    def test_genre_mismatch_fails(self):
        self.check_passes(False, movie(), {"genres": ["Horror"]})

    def test_requested_movie_ids_are_an_exact_hard_filter(self):
        filters = {"movie_query": "spiderman", "include_movie_ids": [1, 2, 3]}
        self.check_passes(True, movie(tmdb_id=2), filters)
        self.check_passes(False, movie(tmdb_id=4), filters)
        self.check_passes(False, movie(), filters)

    def test_movie_request_resolves_collection_parts_from_tmdb(self):
        def tmdb_response(path, **params):
            if path == "/search/collection":
                return {"results": [{"id": 99, "name": "Spider-Man Collection"}]}
            if path == "/collection/99":
                return {"parts": [{"id": 1}, {"id": 2}, {"id": 3}]}
            if path == "/search/movie":
                return {"results": [
                    {"id": 3, "title": "Spider-Man"},
                    {"id": 4, "title": "Spider-Man: Homecoming"},
                    {"id": 5, "title": "Spider-Man: Far From Home"},
                    {"id": 6, "title": "Spider-Man: No Way Home"},
                    {"id": 7, "title": "Unrelated"},
                ]}
            self.fail(f"Unexpected TMDB path: {path}")

        rec._resolve_collection_movie_ids.cache_clear()
        with patch.object(rec, "titles_search", return_value=[]), patch.object(
            rec, "_local_collection_movie_ids", return_value=()
        ), patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", side_effect=tmdb_response
        ) as tmdb_get:
            ids = rec.resolve_movie_request("spiderman")

        self.assertEqual((1, 2, 3, 4, 5, 6), ids)
        paths = [call.args[0] for call in tmdb_get.call_args_list]
        self.assertIn("/search/collection", paths)
        self.assertIn("/search/movie", paths)

    def test_movie_request_requires_a_tmdb_match(self):
        with patch.object(
            rec, "titles_search", return_value=[{"id": "movie-123"}]
        ), patch.object(rec, "web_status", return_value="off"):
            self.assertEqual((), rec.resolve_movie_request("unmatched title"))

    def test_movie_request_ignores_dissimilar_tmdb_title_results(self):
        def tmdb_response(path, **params):
            if path == "/search/movie":
                return {"results": [{"id": 123, "title": "Spider-Man"}]}
            if path == "/search/collection":
                return {"results": []}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", side_effect=tmdb_response
        ):
            self.assertEqual((), rec.resolve_movie_request("letterbox art films"))

    def test_movie_request_accepts_a_close_tmdb_title_match(self):
        def tmdb_response(path, **params):
            if path == "/search/movie":
                return {"results": [{"id": 123, "title": "Interstellar"}]}
            if path == "/search/collection":
                return {"results": []}
            self.fail(f"Unexpected TMDB path: {path}")

        with patch.object(rec, "web_status", return_value="ok"), patch.object(
            rec, "tmdb_get", side_effect=tmdb_response
        ):
            self.assertEqual((123,), rec.resolve_movie_request("Interstllar"))

    def test_mood_genre_and_selected_genre_are_both_required(self):
        filters = {"mood_genres": ["Comedy"], "genres": ["Thriller"]}
        self.check_passes(False, movie(genres="Thriller"), filters)
        self.check_passes(True, movie(genres="Comedy|Thriller"), filters)

    def test_arthouse_requires_rating_vote_floor_and_excludes_mainstream_family(self):
        filters = {"arthouse": True}
        base = {
            "rating": 7.6,
            "vote_count": 120,
            "popularity": 12,
            "genres": "Drama",
        }
        self.check_passes(True, movie(**base), filters)
        self.check_passes(False, movie(**{**base, "genres": "Family"}), filters)
        self.check_passes(False, movie(**{**base, "rating": 6.9}), filters)
        self.check_passes(False, movie(**{**base, "vote_count": 49}), filters)
        self.check_passes(False, movie(**{**base, "vote_count": 5001}), filters)
        self.check_passes(False, movie(**{**base, "popularity": 50.1}), filters)
        self.check_passes(False, movie(**{**base, "genres": "Family|Drama"}), filters)
        self.check_passes(False, movie(**{**base, "genres": "Animation|Drama"}), filters)
        self.check_passes(False, movie(**{**base, "genres": "Comedy"}), filters)
        self.check_passes(False, movie(**{**base, "popularity": None}), filters)

    def test_arthouse_relaxations_only_loosen_the_selected_subcondition(self):
        base = {
            "rating": 7.6,
            "vote_count": 120,
            "popularity": 12,
            "genres": "Drama",
        }
        cases = (
            ("rating", {"rating": 6.9}),
            ("votes", {"vote_count": 20}),
            ("votes", {"vote_count": 5001}),
            ("popularity", {"popularity": 50.1}),
            ("family", {"genres": "Family|Drama"}),
        )
        for relaxed, changes in cases:
            with self.subTest(relaxed=relaxed, changes=changes):
                self.check_passes(
                    True,
                    movie(**{**base, **changes}),
                    {"arthouse": True, "arthouse_relaxed": [relaxed]},
                )
        self.check_passes(
            True,
            movie(**{**base, "genres": "Animation|Drama"}),
            {"arthouse": True, "arthouse_relaxed": ["family"]},
        )
        self.assertNotIn("arthouse", rec.active_relaxable_filters({"arthouse": True}))
    def test_arthouse_ranking_boosts_festival_and_auteur_signals(self):
        festival = movie(
            id="festival", rating=7.8, popularity=20, vote_count=100,
            keywords="Cannes Film Festival",
        )
        auteur = movie(
            id="auteur", rating=7.7, popularity=15, vote_count=100,
            director="Auteur Director",
        )
        ordinary = movie(
            id="ordinary", rating=7.8, popularity=10, vote_count=100,
        )
        ordered = sorted(
            [ordinary, auteur, festival],
            key=lambda film: rec._arthouse_rank_key(film, {"auteur director"}),
        )
        self.assertEqual(["festival", "auteur", "ordinary"], [film["id"] for film in ordered])

    def test_arthouse_ranking_does_not_overvalue_tiny_vote_samples(self):
        established = movie(
            id="established", rating=8.2, vote_count=4500, popularity=20,
        )
        tiny_sample = movie(
            id="tiny-sample", rating=9.8, vote_count=60, popularity=5,
        )

        ordered = sorted(
            [tiny_sample, established],
            key=lambda film: rec._arthouse_rank_key(film, set()),
        )

        self.assertEqual(["established", "tiny-sample"], [film["id"] for film in ordered])

    def test_auteur_signal_uses_consistently_high_rated_directors(self):
        filmography = [
            movie(
                id=f"film-{number}",
                director="Auteur Director",
                rating=7.8,
                vote_count=150,
                popularity=12,
                genres="Drama",
            )
            for number in range(3)
        ]
        directors = rec._catalog_auteur_directors(filmography)
        self.assertIn("auteur director", directors)

    def test_theme_filter_without_genre_filter_does_not_raise(self):
        self.check_passes(
            True,
            movie(keywords="christmas|new year's eve", overview="A holiday story."),
            {"required_themes": ["yilbasi"]},
        )

    def test_holiday_theme_matches_overview_or_keywords(self):
        filters = {"required_themes": ["yilbasi"]}
        self.check_passes(True, movie(overview="A Christmas Eve gathering."), filters)
        self.check_passes(True, movie(keywords="new year's eve"), filters)
        self.check_passes(False, movie(overview="A winter romance."), filters)

    def test_halloween_animation_requires_animation_and_halloween_theme(self):
        filters = {"genres": ["Animation"], "required_themes": ["halloween"]}
        self.check_passes(
            True,
            movie(genres="Animation", keywords="halloween"),
            filters,
        )
        self.check_passes(
            False,
            movie(genres="Horror", keywords="halloween"),
            filters,
        )
        self.check_passes(
            False,
            movie(genres="Animation", keywords="christmas"),
            filters,
        )

    def test_violence_preference_excludes_higher_certifications_and_gore_content(self):
        filters = {"max_cert": "PG-13", "exclude_themes": ["gore"]}
        self.check_passes(
            True,
            movie(cert="PG-13", overview="A tense mystery."),
            filters,
        )
        self.check_passes(
            False,
            movie(cert="R", overview="A tense mystery."),
            filters,
        )
        self.check_passes(
            False,
            movie(cert="PG-13", keywords="violence"),
            filters,
        )

    def test_superhero_theme_matches_overview_or_keywords(self):
        filters = {"required_themes": ["superkahraman"]}
        self.check_passes(True, movie(overview="A superhero saves the city."), filters)
        self.check_passes(True, movie(keywords="superhero"), filters)
        self.check_passes(False, movie(overview="A romantic comedy."), filters)

    def test_all_requested_genres_are_required_for_romantic_comedy(self):
        filters = {"genres": ["Comedy", "Romance"], "genres_all": True}
        self.check_passes(True, movie(genres="Comedy|Romance"), filters)
        self.check_passes(False, movie(genres="Comedy|Drama"), filters)

    def test_tmdb_keyword_match_satisfies_holiday_theme_without_overview_text(self):
        self.check_passes(
            True,
            movie(source="web", overview="A winter story.", _matched_themes=["yilbasi"]),
            {"required_themes": ["yilbasi"]},
        )

    def test_cast_filter_rejects_director_only_and_unrelated_actors(self):
        filters = {"person": "Cem Yılmaz", "person_role": "cast"}
        self.check_passes(
            True,
            movie(cast="Cem Yılmaz|Alex Actor"),
            filters,
        )
        self.check_passes(
            False,
            movie(cast="Alex Actor", director="Cem Yılmaz"),
            filters,
        )
        self.check_passes(
            False,
            movie(cast="Cem Yılmaz Jr."),
            filters,
        )

    def test_web_cast_filter_requires_verified_cast_metadata(self):
        filters = {"person": "Cem Yılmaz", "person_role": "cast"}
        self.check_passes(
            True,
            movie(source="web", cast="Cem Yılmaz|Alex Actor"),
            filters,
        )
        self.check_passes(
            False,
            movie(source="web", cast="Alex Actor"),
            filters,
        )

    def test_multiple_actor_filter_enforces_and_or_semantics(self):
        both = movie(cast="Cem Yılmaz|Yılmaz Erdoğan|Alex Actor")
        one = movie(cast="Cem Yılmaz|Alex Actor")
        filters = {
            "persons": ["Cem Yılmaz", "Yılmaz Erdoğan"],
            "persons_all": True,
            "person_role": "cast",
        }
        self.check_passes(True, both, filters)
        self.check_passes(False, one, filters)

        filters["persons_all"] = False
        self.check_passes(True, both, filters)
        self.check_passes(True, one, filters)
        self.check_passes(False, movie(cast="Alex Actor"), filters)

    def test_director_filter_requires_every_requested_director(self):
        filters = {"directors": ["Jane Doe", "Other Director"]}
        self.check_passes(
            True,
            movie(director="Jane Doe|Other Director"),
            filters,
        )
        self.check_passes(
            False,
            movie(director="Jane Doe"),
            filters,
        )

    def test_collection_filter_rejects_all_collection_parts_and_title_fallback(self):
        filters = {"exclude_collections": ["Harry Potter"]}
        with patch.object(rec, "_collection_movie_ids", return_value=(671, 672)):
            self.check_passes(False, movie(tmdb_id=671, title="Harry Potter and the Order"), filters)
            self.check_passes(
                False,
                movie(tmdb_id=None, title="Harry Potter and the Goblet"),
                filters,
            )
            self.check_passes(True, movie(tmdb_id=900, title="Emma Watson Film"), filters)

    def test_excluded_actor_is_a_hard_cast_constraint(self):
        filters = {"exclude_persons": ["Zendaya"]}
        self.check_passes(False, movie(cast="Alex Actor|Zendaya"), filters)
        self.check_passes(True, movie(cast="Alex Actor|Other Actor"), filters)

    def test_tmdb_verified_excluded_actor_movies_are_rejected_by_local_id(self):
        filters = {
            "exclude_persons": ["Zendaya"],
            "exclude_person_movie_ids": [777],
        }
        self.check_passes(
            False,
            movie(tmdb_id=777, cast="Robert Pattinson"),
            filters,
        )
        self.check_passes(
            True,
            movie(tmdb_id=778, cast="Robert Pattinson"),
            filters,
        )

    def test_collection_exclusion_is_a_hard_filter(self):
        self.assertIn("exclude_collections", rec.HARD)
        self.assertNotIn("exclude_collections", rec.SOFT)

    def test_excluded_actor_filter_is_hard(self):
        self.assertIn("exclude_persons", rec.HARD)
        self.assertNotIn("exclude_persons", rec.SOFT)

    def test_missing_genre_fails_inclusion_filter(self):
        self.check_passes(False, movie(genres=None), {"genres": ["Comedy"]})

    def test_matching_excluded_genre_fails(self):
        self.check_passes(False, movie(), {"exclude_genres": ["Comedy"]})

    def test_nonmatching_excluded_genre_passes(self):
        self.check_passes(True, movie(), {"exclude_genres": ["Horror"]})

    def test_year_inside_bounds_passes(self):
        self.check_passes(True, movie(year=2015), {"min_year": 2010, "max_year": 2020})

    def test_year_before_minimum_fails(self):
        self.check_passes(False, movie(year=2009), {"min_year": 2010})

    def test_year_after_maximum_fails(self):
        self.check_passes(False, movie(year=2021), {"max_year": 2020})

    def test_missing_year_fails_minimum_year_filter(self):
        self.check_passes(False, movie(year=None), {"min_year": 2010})

    def test_missing_year_fails_maximum_year_filter(self):
        self.check_passes(False, movie(year=None), {"max_year": 2020})

    def test_invalid_years_fail_when_year_filter_is_active(self):
        for year in ("unknown", "", float("nan"), float("inf"), 2020.5, 0):
            with self.subTest(year=year):
                self.check_passes(False, movie(year=year), {"min_year": 2010})
                self.check_passes(False, movie(year=year), {"max_year": 2030})

    def test_year_bounds_are_inclusive_when_both_are_set(self):
        filters = {"min_year": 2010, "max_year": 2020}
        self.check_passes(True, movie(year=2010), filters)
        self.check_passes(True, movie(year=2020), filters)

    def test_runtime_at_limit_passes(self):
        self.check_passes(True, movie(runtime=90), {"max_runtime": 90})

    def test_runtime_over_limit_fails(self):
        self.check_passes(False, movie(runtime=91), {"max_runtime": 90})

    def test_missing_runtime_fails_runtime_filter(self):
        for runtime in (None, 0, "unknown", "", float("nan"), float("inf"), -1):
            with self.subTest(runtime=runtime):
                self.check_passes(False, movie(runtime=runtime), {"max_runtime": 90})

    def test_unknown_web_runtime_fails_runtime_filter(self):
        self.check_passes(
            False,
            movie(runtime=0, source="web"),
            {"max_runtime": 90},
        )

    def test_matching_country_passes(self):
        self.check_passes(True, movie(), {"country": "US"})

    def test_no_country_filter_accepts_movies_from_any_country(self):
        self.check_passes(True, movie(countries="TR"), {})
        self.check_passes(True, movie(countries="US"), {})

    def test_multiple_countries_match_any_selected_country(self):
        filters = {"countries": ["US", "JP"]}
        self.check_passes(True, movie(countries="JP"), filters)
        self.check_passes(False, movie(countries="FR"), filters)

    def test_missing_country_fails(self):
        self.check_passes(False, movie(countries=None), {"country": "US"})

    def test_excluded_country_rejects_local_and_web_movies(self):
        filters = {"exclude_countries": ["TR"]}
        self.check_passes(False, movie(countries="TR"), filters)
        self.check_passes(
            False,
            movie(countries="TR", source="web"),
            filters,
        )
        self.check_passes(True, movie(countries="US"), filters)

    def test_actor_match_passes(self):
        self.check_passes(True, movie(), {"person": "Alex Actor"})

    def test_actor_mismatch_fails(self):
        self.check_passes(False, movie(), {"person": "Other Actor"})

    def test_director_match_passes(self):
        self.check_passes(True, movie(), {"person": "Jane Doe"})

    def test_director_mismatch_fails(self):
        self.check_passes(False, movie(), {"person": "Other Director"})

    def test_age_15_allows_pg13(self):
        self.check_passes(True, movie(cert="PG-13"), {"max_cert": "PG-13"})

    def test_age_15_rejects_r(self):
        self.check_passes(False, movie(cert="R"), {"max_cert": "PG-13"})

    def test_age_15_allows_g(self):
        self.check_passes(True, movie(cert="G"), {"max_cert": "PG-13"})

    def test_age_15_allows_pg(self):
        self.check_passes(True, movie(cert="PG"), {"max_cert": "PG-13"})

    def test_missing_cert_is_rejected_when_index_has_certifications(self):
        self.check_passes(False, movie(cert=""), {"max_cert": "PG-13"}, has_certs=True)

    def test_risky_genre_missing_cert_is_rejected_without_index_certifications(self):
        self.check_passes(
            False,
            movie(cert="", genres="Thriller"),
            {"max_cert": "PG-13"},
            has_certs=False,
        )

    def test_missing_cert_is_rejected_when_has_certs_is_false(self):
        self.check_passes(
            False,
            movie(cert="", genres="Comedy"),
            {"max_cert": "PG-13"},
            has_certs=False,
        )

    def test_horror_keyword_tag_excludes_horror_averse_family_film(self):
        horror_tags = movie(
            genres="Animation|Family",
            keywords="witch|curse|ghost",
        )
        self.check_passes(False, horror_tags, {"exclude_genres": ["Horror"]})

    def test_gore_is_excluded_by_explicit_keywords_not_overview_only(self):
        violent = movie(
            genres="Drama",
            keywords="violence|massacre",
            overview="A tense drama.",
        )
        family_text_only = movie(
            genres="Drama",
            keywords="family",
            overview="A violent tragedy with a peaceful ending.",
        )
        self.check_passes(False, violent, {"exclude_themes": ["gore"]})
        self.check_passes(True, family_text_only, {"exclude_themes": ["gore"]})

    def test_cin_theme_is_excluded_but_country_remains_separate(self):
        jinn = movie(
            genres="Fantasy",
            countries="US",
            overview="A family meets a djinn and a genie.",
        )
        china = movie(
            genres="Drama",
            countries="CN",
            overview="A story about a Chinese family.",
        )
        self.check_passes(False, jinn, {"exclude_themes": ["cin"]})
        self.check_passes(True, china, {"exclude_themes": ["cin"]})
        self.check_passes(False, china, {"country": "US"})
        self.check_passes(True, china, {"country": "CN"})

    def test_r_limit_allows_r(self):
        self.check_passes(True, movie(cert="R"), {"max_cert": "R"})

    def test_r_limit_allows_lower_certifications(self):
        for cert in ("G", "PG", "PG-13"):
            with self.subTest(cert=cert):
                self.check_passes(True, movie(cert=cert), {"max_cert": "R"})

    def test_r_limit_rejects_nc17(self):
        self.check_passes(False, movie(cert="NC-17"), {"max_cert": "R"})

    def test_rating_at_minimum_passes(self):
        self.check_passes(True, movie(rating=7.0), {"min_rating": 7.0})

    def test_rating_above_minimum_passes(self):
        self.check_passes(True, movie(rating=7.1), {"min_rating": 7.0})

    def test_rating_below_minimum_fails(self):
        self.check_passes(False, movie(rating=6.9), {"min_rating": 7.0})

    def test_missing_or_invalid_rating_fails_minimum_rating_filter(self):
        for rating in (None, "unrated", "", float("nan"), float("inf"), -1, 10.1):
            with self.subTest(rating=rating):
                self.check_passes(False, movie(rating=rating), {"min_rating": 7.0})

    def test_zero_rating_is_a_valid_numeric_rating_at_a_zero_minimum(self):
        self.check_passes(True, movie(rating=0), {"min_rating": 0})


if __name__ == "__main__":
    unittest.main(verbosity=2)
