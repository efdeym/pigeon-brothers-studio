import asyncio
import json
import re
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from test_filter_relaxation import main


GENRES = [
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Documentary",
    "Drama", "Fantasy", "Horror", "Mystery", "Romance", "Science Fiction",
    "Thriller", "War", "Western", "Music", "Family", "History",
]


def film(
    title_id,
    title,
    *,
    year=2020,
    genres="Comedy",
    country="US",
    director="",
    cast="",
    rating=7.0,
    runtime=90,
    cert="PG",
    source="local",
    tmdb_id=None,
    imdb_id="",
):
    rec = main.rec
    return {
        "id": title_id,
        "tmdb_id": tmdb_id if tmdb_id is not None else (
            int(re.search(r"(\d+)$", title_id).group(1))
            if re.search(r"(\d+)$", title_id)
            else 0
        ),
        "title": title,
        "year": year,
        "type": "movie",
        "rating": rating,
        "runtime": runtime,
        "genres": genres,
        "countries": country,
        "country_names": country,
        "director": director,
        "cast": cast,
        "_p": rec.norm_text("|".join([director, cast])),
        "cert": cert,
        "imdb_id": imdb_id,
        "overview": f"{title} has a test overview. The metadata is synthetic.",
        "score": 0.9,
        "source": source,
    }


