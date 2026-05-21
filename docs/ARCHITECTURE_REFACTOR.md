# Market Scraping Platform Refactor Plan

## Current Implemented Slice

This refactor keeps the current Telegram + SQLite app runnable while moving the hot path toward a production architecture.

Implemented now:

- Long-lived Playwright persistent context started at bot startup.
- Lightweight page creation per scrape task.
- Pages are closed after each page scrape.
- Browser context is closed on application shutdown.
- Configurable resource blocking for `image`, `media`, and `font`.
- Basic tracking-request blocking.
- Parser pipeline: embedded JSON, XHR/API JSON, DOM fallback.
- HTML snapshots on parser failure.
- Shared async worker queue for Telegram price requests.
- Duplicate request suppression by normalized reference.
- Bounded worker pool and bounded page concurrency.
- Fingerprint deduplication using normalized title, currency, price, and seller.
- Confidence scoring on listings.
- Weighted market averages.
- Configurable percentile trimming plus IQR filtering.
- Average cost price CSV benchmarking.

## Runtime Flow

```text
Telegram /price
  -> handler validates user and rate limit
  -> MarketPriceService.get_price()
  -> duplicate suppression by normalized reference
  -> asyncio.Queue
  -> worker pool
  -> SQLite cache check
  -> CarousellScraper
  -> shared Playwright persistent context
  -> page tasks
  -> parser pipeline
  -> fingerprint dedupe
  -> confidence scoring
  -> SQLite persistence
  -> weighted summary
  -> Telegram response
```

## Playwright Lifecycle

Core class:

```text
app/scrapers/browser.py
```

Pattern:

```python
browser_manager = PlaywrightBrowserManager(settings)
await browser_manager.start()
page = await browser_manager.new_page()
try:
    ...
finally:
    await page.close()
await browser_manager.stop()
```

The manager uses `launch_persistent_context()` with `BROWSER_USER_DATA_DIR`, so cookies and local session state persist across bot requests.

Config:

```env
BROWSER_USER_DATA_DIR=data/browser-profile
BLOCKED_RESOURCE_TYPES=image,media,font
PAGE_TIMEOUT_MS=20000
NAVIGATION_TIMEOUT_MS=45000
```

## Worker Queue

Core class:

```text
app/services/market.py
```

Defaults:

```env
MAX_WORKERS=5
QUEUE_MAX_SIZE=100
PARALLEL_PAGES=3
```

Responsibilities:

- Cache lookup.
- Duplicate request suppression.
- Queue backpressure.
- Worker lifecycle.
- Partial failure tolerance.
- Summary persistence.

Future Redis queue migration should preserve the public service API:

```python
await market_service.get_price(reference, user_id)
```

## Parser Pipeline

Implemented priority:

1. Embedded page JSON.
2. XHR/fetch JSON responses.
3. Rendered DOM cards.

The scraper avoids scrolling when structured listing data exists. It scrolls only when no structured payload is detected.

If all parsers fail for a page, the scraper saves:

```text
debug/<reference>_p<page>_<timestamp>.html
```

Add cleanup later with a max age or max file count.

## Data Quality

### Fingerprint Deduplication

Implemented on `Listing.fingerprint`:

```text
sha256(normalized_title + normalized_currency + normalized_price + seller)
```

This tolerates relisted URLs better than URL-only dedupe.

### Outliers

Current summary pipeline:

- Sort by price.
- Remove lowest/highest `OUTLIER_TRIM_PERCENT`.
- Apply IQR filter.
- Calculate median.
- Calculate weighted average by confidence.

Config:

```env
OUTLIER_TRIM_PERCENT=0.10
```

### Confidence Score

Core file:

```text
app/utils/quality.py
```

Weights:

- Exact reference match: 0.4
- Title quality: 0.2
- Seller reputation signal: 0.2
- Description quality: 0.2

Current seller reputation is heuristic. Replace with stored seller metrics when available.

## PostgreSQL Migration Plan

Keep SQLite for development and tests. Add PostgreSQL for production.

Recommended dependencies:

```text
SQLAlchemy[asyncio]
asyncpg
alembic
```

Recommended tables:

