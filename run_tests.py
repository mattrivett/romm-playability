#!/usr/bin/env python3
"""Offline regression tests for the matcher — stdlib only, no network.

Run:  python3 run_tests.py
"""
import unittest
import match3 as M


class Norm(unittest.TestCase):
    def test_trademark_letters_never_survive(self):
        # NFKD turns TM into letters; the strip must happen first
        self.assertEqual(M.norm_title("High Velocity Bowling\u2122"),
                         "high velocity bowling")

    def test_accents_fold(self):
        self.assertEqual(M.norm_title("\u014ckami"), "okami")

    def test_known_region_and_brackets_dropped(self):
        # from_file mode strips known region/rev parentheticals + brackets;
        # NOTE: unknown parentheticals like (En,Fr) partially survive — tuned corpus
        self.assertEqual(M.norm_title("Rugby (USA) [rev 1]", from_file=True), "rugby")

    def test_two_digit_years_expand(self):
        self.assertEqual(M.norm_title("MLB 06"), "mlb 2006")

    def test_roman_numerals_fold(self):
        self.assertEqual(M.norm_title("Dynasty Warriors III"), "dynasty warriors 3")


class Guards(unittest.TestCase):
    def test_year_conflict_blocks(self):
        self.assertTrue(M.conflict_years("backyard baseball 2010", "backyard baseball 2009"))
        self.assertFalse(M.conflict_years("madden 2008", "madden nfl 08"))

    def test_sport_code_conflict(self):
        self.assertTrue(M.sport_conflict("nhl 2k3", "nba 2k3"))
        self.assertFalse(M.sport_conflict("nhl 06", "nhl 2006"))

    def test_subset_direction(self):
        ok, d = M.subset_direction("batman origins", "batman arkham origins")
        self.assertTrue(ok)
        ok, d = M.subset_direction("backyard baseball", "backyard baseball 2009")
        self.assertEqual((ok, d), (True, "suffix-pad"))  # must stay review-band


class Accessory(unittest.TestCase):
    def test_cheat_discs_excluded(self):
        for name in ("Action Replay Max Pad", "GameShark v4", "Code Breaker 2"):
            self.assertTrue(M.ACCESSORY_RE.search(name), name)


class Join(unittest.TestCase):
    def test_serial_extractable_from_filename(self):
        import re
        m = re.search(r"\b([A-Z]{4}[-]?\d{5})\b", "SLUS-20547 (USA)".upper())
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).replace("-", ""), "SLUS20547")


if __name__ == "__main__":
    unittest.main(verbosity=2)
