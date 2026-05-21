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
from app.models import Listing
from app.scrapers.browser import PlaywrightBrowserManager
from app.scrapers.carousell import CarousellScraper
from app.utils.cost_prices import CostPriceBook
from app.utils.logging import configure_logging
from app.utils.matching import is_reference_match, normalize_reference


FIELDNAMES = [
    "reference",
    "audit_status",
    "audit_reason",
    "price",
    "currency",
    "confidence",
    "title",
    "seller_username",
    "location",
    "url",
    "scanned_at",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Carousell listings for unique references in the cost-price CSV in small blocks."
    )
    parser.add_argument("--block-size", type=int, default=10, help="How many references to scan in this block")
    parser.add_argument("--block", type=int, default=1, help="1-based block number to scan")
    parser.add_argument("--limit", type=int, default=None, help="Optional total reference limit before block slicing")
    parser.add_argument("--concurrency", type=int, default=1, help="Concurrent reference scans. Keep low to reduce block risk")
    parser.add_argument("--output", type=Path, default=None, help="CSV output for all accepted listings")
    parser.add_argument("--errors-output", type=Path, default=None, help="CSV output for suspicious accepted listings only")
    return parser.parse_args()


def block_references(references: list[str], block_size: int, block_number: int) -> list[str]:
    if block_size < 1:
        raise ValueError("--block-size must be at least 1")
    if block_number < 1:
        raise ValueError("--block must be at least 1")
    start = (block_number - 1) * block_size
    return references[start : start + block_size]


def audit_listing(scraper: CarousellScraper, reference: str, listing: Listing) -> tuple[str, str]:
    text = f"{listing.title} {listing.seller_username or ''} {listing.url}"
    exact_match = is_reference_match(reference, listing.title, text)
    issue = scraper.listing_quality_issue(reference, listing.title, text, exact_match)
    if issue:
        return "error", issue
    if listing.confidence and listing.confidence < 0.35:
        return "review", "low_confidence"

    normalized = normalize_reference(reference)
    if len(normalized) >= 6 and not exact_match:
        return "review", "no_exact_reference_in_title"

    return "ok", ""


async def scan_reference(
    reference: str,
    scraper: CarousellScraper,
    semaphore: asyncio.Semaphore,
) -> list[dict[str, object]]:
    async with semaphore:
        scanned_at = datetime.now().isoformat(timespec="seconds")
        rows: list[dict[str, object]] = []
        try:
            listings = await scraper.search(reference)
        except Exception as exc:
            return [
                {
                    "reference": reference,
                    "audit_status": "scan_error",
                    "audit_reason": str(exc),
                    "price": "",
                    "currency": "",
                    "confidence": "",
                    "title": "",
                    "seller_username": "",
                    "location": "",
                    "url": "",
                    "scanned_at": scanned_at,
                }
            ]

        for listing in listings:
            status, reason = audit_listing(scraper, reference, listing)
            rows.append(
                {
                    "reference": reference,
                    "audit_status": status,
                    "audit_reason": reason,
                    "price": listing.price,
                    "currency": listing.currency,
                    "confidence": round(listing.confidence, 3),
                    "title": listing.title,
                    "seller_username": listing.seller_username or "",
                    "location": listing.seller_location or "",
                    "url": listing.url,
                    "scanned_at": scanned_at,
                }
            )
        if not rows:
            rows.append(
                {
                    "reference": reference,
                    "audit_status": "no_results",
                    "audit_reason": "",
                    "price": "",
                    "currency": "",
                    "confidence": "",
                    "title": "",
                    "seller_username": "",
                    "location": "",
                    "url": "",
                    "scanned_at": scanned_at,
                }
            )
        return rows


def write_rows(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


async def main_async() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    cost_book = CostPriceBook(settings.cost_price_csv)
    references = cost_book.references()
    if args.limit:
        references = references[: args.limit]
    references = block_references(references, args.block_size, args.block)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output = args.output or Path("data") / f"listing_audit_block_{args.block}_{timestamp}.csv"
    errors_output = args.errors_output or Path("data") / f"listing_errors_block_{args.block}_{timestamp}.csv"

    print(f"Auditing block {args.block}: {len(references)} references")
    print(f"All accepted listings: {output}")
    print(f"Suspicious listings: {errors_output}")
    if not references:
        return

    browser_manager = PlaywrightBrowserManager(settings)
    await browser_manager.start()
    scraper = CarousellScraper(settings, browser_manager)
    semaphore = asyncio.Semaphore(max(1, args.concurrency))
    try:
        tasks = [scan_reference(reference, scraper, semaphore) for reference in references]
        all_rows: list[dict[str, object]] = []
        for index, task in enumerate(asyncio.as_completed(tasks), start=1):
            rows = await task
            all_rows.extend(rows)
            ref = rows[0]["reference"] if rows else "unknown"
            errors = sum(1 for row in rows if row["audit_status"] in {"error", "review", "scan_error"})
            print(f"[{index}/{len(references)}] {ref} rows={len(rows)} flagged={errors}")
    finally:
        await browser_manager.stop()

    error_rows = [row for row in all_rows if row["audit_status"] in {"error", "review", "scan_error"}]
    write_rows(output, all_rows)
    write_rows(errors_output, error_rows)


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