```text
sources
listings
sellers
search_history
price_snapshots
historical_averages
watchlists
watchlist_notifications
user_preferences
```

Suggested listing model fields:

```text
id
source
external_id
fingerprint
reference_query
detected_reference
title
description
price
currency
price_usd
confidence
url
seller_username
seller_location
posted_date
sold
sold_date
scraped_at
created_at
updated_at
```

Repository abstraction:

```python
class ListingRepository(Protocol):
    async def get_cached(reference: str, ttl_seconds: int) -> list[Listing]: ...
    async def upsert_many(reference: str, listings: list[Listing]) -> None: ...
    async def save_snapshot(summary: PriceSummary) -> None: ...
```

Rollout:

1. Add SQLAlchemy models beside current SQLite code.
2. Add repositories with identical methods.
3. Use `DATABASE_URL` to choose SQLite or PostgreSQL.
4. Backfill from SQLite into PostgreSQL.
5. Switch production bot to PostgreSQL.
6. Keep SQLite tests with an in-memory or temp database.

## Redis Migration Plan

Recommended dependency:

```text
redis[hiredis]
```

Use Redis for:

- TTL cache.
- Duplicate suppression.
- Distributed queue.
- Rate limiting.
- Watchlist notification locks.

Suggested keys:

```text
cache:price:<reference>
lock:scrape:<reference>
queue:scrape
rate:user:<telegram_user_id>
watch:<reference>
```

Async client shape:

```python
from redis.asyncio import Redis

redis = Redis.from_url(settings.redis_url, decode_responses=True)
await redis.setex(key, ttl, payload)
```

Incremental path:

1. Add Redis cache behind a `CacheBackend` interface.
2. Keep SQLite cache fallback.
3. Move duplicate suppression from in-process dict to Redis locks.
4. Move queue to Redis only when running multiple bot processes.

## Analytics Roadmap

Tables:

- `historical_averages`
- `price_snapshots`
- `listings`

Metrics:

- 7-day trend.
- 30-day trend.
- Volatility.
- Listing velocity.
- Sold-listing rate.
- Spread against cost basis.

Suggested scheduled jobs:

- Hourly refresh popular references.
- Cache warmup before business hours.
- Nightly historical average recomputation.
- Debug snapshot cleanup.

Use an async scheduler such as `APScheduler` with an async executor, or a separate worker process.

## Sold Listing Detection

Add parser flags for:

- `sold`
- `reserved`
- `listing unavailable`
- removed listing URL

Persist:

```json
{
  "sold": true,
  "sold_date": "..."
}
```

Use sold data for:

- Liquidity scoring.
- More realistic transaction price estimation.
- Spread analysis.

## Multi-Source Aggregation

Define a source interface:

```python
class MarketSource(Protocol):
    source_name: str
    async def search(self, reference: str) -> list[Listing]: ...
```

Sources to add:

- Chrono24.
- eBay.
- Facebook Marketplace.
- Yahoo Auctions.
- Telegram dealer channels.

Normalize all results into the current `Listing` model first, then persist through the same repository layer.

## Telegram UX Roadmap

Inline buttons:

- Active Listings.
- Sold Listings.
- Cheapest.
- Export CSV.

Add:

- Callback query handlers.
- Pagination state store.
- CSV export service.
- `/watch <reference>`.
- `/unwatch <reference>`.
- Notifications for new listings, price drops, and arbitrage.

## Proxy Rotation Roadmap

Add:

```env
PROXY_POOL_URLS=http://user:pass@host1:port,http://user:pass@host2:port
```

Rotation triggers:

- CAPTCHA text.
- HTTP 403/429.
- Repeated page timeouts.
- Sudden zero-result pages for known active references.

Keep proxy selection inside the browser manager or a dedicated `ProxyPool`.

## Incremental Rollout Plan

1. Deploy current refactor locally with SQLite.
2. Observe scrape duration, parser success counts, and cache hit logs.
3. Tune `PARALLEL_PAGES`, `MAX_WORKERS`, and delays.
4. Add Redis cache only.
5. Add PostgreSQL repositories behind the same service API.
6. Add scheduled background refreshes.
7. Add watchlists and notifications.
8. Add multi-source scrapers one source at a time.

