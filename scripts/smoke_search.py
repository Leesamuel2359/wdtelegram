from __future__ import annotations

import argparse
import asyncio
import time
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.scrapers.browser import PlaywrightBrowserManager
from app.scrapers.carousell import CarousellScraper
from app.utils.logging import configure_logging


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Smoke-test a single Carousell reference scrape")
    parser.add_argument("reference")
    parser.add_argument("--limit", type=int, default=10)
    return parser.parse_args()


async def main_async() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    browser_manager = PlaywrightBrowserManager(settings)
    await browser_manager.start()
    started = time.monotonic()
    try:
        listings = await CarousellScraper(settings, browser_manager).search(args.reference)
        print(f"count={len(listings)} seconds={time.monotonic() - started:.2f}")
        for index, listing in enumerate(listings[: args.limit], start=1):
            print(f"{index}. {listing.currency} {listing.price:,.0f} | {listing.title[:140]} | {listing.url}")
    finally:
        await browser_manager.stop()


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
