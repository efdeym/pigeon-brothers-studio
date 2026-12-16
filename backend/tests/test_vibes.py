
import unittest
from itertools import product
from collections import Counter

from vibes import from_zodiac, from_test


class TestZodiac(unittest.TestCase):

    def test_all_12_zodiac_signs(self):
        signs = [
            "aries", "taurus", "gemini", "cancer",
            "leo", "virgo", "libra", "scorpio",
            "sagittarius", "capricorn", "aquarius", "pisces"
        ]

        for sign in signs:
            with self.subTest(sign=sign):
                result = from_zodiac(sign)
                self.assertIsInstance(result, str)
                self.assertTrue(result.strip())

    def test_uppercase_zodiac(self):
        self.assertEqual(
            from_zodiac("VIRGO"),
            from_zodiac("virgo")
        )

    def test_zodiac_with_spaces(self):
        self.assertEqual(
            from_zodiac("  virgo  "),
            from_zodiac("virgo")
        )

    def test_invalid_zodiac(self):
        self.assertEqual(from_zodiac("invalid"), "")

    def test_empty_zodiac(self):
        self.assertEqual(from_zodiac(""), "")


class TestQuiz(unittest.TestCase):

    EXPECTED_ARCHETYPES = {
        ("A", "wit"): "The Neon Mastermind",
        ("A", "tragic"): "The Melancholic Detective",
        ("A", "humor"): "The Deadpan Night Owl",
        ("A", "chaos"): "The Midnight Wildcard",

        ("B", "wit"): "The Armchair Sleuth",
        ("B", "tragic"): "The Fireside Elegist",
        ("B", "humor"): "The Cozy Trickster",
        ("B", "chaos"): "The Mischievous Archivist",

        ("C", "wit"): "The Window-Seat Strategist",
        ("C", "tragic"): "The Wandering Poet",
        ("C", "humor"): "The Carefree Passenger",
        ("C", "chaos"): "The Runaway Express",

        ("D", "wit"): "The Charming Schemer",
        ("D", "tragic"): "The Laughing Heartbreaker",
        ("D", "humor"): "The Life of the Premiere",
        ("D", "chaos"): "The Glorious Mess",
    }

    def test_all_144_combinations(self):

        atmospheres = ["A", "B", "C", "D"]
        brains = ["light", "medium", "deep"]
        characters = ["wit", "tragic", "humor", "chaos"]
        times = ["short", "medium", "long"]

        expected_filters = {
            "short": {"max_runtime": 99},
            "medium": {"max_runtime": 130},
            "long": {}
        }

        atmosphere_keywords = {
            "A": "neo-noir",
            "B": "fireside mystery",
            "C": "journey",
            "D": "crowded party"
        }

        brain_keywords = {
            "light": "easy to watch",
            "medium": "few twists",
            "deep": "mind-bending"
        }

        character_keywords = {
            "wit": "clever protagonist",
            "tragic": "tragic backstory",
            "humor": "comedic characters",
            "chaos": "unpredictable anti-hero"
        }

        total = 0
        archetype_counts = Counter()

        for atm, brain, char, duration in product(
            atmospheres, brains, characters, times
        ):
            answers = {
                "atmosphere": atm,
                "brain": brain,
                "character": char,
                "time": duration
            }

            total += 1

            with self.subTest(answers=answers):

                query, filters, archetype = from_test(answers)

                self.assertIsInstance(query, str)
                self.assertTrue(query.strip())

                self.assertIn(atmosphere_keywords[atm], query)
                self.assertIn(brain_keywords[brain], query)
                self.assertIn(character_keywords[char], query)

                self.assertEqual(
                    filters,
                    expected_filters[duration]
                )

                self.assertEqual(
                    archetype,
                    self.EXPECTED_ARCHETYPES[(atm, char)]
                )

                archetype_counts[archetype] += 1

        self.assertEqual(total, 144)
        self.assertEqual(len(archetype_counts), 16)

        for archetype, count in archetype_counts.items():
            self.assertEqual(count, 9)

        print(f"\nQuiz combinations checked: {total}")
        print(f"Unique archetypes: {len(archetype_counts)}")

    def test_missing_quiz_answers(self):
        query, filters, archetype = from_test({})

        self.assertTrue(query.strip())
        self.assertEqual(filters, {})
        self.assertEqual(archetype, "The Neon Mastermind")

    def test_invalid_quiz_answers(self):
        answers = {
            "atmosphere": "invalid",
            "brain": "invalid",
            "character": "invalid",
            "time": "invalid"
        }

        query, filters, archetype = from_test(answers)

        self.assertEqual(filters, {})
        self.assertEqual(archetype, "The Open-Minded Guest")


if __name__ == "__main__":
    unittest.main(verbosity=2)
