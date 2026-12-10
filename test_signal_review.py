import unittest

from signal_review import review_levels


def candle(day, opened, high, low):
    return {"trading_date": day, "open": opened, "high": high, "low": low}


class SignalReviewTests(unittest.TestCase):
    def test_stop_first_does_not_count_later_target(self):
        result = review_levels(95, 105, 110, [candle("2026-11-23", 100, 103, 94),
                                                candle("2026-11-24", 105, 111, 100)])
        self.assertEqual(result["status"], "STOP_FIRST")
        self.assertTrue(result["hit_stop"])
        self.assertFalse(result["hit_1r"])

    def test_one_r_then_stop_counts_both_in_sequence(self):
        result = review_levels(95, 105, 110, [candle("2026-11-23", 100, 106, 99),
                                                candle("2026-11-24", 103, 104, 94)])
        self.assertEqual(result["status"], "STOP_AFTER_1R")
        self.assertTrue(result["hit_1r"])
        self.assertTrue(result["hit_stop"])

    def test_two_r_and_stop_same_candle_is_ambiguous(self):
        result = review_levels(95, 105, 110, [candle("2026-11-23", 100, 111, 94)])
        self.assertEqual(result["status"], "AMBIGUOUS_SAME_CANDLE")
        self.assertFalse(result["hit_2r"])
        self.assertFalse(result["hit_stop"])

    def test_open_above_target_establishes_target_first(self):
        result = review_levels(95, 105, 110, [candle("2026-11-23", 112, 113, 94)])
        self.assertEqual(result["status"], "TARGET_2R")
        self.assertTrue(result["hit_1r"])
        self.assertTrue(result["hit_2r"])

    def test_pending_and_five_candle_no_hit_are_distinct(self):
        bars = [candle(f"2026-11-{day}", 100, 104, 96) for day in range(23, 28)]
        self.assertEqual(review_levels(95, 105, 110, bars[:4])["status"], "PENDING")
        self.assertEqual(review_levels(95, 105, 110, bars)["status"], "NO_LEVEL_HIT")


if __name__ == "__main__":
    unittest.main()
