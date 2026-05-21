# Carousell Watch Price Bot

Async Telegram bot that searches Carousell for watch reference numbers, filters matching listings, caches results in SQLite, and returns market pricing summaries.

## Recommended Architecture

- `app/bot`: Telegram command handlers and response formatting.
- `app/scrapers`: Playwright-backed Carousell scraper with JavaScript rendering, pagination, retries, context isolation, rotating user agents, and random delays.
- `app/models`: Typed dataclasses for listings and pricing summaries.
- `app/utils`: Reference matching, price parsing, cost-price CSV loading, currency conversion, outlier filtering, logging, and rate limiting.
- `app/db`: SQLite schema and repository-style persistence helpers.
- `data`: Runtime SQLite database location.
- `scripts`: Operational helpers such as database initialization.

The bot flow is:

1. User sends `/price 126610LN`.
2. Handler checks per-user rate limits and cache freshness.
3. Scraper opens isolated Playwright browser contexts, searches Carousell, scrolls rendered results, extracts JSON-backed listing data when available, then falls back to DOM cards.
4. Matching logic normalizes watch references and rejects unrelated partials such as `16610` or `126613`.
5. Listings are deduplicated, sorted by price, stored in SQLite, summarized, and returned to Telegram.

## Folder Structure

```text
.
├── app
│   ├── bot
│   │   ├── handlers.py
│   │   └── messages.py
│   ├── db
│   │   ├── database.py
│   │   └── schema.sql
│   ├── models
│   │   └── listing.py
│   ├── scrapers
│   │   └── carousell.py
│   ├── utils
│   │   ├── currency.py
│   │   ├── logging.py
│   │   ├── matching.py
│   │   ├── pricing.py
│   │   └── rate_limit.py
│   ├── config.py
│   └── main.py
├── data
├── scripts
│   └── init_db.py
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## Commands

- `/start`: Shows command examples.
- `/help`: Shows usage details.
- `/price <reference>`: Searches Carousell and returns pricing data.
- `/compare <reference>`: Runs the same pricing workflow and records the search for trend history.

## Setup

Requirements:

- Python 3.12+
- Telegram bot token from BotFather
- Playwright Chromium runtime

Install locally:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
python scripts/init_db.py
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
Copy-Item .env.example .env
python scripts/init_db.py
```

Edit `.env` and set:

```env
TELEGRAM_BOT_TOKEN=...
COST_PRICE_CSV=data/cost_prices.csv
```

The cost CSV should contain `Reference`, `Cost Price`, and `Currency` columns. Headers are stripped when loaded, so `Reference ` with a trailing space is accepted.

Run:

```bash
python -m app
```

## Deployment

Docker:

```bash
cp .env.example .env
docker compose up -d --build
```

Recommended production settings:

- Keep `PLAYWRIGHT_HEADLESS=true`.
- Use `PROXY_URL` if Carousell blocks your server region or IP.
- Persist `./data` as a Docker volume.
- Rotate logs through your host or container platform.
- Keep `CACHE_TTL_SECONDS` at 15-60 minutes to reduce scrape volume.
- Use `MAX_RESULTS=50` or `MAX_RESULTS=100` to control how many matching listings are sampled.
- Use `PARALLEL_PAGES=2` or `PARALLEL_PAGES=3` to speed up scraping without opening too many browser contexts.

## Notes

Carousell markup can change. The scraper first reads structured JSON objects embedded in the rendered page and only then uses DOM-card parsing. If Carousell changes both, update `app/scrapers/carousell.py` selectors and candidate extraction keys.

Currency conversion uses static rates from `.env`. For trading or accounting use cases, replace `USD_RATES` with a live FX provider before relying on USD values.
