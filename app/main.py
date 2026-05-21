from __future__ import annotations

import asyncio
import logging
import os

from telegram.ext import Application

from app.bot.handlers import build_handlers
from app.config import get_settings
from app.db.database import Database
from app.scrapers.browser import PlaywrightBrowserManager
from app.scrapers.carousell import CarousellScraper
from app.services import MarketPriceService
from app.utils.cost_prices import CostPriceBook
from app.utils.logging import configure_logging


def main() -> None:
    asyncio.set_event_loop(asyncio.new_event_loop())
    settings = get_settings()
    configure_logging(settings.log_level)
    logging.getLogger(__name__).info(
        "Runtime config loaded version=%s max_workers=%s parallel_pages=%s scroll_rounds=%s",
        os.getenv("APP_VERSION", "local"),
        settings.max_workers,
        settings.parallel_pages,
        settings.scroll_rounds,
    )
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and configure it.")

    db = Database(settings.database_path)
    db.initialize()

    async def post_init(application: Application) -> None:
        browser_manager = PlaywrightBrowserManager(settings)
        await browser_manager.start()
        scraper = CarousellScraper(settings, browser_manager)
        market_service = MarketPriceService(settings, db, scraper)
        await market_service.start()
        application.bot_data["browser_manager"] = browser_manager
        application.bot_data["market_service"] = market_service
        logging.getLogger(__name__).info("Application startup complete")

    async def post_shutdown(application: Application) -> None:
        market_service: MarketPriceService | None = application.bot_data.get("market_service")
        if market_service:
            await market_service.stop()
        browser_manager: PlaywrightBrowserManager | None = application.bot_data.get("browser_manager")
        if browser_manager:
            await browser_manager.stop()

    application = (
        Application.builder()
        .token(settings.telegram_bot_token)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    application.bot_data["db"] = db
    application.bot_data["cost_prices"] = CostPriceBook(settings.cost_price_csv)
    for handler in build_handlers(db):
        application.add_handler(handler)

    logging.getLogger(__name__).info("Starting Telegram bot")
    application.run_polling(allowed_updates=["message"])
