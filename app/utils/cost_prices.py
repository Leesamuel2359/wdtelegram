from __future__ import annotations

import csv
import logging
from pathlib import Path
from statistics import mean

from app.models import CostPrice
from app.utils.currency import parse_price
from app.utils.matching import normalize_reference


logger = logging.getLogger(__name__)


class CostPriceBook:
    def __init__(self, csv_path: Path | None) -> None:
        self.csv_path = csv_path
        self._items: dict[str, list[CostPrice]] = {}
        self.reload()

    def reload(self) -> None:
        self._items = {}
        if not self.csv_path or not self.csv_path.exists():
            logger.info("Cost price CSV not found: %s", self.csv_path)
            return

        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                clean = {key.strip().lower(): (value or "").strip() for key, value in row.items() if key}
                reference = normalize_reference(clean.get("reference", ""))
                cost = parse_price(clean.get("cost price"))
                currency = (clean.get("currency") or "SGD").upper()
                if not reference or cost is None:
                    continue
                self._items.setdefault(reference, []).append(
                    CostPrice(reference=reference, cost_price=cost, currency=currency)
                )

        logger.info("Loaded %s cost price rows from %s", len(self._items), self.csv_path)

    def get(self, reference: str) -> CostPrice | None:
        normalized = normalize_reference(reference)
        if normalized in self._items:
            return self._average(normalized, self._items[normalized])

        # Fallback for references with suffixes such as 126610LN when CSV stores 126610.
        matched_rows: list[CostPrice] = []
        matched_reference = normalized
        for ref, rows in self._items.items():
            if normalized.startswith(ref) or ref.startswith(normalized):
                matched_reference = ref
                matched_rows.extend(rows)
        if matched_rows:
            return self._average(matched_reference, matched_rows)
        return None

    def references(self) -> list[str]:
        return sorted(self._items.keys())

    def _average(self, reference: str, rows: list[CostPrice]) -> CostPrice | None:
        if not rows:
            return None
        currencies = {row.currency for row in rows}
        if len(currencies) > 1:
            logger.warning("Multiple currencies found for %s cost prices: %s", reference, sorted(currencies))
        currency = rows[0].currency
        same_currency_rows = [row for row in rows if row.currency == currency]
        return CostPrice(
            reference=reference,
            cost_price=round(mean(row.cost_price for row in same_currency_rows), 2),
            currency=currency,
            sample_size=len(same_currency_rows),
        )
