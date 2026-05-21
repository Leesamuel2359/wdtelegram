from __future__ import annotations

from dataclasses import dataclass
import re

from app.utils.matching import normalize_reference


@dataclass(frozen=True)
class ReferenceProfile:
    reference: str
    brand: str
    model: str
    keywords: tuple[str, ...]

    @property
    def search_queries(self) -> tuple[str, ...]:
        normalized = normalize_reference(self.reference)
        base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", normalized)
        base = base_match.group(1) if base_match else normalized
        model = self.model.lower()
        brand = self.brand.lower()
        queries = [
            f"{base} {model}",
            f"{base} {brand} {model}",
        ]
        if " " in model:
            queries.append(f"{base} {model.replace(' ', '')}")
        return tuple(dict.fromkeys(queries))


def profile_for_reference(reference: str) -> ReferenceProfile | None:
    normalized = normalize_reference(reference)
    exact = _EXACT_PROFILES.get(normalized)
    if exact:
        return exact
    base_match = re.match(r"^(\d{4,6})[A-Z]{1,4}$", normalized)
    if base_match and base_match.group(1) in _EXACT_PROFILES:
        base_profile = _EXACT_PROFILES[base_match.group(1)]
        return ReferenceProfile(
            reference=normalized,
            brand=base_profile.brand,
            model=base_profile.model,
            keywords=base_profile.keywords,
        )

    if normalized.startswith(("691", "692", "791")):
        return _profile(normalized, "Rolex", "Lady Datejust", "lady datejust", "datejust")
    if normalized.startswith(("682", "782")):
        return _profile(normalized, "Rolex", "Datejust", "datejust", "midsize")
    if normalized.startswith(("179", "279")):
        return _profile(normalized, "Rolex", "Lady Datejust", "lady datejust", "datejust")
    if normalized.startswith(("160", "162", "1162", "1263", "278")):
        return _profile(normalized, "Rolex", "Datejust", "datejust")
    if normalized.startswith(("150", "152")):
        return _profile(normalized, "Rolex", "Date", "oyster perpetual date", "date")
    if normalized.startswith(("180", "183")):
        return _profile(normalized, "Rolex", "Day-Date", "day date", "president")
    return None


def model_keywords(reference: str) -> tuple[str, ...]:
    profile = profile_for_reference(reference)
    if not profile:
        return ()
    return tuple(dict.fromkeys((profile.brand.lower(), profile.model.lower(), *profile.keywords)))


def _profile(reference: str, brand: str, model: str, *keywords: str) -> ReferenceProfile:
    base_keywords = tuple(keyword.lower() for keyword in keywords) or (model.lower(),)
    return ReferenceProfile(
        reference=normalize_reference(reference),
        brand=brand,
        model=model,
        keywords=base_keywords,
    )


_EXACT_PROFILES: dict[str, ReferenceProfile] = {
    "1003": _profile("1003", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "1008": _profile("1008", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "114270": _profile("114270", "Rolex", "Explorer", "explorer"),
    "116000": _profile("116000", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "116034": _profile("116034", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "116300": _profile("116300", "Rolex", "Datejust", "datejust", "date just"),
    "116660": _profile("116660", "Rolex", "Sea-Dweller", "sea dweller", "deepsea"),
    "116710LN": _profile("116710LN", "Rolex", "GMT-Master II", "gmt", "gmt master", "gmt-master"),
    "124060": _profile("124060", "Rolex", "Submariner", "submariner", "sub"),
    "126900": _profile("126900", "Rolex", "Air-King", "air king", "airking"),
    "134300": _profile("134300", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "14060": _profile("14060", "Rolex", "Submariner", "submariner", "sub"),
    "14238": _profile("14238", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "16570": _profile("16570", "Rolex", "Explorer II", "explorer", "explorer ii"),
    "16600": _profile("16600", "Rolex", "Sea-Dweller", "sea dweller", "seadweller"),
    "16613": _profile("16613", "Rolex", "Submariner", "submariner", "sub", "two tone", "half gold"),
    "16750": _profile("16750", "Rolex", "GMT-Master", "gmt", "gmt master"),
    "16753": _profile("16753", "Rolex", "GMT-Master", "gmt", "gmt master", "two tone", "half gold"),
    "1680": _profile("1680", "Rolex", "Submariner", "submariner", "sub"),
    "16800": _profile("16800", "Rolex", "Submariner", "submariner", "sub"),
    "168622": _profile("168622", "Rolex", "Yacht-Master", "yacht master", "yachtmaster"),
    "17013": _profile("17013", "Rolex", "Oysterquartz", "oysterquartz", "datejust"),
    "177200": _profile("177200", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "178241": _profile("178241", "Rolex", "Datejust", "datejust", "date just"),
    "178273": _profile("178273", "Rolex", "Datejust", "datejust", "date just"),
    "178274": _profile("178274", "Rolex", "Datejust", "datejust", "date just"),
    "216570": _profile("216570", "Rolex", "Explorer II", "explorer", "explorer ii"),
    "226570": _profile("226570", "Rolex", "Explorer II", "explorer", "explorer ii"),
    "268622": _profile("268622", "Rolex", "Yacht-Master", "yacht master", "yachtmaster"),
    "4111": _profile("4111", "Rolex", "Cellini", "cellini"),
    "5513": _profile("5513", "Rolex", "Submariner", "submariner", "sub"),
    "6094": _profile("6094", "Rolex", "Oyster Precision", "oyster precision", "precision"),
    "6426": _profile("6426", "Rolex", "Oyster Precision", "oyster precision", "precision"),
    "6430": _profile("6430", "Rolex", "Oyster Precision", "oyster precision", "precision"),
    "6466": _profile("6466", "Rolex", "Oysterdate Precision", "oysterdate", "precision"),
    "6494": _profile("6494", "Rolex", "Oysterdate Precision", "oysterdate", "precision"),
    "6694": _profile("6694", "Rolex", "Oysterdate Precision", "oysterdate", "precision"),
    "76080": _profile("76080", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "77080": _profile("77080", "Rolex", "Oyster Perpetual", "oyster perpetual", "op"),
    "78273": _profile("78273", "Tudor", "Prince Date", "prince date", "prince oysterdate"),
    "78274": _profile("78274", "Tudor", "Prince Date", "prince date", "prince oysterdate"),
    "79173": _profile("79173", "Tudor", "Prince Date", "prince date", "prince oysterdate"),
    "79174": _profile("79174", "Tudor", "Prince Date", "prince date", "prince oysterdate"),
}
