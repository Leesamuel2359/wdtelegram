from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, Playwright, Route, async_playwright

from app.config import Settings


logger = logging.getLogger(__name__)

TRACKING_HOST_PARTS = (
    "google-analytics.com",
    "googletagmanager.com",
    "doubleclick.net",
    "facebook.com/tr",
    "analytics",
)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)


class PlaywrightBrowserManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self.settings.browser_user_data_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        try:
            self._context = await self._launch_context()
        except Exception:
            logger.exception("Persistent browser context failed; rotating user data directory")
            await self._recover_user_data_dir()
            self._context = await self._launch_context()
        await self._context.route("**/*", self._route_handler)
        await self.health_check()
        self._started = True
        logger.info("Playwright persistent context started")

    async def stop(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        self._started = False
        logger.info("Playwright stopped")

    async def new_page(self) -> Page:
        if not self._context:
            raise RuntimeError("PlaywrightBrowserManager is not started")
        page = await self._context.new_page()
        page.set_default_timeout(self.settings.page_timeout_ms)
        page.set_default_navigation_timeout(self.settings.navigation_timeout_ms)
        return page

    async def health_check(self) -> None:
        page = await self.new_page()
        try:
            await page.goto("about:blank")
        finally:
            await page.close()

    async def _launch_context(self) -> BrowserContext:
        if not self._playwright:
            raise RuntimeError("Playwright has not been started")
        launch_args: dict[str, Any] = {
            "headless": self.settings.headless,
            "locale": "en-SG",
            "timezone_id": "Asia/Singapore",
            "user_agent": DEFAULT_USER_AGENT,
            "viewport": {"width": 1365, "height": 900},
            "args": [
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-software-rasterizer",
                "--no-sandbox",
            ],
        }
        if self.settings.proxy_url:
            launch_args["proxy"] = {"server": self.settings.proxy_url}
        return await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.settings.browser_user_data_dir),
            **launch_args,
        )

    async def _recover_user_data_dir(self) -> None:
        if self._context:
            await self._context.close()
            self._context = None
        profile_dir = self.settings.browser_user_data_dir
        if not profile_dir.exists():
            return
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        backup_dir = profile_dir.with_name(f"{profile_dir.name}.corrupt.{timestamp}")
        shutil.move(str(profile_dir), str(backup_dir))
        profile_dir.mkdir(parents=True, exist_ok=True)
        logger.warning("Moved corrupted browser profile to %s", backup_dir)

    async def _route_handler(self, route: Route) -> None:
        request = route.request
        if request.resource_type in self.settings.blocked_resource_types:
            await route.abort()
            return
        if any(part in request.url.lower() for part in TRACKING_HOST_PARTS):
            await route.abort()
            return
        await route.continue_()
