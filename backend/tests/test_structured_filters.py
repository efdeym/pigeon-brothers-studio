import json
import unittest
from unittest.mock import patch

import filter_parser
import recommender as rec


def expected(**overrides):
    value = {
        "actors": [],
        "exclude_actors": [],
        "directors": [],
        "include_genres": [],
        "exclude_genres": [],
        "exclude_titles": [],
        "countries": [],
        "years": {"from": None, "to": None},
        "max_runtime": None,
        "themes": [],
        "language": "unknown",
    }
    value.update(overrides)
    return value


CASES = [
    (
        "ben romantik komedi olup hem de yılbaşı teması olsun istiyorum",
        expected(
            include_genres=["Romance", "Comedy"],
            themes=["yilbasi"],
            language="Turkish",
        ),
    ),
    (
        "romantik komedi, yılbaşı",
        expected(
            include_genres=["Romance", "Comedy"],
            themes=["yilbasi"],
            language="Turkish",
        ),
    ),
    (
        "emma watson olsun ama harry potter olmasın",
        expected(
            actors=["Emma Watson"],
            exclude_titles=["Harry Potter"],
            language="Turkish",
        ),
    ),
    (
        "Recommend a movie starring Robert Pattinson, but one that doesn't feature Zendaya and isn't part of the Twilight series.",
        expected(
            actors=["Robert Pattinson"],
            exclude_actors=["Zendaya"],
            exclude_titles=["Twilight"],
            language="English",
        ),
    ),
    (
        "romaantik olmasın, komedi olsun",
        expected(
            include_genres=["Comedy"],
            exclude_genres=["Romance"],
            language="Turkish",
        ),
    ),
    (
        "akşam kız arkadaşımla film izleyeceğiz, beni entelektüel gösterecek niş sanat filmleri öner",
        expected(themes=["arthouse"], language="Turkish"),
    ),
    (
        "asdfgh qwerty oynadığı filmler",
        expected(actors=["Asdfgh Qwerty"], language="Turkish"),
    ),
    (
        "naptın haciii",
        expected(language="Turkish"),
    ),
    (
        "Recommend me a film",
        expected(language="English"),
    ),
    (
        "cadılar bayramı temalı animasyon öner",
        expected(
            include_genres=["Animation"],
            themes=["halloween"],
            language="Turkish",
        ),
    ),
    (
        "a short thriller, not too violent",
        expected(
            include_genres=["Thriller"],
            max_runtime=100,
            themes=["!gore"],
            language="English",
        ),
    ),
    (
        "bana sadece türk film öner Cem Yılmaz ve Yılmaz Erdoğan oynasın",
        expected(
            actors=["Cem Yılmaz", "Yılmaz Erdoğan"],
            countries=["TR"],
            language="Turkish",
        ),
    ),
    (
        "türk olmasın",
        expected(countries=["!TR"], language="Turkish"),
    ),
    (
        "zendaya nın",
        expected(actors=["Zendaya"]),
    ),
    (
        "tom holland'ın",
        expected(actors=["Tom Holland"]),
    ),
    (
        "Christopher Nolan'ın yönettiği filmler",
        expected(directors=["Christopher Nolan"], language="Turkish"),
    ),
    (
        "I want a Turkish-language film",
        expected(language="English"),
    ),
    (
        "Only Turkish movies, please",
        expected(countries=["TR"], language="English"),
    ),
    (
        "I want romantic comedies with Christmas themes",
        expected(
            include_genres=["Romance", "Comedy"],
            themes=["yilbasi"],
            language="English",
        ),
    ),
]


class StructuredFilterParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = rec.pick_model()

    def test_normalizes_possessive_names_and_negative_countries(self):
        raw = {
            "actors": ["zendaya nın", "Tom Holland'ın"],
            "exclude_actors": ["Zendaya"],
            "directors": [],
            "include_genres": ["comedy"],
            "exclude_genres": ["romance"],
            "exclude_titles": [
                "Harry Potter",
                "Zendaya Twilight",
                "Twilight series",
                "The Twilight Saga",
            ],
            "countries": ["!Turkey"],
            "years": {"from": 2001, "to": None},
            "max_runtime": 100,
            "themes": ["Christmas", "avoid violence"],
            "language": "unknown",
        }

        self.assertEqual(
            expected(
                actors=["Zendaya", "Tom Holland"],
                exclude_actors=["Zendaya"],
                include_genres=["Comedy"],
                exclude_genres=["Romance"],
                exclude_titles=["Harry Potter", "Twilight"],
                countries=["!TR"],
                years={"from": 2001, "to": None},
                max_runtime=100,
                themes=["yilbasi", "!gore"],
            ),
            filter_parser.normalize(raw),
        )

    def test_unknown_model_theme_is_not_promoted_to_a_search_filter(self):
        raw = {
            "actors": ["Ezgi Mola"],
            "exclude_actors": [],
            "directors": [],
            "include_genres": [],
            "exclude_genres": [],
            "exclude_titles": [],
            "countries": [],
            "years": {"from": None, "to": None},
            "max_runtime": None,
            "themes": ["ezgi_mola", "yilbasi"],
            "language": "Turkish",
        }

        self.assertEqual(["yilbasi"], filter_parser.normalize(raw)["themes"])

    def test_identical_structured_parse_uses_cached_result(self):
        filter_parser._extract_cached.cache_clear()
        self.addCleanup(filter_parser._extract_cached.cache_clear)
        response = {"message": {"content": json.dumps(expected(language="English"))}}
        with patch.object(
            rec._ollama_client, "chat", return_value=response
        ) as model:
            first = filter_parser.extract(
                "unique cache-check query", "cache-test-model",
                {"slot": "cache-check", "filters": {}},
            )
            second = filter_parser.extract(
                "unique cache-check query", "cache-test-model",
                {"slot": "cache-check", "filters": {}},
            )

        model.assert_called_once()
        self.assertEqual(first, second)

    def test_standalone_person_cannot_become_an_exclusion_without_negation(self):
        filter_parser._extract_cached.cache_clear()
        self.addCleanup(filter_parser._extract_cached.cache_clear)
        raw = expected(exclude_actors=["Zendaya"])
        response = {"message": {"content": json.dumps(raw)}}
        with patch.object(rec._ollama_client, "chat", return_value=response):
            parsed = filter_parser.extract(
                "zendaya nın", "standalone-test-model", {"slot": "mood"}
            )

        self.assertEqual(["Zendaya"], parsed["actors"])
        self.assertEqual([], parsed["exclude_actors"])

    @unittest.skipUnless(rec.pick_model(), "No local Ollama chat model available")
    def test_historical_user_prompts_match_the_fixed_json_schema(self):
        for text, expected_json in CASES:
            with self.subTest(text=text):
                actual = filter_parser.extract(text, self.model, {"slot": "mood"})
                self.assertEqual(expected_json, actual)


if __name__ == "__main__":
    unittest.main()
