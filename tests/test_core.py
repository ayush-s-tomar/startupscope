import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as app_module
import history
from app import _download_filename
from crew.agents import call_llm_with_retry
from crew.crew import (
    _SEARCH_QUERY_SUFFIXES,
    _check_search_health,
    _extract_competitor_funding,
    _timestamp,
)


class SearchAndFundingTests(unittest.TestCase):
    def test_search_query_count_matches_actual_searches(self):
        self.assertEqual(len(_SEARCH_QUERY_SUFFIXES), 6)

    def test_partial_search_failure_does_not_abort_pipeline(self):
        text = (
            "Query: failed 1\nBoth search sources failed\n\n"
            "Query: failed 2\nNo results found from any source\n\n"
            "Query: failed 3\nSearch failed for query\n\n"
            "Query: failed 4\nBoth search sources failed\n\n"
            "Query: failed 5\nNo results found from any source\n\n"
            "Query: successful\n[Serper]\nTitle: Company facts"
        )
        self.assertIsNone(_check_search_health(text, queries_run=6))

    def test_all_search_failures_are_reported(self):
        text = (
            "Query: failed 0\nBoth search sources failed\n\n"
            "Query: failed 1\nBoth search sources failed\n\n"
            "Query: failed 2\nBoth search sources failed\n\n"
            "Query: failed 3\nBoth search sources failed\n\n"
            "Query: failed 4\nBoth search sources failed\n\n"
            "Query: failed 5\nBoth search sources failed"
        )
        self.assertIsNotNone(_check_search_health(text, queries_run=6))

    def test_competitor_funding_requires_explicit_raised_amount(self):
        self.assertEqual(
            _extract_competitor_funding("Acme has raised $75 million to date.", "Acme"),
            75_000_000,
        )
        self.assertIsNone(
            _extract_competitor_funding("Acme's valuation is $900 million.", "Acme")
        )
        self.assertEqual(
            _extract_competitor_funding(
                "Acme raised $20 million at a $400 million valuation.", "Acme"
            ),
            20_000_000,
        )

    def test_output_timestamp_has_subsecond_resolution(self):
        self.assertRegex(_timestamp(), r"^\d{8}_\d{6}_\d{6}$")


class LLMRetryTests(unittest.TestCase):
    def test_tpm_error_waits_and_retries(self):
        rate_limit = RuntimeError(
            "RateLimitError: Rate limit reached for tokens per minute. "
            "Please try again in 1.965s."
        )
        with (
            patch("crew.agents.call_llm", side_effect=[rate_limit, "ok"]),
            patch("crew.agents.time.sleep") as sleep,
        ):
            result = call_llm_with_retry("prompt", max_retries=1)

        self.assertEqual(result, "ok")
        self.assertGreaterEqual(sleep.call_args.args[0], 4)

    def test_exhausted_tpm_error_hides_provider_org_details(self):
        rate_limit = RuntimeError(
            "RateLimitError: org_private token rate limit reached; "
            "tokens per minute limit exceeded"
        )
        with (
            patch("crew.agents.call_llm", side_effect=rate_limit),
            self.assertRaises(RuntimeError) as caught,
        ):
            call_llm_with_retry("prompt", max_retries=0)

        self.assertIn("per-minute token limit", str(caught.exception))
        self.assertIn("Wait about 60 seconds", str(caught.exception))
        self.assertNotIn("org_private", str(caught.exception))


class HistoryTests(unittest.TestCase):
    def test_concurrent_additions_are_not_lost(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "history.json"
            with patch.object(history, "HISTORY_FILE", path):
                with ThreadPoolExecutor(max_workers=8) as executor:
                    list(
                        executor.map(
                            lambda index: history.add_entry(
                                f"Company {index}", f"Report {index}"
                            ),
                            range(30),
                        )
                    )
                saved = history.load_history()

        self.assertEqual(len(saved), 30)
        self.assertEqual(len({entry["id"] for entry in saved}), 30)

    def test_corrupt_history_is_read_as_empty_without_crashing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "history.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{broken", encoding="utf-8")
            with patch.object(history, "HISTORY_FILE", path):
                self.assertEqual(history.load_history(), [])


class FilenameTests(unittest.TestCase):
    def test_download_filename_is_safe_and_bounded(self):
        self.assertEqual(_download_filename(' ACME / "Labs" ', ".pdf"), "acme_labs_report.pdf")
        self.assertEqual(_download_filename(" !!! ", ".md"), "company_report.md")
        self.assertLessEqual(len(_download_filename("x" * 300, ".pdf")), 91)


class ApiTests(unittest.TestCase):
    def test_company_input_is_bounded(self):
        client = TestClient(app_module.app)
        response = client.post("/api/run", json={"company": "x" * 121})
        self.assertEqual(response.status_code, 422)

    def test_mocked_job_completes_and_downloads_both_formats(self):
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            patch.object(history, "HISTORY_FILE", Path(temp_dir) / "history.json"),
            patch.object(
                app_module, "run_crew", return_value=("# Acme report\n\nSafe output", {})
            ),
        ):
            client = TestClient(app_module.app)
            response = client.post("/api/run", json={"company": "Acme"})
            self.assertEqual(response.status_code, 200)
            job_id = response.json()["job_id"]

            status = None
            for _ in range(50):
                status = client.get(f"/api/status/{job_id}")
                if status.json()["status"] in {"done", "error"}:
                    break
                time.sleep(0.02)

            self.assertEqual(status.json()["status"], "done")
            self.assertEqual(client.get(f"/api/download/{job_id}.md").status_code, 200)
            pdf = client.get(f"/api/download/{job_id}.pdf")
            self.assertEqual(pdf.status_code, 200)
            self.assertEqual(pdf.headers["content-type"], "application/pdf")
            self.assertEqual(len(history.load_history()), 1)


if __name__ == "__main__":
    unittest.main()
