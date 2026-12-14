import unittest
from unittest.mock import patch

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
    def setUp(self):
        self.old_index = rec._index
        self.old_imdb = rec._imdb
        self.addCleanup(setattr, rec, "_index", self.old_index)
        self.addCleanup(setattr, rec, "_imdb", self.old_imdb)
        rec._imdb = None

    def test_sufficient_local_results_skip_web_and_card_as_local(self):
        local = [candidate("movie-1"), candidate("movie-2", score=0.8)]
        with patch.object(rec, "search", return_value=local), patch.object(
            rec, "web_ranked"
        ) as web:
            found, dropped, used_web, note = rec.gather(
                [0.0], {}, set(), set(), need=2, use_web=True, k=8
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
        with patch.object(rec, "search", return_value=[local]), patch.object(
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
        self.assertEqual("web", rec.card(found[1], 1)["source"])

    def test_duplicate_local_and_web_id_is_returned_once(self):
        local = candidate("movie-1", score=0.9)
        web = candidate("movie-1", score=0.7, source="web")
        with patch.object(rec, "search", return_value=[local]), patch.object(
            rec, "web_ranked", return_value=([web], "ok")
        ) as web_search:
            found, _, used_web, _ = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=2, use_web=True, k=8
            )
        self.assertEqual(1, len(found))
        self.assertEqual("movie-1", found[0]["id"])
        self.assertEqual({"movie-1"}, web_search.call_args.args[2])
        self.assertTrue(used_web)
        self.assertEqual("web", rec.card(found[0], 0)["source"])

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

    def test_local_results_survive_web_search_error(self):
        local = candidate("movie-1")
        with patch.object(rec, "search", return_value=[local]), patch.object(
            rec, "web_ranked", return_value=([], "error: 401")
        ):
            found, dropped, used_web, note = rec.gather(
                [0.0], {"country": "US"}, set(), set(), need=1, use_web=True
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
