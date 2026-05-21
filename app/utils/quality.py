from __future__ import annotations

import re

from app.models import Listing
from app.utils.matching import normalize_reference


BRANDS = {
    "rolex",
    "patek",
    "philippe",
    "audemars",
    "omega",
    "cartier",
    "tudor",
    "iwc",
    "panerai",
    "tag",
    "heuer",
    "breitling",
    "vacheron",
    "jaeger",
}


def confidence_score(
    reference: str,
    title: str,
    seller_username: str | None = None,
    description: str | None = None,
) -> float:
    normalized_ref = normalize_reference(reference)
    normalized_title = normalize_reference(title)

    exact_ref = 1.0 if normalized_ref and normalized_ref in normalized_title else 0.0
    title_quality = _title_quality(title)
    seller_reputation = _seller_reputation(seller_username)
    description_quality = _description_quality(description)

    score = (
        exact_ref * 0.4
        + title_quality * 0.2
        + seller_reputation * 0.2
        + description_quality * 0.2
    )
    return round(max(0.0, min(score, 1.0)), 3)


def weighted_average_price(listings: list[Listing]) -> float | None:
    weighted = [(item.price, max(item.confidence, 0.05)) for item in listings]
    total_weight = sum(weight for _, weight in weighted)
    if total_weight <= 0:
        return None
    return round(sum(price * weight for price, weight in weighted) / total_weight, 2)


def _title_quality(title: str) -> float:
    words = re.findall(r"[A-Za-z0-9]+", title)
    if len(words) < 3:
        return 0.25
    if len(words) < 6:
        return 0.65
    return 1.0


def _seller_reputation(seller_username: str | None) -> float:
    if not seller_username:
        return 0.35
    if re.search(r"(watch|time|luxury|chrono|dealer)", seller_username, re.IGNORECASE):
        return 1.0
    return 0.7


def _description_quality(description: str | None) -> float:
    if not description:
        return 0.35
    if len(description) < 40:
        return 0.6
    return 1.0
