from __future__ import annotations

import unittest

from app.utils.currency import parse_market_price, parse_price, parse_price_with_currency


class ParsePriceTests(unittest.TestCase):
    def test_supported_price_formats(self) -> None:
        cases = {
            "S$12,500": 12500.0,
            "SGD 12,500": 12500.0,
            "$8,900": 8900.0,
            "RM45,000": 45000.0,
            "HK$120,000": 120000.0,
            "USD 5,250": 5250.0,
            "12,500 SGD": 12500.0,
            "12.500,50": 12500.50,
            "12 500": 12500.0,
            " \n S$ 12,500 \n ": 12500.0,
        }

        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(parse_price(raw), expected)

    def test_decimal_values_are_preserved(self) -> None:
        self.assertEqual(parse_price("SGD 12,500.75"), 12500.75)
        self.assertEqual(parse_price("12,50"), 12.50)

    def test_currency_adjacent_price_beats_earlier_numbers(self) -> None:
        self.assertEqual(parse_price("1 liked Rolex Submariner 126610LN S$12,500 Singapore"), 12500.0)
        self.assertEqual(parse_price("Rolex 5711/1A full set HK$120,000 posted 1 day ago"), 120000.0)
        self.assertEqual(parse_price("116500LN 12,500 SGD dealer listing"), 12500.0)

    def test_parse_failure_returns_none(self) -> None:
        self.assertIsNone(parse_price(""))
        self.assertIsNone(parse_price("Price on request"))
        self.assertIsNone(parse_price(None))

    def test_currency_detection_is_preserved_for_scraper(self) -> None:
        self.assertEqual(parse_price_with_currency("HK$120,000"), (120000.0, "HKD"))
        self.assertEqual(parse_price_with_currency("12,500 SGD"), (12500.0, "SGD"))
        self.assertEqual(parse_price_with_currency("RM45,000"), (45000.0, "MYR"))

    def test_market_price_rejects_years_and_reference_numbers(self) -> None:
        self.assertEqual(parse_market_price("2024 Rolex Submariner 126610LN S$15,800"), (15800.0, "SGD"))
        self.assertEqual(parse_market_price("Rolex 126610LN 2023 full set 15,800"), (15800.0, "SGD"))
        self.assertEqual(parse_market_price("Rolex 126610LN 2023 full set"), (None, "SGD"))
        self.assertEqual(
            parse_market_price("New Rolex Submariner Date Oyster 126610LN 126610 Black Dial Oct 2025"),
            (None, "SGD"),
        )
        self.assertEqual(parse_market_price(2025), (None, "SGD"))
        self.assertEqual(parse_market_price("2025"), (None, "SGD"))

    def test_market_price_can_require_price_signal(self) -> None:
        self.assertEqual(parse_market_price("pc2392", require_price_signal=True), (None, "SGD"))
        self.assertEqual(parse_market_price("3500", require_price_signal=True), (None, "SGD"))
        self.assertEqual(parse_market_price("3,500", require_price_signal=True), (3500.0, "SGD"))
        self.assertEqual(parse_market_price("S$3500", require_price_signal=True), (3500.0, "SGD"))


if __name__ == "__main__":
    unittest.main()
