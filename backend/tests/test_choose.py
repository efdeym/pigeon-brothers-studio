import unittest
from unittest.mock import patch

import recommender as rec


class TestChoose(unittest.TestCase):
    @staticmethod
    def candidate(movie_id, score=1.0):
        return {
            "id": movie_id,
            "title": f"Film {movie_id}",
            "year": 2020,
            "genres": "Comedy",
            "overview": "A simple film story.",
            "score": score,
        }

    def test_selects_ranked_candidates_without_an_llm_call(self):
        candidates = [
            self.candidate("movie-1", 0.9),
            self.candidate("movie-2", 0.8),
            self.candidate("movie-3", 0.7),
            self.candidate("movie-4", 0.6),
        ]
        with patch.object(rec._ollama_client, "chat") as model, patch.object(
            rec, "template_why", return_value="Suitable film."
        ):
            intro, picks = rec.choose(
                "Comedy", "Comedy", candidates, "test-model", "English", 3
            )

        model.assert_not_called()
        self.assertEqual(
            ["movie-1", "movie-2", "movie-3"],
            [pick["id"] for pick in picks],
        )
        self.assertEqual(3, len(picks))
        self.assertTrue(all(pick["why"] == "Suitable film." for pick in picks))
        self.assertIn("Film movie-1", intro)
        self.assertNotIn("Film movie-4", intro)

    def test_returns_available_unique_candidates_when_pool_is_short(self):
        candidates = [
            self.candidate("movie-1"),
            self.candidate("movie-1"),
            self.candidate("movie-2"),
        ]
        with patch.object(rec, "template_why", return_value="Suitable film."):
            _, picks = rec.choose(
                "Comedy", "Comedy", candidates, "test-model", "English", 3
            )

        self.assertEqual(["movie-1", "movie-2"], [pick["id"] for pick in picks])

    def test_no_candidates_returns_no_picks(self):
        intro, picks = rec.choose(
            "Comedy", "Comedy", [], "test-model", "English", 3
        )
        self.assertEqual([], picks)
        self.assertTrue(intro)


if __name__ == "__main__":
    unittest.main()
