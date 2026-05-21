from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.utils.cost_prices import CostPriceBook


class CostPriceBookTests(unittest.TestCase):
    def test_loads_csv_with_spaced_headers_and_currency_price(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cost_prices.csv"
            path.write_text(
                "Reference ,Cost Price,Currency\n"
                '126610,"$14,500.00",SGD\n'
                '126610,"$15,500.00",SGD\n',
                encoding="utf-8",
            )

            book = CostPriceBook(path)
            item = book.get("126610LN")

        self.assertIsNotNone(item)
        assert item is not None
        self.assertEqual(item.reference, "126610")
        self.assertEqual(item.cost_price, 15000.0)
        self.assertEqual(item.currency, "SGD")
        self.assertEqual(item.sample_size, 2)
        self.assertEqual(book.references(), ["126610"])


if __name__ == "__main__":
    unittest.main()
