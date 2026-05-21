from __future__ import annotations

from statistics import mean, median

from app.models import Listing, PriceSummary
from app.utils.quality import weighted_average_price


def remove_outliers(listings: list[Listing], trim_percent: float = 0.10) -> list[Listing]:
    if len(listings) < 4:
        return listings
    sorted_listings = sorted(listings, key=lambda item: item.price)
    trim_count = int(len(sorted_listings) * trim_percent)
    if trim_count > 0 and len(sorted_listings) - (trim_count * 2) >= 3:
        sorted_listings = sorted_listings[trim_count:-trim_count]

    prices = [item.price for item in sorted_listings]
    q1 = prices[len(prices) // 4]
    q3 = prices[(len(prices) * 3) // 4]
    iqr = q3 - q1
    if iqr <= 0:
        return sorted_listings
    low = max(0, q1 - 1.5 * iqr)
    high = q3 + 1.5 * iqr
    return [item for item in sorted_listings if low <= item.price <= high]


def summarize(
    reference: str,
    listings: list[Listing],
    currency: str = "SGD",
    trim_percent: float = 0.10,
) -> PriceSummary:
    sorted_listings = sorted(listings, key=lambda item: item.price)
    filtered = remove_outliers(sorted_listings, trim_percent)
    prices = [item.price for item in filtered]
    weighted_average = weighted_average_price(filtered)
    return PriceSummary(
        reference=reference.upper(),
        listings_found=len(sorted_listings),
        lowest_price=min(prices) if prices else None,
        average_price=weighted_average or (round(mean(prices), 2) if prices else None),
        median_price=round(median(prices), 2) if prices else None,
        currency=currency,
        listings=sorted_listings,
    )
