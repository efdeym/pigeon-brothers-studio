import unittest
from unittest.mock import patch

import easter_eggs


class EasterEggMatchingTests(unittest.TestCase):
    def test_every_configured_trigger_matches(self):
        for egg in easter_eggs.EASTER_EGGS:
            for trigger in egg["triggers"]:
                with self.subTest(egg=egg["id"], trigger=trigger):
                    self.assertEqual(
                        egg["id"],
                        easter_eggs.match_easter_egg(trigger)["id"],
                    )

    def test_common_words_and_numbers_only_match_as_whole_messages(self):
        for text in (
            "42 yaşındayım",
            "101 dakikalık film",
            "ayakkabı filmi",
            "ayak izi",
            "bu akşam 007 gibi bir film",
            "a cameo appearance",
            "A113 is in the background",
        ):
            with self.subTest(text=text):
                self.assertIsNone(easter_eggs.match_easter_egg(text))

    def test_long_quotes_match_inside_sentences_with_fuzzy_variations(self):
        cases = {
            "Somewhere I heard: with great poweR comes great responsibilty!":
                "spider-man",
            "May the force be with you, please.":
                "star-wars",
            "Platform 9 3/4 is over there.":
                "harry-potter-platform",
            "The first rule of Fight Club...":
                "fight-club",
        }
        for text, expected_id in cases.items():
            with self.subTest(text=text):
                self.assertEqual(
                    expected_id,
                    easter_eggs.match_easter_egg(text)["id"],
                )

    def test_101_returns_both_matrix_and_dalmatians_targets(self):
        egg = easter_eggs.match_easter_egg("101")
        self.assertEqual(
            [
                {"type": "series", "name": "The Matrix"},
                {"type": "film", "name": "101 Dalmatians"},
            ],
            egg["targets"],
        )
        self.assertIn("benekli", egg["message"]["Turkish"])
        self.assertIn("spotted", egg["message"]["English"])

    def test_tmdb_candidates_respect_avoid_genre_and_excluded_ids(self):
        parts = [
            {"id": 1, "title": "The Matrix", "release_date": "1999-03-31", "vote_count": 900},
            {"id": 2, "title": "The Matrix Horror", "release_date": "2003-01-01", "vote_count": 800},
            {"id": 3, "title": "The Matrix Reloaded", "release_date": "2003-05-15", "vote_count": 700},
            {"id": 4, "title": "The Matrix Revolutions", "release_date": "2003-11-05", "vote_count": 600},
            {"id": 5, "title": "The Matrix Resurrections", "release_date": "2021-12-22", "vote_count": 500},
        ]

        def tmdb_get(path, **_params):
            if path == "/search/collection":
                return {"results": [{"id": 77, "name": "The Matrix Collection"}]}
            if path == "/collection/77":
                return {"parts": parts}
            movie_id = int(path.removeprefix("/movie/"))
            return {
                "id": movie_id,
                "title": f"Film {movie_id}",
                "release_date": "2020-01-01",
                "genres": [{"name": "Horror" if movie_id == 2 else "Science Fiction"}],
                "runtime": 120,
                "overview": "A story from the hidden cinema door.",
                "production_countries": [{"iso_3166_1": "US"}],
                "credits": {"cast": [], "crew": []},
            }

        with patch.object(easter_eggs.rec, "web_status", return_value="ok"), patch.object(
            easter_eggs.rec, "tmdb_get", side_effect=tmdb_get
        ):
            result = easter_eggs.recommendations(
                "the-matrix",
                {"exclude_genres": ["Horror"]},
                {"movie-1", "movie-4"},
                3,
                "English",
            )

        self.assertEqual(["movie-5", "movie-3"], [pick["id"] for pick in result["picks"]])

    def test_film_director_and_studio_targets_are_resolved_dynamically(self):
        responses = {
            "/search/movie": {
                "results": [{"id": 31, "title": "Fight Club", "popularity": 10}]
            },
            "/movie/31/recommendations": {"results": []},
            "/movie/31/similar": {
                "results": [
                    {"id": 32, "title": "Related 1"},
                    {"id": 33, "title": "Related 2"},
                ]
            },
            "/search/person": {
                "results": [{"id": 41, "name": "Quentin Tarantino"}]
            },
            "/person/41/movie_credits": {
                "crew": [{"id": 42, "title": "Filmography", "job": "Director"}]
            },
            "/search/company": {
                "results": [{"id": 51, "name": "Pixar"}]
            },
            "/discover/movie": {
                "results": [{"id": 52, "title": "Studio film"}]
            },
        }
        calls = []

        def tmdb_get(path, **params):
            calls.append((path, params))
            return responses[path]

        with patch.object(easter_eggs.rec, "tmdb_get", side_effect=tmdb_get):
            film_ids = easter_eggs._film_ids({"type": "film", "name": "Fight Club"})
            director_ids = easter_eggs._film_ids(
                {"type": "director", "name": "Quentin Tarantino"}
            )
            studio_ids = easter_eggs._film_ids(
                {"type": "studio", "name": "Pixar"}
            )

        self.assertEqual([31, 32, 33], [movie["id"] for movie in film_ids])
        self.assertEqual([42], [movie["id"] for movie in director_ids])
        self.assertEqual([52], [movie["id"] for movie in studio_ids])
        self.assertIn(
            ("/discover/movie", {
                "with_companies": 51,
                "sort_by": "vote_count.desc",
                "vote_count.gte": 1,
                "page": 1,
            }),
            calls,
        )


if __name__ == "__main__":
    unittest.main()
