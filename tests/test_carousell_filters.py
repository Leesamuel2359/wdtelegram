from __future__ import annotations

import unittest
from types import SimpleNamespace

from app.scrapers.carousell import CarousellScraper


class CarousellFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scraper = CarousellScraper(
            SimpleNamespace(
                require_watch_terms=True,
                loose_search_mode=True,
                expand_base_references=True,
                strict_reference_matching=False,
                use_products_search_path=True,
                carousell_base_url="https://www.carousell.sg",
            )
        )

    def test_rejects_fishing_reels(self) -> None:
        self.assertFalse(
            self.scraper._is_watch_listing("Daiwa Saltiga 14000-XH Spinning Reel S$1,000", exact_match=True)
        )
        self.assertFalse(
            self.scraper._is_watch_listing("Shimano Stella SW 14000 XG S$1,070", exact_match=True)
        )

    def test_rejects_collectibles_and_buyback_listings(self) -> None:
        self.assertFalse(
            self.scraper._is_watch_listing("WTB BUYING BUYBACK ALL POKEMON TCG SLABS PSA CGC BGS S$8,888", exact_match=False)
        )
        self.assertFalse(
            self.scraper._is_watch_listing("Pokemon sealed product elite trainer box booster box S$10,888", exact_match=True)
        )
        self.assertFalse(
            self.scraper._is_watch_listing("BUYING ALL VINTAGE ROLEX SUBMARINER 16613LN S$88,888", exact_match=True)
        )

    def test_accepts_watch_listing(self) -> None:
        self.assertTrue(
            self.scraper._is_watch_listing("Rolex Oysterdate 6694 silver dial watch", exact_match=True)
        )

    def test_loose_mode_accepts_non_negative_search_result(self) -> None:
        self.assertTrue(
            self.scraper._is_watch_listing("16613 half gold black dial S$12,800", exact_match=False)
        )

    def test_loose_relevance_rejects_wrong_watch_reference(self) -> None:
        self.assertFalse(
            self.scraper._is_relevant_loose_match(
                "16613LN",
                "Tudor Black Bay 41 ETA Smiley 79220 79220N Rose S$3,950",
            )
        )
        self.assertTrue(
            self.scraper._is_relevant_loose_match(
                "16613LN",
                "Pre-Owned Rolex Submariner Date Two-Tone 16613 black discontinued S$14,350",
            )
        )

    def test_listing_quality_rejects_page_context_without_watch_terms(self) -> None:
        self.assertEqual(
            self.scraper.listing_quality_issue(
                "14000",
                "7 search results for '14000' in Singapore Save this search",
                "7 search results for '14000' in Singapore Save this search S$14,350",
                exact_match=True,
                aliases=("14000",),
            ),
            "page_context_title",
        )

    def test_listing_quality_keeps_page_context_with_watch_terms(self) -> None:
        self.assertIsNone(
            self.scraper.listing_quality_issue(
                "16613LN",
                "7 search results for '16613ln' Save this search chuanwatch Pre-Owned Rolex Submariner 16613",
                "7 search results for '16613ln' Save this search chuanwatch Pre-Owned Rolex Submariner 16613 S$14,350",
                exact_match=True,
                aliases=("16613LN", "16613"),
            )
        )

    def test_listing_quality_rejects_non_watch_exact_reference(self) -> None:
        self.assertEqual(
            self.scraper.listing_quality_issue(
                "14000",
                "Shimano Stella SW 14000 XG S$1,070",
                "Shimano Stella SW 14000 XG spinning reel S$1,070",
                exact_match=True,
                aliases=("14000",),
            ),
            "non_watch_terms",
        )

    def test_listing_quality_accepts_relevant_base_reference(self) -> None:
        self.assertIsNone(
            self.scraper.listing_quality_issue(
                "16613LN",
                "Pre-Owned Rolex Submariner Date Two-Tone 16613 black discontinued",
                "Pre-Owned Rolex Submariner Date Two-Tone 16613 black discontinued S$14,350",
                exact_match=True,
                aliases=("16613LN", "16613"),
            )
        )

    def test_loose_mode_title_fallback(self) -> None:
        title = self.scraper._best_title(
            "seller 2 days ago half gold submariner black dial S$12,800",
            ("16613LN", "16613"),
            allow_fallback=True,
        )

        self.assertIsNotNone(title)
        assert title is not None
        self.assertIn("half gold submariner", title)

    def test_search_jobs_include_products_variant(self) -> None:
        jobs = self.scraper._search_jobs("16613LN")
        self.assertEqual(
            [(job.url_variant, job.query) for job in jobs],
            [
                ("modern", "16613LN"),
                ("modern", "16613"),
                ("modern", "16613 submariner"),
                ("modern", "16613 rolex submariner"),
                ("products", "16613LN"),
                ("products", "16613"),
                ("products", "16613 submariner"),
                ("products", "16613 rolex submariner"),
            ],
        )

    def test_model_keywords_accept_broader_model_match(self) -> None:
        self.assertIsNone(
            self.scraper.listing_quality_issue(
                "16613LN",
                "Rolex Submariner two tone black dial",
                "Rolex Submariner two tone black dial S$13,800",
                exact_match=False,
                aliases=("16613LN", "16613"),
            )
        )

    def test_loose_mode_accepts_same_model_conflicting_reference(self) -> None:
        self.assertIsNone(
            self.scraper.listing_quality_issue(
                "16613LN",
                "Rolex Submariner Date 116613LB two tone blue dial",
                "Rolex Submariner Date 116613LB two tone blue dial S$18,500",
                exact_match=False,
                aliases=("16613LN", "16613"),
            )
        )

    def test_strict_mode_rejects_conflicting_reference(self) -> None:
        self.scraper.settings.strict_reference_matching = True

        self.assertEqual(
            self.scraper.listing_quality_issue(
                "16613LN",
                "Rolex Submariner Date 116613LB two tone blue dial",
                "Rolex Submariner Date 116613LB two tone blue dial S$18,500",
                exact_match=False,
                aliases=("16613LN", "16613"),
            ),
            "conflicting_reference",
        )



if __name__ == "__main__":
    unittest.main()
