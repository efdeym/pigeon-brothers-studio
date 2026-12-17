import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import recommender as rec


class RealCatalogIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = rec.index()
        cls.by_title = {
            str(movie.get("title", "")).casefold(): movie
            for movie in cls.index.metas
        }

    def test_real_catalog_reports_no_certification_data(self):
        self.assertFalse(rec.has_certs())
        self.assertEqual(0, sum(bool(movie.get("cert")) for movie in self.index.metas))

    def test_paranorman_real_metadata_and_supported_exclusions(self):
        movie = self.by_title.get("paranorman")
        self.assertIsNotNone(movie)
        self.assertNotIn("Horror", rec.split(movie["genres"]))
        self.assertIn("witch", str(movie.get("_o", "")))
        tags = rec.content_tags(movie)
        self.assertIn("horror", tags)
        self.assertNotIn("gore", tags)

        self.assertFalse(rec.passes(movie, {"exclude_genres": ["Horror"]}))
        self.assertTrue(rec.passes(movie, {"exclude_themes": ["gore"]}))
        self.assertFalse(rec.passes(movie, {
            "exclude_genres": ["Horror"],
            "exclude_themes": ["gore"],
        }))

    def test_normal_family_animation_without_horror_metadata_still_passes(self):
        family = {
            "genres": "Animation|Family",
            "keywords": "friendship|family|adventure",
            "overview": "A family adventure.",
        }
        self.assertTrue(rec.passes(family, {"exclude_genres": ["Horror"]}))
        self.assertTrue(rec.passes(family, {"exclude_themes": ["gore"]}))

    def test_luca_is_not_in_current_catalog_or_certified_family_pass(self):
        self.assertIsNone(self.by_title.get("luca"))
        self.assertFalse(rec.passes(
            {"title": "Luca", "genres": "Animation|Comedy|Family", "cert": ""},
            {"max_cert": "PG"},
        ))
