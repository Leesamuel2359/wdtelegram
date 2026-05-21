from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    database_path: Path
    cost_price_csv: Path | None
    carousell_base_url: str
    carousell_api_base_urls: list[str]
    use_legacy_search_api: bool
    use_products_search_path: bool
    products_max_pages: int
    modern_max_pages: int
    carousell_country: str
    max_pages: int
    max_results: int
    min_results_per_reference: int
    parallel_pages: int
    max_workers: int
    queue_max_size: int
    cache_ttl_seconds: int
    request_min_delay: float
    request_max_delay: float
    headless: bool
    browser_user_data_dir: Path
    blocked_resource_types: set[str]
    page_timeout_ms: int
    navigation_timeout_ms: int
    scroll_rounds: int
    scroll_pause_seconds: float
    scroll_stable_rounds: int
    strict_reference_matching: bool
    require_watch_terms: bool
    expand_base_references: bool
    loose_search_mode: bool
    proxy_url: str | None
    debug_snapshot_dir: Path
    debug_network: bool
    outlier_trim_percent: float
    default_currency: str
    usd_rates: dict[str, float]
    log_level: str


def _bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _rates(value: str | None) -> dict[str, float]:
    rates = {
        "USD": 1.0,
        "SGD": 0.74,
        "MYR": 0.21,
        "HKD": 0.13,
        "AUD": 0.66,
        "EUR": 1.08,
        "GBP": 1.27,
        "JPY": 0.0064,
    }
    if not value:
        return rates
    for item in value.split(","):
        if not item.strip() or ":" not in item:
            continue
        code, raw_rate = item.split(":", 1)
        rates[code.strip().upper()] = float(raw_rate.strip())
    return rates


def _csv_set(value: str | None, default: set[str]) -> set[str]:
    if not value:
        return default
    return {item.strip().lower() for item in value.split(",") if item.strip()}


@lru_cache
def get_settings() -> Settings:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    return Settings(
        telegram_bot_token=token,
        database_path=Path(os.getenv("DATABASE_PATH", "data/carousell_prices.db")),
        cost_price_csv=Path(os.getenv("COST_PRICE_CSV", "data/cost_prices.csv")) if os.getenv("COST_PRICE_CSV", "data/cost_prices.csv") else None,
        carousell_base_url=os.getenv("CAROUSELL_BASE_URL", "https://www.carousell.sg").rstrip("/"),
        carousell_api_base_urls=[
            url.strip().rstrip("/")
            for url in os.getenv(
                "CAROUSELL_API_BASE_URLS",
                "https://www.carousell.sg,https://sg.carousell.com",
            ).split(",")
            if url.strip()
        ],
        use_legacy_search_api=_bool(os.getenv("USE_LEGACY_SEARCH_API"), False),
        use_products_search_path=_bool(os.getenv("USE_PRODUCTS_SEARCH_PATH"), False),
        products_max_pages=max(1, int(os.getenv("PRODUCTS_MAX_PAGES", "1"))),
        modern_max_pages=max(1, int(os.getenv("MODERN_MAX_PAGES", "1"))),
        carousell_country=os.getenv("CAROUSELL_COUNTRY", "sg").lower(),
        max_pages=int(os.getenv("MAX_PAGES", "4")),
        max_results=max(50, min(int(os.getenv("MAX_RESULTS", "100")), 300)),
        min_results_per_reference=max(1, min(int(os.getenv("MIN_RESULTS_PER_REFERENCE", "30")), 300)),
        parallel_pages=max(1, min(int(os.getenv("PARALLEL_PAGES", "4")), 5)),
        max_workers=max(1, min(int(os.getenv("MAX_WORKERS", "5")), 10)),
        queue_max_size=max(10, int(os.getenv("QUEUE_MAX_SIZE", "100"))),
        cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "1800")),
        request_min_delay=float(os.getenv("REQUEST_MIN_DELAY", "0.2")),
        request_max_delay=float(os.getenv("REQUEST_MAX_DELAY", "0.8")),
        headless=_bool(os.getenv("PLAYWRIGHT_HEADLESS"), True),
        browser_user_data_dir=Path(os.getenv("BROWSER_USER_DATA_DIR", "data/browser-profile")),
        blocked_resource_types=_csv_set(os.getenv("BLOCKED_RESOURCE_TYPES"), {"image", "media", "font"}),
        page_timeout_ms=int(os.getenv("PAGE_TIMEOUT_MS", "20000")),
        navigation_timeout_ms=int(os.getenv("NAVIGATION_TIMEOUT_MS", "45000")),
        scroll_rounds=max(1, int(os.getenv("SCROLL_ROUNDS", "10"))),
        scroll_pause_seconds=float(os.getenv("SCROLL_PAUSE_SECONDS", "0.6")),
        scroll_stable_rounds=max(1, int(os.getenv("SCROLL_STABLE_ROUNDS", "2"))),
        strict_reference_matching=_bool(os.getenv("STRICT_REFERENCE_MATCHING"), False),
        require_watch_terms=_bool(os.getenv("REQUIRE_WATCH_TERMS"), True),
        expand_base_references=_bool(os.getenv("EXPAND_BASE_REFERENCES"), True),
        loose_search_mode=_bool(os.getenv("LOOSE_SEARCH_MODE"), True),
        proxy_url=os.getenv("PROXY_URL") or None,
        debug_snapshot_dir=Path(os.getenv("DEBUG_SNAPSHOT_DIR", "debug")),
        debug_network=_bool(os.getenv("DEBUG_NETWORK"), False),
        outlier_trim_percent=max(0.0, min(float(os.getenv("OUTLIER_TRIM_PERCENT", "0.10")), 0.4)),
        default_currency=os.getenv("DEFAULT_CURRENCY", "SGD").upper(),
        usd_rates=_rates(os.getenv("USD_RATES")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
