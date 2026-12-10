import unittest

from fee_reference import estimate_delivery_fees


class DeliveryFeeReferenceTests(unittest.TestCase):
    def test_nse_delivery_components_and_net_pnl(self):
        result = estimate_delivery_fees(100, 110, 10)
        self.assertEqual(result["brokerage"], 0)
        self.assertEqual(result["stt"], 2.1)
        self.assertEqual(result["stamp_duty"], .15)
        self.assertEqual(result["dp_on_sell"], 15.34)
        self.assertEqual(result["gross_pnl"], 100)
        self.assertAlmostEqual(result["net_pnl_before_slippage"],
                               100 - result["total_estimated_fees"], places=2)

    def test_invalid_prices_are_rejected(self):
        with self.assertRaises(ValueError):
            estimate_delivery_fees(0, 110, 10)


if __name__ == "__main__":
    unittest.main()
