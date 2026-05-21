# Carousell Price Scraper Handover

Last updated: 2026-05-21

## Current Objective

Improve the Carousell watch price scraper so searches return enough listings quickly and reliably. The immediate target is that each reference number should find at least 30 usable listings where Carousell has enough marketplace supply.

The main issue found today was not the listing filter. Carousell no longer exposes useful `page=` pagination for search results. It renders an initial batch, then loads more listings through a bottom button:

```html
<button class="D_ot D_oO D_oG D_oA D_oS D_Pw" type="button">Show more results</button>
```

The scraper must scroll, click this button, wait for new listings/network responses, and parse the updated DOM/API payloads.

## Project Location

```powershell
C:\Users\watch\OneDrive\Desktop\Carousell Price SCraper
```

Use PowerShell.

## Important Files

- `app/scrapers/carousell.py`
  - Main Carousell scraper.
  - Builds search jobs.
  - Scrolls/clicks `Show more results`.
  - Parses embedded JSON, network API payloads, and DOM listing anchors.
  - Applies quality/reference filtering.

- `app/scrapers/browser.py`
  - Starts Playwright persistent Chromium context.
  - Important fix: uses a normal Chrome user agent so Carousell hydrates its React app.

- `app/config.py`
  - Runtime defaults such as `MAX_RESULTS`, `SCROLL_ROUNDS`, `MODERN_MAX_PAGES`, `MIN_RESULTS_PER_REFERENCE`.

- `.env.example`
  - Mirrors important runtime defaults.

- `scripts/smoke_search.py`
  - Fast live smoke test for one reference.

- `scripts/batch_scan_cost_refs.py`
  - Scans all references from `data/cost_prices.csv`.

- `tests/test_carousell_filters.py`
  - Tests loose vs strict reference filtering.

## Key Fixes Already Made

### 1. Loosened strict reference filtering

In `CarousellScraper.listing_quality_issue`, conflicting references are rejected only when strict matching is enabled:

```python
if self.settings.strict_reference_matching and self._has_conflicting_watch_reference(reference, haystack):
    return "conflicting_reference"
```

This lets the scraper keep useful same-family watch listings, for example Submariner listings that mention nearby references.

### 2. Removed fake page pagination

Carousell `page=2`, `page=3`, etc. returned duplicate rendered listings. Defaults were changed so modern Carousell search uses one page and relies on `Show more results` instead.

Important default:

```env
MODERN_MAX_PAGES=1
```

### 3. Added fallback broad model searches

The scraper now first runs targeted reference searches. If fewer than `MIN_RESULTS_PER_REFERENCE` results are found, it runs broader model-level fallback queries.

Important default:

```env
MIN_RESULTS_PER_REFERENCE=30
```

### 4. Added show-more click and wait logic

`_scroll()` in `app/scrapers/carousell.py` now:

- Scrolls to the bottom.
- Looks for the exact `Show more results` button.
- Clicks it.
- Waits for unique listing link count to increase.
- Re-checks DOM/API payloads after the click.
- Stops when the click does not load more listings.

Expected good logs look like:

```text
Clicked Carousell show-more-results control links_before=45 links_after=93
Clicked Carousell show-more-results control links_before=93 links_after=141
Clicked Carousell show-more-results control links_before=141 links_after=189
```

Bad logs look like:

```text
Show-more click did not increase listing links within timeout previous_count=47
Clicked Carousell show-more-results control links_before=47 links_after=47
```

### 5. Critical user-agent fix

Root cause of inert button:

Without a normal browser user agent, Carousell served mostly static SSR markup plus analytics/CSS. The `Show more results` button existed in the DOM, but React did not hydrate properly and clicking did not trigger the search API.

Fix in `app/scrapers/browser.py`:

```python
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)
```

This is passed into the Playwright persistent context with:

```python
"user_agent": DEFAULT_USER_AGENT,
```

After this fix, Carousell hydrated normally and click testing showed a real API call:

```text
POST https://www.carousell.sg/ds/search/cf/4.0/search/
```

## Verified Results So Far

### Reference `6694`

Command:

```powershell
$env:MAX_RESULTS='100'
$env:SCROLL_ROUNDS='8'
.\.venv\Scripts\python.exe scripts\smoke_search.py 6694 --limit 10
```