class EndToEndRecommendationFlowTests(unittest.TestCase):
    def setUp(self):
        self.rec = main.rec
        self.old_has_certs = self.rec._has_certs
        self.rec._has_certs = True
        self.addCleanup(setattr, self.rec, "_has_certs", self.old_has_certs)

        self.facets = patch.object(
            main.chat.rec, "facets", return_value={"genres": GENRES}
        )
        self.people = patch.object(
            main.chat.rec,
            "people_search",
            side_effect=lambda text, _limit=1: (
                ["Akira Kurosawa"] if text.casefold() == "akira kurosawa" else []
            ),
        )
        self.people_in_text = patch.object(
            main.chat.rec, "people_in_text", return_value=[]
        )
        self.person_role = patch.object(
            main.chat.rec,
            "person_role",
            side_effect=lambda name: (
                "director" if name == "Akira Kurosawa" else "cast"
            ),
        )
        empty_schema = {
            "actors": [], "exclude_actors": [], "directors": [],
            "include_genres": [], "exclude_genres": [], "exclude_titles": [],
            "countries": [], "years": {"from": None, "to": None},
            "max_runtime": None, "themes": [], "language": "unknown",
        }
        self.search_person = patch.object(
            main.chat.rec, "search_person",
            side_effect=lambda text, _limit=8: (
                ["Akira Kurosawa"] if text.casefold() == "akira kurosawa" else []
            ),
        )
        self.local_person_match = patch.object(
            main.chat.rec, "local_person_match", return_value=None
        )
        self.chat_pick_model = patch.object(
            main.chat.rec, "pick_model", return_value="mock-model"
        )
        self.filter_extract = patch.object(
            main.chat.filter_parser, "extract", return_value=empty_schema
        )
        self.facets.start()
        self.people.start()
        self.people_in_text.start()
        self.person_role.start()
        self.search_person.start()
        self.local_person_match.start()
        self.chat_pick_model.start()
        self.filter_extract.start()
        self.addCleanup(self.facets.stop)
        self.addCleanup(self.people.stop)
        self.addCleanup(self.people_in_text.stop)
        self.addCleanup(self.person_role.stop)
        self.addCleanup(self.search_person.stop)
        self.addCleanup(self.local_person_match.stop)
        self.addCleanup(self.chat_pick_model.stop)
        self.addCleanup(self.filter_extract.stop)

    def post_json(self, path, body):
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

        raw_path = path.encode("ascii")
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": raw_path,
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
        response_start = next(
            message for message in messages if message["type"] == "http.response.start"
        )
        response_body = b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        )
        return response_start["status"], json.loads(response_body)

    def chat_request(self, body):
        status, response = self.post_json("/api/chat", body.model_dump())
        self.assertEqual(200, status, response)
        return response

    def converse(self, answers, *, ui_filters=None, lang="English"):
        response = self.chat_request(
            main.ChatIn(
                action="start",
                state={},
                lang=lang,
                ui_filters=main.Filters(**(ui_filters or {})),
            )
        )
        history = [response]
        for _ in range(20):
            if response["ready"]:
                return response, history

            slot = response["state"]["slot"]
            text, chip_id = answers.get(slot, ("", "skip"))
            response = self.chat_request(
                main.ChatIn(
                    action="answer",
                    text=text,
                    chip_id=chip_id,
                    state=response["state"],
                    lang=lang,
                    ui_filters=main.Filters(**(ui_filters or {})),
                )
            )
            history.append(response)

            if not response["ready"] and response["state"]["slot"] == slot and text and not chip_id:
                response = self.chat_request(
                    main.ChatIn(
                        action="answer",
                        chip_id="skip",
                        state=response["state"],
                        lang=lang,
                        ui_filters=main.Filters(**(ui_filters or {})),
                    )
                )
                history.append(response)

        self.fail("Conversation did not reach ready state")

    def run_recommendation(
        self,
        chat_result,
        catalog,
        *,
        count=1,
        locked=None,
        exclude_ids=None,
        excluded_ids=None,
        excluded_movies=None,
        web=False,
        web_results=None,
        lang="English",
    ):
        trace = {"filters_seen": [], "exclude_seen": []}
        body = main.RecommendIn(
            mode="mood",
            text=chat_result["taste"],
            said=chat_result["said"],
            filters=main.Filters(**chat_result["filters"]),
            locked=main.Filters(**(locked or {})),
            exclude_ids=list(exclude_ids or []),
            count=count,
            lang=lang,
            web=web,
        )

        def search(_vec, filters, exclude, k, excluded_movies=None):
            trace["filters_seen"].append(dict(filters))
            trace["exclude_seen"].append(set(exclude))
            return [
                candidate for candidate in catalog
                if candidate["id"] not in exclude and self.rec.passes(candidate, filters)
                and not any(self.rec.same_movie(candidate, old) for old in (excluded_movies or []))
            ][:k]

        def web_ranked(_vec, _filters, _exclude):
            return list(web_results or []), "ok"

        def mocked_llm(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            ids = re.findall(r"^\[([^\]]+)\]", prompt, flags=re.MULTILINE)
            requested = re.search(r"Choose the (\d+) best", prompt)
            requested_count = int(requested.group(1)) if requested else count
            metadata = {candidate["id"]: candidate for candidate in catalog + list(web_results or [])}
            picks = [
                {"id": title_id, "why": self.rec.template_why(metadata[title_id], lang)}
                for title_id in ids[:requested_count]
                if title_id in metadata
            ]
            return {
                "message": {
                    "content": json.dumps({
                        "intro": self.rec.INTRO.get(lang, self.rec.INTRO["English"]),
                        "picks": picks,
                    }),
                },
            }

        with ExitStack() as stack:
            stack.enter_context(patch.object(main.db, "excluded_ids", return_value=excluded_ids or set()))
            stack.enter_context(patch.object(main.db, "excluded_movies", return_value=excluded_movies or [], create=True))
            stack.enter_context(patch.object(self.rec, "pick_model", return_value="mock-model"))
            stack.enter_context(patch.object(self.rec, "to_english", side_effect=lambda text, _model: text))
            stack.enter_context(patch.object(self.rec, "embed_query", return_value=[0.0]))
            stack.enter_context(patch.object(self.rec, "search", side_effect=search))
            stack.enter_context(patch.object(self.rec, "web_ranked", side_effect=web_ranked))
            stack.enter_context(patch.object(self.rec._ollama_client, "chat", side_effect=mocked_llm, create=True))
            stack.enter_context(patch.object(self.rec, "localize_picks", side_effect=lambda picks, _lang, _model: picks))
            mock_idx = self.rec.Index(
                ids=[c["id"] for c in catalog],
                metas=[{**c} for c in catalog],
                overviews=[c["overview"] for c in catalog],
                matrix=self.rec.np.zeros((len(catalog), 1), dtype=self.rec.np.float32),
                pos={c["id"]: i for i, c in enumerate(catalog)},
            )
            stack.enter_context(patch.object(self.rec, "index", return_value=mock_idx))
            status, result = self.post_json("/api/recommend", body.model_dump())
        if status != 200:
            raise main.HTTPException(status_code=status, detail=result.get("detail"))
        return result, trace

    def report_row(self, scenario, chat_result, history, result=None, trace=None, error=None, locked=None):
        summaries = [
            item["reply"] for item in history
            if item["reply"].startswith(("Anladım: ", "Got it: "))
        ]
        effective = {**chat_result["filters"], **(locked or {})}
        if result:
            for key in result["dropped"]:
                effective.pop(key, None)
        row = {
            "scenario": scenario,
            "taste": chat_result["taste"],
            "chat_filters": chat_result["filters"],
            "locked": locked or {},
            "effective_after_relaxation": effective,
            "summary": summaries[-1] if summaries else "",
            "dropped": result["dropped"] if result else [],
            "picks": [
                {
                    key: pick.get(key)
                    for key in ("id", "title", "year", "genres", "countries", "director",
                                "rating", "runtime", "cert", "source")
                }
                for pick in result["picks"]
            ] if result else [],
            "error": error,
            "final_search_filters": trace["filters_seen"][-1] if trace and trace["filters_seen"] else {},
        }
        print("E2E_RESULT " + json.dumps(row, ensure_ascii=True, sort_keys=True))

    def test_01_normal_science_fiction_mood_and_after_2000(self):
        chat_result, history = self.converse(
            {
                "mood": ("Düşündürücü bir şey", ""),
                "genre": ("Bilim kurgu", ""),
                "era": ("2000 sonrası", ""),
            },
            lang="Turkish",
        )
        catalog = [
            film("scifi-2005", "Later Orbit", year=2005, genres="Science Fiction", cert="PG-13"),
            film("scifi-2008", "Outer Orbit", year=2008, genres="Science Fiction", cert="PG-13"),
            film("scifi-2000", "Orbit 2000", year=2000, genres="Science Fiction", cert="PG-13"),
            film("comedy-2000", "Comedy 2000", year=2000, genres="Comedy"),
        ]
        result, trace = self.run_recommendation(
            chat_result, catalog, count=2, lang="Turkish"
        )
        self.report_row("01 normal", chat_result, history, result, trace)

        with self.subTest("chat filters"):
            self.assertEqual(
                {"genres": ["Science Fiction"], "min_year": 2001},
                chat_result["filters"],
            )
        with self.subTest("acknowledgment"):
            self.assertTrue(any("2001 ve sonrası" in reply for reply in
                                (item["reply"] for item in history)))
        with self.subTest("returned metadata"):
            self.assertTrue(all(
                "Bilim kurgu" in pick["genres"] and pick["year"] >= 2001
                for pick in result["picks"]
            ))

    def test_02_comedy_excludes_horror(self):
        chat_result, history = self.converse({
            "genre": ("Komedi", ""),
            "extra": ("Korku olmasın", ""),
        })
        catalog = [
            film("comedy-1", "Quiet Comedy", genres="Comedy"),
            film("horror-1", "Night Horror", genres="Horror"),
            film("comedy-horror", "Dark Comedy", genres="Comedy|Horror"),
        ]
        result, trace = self.run_recommendation(chat_result, catalog)
        self.report_row("02 exclude genre", chat_result, history, result, trace)

        self.assertEqual(["Comedy"], chat_result["filters"]["genres"])
        self.assertEqual(["Horror"], chat_result["filters"]["exclude_genres"])
        self.assertTrue(all("Komedi" in pick["genres"] for pick in result["picks"]))
        self.assertTrue(all("Korku" not in pick["genres"] and "Horror" not in pick["genres"] for pick in result["picks"]))

    def test_03_japan_and_director_match_returned_metadata(self):
        chat_result, history = self.converse({
            "person": ("Akira Kurosawa", ""),
            "country": ("Japonya", ""),
        })
        catalog = [
            film("us-akira", "US Film", country="US", director="Akira Kurosawa"),
            film("jp-other", "Other Director", country="JP", director="Yasujiro Ozu"),
            film("jp-akira", "Seven Samurai", country="JP", director="Akira Kurosawa",
                 genres="Drama", year=1954),
        ]
        result, trace = self.run_recommendation(chat_result, catalog)
        self.report_row("03 country + person", chat_result, history, result, trace)

        self.assertEqual("JP", chat_result["filters"]["country"])
        self.assertEqual(["Akira Kurosawa"], chat_result["filters"]["directors"])
        self.assertTrue(all(pick["countries"] == ['Japan'] for pick in result["picks"]))
        self.assertTrue(all(pick["director"] == "Akira Kurosawa" for pick in result["picks"]))
        self.assertTrue(all("Akira Kurosawa" in pick["why"] for pick in result["picks"]))

    def test_04_minimum_rating_is_applied_end_to_end(self):
        chat_result, history = self.converse({"extra": ("En az 7 puan olsun", "")})
        catalog = [
            film("low-rated", "Low Rating", rating=6.5),
            film("good-rated", "Good Rating", rating=7.0),
        ]
        result, trace = self.run_recommendation(chat_result, catalog)
        self.report_row("04 minimum rating", chat_result, history, result, trace)

        self.assertEqual(7.0, chat_result["filters"].get("min_rating"))
        self.assertTrue(all(pick["rating"] >= 7.0 for pick in result["picks"]))

    def test_explicit_imdb_rating_is_not_forwarded_as_a_tmdb_filter(self):
        chat_result = self.chat_request(main.ChatIn(
            action="refine",
            text="IMDb puanı en az 7 olsun.",
            state={},
            lang="Turkish",
        ))
        self.assertNotIn("min_rating", chat_result["filters"])
        self.assertIn("IMDb puanına göre filtreleme desteklenmiyor", chat_result["reply"])
        self.assertIn("TMDB puanını kullanıyor", chat_result["reply"])

        catalog = [
            film("low-rated", "Low Rating", rating=6.5),
            film("good-rated", "Good Rating", rating=7.5),
        ]
        result, trace = self.run_recommendation(chat_result, catalog, count=2, lang="Turkish")
        self.assertNotIn("min_rating", trace["filters_seen"][0])
        self.assertEqual({"low-rated", "good-rated"}, {pick["id"] for pick in result["picks"]})

    def test_tmdb_and_providerless_rating_filters_reach_recommendations(self):
        cases = (
            ("TMDB puanı en az 7 olsun.", "TMDB puanı en az 7.0"),
            ("En az 7 puanlı filmler olsun.", "TMDB puanı en az 7.0"),
        )
        catalog = [
            film("low-rated", "Low Rating", rating=6.5),
            film("good-rated", "Good Rating", rating=7.5),
        ]
        for phrase, explanation in cases:
            with self.subTest(phrase=phrase):
                chat_result = self.chat_request(main.ChatIn(
                    action="refine",
                    text=phrase,
                    state={},
                    lang="Turkish",
                ))
                self.assertEqual(7.0, chat_result["filters"].get("min_rating"))
                self.assertIn(explanation, chat_result["reply"])

                result, trace = self.run_recommendation(chat_result, catalog, lang="Turkish")
                self.assertEqual(7.0, trace["filters_seen"][0]["min_rating"])
                self.assertEqual(["good-rated"], [pick["id"] for pick in result["picks"]])

    def test_05_runtime_limit_stays_active_after_too_few_matches(self):
        chat_result, history = self.converse({"extra": ("En fazla 90 dakika", "")})
        catalog = [
            film("runtime-90", "Ninety Minutes", runtime=90),
            film("runtime-100", "Long Film", runtime=100),
            film("runtime-zero", "Unknown Zero Runtime", runtime=0),
            film("runtime-none", "Unknown Missing Runtime", runtime=None),
        ]
        result, trace = self.run_recommendation(chat_result, catalog, count=4)
        self.report_row("05 runtime", chat_result, history, result, trace)

        self.assertEqual(90, chat_result["filters"]["max_runtime"])
        self.assertEqual(["runtime"], result["dropped"])
        self.assertTrue(result["relaxed"])
        self.assertEqual(90, trace["filters_seen"][0]["max_runtime"])
        self.assertEqual(90, trace["filters_seen"][-1]["max_runtime"])
        self.assertEqual({"runtime-90"}, {pick["id"] for pick in result["picks"]})
        self.assertEqual(3, len(result["closest_picks"]))
        self.assertTrue(all(
            "runtime limit (90 min)" in pick["relaxed_filters"]
            for pick in result["closest_picks"]
        ))

    def test_06_age_15_pg13_excludes_adult_and_unknown_certificates(self):
        chat_result, history = self.converse({"age": ("15", "")})
        catalog = [
            film("age-g", "G Film", cert="G"),
            film("age-pg", "PG Film", cert="PG"),
            film("age-pg13", "PG-13 Film", cert="PG-13"),
            film("age-r", "R Film", cert="R"),
            film("age-nc17", "NC-17 Film", cert="NC-17"),
            film("age-unknown", "Unrated Comedy", cert=""),
        ]
        result, trace = self.run_recommendation(chat_result, catalog, count=6)
        self.report_row("06 age 15", chat_result, history, result, trace)

        self.assertEqual("PG-13", chat_result["filters"]["max_cert"])
        self.assertTrue(all(pick["cert"] not in ("R", "NC-17", "") for pick in result["picks"]))
        self.assertEqual({"G", "PG", "PG-13"}, {pick["cert"] for pick in result["picks"]})

    def test_07_no_preference_answers_do_not_create_person_or_taste_filters(self):
        chat_result, history = self.converse({
            "genre": ("Bilmiyorum", ""),
            "person": ("Önemli değil", ""),
            "country": ("Fark etmez", ""),
        })
        catalog = [film("default-1", "Default Pick")]
        try:
            result, trace = self.run_recommendation(chat_result, catalog)
            error = None
        except main.HTTPException as exc:
            result, trace, error = None, None, f"{exc.status_code} {exc.detail}"
        self.report_row("07 skipped questions", chat_result, history, result, trace, error)

        with self.subTest("filters"):
            self.assertEqual({}, chat_result["filters"])
        with self.subTest("taste"):
            self.assertNotIn("bilmiyorum", chat_result["taste"].casefold())
            self.assertNotIn("films similar to", chat_result["taste"].casefold())
        with self.subTest("a recommendation remains possible"):
            self.assertIsNotNone(result, error)
            self.assertEqual(["default-1"], [pick["id"] for pick in result["picks"]])

    def test_08_mood_only_creates_no_filters_and_flows_to_cards(self):
        mood = "Bugün kafa dağıtmak istiyorum."
        chat_result, history = self.converse({"mood": (mood, "")})
        catalog = [film("mood-pick", "Evening Comedy", genres="Comedy")]
        result, trace = self.run_recommendation(chat_result, catalog)
        self.report_row("08 mood only", chat_result, history, result, trace)

        self.assertEqual({}, chat_result["filters"])
        self.assertIn(mood, chat_result["taste"])
        self.assertEqual(["mood-pick"], [pick["id"] for pick in result["picks"]])

    def test_09_relaxation_drops_chat_genre_but_keeps_locked_panel_age(self):
        chat_result, history = self.converse(
            {
                "genre": ("Bilim kurgu", ""),
                "era": ("2000", ""),
            },
            ui_filters={"max_cert": "PG"},
        )
        locked = {"max_cert": "PG"}
        catalog = [
            film("scifi-2001-r", "Adult Sci-Fi", year=2001,
                 genres="Science Fiction", cert="R"),
            film("comedy-2000-a", "Comedy A", year=2000, cert="PG"),
            film("comedy-2000-b", "Comedy B", year=2000, cert="PG"),
        ]
        with self.assertRaises(main.HTTPException) as ctx:
            self.run_recommendation(chat_result, catalog, count=2, locked=locked)
        error = {"status": ctx.exception.status_code, "detail": ctx.exception.detail}
        self.report_row("09 relaxation", chat_result, history, None, None, error, locked=locked)

        self.assertEqual(404, error["status"])
        self.assertEqual("NO_MATCH", error["detail"]["code"])
        self.assertFalse(error["detail"]["relaxed"])
        self.assertEqual([], error["detail"]["dropped"])

    def test_10_local_and_web_sources_are_marked_and_same_id_is_unique(self):
        chat_result, history = self.converse({"country": ("Japonya", "")})
        local = [
            film("local-1", "Local Film One", country="JP", source="local"),
            film("local-2", "Local Film Two", country="JP", source="local"),
        ]
        web = [
            film("local-1", "Local Film One", country="JP", source="web"),
            film("web-3", "Web Film Three", country="JP", source="web"),
        ]
        result, trace = self.run_recommendation(
            chat_result, local, count=3, web=True, web_results=web
        )
        self.report_row("10 local + web", chat_result, history, result, trace)

        ids = [pick["id"] for pick in result["picks"]]
        self.assertEqual({"local-1", "local-2"}, set(ids))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual({"local"}, {pick["source"] for pick in result["picks"]})

    def test_11_iceland_1950_animation_no_match_contract(self):
        chat_result, history = self.converse({
            "genre": ("Animation", ""),
            "era": ("1950", ""),
            "country": ("Iceland", ""),
        })
        catalog = [film("us-1950-animation", "US Animation", year=1950, genres="Animation")]
        try:
            result, trace = self.run_recommendation(chat_result, catalog)
            error = None
        except main.HTTPException as exc:
            result, trace = None, None
            error = {"status": exc.status_code, "detail": exc.detail}
        self.report_row("11 Iceland 1950 Animation", chat_result, history, result, trace, error)

        with self.subTest("country filter parsed"):
            self.assertEqual("IS", chat_result["filters"].get("country"))
        with self.subTest("must not return a US film"):
            self.assertFalse(result and result["picks"])
        with self.subTest("NO_MATCH follows frontend code-object contract"):
            self.assertEqual(404, error["status"])
            self.assertEqual("NO_MATCH", error["detail"]["code"])
            self.assertFalse(error["detail"]["relaxed"])
            self.assertEqual([], error["detail"]["dropped"])
            self.assertEqual("off", error["detail"]["web"])

    def test_12_feedback_excludes_same_film_under_another_id(self):
        chat_result, history = self.converse({"mood": ("a quiet comedy", "")})
        catalog = [
            film("film-1", "Same Film", year=2021, genres="Comedy", tmdb_id=314),
            film("film-2", "Same Film", year=2021, genres="Comedy", tmdb_id=314),
            film("film-3", "Same Film", year=2021, genres="Comedy", tmdb_id=315),
        ]
        for action in ("swap", "dislike", "watched"):
            with self.subTest(action=action):
                persisted_ids = set()
                persisted_movies = []
                first, _ = self.run_recommendation(
                    chat_result, catalog, exclude_ids=[], excluded_ids=persisted_ids,
                    excluded_movies=persisted_movies,
                )
                excluded = first["picks"][0]

                def save_feedback(title_id, title, saved_action, card):
                    if saved_action == action:
                        persisted_ids.add(title_id)
                        persisted_movies.append({**card, "id": title_id, "title": title})

                with patch.object(main.db, "add", side_effect=save_feedback, create=True), patch.object(
                    main.db, "remove", create=True
                ):
                    feedback = main.FeedbackIn(
                        title_id=excluded["id"],
                        title=excluded["title"],
                        action=action,
                        card=excluded,
                    )
                    status, response = self.post_json("/api/feedback", feedback.model_dump())
                    self.assertEqual(200, status, response)
                    self.assertEqual({"ok": True}, response)

                second, second_trace = self.run_recommendation(
                    chat_result,
                    catalog,
                    exclude_ids=[excluded["id"]],
                    excluded_ids=persisted_ids,
                    excluded_movies=persisted_movies,
                )
                self.assertNotIn(excluded["id"], [pick["id"] for pick in second["picks"]])
                self.assertNotIn("film-2", [pick["id"] for pick in second["picks"]])
                self.assertEqual(["film-3"], [pick["id"] for pick in second["picks"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
