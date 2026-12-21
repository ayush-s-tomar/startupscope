import unittest

from crew.crew import _scrub_competitor_model_placeholder
from crew.guards import UNAVAILABLE, scrub_report, verify_funding


class FundingTests(unittest.TestCase):
    def test_equity_round_is_kept(self):
        text = "Acme raised $20 million at a $400 million valuation."
        self.assertEqual(verify_funding("$20M", text), "$20M")
        self.assertEqual(verify_funding("$400M", text), UNAVAILABLE)

    def test_debt_is_not_equity_funding(self):
        text = "Acme raised $50 million in debt."
        self.assertEqual(verify_funding("$50M", text), UNAVAILABLE)

    def test_currency_is_not_converted(self):
        text = "Acme raised €50 million in a Series B round."
        self.assertEqual(verify_funding("€50M", text), "€50M")
        self.assertEqual(verify_funding("$50M", text), UNAVAILABLE)


    def test_round_name_survives_without_an_amount(self):
        text = "Acme closed its Series F round."
        self.assertEqual(verify_funding("Series F", text), "Series F")
        self.assertEqual(verify_funding("Series F ($9M)", text), "Series F")
        self.assertEqual(verify_funding("Series B", text), UNAVAILABLE)


class ReportTests(unittest.TestCase):
    def test_supported_figures_survive_reformatting(self):
        report = "Raised $1.2B, up 30%."
        self.assertEqual(scrub_report(report, "$1,200 million raised; 30% growth"), report)

    def test_unsupported_and_glued_figures_are_removed(self):
        cleaned = scrub_report("Revenue $7.5$1B and 45% margin.", "No numbers here.")
        self.assertEqual(cleaned, f"Revenue {UNAVAILABLE} and {UNAVAILABLE} margin.")

    def test_empty_inline_details_are_removed(self):
        report = (
            "PayU (funding $5M, model Data unavailable)\n"
            "- Headline – Data unavailable (Data unavailable)\n"
            "| Team size | Data unavailable |"
        )
        self.assertEqual(
            _scrub_competitor_model_placeholder(report),
            "PayU (funding $5M)\n- Headline\n| Team size | Data unavailable |",
        )


if __name__ == "__main__":
    unittest.main()
