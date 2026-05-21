from __future__ import annotations

import re


REFERENCE_RE = re.compile(r"\b(?=[A-Z0-9/-]*\d)[A-Z0-9]{4,8}(?:/[A-Z0-9]{1,3})?[A-Z0-9-]{0,4}\b", re.IGNORECASE)


def normalize_reference(reference: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", reference.upper())


def relaxed_reference_pattern(reference: str) -> re.Pattern[str]:
    chars = [re.escape(char) for char in normalize_reference(reference)]
    return re.compile(r"(?<![A-Z0-9])" + r"[\s/-]*".join(chars) + r"(?![A-Z0-9])", re.IGNORECASE)


def extract_references(text: str) -> set[str]:
    refs: set[str] = set()
    for match in REFERENCE_RE.finditer(text.upper()):
        normalized = normalize_reference(match.group(0))
        if len(normalized) >= 4 and any(char.isdigit() for char in normalized):
            refs.add(normalized)
    return refs


def is_reference_match(input_reference: str, title: str, description: str = "") -> bool:
    wanted = normalize_reference(input_reference)
    text = f"{title} {description}".upper()
    if relaxed_reference_pattern(input_reference).search(text):
        return True

    extracted = extract_references(text)
    if wanted in extracted:
        return True

    if len(wanted) >= 6:
        return any(ref.startswith(wanted) or wanted.startswith(ref) for ref in extracted if len(ref) >= 6)
    return False

