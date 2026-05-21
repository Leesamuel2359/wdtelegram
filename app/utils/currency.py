from __future__ import annotations

import re


CURRENCY_SYMBOLS = {
    "S$": "SGD",
    "$": "SGD",
    "SGD": "SGD",
    "RM": "MYR",
    "MYR": "MYR",
    "HK$": "HKD",
    "HKD": "HKD",
    "A$": "AUD",
    "AUD": "AUD",
    "US$": "USD",
    "USD": "USD",
    "\u20ac": "EUR",
    "EUR": "EUR",
    "\u00a3": "GBP",
    "GBP": "GBP",
    "\u00a5": "JPY",
    "JPY": "JPY",
}

CURRENCY_RE = re.compile(
    r"S\$|US\$|HK\$|A\$|SGD|USD|MYR|RM|HKD|AUD|EUR|GBP|JPY|[$\u20ac\u00a3\u00a5]",
    re.IGNORECASE,
)
AMOUNT_PATTERN = r"(?:\d[\d\s,.\u00a0]*\d|\d)"
PRICE_TOKEN_RE = re.compile(rf"(?<!\d){AMOUNT_PATTERN}(?!\d)")
CURRENCY_AMOUNT_RE = re.compile(
    rf"(?P<prefix>S\$|US\$|HK\$|A\$|SGD|USD|MYR|RM|HKD|AUD|EUR|GBP|JPY|[$\u20ac\u00a3\u00a5])\s*"
    rf"(?P<prefix_amount>{AMOUNT_PATTERN})(?!\d)"
    rf"|(?<!\d)(?P<suffix_amount>{AMOUNT_PATTERN})\s*"
    rf"(?P<suffix>S\$|US\$|HK\$|A\$|SGD|USD|MYR|RM|HKD|AUD|EUR|GBP|JPY|[$\u20ac\u00a3\u00a5])",
    re.IGNORECASE,
)


def parse_price(price_text: str | int | float | None) -> float | None:
    if price_text is None:
        return None
    if isinstance(price_text, (int, float)):
        return float(price_text)

    text = " ".join(str(price_text).replace("\u00a0", " ").split())
    currency_price = _parse_currency_adjacent_amount(text)
    if currency_price is not None:
        return currency_price

    text = CURRENCY_RE.sub(" ", text)
    match = PRICE_TOKEN_RE.search(text)
    if not match:
        return None

    normalized = _normalize_number_token(match.group(0))
    if normalized is None:
        return None

    try:
        return float(normalized)
    except ValueError:
        return None


def _parse_currency_adjacent_amount(text: str) -> float | None:
    for match in CURRENCY_AMOUNT_RE.finditer(text):
        token = match.group("prefix_amount") or match.group("suffix_amount")
        normalized = _normalize_number_token(token)
        if normalized is None:
            continue
        try:
            return float(normalized)
        except ValueError:
            continue
    return None


def parse_price_with_currency(raw: str | int | float | None, default_currency: str = "SGD") -> tuple[float | None, str]:
    if raw is None:
        return None, default_currency
    if isinstance(raw, (int, float)):
        return float(raw), default_currency

    text = str(raw).strip()
    currency = default_currency
    currency_match = CURRENCY_RE.search(text)
    if currency_match:
        token = currency_match.group(0)
        currency = CURRENCY_SYMBOLS.get(token.upper(), CURRENCY_SYMBOLS.get(token, default_currency))
    return parse_price(text), currency


def parse_market_price(
    price_text: str | int | float | None,
    default_currency: str = "SGD",
    min_price: float = 1000.0,
    require_price_signal: bool = False,
) -> tuple[float | None, str]:
    if price_text is None:
        return None, default_currency
    if isinstance(price_text, (int, float)):
        value = float(price_text)
        if 1900 <= value <= 2099:
            return None, default_currency
        if require_price_signal:
            return None, default_currency
        return (value, default_currency) if value >= min_price else (None, default_currency)

    text = " ".join(str(price_text).replace("\u00a0", " ").split())
    currency = _detect_currency(text, default_currency)

    currency_amount = _parse_currency_adjacent_amount(text)
    if currency_amount is not None and currency_amount >= min_price:
        return currency_amount, currency

    for token in _price_tokens(text):
        value = _parse_token(token)
        if value is None:
            continue
        if require_price_signal and not _has_price_signal(token):
            continue
        if value < min_price:
            continue
        if _looks_like_year(value, token):
            continue
        if _looks_like_reference_fragment(token):
            continue
        return value, currency

    return None, currency


def _detect_currency(text: str, default_currency: str) -> str:
    currency_match = CURRENCY_RE.search(text)
    if not currency_match:
        return default_currency
    token = currency_match.group(0)
    return CURRENCY_SYMBOLS.get(token.upper(), CURRENCY_SYMBOLS.get(token, default_currency))


def _normalize_number_token(token: str) -> str | None:
    compact = re.sub(r"[\s\u00a0]", "", token)
    if not compact or not re.search(r"\d", compact):
        return None

    separators = [index for index, char in enumerate(compact) if char in ",."]
    if not separators:
        return compact if compact.isdigit() else None

    decimal_index = _decimal_separator_index(compact, separators)
    chars: list[str] = []
    for index, char in enumerate(compact):
        if char.isdigit():
            chars.append(char)
        elif index == decimal_index:
            chars.append(".")
        elif char in ",.":
            continue
        else:
            return None

    normalized = "".join(chars)
    return normalized if re.fullmatch(r"\d+(?:\.\d+)?", normalized) else None


def _price_tokens(text: str) -> list[str]:
    text_without_currency = CURRENCY_RE.sub(" ", text)
    return [match.group(0) for match in PRICE_TOKEN_RE.finditer(text_without_currency)]


def _parse_token(token: str) -> float | None:
    normalized = _normalize_number_token(token)
    if normalized is None:
        return None
    try:
        return float(normalized)
    except ValueError:
        return None


def _looks_like_year(value: float, token: str) -> bool:
    compact = re.sub(r"\D", "", token)
    return compact == str(int(value)) and 1900 <= value <= 2099


def _looks_like_reference_fragment(token: str) -> bool:
    compact = re.sub(r"\D", "", token)
    return len(compact) >= 5 and "," not in token and "." not in token and " " not in token


def _has_price_signal(token: str) -> bool:
    return "," in token or "." in token or " " in token or "\u00a0" in token


def _decimal_separator_index(compact: str, separators: list[int]) -> int | None:
    last = separators[-1]
    digits_after_last = len(compact) - last - 1

    if "," in compact and "." in compact:
        return last if 1 <= digits_after_last <= 2 else None

    if len(separators) > 1:
        return last if 1 <= digits_after_last <= 2 and digits_after_last != 3 else None

    if 1 <= digits_after_last <= 2:
        return last
    return None


def to_usd(amount: float, currency: str, usd_rates: dict[str, float]) -> float:
    return round(amount * usd_rates.get(currency.upper(), 1.0), 2)


def format_money(amount: float | None, currency: str) -> str:
    if amount is None:
        return "N/A"
    if float(amount).is_integer():
        return f"{currency} {amount:,.0f}"
    return f"{currency} {amount:,.2f}"