Good result after user-agent and show-more fixes:

```text
count=100 seconds=27.17
```

The scraper loaded far past the old 47-link cap:

```text
links_before=45 links_after=93
links_before=93 links_after=141
links_before=141 links_after=189
links_before=189 links_after=237
Finished max scroll rounds=8 unique_listing_links=342
```

Earlier, before the user-agent fix, the same click stayed stuck at:

```text
links_before=47 links_after=47
```

## Commands To Continue

### Activate environment

```powershell
cd "C:\Users\watch\OneDrive\Desktop\Carousell Price SCraper"
.\.venv\Scripts\Activate.ps1
```

### Run one smoke test

```powershell
$env:MAX_RESULTS='100'
$env:SCROLL_ROUNDS='8'
python scripts\smoke_search.py 6694 --limit 10
```

Success criteria:

- Final `count` should be at least `30`.
- Logs should show `links_after` increasing after show-more clicks.
- If logs say `links_before=47 links_after=47`, hydration or click handling is broken again.

### Run all unit tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

Last known result:

```text
Ran 22 tests
OK
```

### Scan all cost-price references

```powershell
$env:MAX_RESULTS='100'
$env:SCROLL_ROUNDS='8'
python scripts\batch_scan_cost_refs.py --concurrency 3 --output data\batch_scan_all_refs_after_show_more.csv
```

Use this to confirm every reference gets at least 30 listings where possible.

## Current Runtime Defaults To Know

Important environment/config values:

```env
MAX_RESULTS=100
SCROLL_ROUNDS=10
MODERN_MAX_PAGES=1
MIN_RESULTS_PER_REFERENCE=30
STRICT_REFERENCE_MATCHING=false
```

For live debugging, `SCROLL_ROUNDS=8` is enough for `6694` to exceed 100 returned listings. The scraper may discover hundreds of unique listing links, but returned output is capped by `MAX_RESULTS`.

## How To Interpret Logs

Good show-more behavior:

```text
Clicked Carousell show-more-results control links_before=45 links_after=93
```

Button click happened, Carousell loaded a new result batch, and DOM/API payload parsing should have more material.

No-op show-more behavior:

```text
Show-more click did not increase listing links within timeout previous_count=47
Clicked Carousell show-more-results control links_before=47 links_after=47
```

The button was clicked but did not load listings. Check user agent/hydration first.

Parser success:

```text
DOM parser found 94 listing anchors for 6694
DOM parser produced 45 deduped listings for 6694
Parser pipeline results for 6694: {'embedded_json': 0, 'api_payloads': ..., 'dom': ...}
```

Parser failure:

```text
DOM parser found 0 listing anchors
Parser pipeline results ... 0
Saved parser failure snapshot to debug\...
```

Open the saved `debug\*.html` snapshot if needed.

## Network/DOM Findings

Before the user-agent fix:

- The page had the SSR `Show more results` button.
- Clicking did not increase listing anchors.
- No useful search network call fired.
- Page had only a small set of scripts and no proper hydrated app behavior.

After the user-agent fix:

- The page loaded 60+ app scripts.
- React event listeners were present.
- Clicking `Show more results` fired:

```text
POST https://www.carousell.sg/ds/search/cf/4.0/search/
```

- Listing anchors increased immediately after each click.

## Recommended Next Step

Run the all-reference batch scan now that show-more works:

```powershell
cd "C:\Users\watch\OneDrive\Desktop\Carousell Price SCraper"
.\.venv\Scripts\Activate.ps1
$env:MAX_RESULTS='100'
$env:SCROLL_ROUNDS='8'
python scripts\batch_scan_cost_refs.py --concurrency 3 --output data\batch_scan_all_refs_after_show_more.csv
```

Then inspect the CSV for references below 30 listings. Any remaining low counts are likely due to query coverage or actual low supply, not the old pagination cap.

## Do Not Revert

Do not revert these changes unless deliberately testing old behavior:

- Normal Chrome user agent in `app/scrapers/browser.py`.
- `Show more results` click/wait loop in `app/scrapers/carousell.py`.
- `MODERN_MAX_PAGES=1`.
- Loose reference filtering unless `STRICT_REFERENCE_MATCHING=true`.

