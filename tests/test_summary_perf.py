"""项目总结缓存与固定口径回归：重复请求不重复计算，返回对象互不污染。"""
from pathlib import Path
import unittest
from unittest.mock import patch

from dashboard.app import create_app
from dashboard.services.data_store import DataStore


class ProjectSummaryCacheTests(unittest.TestCase):
    def test_summary_computed_once_per_store_and_returns_shallow_copies(self):
        store = DataStore()
        with patch.object(store, "word_freq", wraps=store.word_freq) as counted:
            first = store.project_summary()
            first["chart"] = "mutated-by-caller"
            second = store.project_summary()
        self.assertEqual(counted.call_count, 1)
        self.assertNotIn("chart", second)
        self.assertEqual(first["answers"], second["answers"])
        self.assertEqual(first["lead"], second["lead"])

    def test_endpoint_ignores_filters_and_stays_cache_friendly(self):
        client = create_app().test_client()
        plain = client.get("/api/v1/analysis/project-summary")
        filtered = client.get("/api/v1/analysis/project-summary", query_string={
            "category_ids": "动作冒险类", "price_band": "0-50", "release_year_from": "2015",
        })
        self.assertEqual(plain.status_code, 200)
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(plain.json["data"], filtered.json["data"])
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("analysis/project-summary", script)


if __name__ == "__main__":
    unittest.main()
