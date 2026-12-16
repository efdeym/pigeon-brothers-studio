import asyncio
import json
import unittest
from unittest.mock import patch

from test_filter_relaxation import main
from test_recommender_passes import rec


def candidate(title_id, country="IS", year=1950, genres="Science Fiction"):
    return {
        "id": title_id,
        "title": title_id,
        "year": year,
        "type": "movie",
        "runtime": 100,
        "rating": 7.0,
        "genres": genres,
        "countries": country,
        "country_names": country,
        "director": "",
        "cast": "",
        "_p": "",
        "cert": "PG",
        "overview": "A finite-catalog test film.",
        "score": 0.9,
    }


class NoMatchAndEdgeCaseTests(unittest.TestCase):
    def request_asgi(self, body):
        body_bytes = json.dumps(body).encode("utf-8")
        messages = []
        request_sent = False

        async def receive():
            nonlocal request_sent
            if request_sent:
                return {"type": "http.disconnect"}
            request_sent = True
            return {
                "type": "http.request",
                "body": body_bytes,
                "more_body": False,
            }

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/recommend",
            "raw_path": b"/api/recommend",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body_bytes)).encode("ascii")),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        asyncio.run(main.app(scope, receive, send))
        return messages

    def test_iceland_1950_animation_relaxes_soft_filters_but_keeps_country(self):
        item = candidate("iceland-scifi")

        def search(_vec, filters, exclude, k):
            return [item] if item["id"] not in exclude and rec.passes(item, filters) else []

        with patch.object(rec, "search", side_effect=search):
            found, dropped, _, _ = rec.gather(
                [0.0],
                {
                    "country": "IS",
                    "min_year": 1950,
                    "max_year": 1950,
                    "genres": ["Animation"],
                },
                {"country"},
                set(),
                need=1,
                use_web=False,
            )

        self.assertEqual(["iceland-scifi"], [item["id"] for item in found])
        self.assertEqual(["genres"], dropped)
        self.assertEqual("IS", found[0]["countries"])

    def test_no_match_after_relaxation_still_returns_http_404(self):
        item = candidate("us-animation", country="US", genres="Animation")
        observed = {}
        real_gather = rec.gather

        def search(_vec, filters, exclude, k):
            return [item] if item["id"] not in exclude and rec.passes(item, filters) else []

        def gather(*args, **kwargs):
            observed["result"] = real_gather(*args, **kwargs)
            return observed["result"]

        body = {
            "mode": "mood",
            "text": "an Icelandic animated film from 1950",
            "lang": "English",
            "count": 1,
            "web": False,
            "filters": {
                "country": "IS",
                "min_year": 1950,
                "max_year": 1950,
                "genres": ["Animation"],
            },
        }
        with patch.object(
            main.db, "excluded_ids", return_value=set()
        ), patch.object(rec, "pick_model", return_value="mock"), patch.object(
            rec, "to_english", return_value="test query"
        ), patch.object(rec, "embed_query", return_value=[0.0]), patch.object(
            rec, "search", side_effect=search
        ), patch.object(rec, "gather", side_effect=gather):
            messages = self.request_asgi(body)

        self.assertEqual(
            ["genres", "min_year", "max_year"],
            observed["result"][1],
        )
        response_start = next(
            message for message in messages if message["type"] == "http.response.start"
        )
        response_body = next(
            message for message in messages if message["type"] == "http.response.body"
        )
        self.assertEqual(404, response_start["status"])
        payload = json.loads(response_body["body"])
        self.assertEqual(
            {
                "detail": {
                    "code": "NO_MATCH",
                    "web": "off",
                    "relaxed": True,
                    "dropped": ["genres", "min_year", "max_year"],
                },
            },
            payload,
        )

    def test_no_match_error_preserves_relaxation_details(self):
        body = main.RecommendIn(
            mode="mood",
            text="a highly specific request",
            lang="English",
            count=1,
            web=False,
        )
        with patch.object(main.db, "excluded_ids", return_value=set()), patch.object(
            rec, "pick_model", return_value="mock"
        ), patch.object(rec, "to_english", return_value="specific request"), patch.object(
            rec, "embed_query", return_value=[0.0]
        ), patch.object(
            rec, "gather", return_value=([], ["genres", "min_year"], False, "off")
        ):
            with self.assertRaises(main.HTTPException) as raised:
                main.recommend(body)

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual(
            {
                "code": "NO_MATCH",
                "web": "off",
                "relaxed": True,
                "dropped": ["genres", "min_year"],
            },
            raised.exception.detail,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
