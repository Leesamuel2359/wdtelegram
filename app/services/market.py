from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from app.config import Settings
from app.db.database import Database
from app.models import Listing, PriceSummary
from app.scrapers.carousell import CarousellScraper
from app.utils.matching import normalize_reference
from app.utils.pricing import summarize


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MarketPriceResult:
    summary: PriceSummary
    listings: list[Listing]
    cache_hit: bool


@dataclass
class _ScrapeJob:
    reference: str
    user_id: int | None
    future: asyncio.Future[MarketPriceResult]
    created_at: float


class MarketPriceService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        scraper: CarousellScraper,
    ) -> None:
        self.settings = settings
        self.db = db
        self.scraper = scraper
        self._queue: asyncio.Queue[_ScrapeJob] = asyncio.Queue(maxsize=settings.queue_max_size)
        self._workers: list[asyncio.Task[None]] = []
        self._inflight: dict[str, asyncio.Future[MarketPriceResult]] = {}
        self._stopping = False

    async def start(self) -> None:
        if self._workers:
            return
        self._stopping = False
        self._workers = [
            asyncio.create_task(self._worker(index), name=f"market-worker-{index}")
            for index in range(self.settings.max_workers)
        ]
        logger.info("MarketPriceService started with %s workers", len(self._workers))

    async def stop(self) -> None:
        self._stopping = True
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers = []
        for future in self._inflight.values():
            if not future.done():
                future.cancel()
        self._inflight.clear()
        logger.info("MarketPriceService stopped")

    async def get_price(self, reference: str, user_id: int | None) -> MarketPriceResult:
        key = normalize_reference(reference)
        existing = self._inflight.get(key)
        if existing:
            logger.info("Duplicate request suppressed for %s", key)
            return await asyncio.shield(existing)

        loop = asyncio.get_running_loop()
        future: asyncio.Future[MarketPriceResult] = loop.create_future()
        job = _ScrapeJob(reference=reference, user_id=user_id, future=future, created_at=time.monotonic())
        self._inflight[key] = future
        try:
            self._queue.put_nowait(job)
        except asyncio.QueueFull:
            self._inflight.pop(key, None)
            raise RuntimeError("Scrape queue is full")

        try:
            return await asyncio.shield(future)
        finally:
            self._inflight.pop(key, None)

    def metrics(self) -> dict[str, int]:
        return {
            "queue_size": self._queue.qsize(),
            "workers": len(self._workers),
            "inflight": len(self._inflight),
        }

    async def _worker(self, index: int) -> None:
        while not self._stopping:
            try:
                job = await self._queue.get()
            except asyncio.CancelledError:
                break

            try:
                result = await self._process(job)
                if not job.future.done():
                    job.future.set_result(result)
            except asyncio.CancelledError:
                if not job.future.done():
                    job.future.cancel()
                raise
            except Exception as exc:
                logger.exception("Market worker %s failed for %s", index, job.reference)
                if not job.future.done():
                    job.future.set_exception(exc)
            finally:
                self._queue.task_done()

    async def _process(self, job: _ScrapeJob) -> MarketPriceResult:
        started = time.monotonic()
        cached = await asyncio.to_thread(
            self.db.get_cached_listings,
            job.reference,
            self.settings.cache_ttl_seconds,
        )
        cache_hit = bool(cached)
        target = getattr(self.settings, "min_results_per_reference", 50)
        if cached and len(cached) < target:
            logger.info(
                "Ignoring cached result for %s because listings=%s is below target=%s",
                job.reference,
                len(cached),
                target,
            )
            cached = []
            cache_hit = False
        listings = cached
        if not listings:
            listings = await self.scraper.search(job.reference)
            await asyncio.to_thread(self.db.save_listings, job.reference, listings)

        await asyncio.to_thread(self.db.save_search, job.reference, job.user_id, len(listings))
        summary = summarize(
            job.reference,
            listings,
            self.settings.default_currency,
            self.settings.outlier_trim_percent,
        )
        await asyncio.to_thread(self.db.save_price_snapshot, summary)
        logger.info(
            "Market job completed reference=%s listings=%s cache_hit=%s duration=%.2fs metrics=%s",
            job.reference,
            len(listings),
            cache_hit,
            time.monotonic() - started,
            self.metrics(),
        )
        return MarketPriceResult(summary=summary, listings=listings, cache_hit=cache_hit)
