from __future__ import annotations

import argparse
import asyncio
import csv
from datetime import datetime
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.db.database import Database
from app.scrapers.browser import PlaywrightBrowserManager
from app.scrapers.carousell import CarousellScraper
from app.services import MarketPriceService
from app.utils.cost_prices import CostPriceBook
from app.utils.logging import configure_logging


FIELDNAMES = [
    "reference",
    "cost_price",
    "cost_currency",
    "cost_samples",
    "listings_found",
    "lowest_price",
    "average_price",
    "median_price",
    "market_currency",
    "lowest_spread",
    "lowest_spread_pct",
    "cache_hit",
    "status",
    "error",
    "scanned_at",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Batch scan Carousell using unique references from cost_prices.csv")
    parser.add_argument("--limit", type=int, default=None, help="Only scan the first N references")
    parser.add_argument("--concurrency", type=int, default=1, help="Concurrent reference scans. Keep low to reduce block risk")
    parser.add_argument("--output", type=Path, default=None, help="Output CSV path")
    parser.add_argument("--resume", action="store_true", help="Skip references already present in the output CSV")
    return parser.parse_args()


def scanned_references(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {row["reference"] for row in csv.DictReader(handle) if row.get("reference")}


async def scan_reference(
    reference: str,
    service: MarketPriceService,
    cost_book: CostPriceBook,
    semaphore: asyncio.Semaphore,
) -> dict[str, object]:
    async with semaphore:
        scanned_at = datetime.now().isoformat(timespec="seconds")
        cost = cost_book.get(reference)
        try:
            result = await service.get_price(reference, user_id=None)
            summary = result.summary
            spread = None
            spread_pct = None
            if cost and summary.lowest_price is not None and cost.cost_price:
                spread = round(summary.lowest_price - cost.cost_price, 2)
                spread_pct = round((spread / cost.cost_price) * 100, 2)
            return {
                "reference": reference,
                "cost_price": cost.cost_price if cost else None,
                "cost_currency": cost.currency if cost else None,
                "cost_samples": cost.sample_size if cost else None,
                "listings_found": summary.listings_found,
                "lowest_price": summary.lowest_price,
                "average_price": summary.average_price,
                "median_price": summary.median_price,
                "market_currency": summary.currency,
                "lowest_spread": spread,
                "lowest_spread_pct": spread_pct,
                "cache_hit": result.cache_hit,
                "status": "ok",
                "error": "",
                "scanned_at": scanned_at,
            }
        except Exception as exc:
            return {
                "reference": reference,
                "cost_price": cost.cost_price if cost else None,
                "cost_currency": cost.currency if cost else None,
                "cost_samples": cost.sample_size if cost else None,
                "listings_found": None,
                "lowest_price": None,
                "average_price": None,
                "median_price": None,
                "market_currency": None,
                "lowest_spread": None,
                "lowest_spread_pct": None,
                "cache_hit": False,
                "status": "error",
                "error": str(exc),
                "scanned_at": scanned_at,
            }


async def main_async() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    db = Database(settings.database_path)
    db.initialize()
    cost_book = CostPriceBook(settings.cost_price_csv)
    references = cost_book.references()
    if args.limit:
        references = references[: args.limit]

    output = args.output or Path("data") / f"batch_scan_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)

    if args.resume:
        done = scanned_references(output)
        references = [reference for reference in references if reference not in done]

    print(f"Scanning {len(references)} unique references. Output: {output}")
    if not references:
        return

    browser_manager = PlaywrightBrowserManager(settings)
    await browser_manager.start()
    scraper = CarousellScraper(settings, browser_manager)
    service = MarketPriceService(settings, db, scraper)
    await service.start()

    semaphore = asyncio.Semaphore(max(1, args.concurrency))
    write_header = not output.exists() or output.stat().st_size == 0
    try:
        with output.open("a", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
            if write_header:
                writer.writeheader()
            tasks = [scan_reference(reference, service, cost_book, semaphore) for reference in references]
            for index, task in enumerate(asyncio.as_completed(tasks), start=1):
                row = await task
                writer.writerow(row)
                handle.flush()
                print(f"[{index}/{len(references)}] {row['reference']} {row['status']} listings={row['listings_found']}")
    finally:
        await service.stop()
        await browser_manager.stop()


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
