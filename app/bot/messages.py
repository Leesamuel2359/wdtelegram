from __future__ import annotations

from app.models import CostPrice, PriceSummary
from app.utils.currency import format_money


def render_summary(summary: PriceSummary, cost_price: CostPrice | None = None, limit: int = 5) -> str:
    lines = [
        f"<b>{summary.reference}</b>",
        "",
    ]
    if cost_price:
        label = "Average Cost Price" if cost_price.sample_size > 1 else "Cost Price"
        lines.append(f"{label}: {format_money(cost_price.cost_price, cost_price.currency)}")
        if cost_price.sample_size > 1:
            lines.append(f"Cost Samples: {cost_price.sample_size}")
        if summary.lowest_price is not None and cost_price.currency == summary.currency:
            spread = summary.lowest_price - cost_price.cost_price
            spread_pct = (spread / cost_price.cost_price) * 100 if cost_price.cost_price else 0.0
            lines.append(f"Lowest Spread: {format_money(spread, summary.currency)} ({spread_pct:+.1f}%)")
        elif summary.lowest_price is not None:
            lines.append("Lowest Spread: unavailable across different currencies")
        lines.append("")

    lines.extend(
        [
            f"Listings Found: {summary.listings_found}",
            f"Lowest Price: {format_money(summary.lowest_price, summary.currency)}",
            f"Average Price: {format_money(summary.average_price, summary.currency)}",
            f"Median Price: {format_money(summary.median_price, summary.currency)}",
        ]
    )
    if not summary.listings:
        lines.extend(["", "No matching listings found."])
        return "\n".join(lines)

    lines.append("")
    lines.append("<b>Top Listings:</b>")
    top_listings = _unique_display_listings(summary.listings, limit)
    for index, listing in enumerate(top_listings, start=1):
        location = listing.seller_location or "Location unavailable"
        seller = f" by {listing.seller_username}" if listing.seller_username else ""
        lines.extend(
            [
                "",
                f"{index}. {format_money(listing.price, listing.currency)}",
                f"   {listing.title}",
                f"   {location}{seller}",
                f"   {listing.url}",
            ]
        )
    return "\n".join(lines)


def _unique_display_listings(listings, limit: int):
    seen_urls: set[str] = set()
    unique = []
    for listing in listings:
        url_key = listing.url.split("?", 1)[0].rstrip("/").lower()
        if url_key in seen_urls:
            continue
        seen_urls.add(url_key)
        unique.append(listing)
        if len(unique) >= limit:
            return unique
    return unique


START_MESSAGE = (
    "Send a watch reference to get Carousell market prices.\n\n"
    "Commands:\n"
    "/price 126610LN\n"
    "/compare 116500LN\n"
    "/help"
)

HELP_MESSAGE = (
    "Use /price followed by a watch reference number.\n\n"
    "Examples:\n"
    "/price 126610LN\n"
    "/price 5711/1A\n\n"
    "/compare returns the same pricing summary and stores the search in history for trend tracking."
)
