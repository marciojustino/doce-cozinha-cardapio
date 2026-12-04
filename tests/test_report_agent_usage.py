import json
from pathlib import Path
import tempfile
import unittest

from scripts.report_agent_usage import build_report_data, load_ledger, render_html


def measured_usage(model, input_tokens, output_tokens, nano_aiu):
    return {
        "status": "measured",
        "model": model,
        "requests": 1,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "reasoning_tokens": 0,
        "total_nano_aiu": nano_aiu,
    }


class AgentUsageReportTests(unittest.TestCase):
    def test_aggregates_models_and_marks_unavailable_values_partial(self):
        changes = [
            {
                "change_id": "first",
                "session_id": "session-a",
                "turn_index": 0,
                "date": "2026-01-01",
                "title": "First change",
                "files": ["src/a.py"],
                "usage": [
                    measured_usage("model-a", 120, 30, 2_500_000_000),
                    measured_usage("model-b", 80, 20, 1_500_000_000),
                ],
            },
            {
                "change_id": "second",
                "session_id": "session-b",
                "turn_index": 1,
                "date": "2026-01-02",
                "title": "Second change",
                "files": ["src/b.py"],
                "usage": [{
                    "status": "unavailable",
                    "model": None,
                    "requests": None,
                    "input_tokens": None,
                    "output_tokens": None,
                    "cache_read_tokens": None,
                    "cache_write_tokens": None,
                    "reasoning_tokens": None,
                    "total_nano_aiu": None,
                }],
            },
        ]

        rows, totals = build_report_data(changes)

        self.assertEqual(rows[0]["total_tokens"], 250)
        self.assertEqual(rows[0]["metrics"]["total_nano_aiu"], 4_000_000_000)
        self.assertEqual(rows[1]["cumulative_tokens"], 250)
        self.assertFalse(rows[1]["cumulative_tokens_complete"])
        self.assertEqual(totals["input_tokens"], 200)
        self.assertEqual(totals["output_tokens"], 50)
        self.assertFalse(totals["total_nano_aiu_complete"])

    def test_html_escapes_change_content_and_includes_filters(self):
        changes = [{
            "change_id": "safe-id",
            "session_id": "session-a",
            "turn_index": 0,
            "date": "2026-01-01",
            "title": '<script>alert("x")</script>',
            "files": ["src/<unsafe>.py"],
            "usage": [measured_usage("model-a", 10, 5, 1_000_000_000)],
        }]
        rows, totals = build_report_data(changes)

        report = render_html(rows, totals, "2026-01-02 12:00")

        self.assertIn("https://cdn.tailwindcss.com", report)
        self.assertIn("usage-search", report)
        self.assertIn("&lt;script&gt;", report)
        self.assertNotIn('<script>alert("x")</script>', report)

    def test_loader_rejects_duplicate_change_ids(self):
        change = {
            "change_id": "duplicate",
            "session_id": "session-a",
            "turn_index": 0,
            "date": "2026-01-01",
            "title": "A change",
            "files": [],
            "usage": [measured_usage("model-a", 1, 1, 1)],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            ledger_path = Path(temp_dir) / "ledger.jsonl"
            ledger_path.write_text(
                json.dumps(change) + "\n" + json.dumps(change) + "\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "change_id duplicado"):
                load_ledger(ledger_path)


if __name__ == "__main__":
    unittest.main()
