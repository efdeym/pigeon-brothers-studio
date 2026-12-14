
import unittest
import chat


class TestGenrePreferences(unittest.TestCase):

    def setUp(self):
        self.genres = [
            "Comedy", "Romance", "Drama",
            "Thriller", "Adventure"
        ]
        self.state = chat.new_state("normal")

    def send(self, text):
        chat.absorb(
            self.state, text, "", self.genres, True
        )

    def test_initial_genre(self):
        self.send("I want a comedy movie.")
        self.assertEqual(
            self.state["filters"]["genres"], ["Comedy"]
        )

    def test_romantic_alias(self):
        self.send("I want a romantic movie.")
        self.assertEqual(
            self.state["filters"]["genres"], ["Romance"]
        )

    def test_genre_replacement_english(self):
        self.send("I want a comedy movie.")
        self.send("I prefer romance instead of comedy.")
        self.assertEqual(
            self.state["filters"]["genres"], ["Romance"]
        )
        self.assertEqual(
            self.state["filters"]["exclude_genres"], ["Comedy"]
        )

    def test_genre_replacement_turkish(self):
        self.send("Komedi filmi istiyorum.")
        self.send("Komedi yerine romantik film istiyorum.")
        self.assertEqual(
            self.state["filters"]["genres"], ["Romance"]
        )
        self.assertEqual(
            self.state["filters"]["exclude_genres"], ["Comedy"]
        )

    def test_return_to_previous_genre(self):
        self.send("I want a comedy movie.")
        self.send("I prefer romance instead of comedy.")
        self.send("I prefer comedy instead of romance.")
        self.assertEqual(
            self.state["filters"]["genres"], ["Comedy"]
        )
        self.assertEqual(
            self.state["filters"]["exclude_genres"], ["Romance"]
        )

    def test_reenable_excluded_genre(self):
        self.send("No comedy.")
        self.send("I want a comedy movie.")
        self.assertEqual(
            self.state["filters"], {"genres": ["Comedy"]}
        )

    def test_additional_genre(self):
        self.send("I want a comedy movie.")
        self.send("Also romance.")
        self.assertEqual(
            self.state["filters"]["genres"],
            ["Comedy", "Romance"]
        )

    def test_negative_genre(self):
        self.send("I want a comedy movie.")
        self.send("No comedy anymore.")
        self.assertEqual(
            self.state["filters"],
            {"exclude_genres": ["Comedy"]}
        )

    def test_preserve_other_filters(self):
        self.send(
            "I want American comedy movies released after 2010."
        )
        self.send("Under 100 minutes.")
        self.send("Rating at least 7.")
        self.send("I prefer romance instead of comedy.")

        filters = self.state["filters"]

        self.assertEqual(filters["genres"], ["Romance"])
        self.assertEqual(filters["country"], "US")
        self.assertEqual(filters["min_year"], 2011)
        self.assertEqual(filters["max_runtime"], 99)
        self.assertEqual(filters["min_rating"], 7.0)

    def test_archetype_updates(self):
        self.send("I want a comedy movie.")
        self.assertEqual(
            self.state["archetype"], "The Gleeful Night Owl"
        )

        self.send("I prefer romance instead of comedy.")
        self.assertEqual(
            self.state["archetype"], "The Hopeless Romantic"
        )

        self.send("I prefer comedy instead of romance.")
        self.assertEqual(
            self.state["archetype"], "The Gleeful Night Owl"
        )

    def test_remove_previous_mood(self):
        self.send("I want a comedy movie.")
        self.send("I prefer romance instead of comedy.")
        self.assertEqual(
            self.state["moods"], [chat.MOOD_TASTE["romance"]]
        )

    def test_remove_negative_mood(self):
        self.send("I want a romantic movie.")
        self.send("No romance anymore.")
        self.assertEqual(self.state["moods"], [])
        self.assertEqual(self.state["archetype"], "")

    def test_preserve_independent_mood(self):
        self.send("I want a cozy movie.")
        self.send("I want a comedy movie.")
        self.send("I prefer romance instead of comedy.")

        self.assertIn(
            chat.MOOD_TASTE["cozy"], self.state["moods"]
        )
        self.assertIn(
            chat.MOOD_TASTE["romance"], self.state["moods"]
        )
        self.assertNotIn(
            chat.MOOD_TASTE["laugh"], self.state["moods"]
        )

    def test_preserve_conversation_history(self):
        messages = [
            "I want a comedy movie.",
            "I prefer romance instead of comedy.",
            "I prefer comedy instead of romance."
        ]

        for message in messages:
            self.send(message)

        self.assertEqual(self.state["said"], messages)

    def test_turkish_archetype_updates(self):
        self.send("Komedi filmi istiyorum.")
        self.assertEqual(
            self.state["archetype"], "The Gleeful Night Owl"
        )

        self.send("Komedi yerine romantik film istiyorum.")
        self.assertEqual(
            self.state["archetype"], "The Hopeless Romantic"
        )

        self.send("Romantik film yerine komedi istiyorum.")
        self.assertEqual(
            self.state["archetype"], "The Gleeful Night Owl"
        )


if __name__ == "__main__":
    unittest.main()
