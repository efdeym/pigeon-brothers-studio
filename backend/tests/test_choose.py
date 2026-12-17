
import json
import unittest
from unittest.mock import patch

import recommender as rec


class TestChoose(unittest.TestCase):

    def candidate(self, movie_id):
        return {
            "id": movie_id,
            "title": f"Film {movie_id}",
            "overview": "A simple film story.",
        }

    def choose_movies(self, candidates, ai_picks, count=3):
        response = {
            "message": {
                "content": json.dumps({
                    "intro": "Film recommendations.",
                    "picks": ai_picks
                })
            }
        }

        with patch.object(rec._ollama_client, "chat",
                          return_value=response) as mock_chat, \
             patch.object(rec, "_line", return_value="Film"), \
             patch.object(rec, "mixed", return_value=False), \
             patch.object(rec, "template_why",
                          return_value="Suitable film."):

            intro, picks = rec.choose(
                "Comedy", "Comedy", candidates,
                "test-model", "English", count
            )

            if candidates and count > 0:
                mock_chat.assert_called_once()

            return intro, picks, mock_chat

    def test_one_candidate_requested_three(self):
        _, picks, _ = self.choose_movies(
            [self.candidate("1")], []
        )
        self.assertEqual(len(picks), 1)

    def test_two_candidates_requested_three(self):
        intro, picks, _ = self.choose_movies(
            [self.candidate("1"), self.candidate("2")], []
        )
        self.assertEqual(len(picks), 2)
        self.assertIn("Film 1", intro)
        self.assertIn("Film 2", intro)
        self.assertEqual(
            [f"Film {number}" for number in ("1", "2")],
            [pick["title"] for pick in picks],
        )

    def test_intro_lists_only_the_selected_cards(self):
        intro, picks, _ = self.choose_movies(
            [self.candidate("1"), self.candidate("2")],
            [{"id": "2"}],
            count=1,
        )
        self.assertEqual(["Film 2"], [pick["title"] for pick in picks])
        self.assertIn("Film 2", intro)
        self.assertNotIn("Film 1", intro)

    def test_no_candidates(self):
        _, picks, mock_chat = self.choose_movies([], [])
        self.assertEqual(picks, [])
        mock_chat.assert_not_called()

    def test_invalid_movie_id(self):
        _, picks, _ = self.choose_movies(
            [self.candidate("1")],
            [{"id": "fake-id", "why": "AI generated"}]
        )
        self.assertEqual([p["id"] for p in picks], ["1"])

    def test_duplicate_movie_id(self):
        _, picks, _ = self.choose_movies(
            [self.candidate("1"), self.candidate("2")],
            [{"id": "1"}, {"id": "1"}]
        )
        self.assertEqual(len(picks), 2)
        self.assertEqual(len({p["id"] for p in picks}), 2)

    def test_requested_count_limit(self):
        _, picks, _ = self.choose_movies(
            [self.candidate(str(i)) for i in range(5)],
            [],
            count=3
        )
        self.assertEqual(len(picks), 3)

    def test_duplicate_candidates(self):
        _, picks, _ = self.choose_movies(
            [self.candidate("1"), self.candidate("1")],
            []
        )
        self.assertEqual(len(picks), 1)


if __name__ == "__main__":
    unittest.main()
