import unittest
import chat


class TestGenreNegation(unittest.TestCase):

    def setUp(self):
        self.genres = [
            "Comedy", "Horror", "Drama",
            "Romance", "Action", "Thriller"
        ]

    def check_filters(self, text, included, excluded):
        result = chat.parse_text(text, self.genres)
        filters = result["filters"]

        self.assertEqual(
            sorted(filters.get("genres", [])),
            sorted(included)
        )

        self.assertEqual(
            sorted(filters.get("exclude_genres", [])),
            sorted(excluded)
        )

    def test_turkish_but(self):
        self.check_filters(
            "Komedi istiyorum ama korku olmasin.",
            ["Comedy"], ["Horror"]
        )

    def test_turkish_negative_only(self):
        self.check_filters(
            "Korku filmi istemiyorum.",
            [], ["Horror"]
        )

    def test_romance_without_drama(self):
        self.check_filters(
            "Romantik film olsun ama dram olmasin.",
            ["Romance"], ["Drama"]
        )

    def test_negative_before_positive(self):
        self.check_filters(
            "Aksiyon sevmiyorum, komedi istiyorum.",
            ["Comedy"], ["Action"]
        )

    def test_positive_before_negative(self):
        self.check_filters(
            "Komedi olsun, gerilim istemiyorum.",
            ["Comedy"], ["Thriller"]
        )

    def test_turkish_replacement(self):
        self.check_filters(
            "Korku yerine komedi istiyorum.",
            ["Comedy"], ["Horror"]
        )

    def test_negative_before_but(self):
        self.check_filters(
            "Dram istemiyorum ama romantik film olabilir.",
            ["Romance"], ["Drama"]
        )

    def test_english_but(self):
        self.check_filters(
            "I want comedy but not horror.",
            ["Comedy"], ["Horror"]
        )

    def test_english_comma(self):
        self.check_filters(
            "No action, I want comedy.",
            ["Comedy"], ["Action"]
        )

    def test_english_replacement(self):
        self.check_filters(
            "I want comedy instead of horror.",
            ["Comedy"], ["Horror"]
        )

    def test_rejected_mood(self):
        result = chat.parse_text(
            "Komedi istemiyorum.",
            self.genres
        )
        self.assertNotIn("laugh", result["moods"])

    def test_positive_mood_preserved(self):
        result = chat.parse_text(
            "Dram istemiyorum ama komedi istiyorum.",
            self.genres
        )
        self.assertIn("laugh", result["moods"])


if __name__ == "__main__":
    unittest.main()