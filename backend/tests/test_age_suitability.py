import unittest

from test_recommender_passes import movie, rec


class AgeSuitabilityTests(unittest.TestCase):
    def setUp(self):
        self.old_has_certs = rec._has_certs
        rec._has_certs = True
        self.addCleanup(setattr, rec, "_has_certs", self.old_has_certs)

    def test_age_15_allows_pg13_and_lower_ratings(self):
        for cert in ("G", "PG", "PG-13"):
            with self.subTest(cert=cert):
                self.assertTrue(rec.passes(movie(cert=cert), {"max_cert": "PG-13"}))

    def test_age_15_rejects_r_and_nc17(self):
        for cert in ("R", "NC-17"):
            with self.subTest(cert=cert):
                self.assertFalse(rec.passes(movie(cert=cert), {"max_cert": "PG-13"}))

    def test_age_15_rejects_rated_r_horror(self):
        self.assertFalse(
            rec.passes(movie(cert="R", genres="Horror"), {"max_cert": "PG-13"})
        )

    def test_pg13_certification_is_allowed_even_with_horror_genre(self):
        self.assertTrue(
            rec.passes(movie(cert="PG-13", genres="Comedy|Horror"), {"max_cert": "PG-13"})
        )

    def test_missing_cert_is_rejected_when_index_has_certifications(self):
        rec._has_certs = True
        self.assertFalse(rec.passes(movie(cert=""), {"max_cert": "PG-13"}))

    def test_missing_cert_with_no_index_certifications_is_rejected_for_comedy(self):
        rec._has_certs = False
        self.assertFalse(
            rec.passes(movie(cert="", genres="Comedy"), {"max_cert": "PG-13"})
        )

    def test_missing_cert_with_no_index_certifications_is_rejected_for_risky_genre(self):
        rec._has_certs = False
        self.assertFalse(
            rec.passes(movie(cert="", genres="Comedy|Horror"), {"max_cert": "PG-13"})
        )

    def test_r_limit_rejects_nc17(self):
        self.assertFalse(rec.passes(movie(cert="NC-17"), {"max_cert": "R"}))

    def test_tv_certification_normalization(self):
        self.assertEqual("PG-13", rec.norm_cert("TV-14"))
        self.assertEqual("R", rec.norm_cert("TV-MA"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
