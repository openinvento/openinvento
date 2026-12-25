from django.test import SimpleTestCase

from ..csv_cells import defused


class DefusedTests(SimpleTestCase):
    def test_texts_a_spreadsheet_takes_for_a_formula_get_an_apostrophe(self):
        for text in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", "\n=1", "  =1", "\u00a0=1"):
            with self.subTest(repr(text)):
                self.assertEqual(defused(text), f"'{text}")

    def test_other_texts_stay_as_they_are(self):
        for text in ("", " ", "Drill", "A=1", "3-pin plug", "mail@example.com", "'=1", "2026-12-25", "[1]", '{"a": "=1"}'):
            with self.subTest(repr(text)):
                self.assertEqual(defused(text), text)
