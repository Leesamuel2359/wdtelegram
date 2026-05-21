from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote_plus, urljoin

from bs4 import BeautifulSoup
from playwright.async_api import Page, Response, TimeoutError as PlaywrightTimeoutError

from app.config import Settings
from app.models import Listing
from app.scrapers.browser import PlaywrightBrowserManager
from app.utils.currency import parse_market_price, to_usd
from app.utils.matching import extract_references, is_reference_match, normalize_reference
from app.utils.quality import confidence_score
from app.utils.rate_limit import random_delay
from app.utils.reference_catalog import model_keywords, profile_for_reference


logger = logging.getLogger(__name__)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
]

WATCH_TERMS = re.compile(
    r"\b("
    r"watch|watches|rolex|oyster|oysterdate|datejust|submariner|daytona|gmt|explorer|"
    r"patek|philippe|nautilus|aquanaut|omega|speedmaster|seamaster|audemars|ap|royal oak|"
    r"cartier|santos|tank|tudor|iwc|panerai|breitling|tag heuer|vacheron|jaeger|"
    r"hublot|zenith|blancpain|breguet|chopard|piaget|longines|seiko|grand seiko|citizen|"
    r"oris|nomos|bell ross|bell & ross|richard mille|rm|franck muller|girard|perregaux|"
    r"glashutte|ulysse|nardin|parmigiani|harry winston|montblanc|hermes|bulgari|bvlgari|"
    r"dial|bezel|bracelet|case|full set|box papers|box and papers|fullset|watch only|"
    r"automatic|chronograph|manual wind|quartz|movement|calibre|caliber|warranty card|"
    r"mm|steel|gold|rose gold|white gold|yellow gold|platinum|ceramic|rubber strap|"
    r"leather strap|deployant|clasp|links|extra links|serviced|polished|unpolished"
    r")\b",
    re.IGNORECASE,
)
NON_WATCH_TERMS = re.compile(
    r"\b("
    r"spinning reel|reel|fishing|rod|shimano|daiwa|saltiga|stella sw|lure|bait|tackle|"
    r"bicycle|bike|shoe|sneaker|phone|camera|pokemon|pok[eé]mon|tcg|slabs?|sealed product|"
    r"psa|cgc|bgs|booster box|elite trainer box|trading card|buyback|buy back|wtb|"
    r"want to buy|buying back|buying all|buy all|we buy|cash buyer|looking to buy|looking for"
    r")\b",
    re.IGNORECASE,
)
PAGE_CONTEXT_TERMS = re.compile(
    r"\b(search results for|save this search|filters sort|more filters|advertisement|visit site)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ScrapePayload:
    html: str
    html_snapshots: list[str]
    api_payloads: list[Any]


@dataclass(frozen=True)
class SearchJob:
    query: str
    aliases: tuple[str, ...]
    allow_search_context_fallback: bool
    url_variant: str = "modern"
    model_keywords: tuple[str, ...] = ()


class CarousellScraper:
    def __init__(self, settings: Settings, browser_manager: PlaywrightBrowserManager | None = None) -> None:
        self.settings = settings
        self._browser_manager = browser_manager
        self._owns_browser_manager = browser_manager is None

    async def __aenter__(self) -> "CarousellScraper":
        if not self._browser_manager:
            self._browser_manager = PlaywrightBrowserManager(self.settings)
        await self._browser_manager.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._owns_browser_manager and self._browser_manager:
            await self._browser_manager.stop()

    async def search(self, reference: str) -> list[Listing]:
        if not self._browser_manager:
            raise RuntimeError("Scraper requires a started PlaywrightBrowserManager")

        semaphore = asyncio.Semaphore(self.settings.parallel_pages)
        search_jobs = self._search_jobs(reference)
        seen: set[str] = set()
        results: list[Listing] = []
        await self._run_search_jobs(reference, search_jobs, semaphore, seen, results)

        target = getattr(self.settings, "min_results_per_reference", 30)
        if len(results) < target:
            fallback_jobs = self._fallback_search_jobs(reference, search_jobs)
            if fallback_jobs:
                logger.info(
                    "Search for %s found %s listings; running broad fallback jobs: %s",
                    reference,
                    len(results),
                    [f"{job.url_variant}:{job.query}" for job in fallback_jobs],
                )
                await self._run_search_jobs(reference, fallback_jobs, semaphore, seen, results)

        if len(results) < target:
            logger.info(
                "Search for %s returned %s accepted listings below target=%s",
                reference,
                len(results),
                target,
            )
        return sorted(results, key=lambda listing: listing.price)

    async def _run_search_jobs(
        self,
        reference: str,
        search_jobs: list[SearchJob],
        semaphore: asyncio.Semaphore,
        seen: set[str],
        results: list[Listing],
    ) -> None:
        tasks = [
            self._search_page(reference, search_job, page_number, semaphore)
            for search_job in search_jobs
            for page_number in range(1, self._max_pages_for_job(search_job) + 1)
        ]
        page_results = await asyncio.gather(*tasks, return_exceptions=True)

        for task_number, page_result in enumerate(page_results, start=1):
            if isinstance(page_result, Exception):
                logger.warning("Carousell scrape task %s failed", task_number, exc_info=page_result)
                continue
            for item in page_result:
                if item.fingerprint in seen:
                    continue
                seen.add(item.fingerprint)
                results.append(item)
                if len(results) >= self.settings.max_results:
                    return

    async def _search_page(
        self,
        reference: str,
        search_job: SearchJob,
        page_number: int,
        semaphore: asyncio.Semaphore,
    ) -> list[Listing]:
        async with semaphore:
            await random_delay(self.settings.request_min_delay, self.settings.request_max_delay)
            assert self._browser_manager is not None
            page = await self._browser_manager.new_page()
            try:
                if self.settings.use_legacy_search_api:
                    api_listings = await self._fetch_legacy_search_api(page, reference, search_job, page_number)
                    if api_listings:
                        return api_listings
                payload = await self._fetch_search_page(page, reference, search_job, page_number)
                listings = self._parse_listings(payload, reference, search_job)
                if not listings:
                    await self._save_debug_snapshot(search_job.query, page_number, payload.html)
                return listings
            finally:
                await page.close()

    async def _fetch_legacy_search_api(
        self,
        page: Page,
        reference: str,
        search_job: SearchJob,
        page_number: int,
    ) -> list[Listing]:
        offset = (page_number - 1) * 20
        for api_base_url in self.settings.carousell_api_base_urls:
            api_url = (
                f"{api_base_url}/api-service/search/search/3.3/products/"
                f"?count=20&start={offset}&query={quote_plus(search_job.query)}"
            )
            try:
                response = await page.request.get(
                    api_url,
                    headers={
                        "accept": "application/json",
                        "referer": self._search_url_for_job(search_job, page_number),
                        "user-agent": random.choice(USER_AGENTS),
                    },
                    timeout=self.settings.page_timeout_ms,
                )
                if not response.ok:
                    logger.info("Legacy search API returned status=%s url=%s", response.status, api_url)
                    continue
                payload = await response.json()
            except Exception:
                logger.debug("Legacy search API failed for %s page=%s host=%s", search_job.query, page_number, api_base_url, exc_info=True)
                continue

            listings = self._parse_api_payloads([payload], reference, search_job)
            logger.info(
                "Legacy search API host=%s returned %s listings query=%s page=%s",
                api_base_url,
                len(listings),
                search_job.query,
                page_number,
            )
            if listings:
                return listings
        return []

    async def _fetch_search_page(
        self,
        page: Page,
        reference: str,
        search_job: SearchJob,
        page_number: int,
    ) -> ScrapePayload:
        url = self._search_url_for_job(search_job, page_number)
        api_payloads: list[Any] = []
        page.on("response", lambda response: asyncio.create_task(self._capture_api_response(response, api_payloads)))
        logger.info("Fetching Carousell search page: %s", url)
        for attempt in range(3):
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=self.settings.navigation_timeout_ms)
                await self._wait_for_search_results(page)
                await self._select_all_results_tab(page)
                html_snapshots = [await page.content()]
                initial_payload = ScrapePayload(
                    html=html_snapshots[0],
                    html_snapshots=html_snapshots,
                    api_payloads=api_payloads,
                )
                structured_count = self._structured_listing_count(initial_payload, reference, search_job)
                if structured_count >= min(20, self.settings.max_results):
                    logger.info(
                        "Skipping scroll for %s page=%s because structured parsers found %s listings",
                        search_job.query,
                        page_number,
                        structured_count,
                    )
                    return initial_payload
                html_snapshots.extend(await self._scroll(page))
                final_html = await page.content()
                if not html_snapshots or html_snapshots[-1] != final_html:
                    html_snapshots.append(final_html)
                return ScrapePayload(html=final_html, html_snapshots=html_snapshots, api_payloads=api_payloads)
            except Exception:
                if attempt == 2:
                    raise
                await asyncio.sleep(2**attempt)
        html = await page.content()
        return ScrapePayload(html=html, html_snapshots=[html], api_payloads=api_payloads)

    def _structured_listing_count(self, payload: ScrapePayload, reference: str, search_job: SearchJob) -> int:
        listings: list[Listing] = []
        for html in payload.html_snapshots or [payload.html]:
            soup = BeautifulSoup(html, "html.parser")
            listings.extend(self._parse_json_state(soup, reference, search_job))
        listings.extend(self._parse_api_payloads(payload.api_payloads, reference, search_job))
        return len(self._dedupe(listings))

    async def _capture_api_response(self, response: Response, api_payloads: list[Any]) -> None:
        resource_type = response.request.resource_type
        url = response.url
        looks_relevant = any(token in url.lower() for token in ("search", "listing", "product", "graphql", "api"))
        if self.settings.debug_network and looks_relevant:
            logger.info("Network response type=%s status=%s url=%s", resource_type, response.status, url)

        if resource_type not in {"xhr", "fetch", "document"}:
            return
        content_type = response.headers.get("content-type", "")
        if "json" not in content_type.lower() and not looks_relevant:
            return
        try:
            payload = await response.json()
        except Exception:
            if self.settings.debug_network and looks_relevant:
                try:
                    body = await response.text()
                    logger.info("Non-JSON relevant response sample url=%s body=%s", url, body[:500])
                except Exception:
                    pass
            return
        if looks_relevant:
            api_payloads.append(payload)

    async def _wait_for_search_results(self, page: Page) -> None:
        try:
            await page.wait_for_selector('a[href*="/p/"], a[href*="/listing/"]', timeout=12000)
            return
        except PlaywrightTimeoutError:
            pass

        try:
            await page.get_by_text(re.compile(r"S\$|SGD|RM|HK\$|USD", re.IGNORECASE)).first.wait_for(timeout=5000)
            return
        except PlaywrightTimeoutError:
            logger.warning("Timed out waiting for listing content; continuing with current page content")

    async def _select_all_results_tab(self, page: Page) -> None:
        try:
            all_tab = page.get_by_role("tab", name=re.compile(r"^All$", re.IGNORECASE)).first
            if await all_tab.count():
                selected = await all_tab.get_attribute("aria-selected")
                if selected != "true":
                    await all_tab.click(timeout=5000)
                    await page.wait_for_timeout(1500)
                return
        except Exception:
            logger.debug("Could not select All tab via tab role", exc_info=True)

        try:
            await page.get_by_text(re.compile(r"^All$", re.IGNORECASE)).first.click(timeout=3000)
            await page.wait_for_timeout(1500)
        except Exception:
            logger.debug("All tab not clickable or not present; continuing with current page", exc_info=True)

    async def _scroll(self, page: Page) -> list[str]:
        snapshots: list[str] = []
        previous_count = -1
        last_snapshot_count = -1
        stable_rounds = 0
        for round_number in range(1, self.settings.scroll_rounds + 1):
            current_count = await self._unique_listing_href_count(page)
            await self._trigger_lazy_load(page)
            await page.wait_for_timeout(int(self.settings.scroll_pause_seconds * 1000))
            show_more_result = await self._click_show_more(page)
            if show_more_result is False:
                logger.info("Stopping scroll because show-more-results click did not load more listings")
                return snapshots
            await page.wait_for_timeout(int(self.settings.scroll_pause_seconds * 1000))
            updated_count = await self._unique_listing_href_count(page)
            if updated_count <= previous_count:
                stable_rounds += 1
            else:
                stable_rounds = 0
                previous_count = updated_count

            if updated_count != last_snapshot_count:
                snapshots.append(await page.content())
                last_snapshot_count = updated_count

            if stable_rounds >= self.settings.scroll_stable_rounds and show_more_result is not True:
                logger.info("Stopping scroll after %s rounds with %s unique listing links", round_number, updated_count)
                return snapshots

        final_count = await self._unique_listing_href_count(page)
        logger.info("Finished max scroll rounds=%s unique_listing_links=%s", self.settings.scroll_rounds, final_count)
        return snapshots

    async def _click_show_more(self, page: Page) -> bool | None:
        exact_buttons = [
            page.locator("button[type='button']").filter(has_text=re.compile(r"^\s*Show\s+more\s+results\s*$", re.IGNORECASE)).last,
            page.get_by_role("button", name=re.compile(r"^\s*show\s+more\s+results\s*$", re.IGNORECASE)).last,
        ]
        for exact_button in exact_buttons:
            try:
                if not await exact_button.count():
                    continue
                before = await self._unique_listing_href_count(page)
                await exact_button.scroll_into_view_if_needed(timeout=3000)
                disabled = await exact_button.get_attribute("disabled")
                aria_disabled = await exact_button.get_attribute("aria-disabled")
                if disabled is not None or aria_disabled == "true":
                    logger.info("Show-more-results button is disabled links=%s", before)
                    return False
                await exact_button.click(timeout=5000)
                await self._wait_for_listing_count_increase(page, before)
                after = await self._unique_listing_href_count(page)
                logger.info("Clicked Carousell show-more-results control links_before=%s links_after=%s", before, after)
                return after > before
            except Exception:
                logger.debug("Show-more-results button was not clickable", exc_info=True)

        try:
            clicked = await page.evaluate(
                """() => {
                    const exactPattern = /^\\s*show\\s+more\\s+results\\s*$/i;
                    const fallbackPattern = /show\\s*more\\s*results|load\\s*more\\s*results/i;
                    const elements = Array.from(document.querySelectorAll('button, [role="button"], a'));
                    const candidates = elements
                        .map((element) => ({ element, rect: element.getBoundingClientRect() }))
                        .filter(({ element, rect }) => {
                            const text = (element.innerText || element.textContent || '').trim();
                            if (!exactPattern.test(text) && !fallbackPattern.test(text)) return false;
                            if (rect.width <= 0 || rect.height <= 0) return false;
                            if (rect.bottom < 0 || rect.top > window.innerHeight) return false;
                            const style = window.getComputedStyle(element);
                            if (style.visibility === 'hidden' || style.display === 'none') return false;
                            return true;
                        })
                        .sort((a, b) => b.rect.top - a.rect.top);
                    const target = candidates[0]?.element;
                    if (!target) return false;
                    target.scrollIntoView({ block: 'center' });
                    target.click();
                    return true;
                }"""
            )
            if clicked:
                logger.info("Clicked Carousell show-more control")
                return False
        except Exception:
            logger.debug("Show-more control was not clickable", exc_info=True)
        return None

    async def _wait_for_listing_count_increase(self, page: Page, previous_count: int) -> None:
        try:
            await page.wait_for_function(
                """previousCount => {
                    const links = Array.from(document.querySelectorAll('a[href*="/p/"], a[href*="/listing/"]'))
                        .map(element => element.href || element.getAttribute('href') || '')
                        .map(href => href.split('?')[0].replace(/\\/$/, ''))
                        .filter(Boolean);
                    return new Set(links).size > previousCount;
                }""",
                arg=previous_count,
                timeout=max(5000, int(self.settings.scroll_pause_seconds * 5000)),
            )
        except PlaywrightTimeoutError:
            logger.info("Show-more click did not increase listing links within timeout previous_count=%s", previous_count)

    async def _unique_listing_href_count(self, page: Page) -> int:
        hrefs = await page.locator('a[href*="/p/"], a[href*="/listing/"]').evaluate_all(
            """elements => Array.from(new Set(
                elements
                    .map(element => element.href || element.getAttribute('href') || '')
                    .map(href => href.split('?')[0].replace(/\\/$/, ''))
                    .filter(Boolean)
            )).length"""
        )
        return int(hrefs)

    async def _trigger_lazy_load(self, page: Page) -> None:
        anchors = page.locator('a[href*="/p/"], a[href*="/listing/"]')
        count = await anchors.count()
        if count:
            try:
                await anchors.nth(count - 1).scroll_into_view_if_needed(timeout=3000)
            except Exception:
                logger.debug("Could not scroll last listing into view", exc_info=True)

        await page.evaluate(
            """() => {
                window.scrollBy(0, Math.max(window.innerHeight * 2, 1800));
                window.scrollTo(0, document.body.scrollHeight);
                const scrollables = Array.from(document.querySelectorAll('*')).filter(el => {
                    const style = window.getComputedStyle(el);
                    return /(auto|scroll)/.test(style.overflowY) && el.scrollHeight > el.clientHeight + 100;
                });
                for (const el of scrollables.slice(0, 5)) {
                    el.scrollTop = el.scrollHeight;
                }
            }"""
        )
        await page.keyboard.press("End")

    def _search_url(self, reference: str, page_number: int) -> str:
        query = quote_plus(reference)
        params = "addRecent=true&canChangeKeyword=true&includeSuggestions=true&t-search_query_source=direct_search"
        if page_number <= 1:
            return f"{self.settings.carousell_base_url}/search/{query}?{params}"
        return f"{self.settings.carousell_base_url}/search/{query}?{params}&page={page_number}"

    def _search_url_for_job(self, search_job: SearchJob, page_number: int) -> str:
        query = quote_plus(search_job.query)
        if search_job.url_variant == "products":
            page_part = f"&page={page_number}" if page_number > 1 else ""
            return f"{self.settings.carousell_base_url}/search/products/?query={query}{page_part}"
        return self._search_url(search_job.query, page_number)

    def _search_jobs(self, reference: str) -> list[SearchJob]:
        normalized = normalize_reference(reference)
        profile = profile_for_reference(normalized)
        keywords = model_keywords(normalized)
        jobs = [
            SearchJob(
                query=reference,
                aliases=(normalized,),
                allow_search_context_fallback=not self.settings.strict_reference_matching,
                model_keywords=keywords,
            )
        ]
        base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", normalized)
        if self.settings.expand_base_references and base_match:
            base = base_match.group(1)
            jobs.append(
                SearchJob(
                    query=base,
                    aliases=(normalized, base),
                    allow_search_context_fallback=not self.settings.strict_reference_matching,
                    model_keywords=keywords,
                )
            )
        if profile:
            aliases = tuple(dict.fromkeys((normalized, *(job.aliases[-1] for job in jobs))))
            for query in profile.search_queries:
                jobs.append(
                    SearchJob(
                        query=query,
                        aliases=aliases,
                        allow_search_context_fallback=True,
                        model_keywords=keywords,
                    )
                )
        if self.settings.use_products_search_path:
            product_jobs = [
                SearchJob(
                    query=job.query,
                    aliases=job.aliases,
                    allow_search_context_fallback=job.allow_search_context_fallback,
                    url_variant="products",
                    model_keywords=job.model_keywords,
                )
                for job in jobs
            ]
            jobs = jobs + product_jobs
        deduped: list[SearchJob] = []
        seen: set[tuple[str, str]] = set()
        for job in jobs:
            key = (job.url_variant, job.query.lower())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(job)
        jobs = deduped
        logger.info("Search jobs for %s: %s", reference, [f"{job.url_variant}:{job.query}" for job in jobs])
        return jobs

    def _fallback_search_jobs(self, reference: str, existing_jobs: list[SearchJob]) -> list[SearchJob]:
        normalized = normalize_reference(reference)
        profile = profile_for_reference(normalized)
        if not profile:
            return []

        base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", normalized)
        base = base_match.group(1) if base_match else normalized
        aliases = tuple(dict.fromkeys((normalized, base)))
        keywords = model_keywords(normalized)
        broad_queries = [
            f"{profile.brand.lower()} {profile.model.lower()}",
            profile.model.lower(),
            *profile.keywords,
        ]
        jobs = [
            SearchJob(
                query=query,
                aliases=aliases,
                allow_search_context_fallback=True,
                model_keywords=keywords,
            )
            for query in dict.fromkeys(broad_queries)
            if query and query != normalized.lower()
        ]
        if self.settings.use_products_search_path:
            product_jobs = [
                SearchJob(
                    query=job.query,
                    aliases=job.aliases,
                    allow_search_context_fallback=job.allow_search_context_fallback,
                    url_variant="products",
                    model_keywords=job.model_keywords,
                )
                for job in jobs
            ]
            jobs = jobs + product_jobs

        existing = {(job.url_variant, job.query.lower()) for job in existing_jobs}
        deduped: list[SearchJob] = []
        seen: set[tuple[str, str]] = set(existing)
        for job in jobs:
            key = (job.url_variant, job.query.lower())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(job)
        return deduped

    def _max_pages_for_job(self, search_job: SearchJob) -> int:
        if search_job.url_variant == "products":
            return min(self.settings.max_pages, self.settings.products_max_pages)
        return min(self.settings.max_pages, getattr(self.settings, "modern_max_pages", self.settings.max_pages))

    def _parse_listings(self, payload: ScrapePayload, reference: str, search_job: SearchJob) -> list[Listing]:
        parser_counts: dict[str, int] = {}
        embedded: list[Listing] = []
        dom: list[Listing] = []
        snapshots = payload.html_snapshots or [payload.html]
        for html in snapshots:
            soup = BeautifulSoup(html, "html.parser")
            embedded.extend(self._parse_json_state(soup, reference, search_job))
            dom.extend(self._parse_dom_cards(soup, reference, search_job))
        api = self._parse_api_payloads(payload.api_payloads, reference, search_job)
        parser_counts["embedded_json"] = len(embedded)
        parser_counts["api_payloads"] = len(api)
        parser_counts["dom"] = len(dom)
        parser_counts["snapshots"] = len(snapshots)
        listings = self._dedupe([*embedded, *api, *dom])
        logger.info("Parser pipeline results for %s: %s", reference, parser_counts)
        return listings

    def _parse_api_payloads(self, payloads: list[Any], reference: str, search_job: SearchJob) -> list[Listing]:
        listings: list[Listing] = []
        for payload in payloads:
            for candidate in self._walk_json(payload):
                listing = self._listing_from_candidate(candidate, reference, search_job)
                if listing:
                    listings.append(listing)
        return self._dedupe(listings)

    def _parse_json_state(self, soup: BeautifulSoup, reference: str, search_job: SearchJob) -> list[Listing]:
        listings: list[Listing] = []
        for script in soup.find_all("script"):
            text = script.string or script.get_text()
            if not text or ("listing" not in text.lower() and "price" not in text.lower()):
                continue
            for obj in self._json_objects_from_script(text):
                for candidate in self._walk_json(obj):
                    listing = self._listing_from_candidate(candidate, reference, search_job)
                    if listing:
                        listings.append(listing)
        return self._dedupe(listings)

    def _json_objects_from_script(self, text: str) -> Iterable[Any]:
        if text.strip().startswith("{") or text.strip().startswith("["):
            try:
                yield json.loads(text)
                return
            except json.JSONDecodeError:
                pass
        next_data = re.search(r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.DOTALL)
        if next_data:
            try:
                yield json.loads(next_data.group(1))
            except json.JSONDecodeError:
                return

    def _walk_json(self, obj: Any) -> Iterable[dict[str, Any]]:
        if isinstance(obj, dict):
            keys = {key.lower() for key in obj.keys()}
            if {"title", "price"}.issubset(keys) or {"name", "price"}.issubset(keys):
                yield obj
            for value in obj.values():
                yield from self._walk_json(value)
        elif isinstance(obj, list):
            for value in obj:
                yield from self._walk_json(value)

    def _listing_from_candidate(self, data: dict[str, Any], reference: str, search_job: SearchJob) -> Listing | None:
        title = str(data.get("title") or data.get("name") or "").strip()
        description = str(data.get("description") or "")
        exact_match = self._matches_any_alias(search_job.aliases, title, description)
        if not title or (not exact_match and not search_job.allow_search_context_fallback):
            return None
        if not self._is_watch_listing(f"{title} {description}", exact_match):
            return None

        url = self._candidate_url(data)
        if not url:
            return None

        raw_price = self._raw_price_from_candidate(data)
        price, currency = parse_market_price(raw_price, self.settings.default_currency)
        context = " ".join(
            str(value)
            for value in (title, data.get("description"), data.get("posted_date"), data.get("created_at"), url)
            if value
        )
        if price is None or price <= 0 or self._is_year_like_price(price, context):
            return None
        quality_issue = self.listing_quality_issue(reference, title, f"{title} {description}", exact_match, search_job.aliases)
        if quality_issue:
            logger.debug("Rejected structured listing reason=%s title=%s", quality_issue, title)
            return None

        refs = extract_references(title)
        detected_ref = normalize_reference(reference) if normalize_reference(reference) in refs else normalize_reference(reference)
        seller = data.get("seller") or data.get("owner") or data.get("user") or {}
        if not isinstance(seller, dict):
            seller = {}
        seller_username = seller.get("username") or seller.get("display_name") or data.get("seller_username")
        confidence = confidence_score(reference, title, seller_username, description)
        if not exact_match:
            confidence = min(confidence, 0.45)

        return Listing(
            title=title,
            price=price,
            currency=currency,
            price_usd=to_usd(price, currency, self.settings.usd_rates),
            reference=detected_ref,
            url=url,
            seller_username=seller_username,
            seller_location=data.get("location") or data.get("seller_location"),
            posted_date=str(data.get("created_at") or data.get("posted_date") or "") or None,
            scraped_at=datetime.now(timezone.utc),
            confidence=confidence,
        )

    def _candidate_url(self, data: dict[str, Any]) -> str | None:
        for key in ("url", "share_url", "listing_url", "canonical_url"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return urljoin(self.settings.carousell_base_url, value)
        listing_id = data.get("id") or data.get("listing_id")
        slug = data.get("slug")
        if slug:
            return urljoin(self.settings.carousell_base_url, f"/p/{slug}")
        if listing_id:
            return urljoin(self.settings.carousell_base_url, f"/p/{listing_id}")
        return None

    def _raw_price_from_candidate(self, data: dict[str, Any]) -> Any:
        for key in ("price_text", "priceText", "formatted_price", "formattedPrice", "display_price", "displayPrice"):
            value = data.get(key)
            if value:
                return value

        price = data.get("price")
        if isinstance(price, dict):
            for key in ("formatted", "formatted_price", "display", "text", "amount"):
                value = price.get(key)
                if value:
                    return value
        return price

    def _parse_dom_cards(self, soup: BeautifulSoup, reference: str, search_job: SearchJob) -> list[Listing]:
        listings: list[Listing] = []
        anchors = soup.select('a[href*="/p/"], a[href*="/listing/"]')
        logger.info("DOM parser found %s listing anchors for %s", len(anchors), reference)
        rejected_no_card = 0
        rejected_no_title = 0
        rejected_domain = 0
        rejected_price = 0
        rejected_quality: dict[str, int] = {}
        seen_hrefs: set[str] = set()
        for anchor in anchors:
            href = anchor.get("href")
            if not href:
                continue
            href_key = href.split("?", 1)[0].rstrip("/")
            if href_key in seen_hrefs:
                continue
            seen_hrefs.add(href_key)
            card = self._find_listing_card(anchor, search_job)
            if not card:
                rejected_no_card += 1
                continue
            text = " ".join(card.get_text(" ", strip=True).split())
            title = anchor.get("title") or self._best_title(
                text,
                search_job.aliases,
                allow_fallback=search_job.allow_search_context_fallback,
            )
            exact_match = self._matches_any_alias(search_job.aliases, title or "", text)
            if not title or (not exact_match and not search_job.allow_search_context_fallback):
                rejected_no_title += 1
                continue
            if not exact_match and not self._is_relevant_loose_match(reference, text):
                rejected_domain += 1
                continue
            if not self._is_watch_listing(text, exact_match):
                rejected_domain += 1
                continue
            price_text = self._dom_price_text(card) or self._nearby_price_text(anchor)
            price, currency = parse_market_price(
                price_text or text,
                self.settings.default_currency,
                require_price_signal=price_text is None,
            )
            if price is None or self._is_year_like_price(price, text):
                rejected_price += 1
                continue
            quality_issue = self.listing_quality_issue(reference, title, text, exact_match, search_job.aliases)
            if quality_issue:
                rejected_quality[quality_issue] = rejected_quality.get(quality_issue, 0) + 1
                continue
            confidence = confidence_score(reference, title, description=text)
            if not exact_match:
                confidence = min(confidence, 0.45)
            listings.append(
                Listing(
                    title=title,
                    price=price,
                    currency=currency,
                    price_usd=to_usd(price, currency, self.settings.usd_rates),
                    reference=normalize_reference(reference),
                    url=urljoin(self.settings.carousell_base_url, href),
                    seller_location=self._extract_location(text),
                    scraped_at=datetime.now(timezone.utc),
                    confidence=confidence,
                )
            )
        deduped = self._dedupe(listings)
        logger.info(
            "DOM parser produced %s deduped listings for %s rejects=%s",
            len(deduped),
            reference,
            {
                "no_card": rejected_no_card,
                "no_title": rejected_no_title,
                "domain": rejected_domain,
                "price": rejected_price,
                "quality": rejected_quality,
            },
        )
        return deduped

    def _find_listing_card(self, anchor, search_job: SearchJob):
        current = anchor
        first_reference = None
        first_price = None
        for _ in range(8):
            current = current.find_parent(["div", "article"])
            if not current:
                break
            text = " ".join(current.get_text(" ", strip=True).split())
            if not text or len(text) > 900:
                continue
            has_reference = self._matches_any_alias(search_job.aliases, text)
            has_price = self._dom_price_text(current) is not None
            if has_reference and has_price:
                return current
            if has_price and search_job.allow_search_context_fallback and first_price is None:
                first_price = current
            if has_reference and first_reference is None:
                first_reference = current
        return first_reference or first_price

    def _is_watch_listing(self, text: str, exact_match: bool) -> bool:
        if not self.settings.require_watch_terms:
            return True
        if NON_WATCH_TERMS.search(text):
            return False
        if WATCH_TERMS.search(text):
            return True
        if self.settings.loose_search_mode and exact_match:
            return True
        return exact_match and len(normalize_reference(text)) > 0

    def _is_relevant_loose_match(self, reference: str, text: str) -> bool:
        normalized_reference = normalize_reference(reference)
        base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", normalized_reference)
        base = base_match.group(1) if base_match else normalized_reference
        normalized_text = normalize_reference(text)
        if base and base in normalized_text:
            return True
        if normalized_reference and normalized_reference in normalized_text:
            return True
        keywords = model_keywords(normalized_reference)
        if keywords and self._matches_model_keywords(text, keywords):
            return True
        if base == "16613":
            return bool(re.search(r"\b(rolex|submariner|half\s*gold|two[-\s]*tone)\b", text, re.IGNORECASE))
        return WATCH_TERMS.search(text) is not None

    def listing_quality_issue(
        self,
        reference: str,
        title: str,
        text: str,
        exact_match: bool | None = None,
        aliases: tuple[str, ...] | None = None,
    ) -> str | None:
        haystack = " ".join(f"{title} {text}".split())
        if PAGE_CONTEXT_TERMS.search(title) and not WATCH_TERMS.search(title):
            return "page_context_title"
        if NON_WATCH_TERMS.search(haystack):
            return "non_watch_terms"

        aliases = aliases or (normalize_reference(reference),)
        if exact_match is None:
            exact_match = self._matches_any_alias(aliases, title, text)
        if exact_match:
            return None

        keyword_match = self._matches_model_keywords(haystack, aliases and model_keywords(reference) or ())
        if not keyword_match and not self._is_relevant_loose_match(reference, haystack):
            return "missing_reference_or_model_context"
        if self.settings.strict_reference_matching and self._has_conflicting_watch_reference(reference, haystack):
            return "conflicting_reference"
        return None

    def _matches_model_keywords(self, text: str, keywords: tuple[str, ...]) -> bool:
        if not keywords:
            return False
        lowered = text.lower()
        brand_terms = {"rolex", "tudor"}
        has_brand = any(term in lowered for term in brand_terms if term in keywords)
        model_terms = [keyword for keyword in keywords if keyword not in brand_terms and len(keyword) > 2]
        has_model = any(keyword in lowered for keyword in model_terms)
        return has_brand and has_model

    def _has_conflicting_watch_reference(self, reference: str, text: str) -> bool:
        wanted = normalize_reference(reference)
        base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", wanted)
        wanted_base = base_match.group(1) if base_match else wanted
        for found in extract_references(text):
            if found in {wanted, wanted_base}:
                continue
            if found.startswith(wanted) or wanted.startswith(found):
                continue
            if found.isdigit() and 1900 <= int(found) <= 2099:
                continue
            if len(found) >= 5:
                return True
        return False

    def _dom_price_text(self, card) -> str | None:
        candidates: list[str] = []
        for element in card.find_all(["p", "span", "div"], limit=80):
            text = " ".join(element.get_text(" ", strip=True).split())
            if not text:
                continue
            if re.search(r"(?:S\$|SGD|US\$|USD|HK\$|HKD|RM|MYR|\$)\s*\d", text, re.IGNORECASE):
                candidates.append(text)
            elif re.search(r"\d[\d,.\s]*\s*(?:SGD|USD|HKD|MYR)\b", text, re.IGNORECASE):
                candidates.append(text)
        if not candidates:
            return None

        candidates.sort(key=lambda item: (len(item), item.count(" ")))
        return candidates[0]

    def _nearby_price_text(self, anchor) -> str | None:
        current = anchor
        for _ in range(10):
            current = current.find_parent(["div", "article"])
            if not current:
                break
            text = " ".join(current.get_text(" ", strip=True).split())
            if len(text) > 2500:
                break
            price = self._dom_price_text(current)
            if price:
                return price
        return None

    def _best_title(self, text: str, aliases: tuple[str, ...], allow_fallback: bool = False) -> str | None:
        sentences = re.split(r"\s{2,}|(?<=\d)\s(?=[A-Z][a-z])", text)
        for sentence in sentences:
            if self._matches_any_alias(aliases, sentence):
                return sentence[:180]
        if self._matches_any_alias(aliases, text):
            return text[:180]
        if allow_fallback:
            return self._fallback_title(text)
        return None

    def _fallback_title(self, text: str) -> str | None:
        cleaned = re.sub(
            r"\b(?:\d+\s+(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s+ago|new|like new|lightly used|well used|description|see listing details)\b",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned[:180] if cleaned else None

    def _matches_any_alias(self, aliases: tuple[str, ...], title: str, description: str = "") -> bool:
        return any(is_reference_match(alias, title, description) for alias in aliases)

    def _extract_location(self, text: str) -> str | None:
        for location in ("Singapore", "Kuala Lumpur", "Johor Bahru", "Hong Kong", "Melbourne", "Sydney"):
            if location.lower() in text.lower():
                return location
        return None

    def _is_year_like_price(self, price: float, context: str) -> bool:
        if not float(price).is_integer() or not 1900 <= price <= 2099:
            return False
        year = str(int(price))
        if re.search(rf"\b(?:19|20)\d{{2}}\b", context):
            return True
        return year in context

    def _dedupe(self, listings: list[Listing]) -> list[Listing]:
        seen: set[str] = set()
        deduped: list[Listing] = []
        for item in listings:
            key = item.fingerprint
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    async def _save_debug_snapshot(self, reference: str, page_number: int, html: str) -> None:
        try:
            self.settings.debug_snapshot_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            path = self.settings.debug_snapshot_dir / f"{normalize_reference(reference)}_p{page_number}_{timestamp}.html"
            path.write_text(html, encoding="utf-8")
            logger.warning("Saved parser failure snapshot to %s", path)
        except Exception:
            logger.exception("Failed to save parser debug snapshot")
