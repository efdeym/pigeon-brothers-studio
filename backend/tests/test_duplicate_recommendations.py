import importlib
import json
import unittest
from unittest.mock import patch

from test_filter_relaxation import main
from test_recommender_passes import rec


def candidate(
    title_id,
    title="Example Film",
    year=2020,
    genres="Comedy",
    *,
    tmdb_id=None,
    imdb_id="",
    director="Jane Doe",
    cast="Alex Actor|Sam Actor",
    runtime=100,
    overview="A quiet story follows a family over one summer.",
    source="local",
    score=0.9,
):
    return {
        "id": title_id,
        "tmdb_id": tmdb_id,
        "imdb_id": imdb_id,
        "title": title,
        "year": year,
        "genres": genres,
        "director": director,
        "cast": cast,
        "runtime": runtime,
        "overview": overview,
        "source": source,
        "score": score,
    }


def llm_result(picks, intro="Here's tonight's programme:"):
    return {
        "message": {
            "content": json.dumps({"intro": intro, "picks": picks}),
        },
    }


class DuplicateRecommendationTests(unittest.TestCase):
    def test_choose_deduplicates_repeated_candidate_id(self):
        item = candidate("movie-1")
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result([
                {"id": "movie-1", "why": "A comedy film from 2020."},
                {"id": "movie-1", "why": "A comedy film from 2020."},
            ]),
            create=True,
        ):
            _, picks = rec.choose("comedy", "A comedy", [item], "mock", "English", 2)

        self.assertEqual(["movie-1"], [pick["id"] for pick in picks])

    def choose_ids(self, first, second):
        with patch.object(
            rec.ollama,
            "chat",
            return_value=llm_result([
                {"id": "local-1", "why": "A comedy film from 2020."},
                {"id": "web-99", "why": "A comedy film from 2020."},
            ]),
            create=True,
        ):
            _, picks = rec.choose(
                "comedy", "A comedy", [first, second], "mock", "English", 2
            )
        return picks

    def test_different_internal_ids_with_same_tmdb_id_are_recommended_once(self):
        first = candidate("local-copy", tmdb_id=77)
        second = candidate("web-copy", tmdb_id=77, source="web")
        picks = self.choose_ids(first, second)

        self.assertEqual(["local-copy"], [pick["id"] for pick in picks])

    def test_different_internal_ids_with_same_imdb_id_are_recommended_once(self):
        first = candidate("local-copy", tmdb_id=77, imdb_id="tt1234567")
        second = candidate("web-copy", tmdb_id=88, imdb_id="TT1234567", source="web")
        picks = self.choose_ids(first, second)

        self.assertEqual(["local-copy"], [pick["id"] for pick in picks])

    def test_same_title_and_year_with_different_tmdb_ids_are_preserved(self):
        first = candidate("movie-101", tmdb_id=101)
        second = candidate("movie-202", tmdb_id=202)
        picks = self.choose_ids(first, second)

        self.assertEqual({"movie-101", "movie-202"}, {pick["id"] for pick in picks})

    def test_metadata_fallback_requires_high_confidence_match(self):
        first = candidate("local-copy")
        same = candidate("web-copy", source="web")
        different = candidate("other-copy", director="Different Director", source="web")

        self.assertTrue(rec.same_movie(first, same))
        self.assertFalse(rec.same_movie(first, different))

    def test_search_excludes_persisted_same_movie_under_another_id(self):
        np = rec.np

        excluded = candidate("old-copy", tmdb_id=77)
        available = candidate("new-copy", tmdb_id=77)
        fake_index = rec.Index(
            ids=[available["id"]],
            metas=[available],
            overviews=[available["overview"]],
            matrix=np.asarray([[1.0]], dtype=np.float32),
            pos={available["id"]: 0},
        )
        with patch.object(rec, "index", return_value=fake_index):
            results = rec.search(
                np.asarray([1.0], dtype=np.float32), {}, set(),
                excluded_movies=[excluded],
            )

        self.assertEqual([], results)

    def test_same_title_and_year_without_supporting_metadata_are_preserved(self):
        first = candidate("film-a", tmdb_id=None, director="", cast="", runtime=0, overview="")
        second = candidate("film-b", tmdb_id=None, director="", cast="", runtime=0, overview="")

        self.assertFalse(rec.same_movie(first, second))

    def test_local_and_web_candidates_with_same_tmdb_id_are_returned_once(self):
        local = candidate("local-copy", tmdb_id=77, score=0.9, source="local")
        web = candidate("web-copy", tmdb_id=77, score=0.8, source="web")
        fake_index = rec.Index(
            ids=[local["id"]],
            metas=[local],
            overviews=[local["overview"]],
            matrix=None,
            pos={local["id"]: 0},
        )
        with patch.object(rec, "index", return_value=fake_index), patch.object(
            rec, "search", return_value=[local]
        ), patch.object(rec, "web_ranked", return_value=([web], "ok")):
            found, dropped, _, _ = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )

        self.assertEqual(["local-copy"], [item["id"] for item in found])
        self.assertEqual([], dropped)

    def test_feedback_actions_keep_card_identity_metadata(self):
        card = candidate("movie-77", tmdb_id=77, imdb_id="tt1234567")
        for action in ("swap", "dislike", "watched"):
            with self.subTest(action=action):
                body = main.FeedbackIn(
                    title_id=card["id"], title=card["title"], action=action, card=card
                )
                with patch.object(main.db, "add", create=True) as add, patch.object(
                    main.db, "remove", create=True
                ):
                    self.assertEqual({"ok": True}, main.feedback(body))
                add.assert_called_once_with(card["id"], card["title"], action, card)

    def test_feedback_endpoint_accepts_swap_and_dislike_actions(self):
        for action in ("swap", "dislike"):
            with self.subTest(action=action):
                body = main.FeedbackIn(
                    title_id="movie-1",
                    title="Example Film",
                    action=action,
                )
                with patch.object(main.db, "add", create=True) as add:
                    self.assertEqual({"ok": True}, main.feedback(body))
                add.assert_called_once_with("movie-1", "Example Film", action, None)

    def test_recommendation_excludes_frontend_and_persisted_ids(self):
        shown_id = "shown-in-this-session"
        persisted_ids = {"swapped-id", "disliked-id", "watched-id"}
        saved_movie = candidate("swapped-id", tmdb_id=77, imdb_id="tt1234567")
        persisted_movies = [{**saved_movie, "id": "swapped-id"}]
        item = candidate("new-movie")
        body = main.RecommendIn(
            mode="mood",
            text="a quiet comedy",
            lang="English",
            count=1,
            web=False,
            exclude_ids=[shown_id],
        )
        observed = {}

        def gather(_vec, _filters, _locked, exclude, _need, _web, **kwargs):
            observed["exclude"] = exclude
            observed["excluded_movies"] = kwargs.get("excluded_movies")
            return [item], [], False, "off"

        with patch.object(main.db, "excluded_ids", return_value=persisted_ids), patch.object(
            main.db, "excluded_movies", return_value=persisted_movies, create=True
        ), patch.object(
            rec, "pick_model", return_value="mock"
        ), patch.object(rec, "to_english", return_value="quiet comedy"), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(rec, "gather", side_effect=gather), patch.object(
            rec, "choose", return_value=("Intro", [{**item, "why": "A comedy film."}])
        ), patch.object(
            rec,
            "card",
            side_effect=lambda pick, _i, required_actor=None, **_kwargs: {"id": pick["id"]},
        ):
            main.recommend(body)

        self.assertEqual({shown_id} | persisted_ids, observed["exclude"])
        self.assertEqual(persisted_movies, observed["excluded_movies"])

    def test_database_exclusion_query_covers_watched_dislike_and_swap(self):
        db = importlib.import_module("db")
        rows = [("watched-id",), ("disliked-id",), ("swapped-id",)]
        with patch.object(db, "_run", return_value=rows) as run:
            excluded = db.excluded_ids()

        self.assertEqual({"watched-id", "disliked-id", "swapped-id"}, excluded)
        self.assertEqual(db.EXCLUDING, run.call_args.args[1])

    def test_database_exclusion_records_keep_card_identity_metadata(self):
        db = importlib.import_module("db")
        rows = [
            ("watched-id", "Watched", json.dumps({"tmdb_id": 71, "imdb_id": "tt0000071"})),
            ("disliked-id", "Disliked", json.dumps({"tmdb_id": 72, "imdb_id": "tt0000072"})),
            ("swapped-id", "Swapped", json.dumps({"tmdb_id": 73, "imdb_id": "tt0000073"})),
        ]
        with patch.object(db, "_run", return_value=rows) as run:
            excluded = db.excluded_movies()

        self.assertEqual(
            [
                {"tmdb_id": 71, "imdb_id": "tt0000071", "id": "watched-id", "title": "Watched"},
                {"tmdb_id": 72, "imdb_id": "tt0000072", "id": "disliked-id", "title": "Disliked"},
                {"tmdb_id": 73, "imdb_id": "tt0000073", "id": "swapped-id", "title": "Swapped"},
            ],
            excluded,
        )
        self.assertEqual(db.EXCLUDING, run.call_args.args[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
