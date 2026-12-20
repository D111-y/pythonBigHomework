"""用已提交的两轮样本回归 Flask 接口和发送给 ECharts 的实际配置。"""
import json
import unittest

from dashboard import config
from dashboard.app import create_app


ROGUE = "Roguelike卡牌构建"
NO_MATCH = {"category_ids": ROGUE, "price_band": "100+"}
SUMMARY = "dashboard/summary"


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = create_app().test_client()

    def query(self, path, **params):
        response = self.client.get("/api/v1/" + path, query_string=params)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[:200])
        body = response.get_json()
        json.dumps(body, allow_nan=False)  # 浏览器的 JSON 解析器拒绝 NaN 和 Infinity
        self.assertEqual(body["code"], 0)
        self.assertEqual(body["meta"]["rule_version"], config.RULE_VERSION)
        return body["data"]

    def test_raw_totals_and_eligible_sample(self):
        health = self.query("health")
        self.assertEqual((health["games"], health["reviews"]), (246, 24182))
        meta = self.query("meta/categories")
        self.assertEqual(meta["year_range"]["to"], 2026)
        self.assertEqual([item["value"] for item in meta["batches"]], ["wave1", "wave2"])
        summary = self.query(SUMMARY)
        self.assertEqual((summary["games_count"], summary["reviews_count"]), (240, 24000))
        self.assertEqual(summary["positive_count"], 20056)
        self.assertEqual(summary["positive_rate_pct"], 83.6)
        self.assertEqual((summary["valid_price_games"], summary["missing_detail_games"]), (224, 16))
        self.assertEqual(self.query(SUMMARY, release_year_from=2027)["games_count"], 0)

    def test_union_deduplicates_games_but_preserves_six_categories(self):
        params = {"category_ids": f"卡牌类,{ROGUE},卡牌类"}
        summary = self.query(SUMMARY, **params)
        # 两组 50 + 46 款，其中 16 款同时属于两类。
        self.assertEqual((summary["games_count"], summary["reviews_count"]), (80, 8000))
        rows = self.query("analysis/category", **params)["rows"]
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["category"] for r in rows if r["selected"]}, {"卡牌类", ROGUE})
        self.assertEqual(self.query(SUMMARY)["games_count"], 240)

    def test_category_metrics_and_chart_agree(self):
        for metric, leader in [("avg_online", "开放世界"), ("median_online", "沙盒类")]:
            with self.subTest(metric=metric):
                result = self.query("analysis/category", metric=metric)
                rows = result["rows"]
                self.assertEqual(max(rows, key=lambda r: r[metric])["category"], leader)
                self.assertIn(leader, result["insight"])
                rogue = next(r for r in rows if r["category"] == ROGUE)
                self.assertEqual((rogue["leader_online"], rogue["share_pct"]), (87508, 79.5))
                self.assertEqual((rogue["positive_rate_pct"], rogue["median_online"]), (90.2, 95.5))
                option = result["option"]
                self.assertEqual(option["yAxis"][1]["max"], 100)
                bars, points = option["series"]
                self.assertEqual(bars["data"], [r[metric] for r in rows])
                self.assertEqual(points["type"], "scatter")
                self.assertEqual(dict(points["data"]), {r["category"]: r["positive_rate_pct"] for r in rows})

    def test_missing_category_values_stay_null_and_real_zero_survives(self):
        empty = self.query(SUMMARY, **NO_MATCH)
        self.assertEqual(empty["games_count"], 0)
        for key in ["avg_online", "peak_online", "positive_rate_pct"]:
            self.assertIsNone(empty[key])
        baseline = self.query("analysis/category", **NO_MATCH)
        self.assertFalse(baseline["empty"])
        self.assertIn("没有匹配", baseline["insight"])
        bars, points = baseline["option"]["series"]
        index = next(i for i, row in enumerate(baseline["rows"]) if row["selected"])
        self.assertIsNone(bars["data"][index])
        self.assertIsNone(dict(points["data"])[ROGUE])
        # For The Warp 在第一轮实测为 0，次轮为 1。
        params = dict(category_ids=ROGUE, price_band="50-100", release_year_from=2022, release_year_to=2022)
        first = self.query(SUMMARY, **params)
        self.assertEqual((first["online_count"], first["peak_online"]), (1, 0))
        self.assertEqual(self.query(SUMMARY, batch_range="wave2", **params)["peak_online"], 1)

    def test_empty_filters_have_no_chart_or_words(self):
        for name in ["price-review", "price-distribution", "time-trend", "year-heatmap", "word-frequency"]:
            with self.subTest(name=name):
                data = self.query("analysis/" + name, **NO_MATCH)
                self.assertTrue(data["empty"])
                self.assertIsNone(data["option"])
                if name == "word-frequency":
                    self.assertEqual((data["sample_reviews"], data["words"]), (0, []))
                    self.assertTrue(all(not group["terms"] for group in data["groups"].values()))
        self.assertEqual(self.query("analysis/comparison", **NO_MATCH)["paired"], 0)
        self.assertIsNone(self.query("analysis/comparison", **NO_MATCH)["overall"])
        no_baseline = self.query("analysis/category", release_year_from=2027, category_ids=ROGUE)
        self.assertTrue(no_baseline["empty"])
        self.assertIn("均无样本", no_baseline["insight"])

    def test_free_prices_never_imply_price_variation(self):
        self.assertEqual(self.query(SUMMARY, price_band="free")["games_count"], 19)
        box = self.query("analysis/price-distribution", price_band="free")
        self.assertIn("¥0", box["insight"])
        self.assertNotIn("最高", box["insight"])
        self.assertTrue(box["empty"])
        data = self.query("analysis/price-review", price_band="free")
        self.assertIsNone(data["r"])
        self.assertEqual(data["uniform_price"], 0)
        self.assertIn("76.0%", data["insight"])
        self.assertEqual([row["count"] for row in data["correlations"]], [7, 6, 3, 0, 0, 8])
        self.assertTrue(all(row["rate"] is None for row in data["correlations"] if not row["count"]))
        self.assertTrue(all(row["r"] is None for row in data["correlations"]))
        self.assertTrue(self.query("analysis/price-review", price_band="free", paid_only=1)["empty"])

    def test_price_bands_correlations_and_basis(self):
        prices = self.query("analysis/price-review")
        self.assertIsNone(prices["uniform_price"])
        self.assertEqual([(b["count"], b["rate"]) for b in prices["bands"]],
                         [(19, 76.0), (57, 89.5), (57, 87.3), (91, 80.6)])
        self.assertEqual((prices["count"], prices["discounted"]), (224, 74))
        self.assertAlmostEqual(prices["r"], -.14462, places=3)
        self.assertIn("r = -0.145", prices["insight"])
        by_name = {row["category"]: row["r"] for row in prices["correlations"]}
        self.assertAlmostEqual(by_name["开放世界"], .233, places=3)
        self.assertAlmostEqual(by_name["体育类"], -.401, places=3)
        paid = self.query("analysis/price-review", paid_only=1)
        self.assertEqual((paid["count"], paid["r"]), (205, prices["paid_r"]))
        original = self.query("analysis/price-review", basis="original")
        self.assertEqual(original["x_name"], "原价")
        self.assertAlmostEqual(original["r"], -.221, places=3)

    def test_single_category_uses_matched_labels_in_both_price_charts(self):
        params = {"category_ids": "开放世界"}
        scatter = self.query("analysis/price-review", **params)["option"]["series"]
        self.assertEqual([s["name"] for s in scatter], ["开放世界"])
        self.assertEqual(len({p[4] for p in scatter[0]["data"]}), 45)
        self.assertTrue(all("开放世界" in p[5] for p in scatter[0]["data"]))
        box = self.query("analysis/price-distribution", **params)
        self.assertEqual(box["counts"], [45])
        self.assertEqual(box["option"]["xAxis"][0]["data"], ["开放世界"])
        self.assertNotIn("最高", box["insight"])

    def test_year_filter_and_heatmap_measure(self):
        for mode, dimension in [("median", 4), ("count", 3)]:
            with self.subTest(mode=mode):
                heat = self.query("analysis/year-heatmap", release_year_to=2022, mode=mode)
                self.assertIn("100", heat["insight"])
                self.assertNotIn("偏低", heat["insight"])
                cells = heat["option"]["series"][0]["data"]
                self.assertEqual(len(cells), 6)
                self.assertTrue(all(c[0] == 0 and c[2] == c[dimension] for c in cells))
        self.assertEqual(self.query(SUMMARY, release_year_to=2022)["games_count"], 75)

    def test_monthly_rates_only_with_enough_reviews(self):
        counts, rates = self.query("analysis/time-trend")["option"]["series"]
        self.assertEqual((len(counts["data"]), sum(counts["data"])), (18, 23931))
        for n, (_, rate) in zip(counts["data"], rates["data"], strict=True):
            self.assertEqual(rate is None, n < 10)

    def test_comparison_uses_the_same_games_from_both_waves(self):
        waves = self.query("analysis/comparison")
        self.assertEqual((waves["paired"], len(waves["rows"])), (240, 6))
        self.assertLess(waves["waves"][0]["end"], waves["waves"][1]["start"])
        selected = self.query("analysis/comparison", category_ids=ROGUE)
        self.assertEqual((selected["paired"], len(selected["rows"])), (46, 1))
        row = selected["rows"][0]
        # 次轮中位数更高，但把每款游戏的差值取中位数后为负。
        self.assertEqual((row["first"], row["second"], row["delta"], row["increased"]), (95.5, 100, -.5, 22))

    def test_paired_totals_count_each_game_once(self):
        result = self.query("analysis/comparison")
        totals = result["overall"]
        self.assertEqual((totals["count"], totals["delta"]), (240, 245.5))
        self.assertEqual((totals["increased"], totals["decreased"], totals["unchanged"]), (186, 53, 1))
        for row in result["rows"] + [totals]:
            self.assertEqual(row["count"], row["increased"] + row["decreased"] + row["unchanged"])
        selected = self.query("analysis/comparison", category_ids=f"卡牌类,{ROGUE}")
        self.assertEqual(selected["overall"]["count"], 80)
        self.assertEqual(sum(r["count"] for r in selected["rows"]), 96)

    def test_topic_rates_keep_separate_denominators(self):
        data = self.query("analysis/word-frequency")
        topics = {t["term"]: t for t in data["topics"]}
        self.assertEqual(len(topics), 6)
        self.assertEqual((topics["优化"]["positive"], topics["优化"]["negative"]), (3.3, 8.1))
        negative = self.query("analysis/word-frequency", sentiment="negative")
        self.assertEqual(data["topics"], negative["topics"])
        self.assertEqual(self.query("analysis/word-frequency", **NO_MATCH)["topics"], [])

    def test_word_counts_and_coverage_by_recommendation(self):
        all_words = self.query("analysis/word-frequency")
        self.assertEqual(all_words["sample_reviews"], 1784)
        for name, n in [("positive", 1325), ("negative", 459)]:
            with self.subTest(sentiment=name):
                group = all_words["groups"][name]
                subset = self.query("analysis/word-frequency", sentiment=name)
                self.assertEqual((group["count"], subset["sample_reviews"]), (n, n))
                self.assertTrue(all(w not in ("h2", "the") for w, _ in subset["words"]))
                self.assertTrue(any(t["mentions"] > t["reviews"] for t in group["terms"]))
                for entry in group["terms"]:
                    self.assertLessEqual(entry["reviews"], entry["mentions"])
                    self.assertEqual(entry["coverage_pct"], round(100 * entry["reviews"] / n, 1))

    def test_global_snapshot_ignores_game_filters_and_opens_at_full_range(self):
        data = self.query("snapshots/online", **NO_MATCH)
        self.assertEqual((len(data["values"]), max(data["values"])), (145, 41787216))
        self.assertEqual(data["option"]["xAxis"][0]["data"], data["labels"])
        zoom = data["option"]["dataZoom"]
        self.assertTrue(zoom and all((z["start"], z["end"]) == (0, 100) for z in zoom))

    def test_bad_filters_return_json_400(self):
        cases = [
            (SUMMARY, {"release_year_from": "2022.5"}),
            (SUMMARY, {"release_year_to": "inf"}),
            (SUMMARY, {"release_year_from": 2025, "release_year_to": 2022}),
            (SUMMARY, {"category_ids": "不存在"}),
            (SUMMARY, {"price_band": "unknown"}),
            (SUMMARY, {"batch_range": "wave3"}),
            ("analysis/category", {"metric": "unknown"}),
            ("analysis/price-review", {"basis": "unknown"}),
            ("analysis/price-distribution", {"paid_only": "yes"}),
            ("analysis/year-heatmap", {"mode": "unknown"}),
            ("analysis/word-frequency", {"sentiment": "unknown"}),
        ]
        for path, params in cases:
            with self.subTest(path=path, params=params):
                response = self.client.get("/api/v1/" + path, query_string=params)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json["code"], 400)
                self.assertIsNone(response.json["data"])
                self.assertTrue(response.json["message"])


if __name__ == "__main__":
    unittest.main()
