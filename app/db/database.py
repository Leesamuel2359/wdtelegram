from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.models import Listing, PriceSummary
from app.utils.matching import normalize_reference


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        with self._connect() as conn:
            conn.executescript(schema_path.read_text(encoding="utf-8"))

    def save_search(self, reference: str, user_id: int | None, result_count: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO search_history(reference, user_id, result_count) VALUES (?, ?, ?)",
                (normalize_reference(reference), user_id, result_count),
            )

    def save_listings(self, reference: str, listings: list[Listing]) -> None:
        query_ref = normalize_reference(reference)
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO listings (
                    reference_query, title, price, currency, price_usd, detected_reference, url,
                    seller_username, seller_location, posted_date, source, scraped_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(url) DO UPDATE SET
                    reference_query=excluded.reference_query,
                    title=excluded.title,
                    price=excluded.price,
                    currency=excluded.currency,
                    price_usd=excluded.price_usd,
                    detected_reference=excluded.detected_reference,
                    seller_username=excluded.seller_username,
                    seller_location=excluded.seller_location,
                    posted_date=excluded.posted_date,
                    source=excluded.source,
                    scraped_at=excluded.scraped_at,
                    updated_at=CURRENT_TIMESTAMP
                """,
                [
                    (
                        query_ref,
                        item.title,
                        item.price,
                        item.currency,
                        item.price_usd,
                        item.reference,
                        item.url,
                        item.seller_username,
                        item.seller_location,
                        item.posted_date,
                        item.source,
                        item.scraped_at.astimezone(timezone.utc).isoformat(),
                    )
                    for item in listings
                ],
            )

    def get_cached_listings(self, reference: str, ttl_seconds: int) -> list[Listing]:
        threshold = datetime.now(timezone.utc) - timedelta(seconds=ttl_seconds)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM listings
                WHERE reference_query = ? AND updated_at >= ?
                ORDER BY price ASC
                """,
                (normalize_reference(reference), threshold.strftime("%Y-%m-%d %H:%M:%S")),
            ).fetchall()
        return [self._listing_from_row(row) for row in rows]

    def save_price_snapshot(self, summary: PriceSummary) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO price_snapshots(reference, listings_found, lowest_price, average_price, median_price, currency)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    normalize_reference(summary.reference),
                    summary.listings_found,
                    summary.lowest_price,
                    summary.average_price,
                    summary.median_price,
                    summary.currency,
                ),
            )

    def _listing_from_row(self, row: sqlite3.Row) -> Listing:
        scraped_at = datetime.fromisoformat(row["scraped_at"])
        return Listing(
            title=row["title"],
            price=row["price"],
            currency=row["currency"],
            price_usd=row["price_usd"],
            reference=row["detected_reference"],
            url=row["url"],
            seller_username=row["seller_username"],
            seller_location=row["seller_location"],
            posted_date=row["posted_date"],
            source=row["source"],
            scraped_at=scraped_at,
        )

