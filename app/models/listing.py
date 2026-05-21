from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import re


@dataclass(frozen=True)
class Listing:
    title: str
    price: float
    currency: str
    price_usd: float
    reference: str
    url: str
    seller_username: str | None = None
    seller_location: str | None = None
    posted_date: str | None = None
    source: str = "carousell"
    scraped_at: datetime = datetime.now(timezone.utc)
    confidence: float = 0.0

    @property
    def dedupe_key(self) -> str:
        return self.url.rstrip("/").lower()

    @property
    def fingerprint(self) -> str:
        seller = self.seller_username or ""
        raw = f"{self.title}|{self.currency}|{round(self.price, 2)}|{seller}"
        normalized = re.sub(r"[^a-z0-9]+", "", raw.lower())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PriceSummary:
    reference: str
    listings_found: int
    lowest_price: float | None
    average_price: float | None
    median_price: float | None
    currency: str
    listings: list[Listing]
