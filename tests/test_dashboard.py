"""用已提交的两轮样本回归 Flask 接口和发送给 ECharts 的实际配置。"""
import json
import unittest
from pathlib import Path

from dashboard import config
from dashboard.app import create_app


ROGUE = "Roguelike卡牌构建"
NO_MATCH = {"category_ids": ROGUE, "price_band": "100+"}
SUMMARY = "dashboard/summary"
ANALYSIS_FIELDS = ("data", "conclusion", "judgment", "direction")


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

    def assertAnalysis(self, analysis, minimum=10):
        self.assertIsInstance(analysis, dict)
        self.assertEqual(set(analysis), set(ANALYSIS_FIELDS))
        for field in ANALYSIS_FIELDS:
            self.assertIsInstance(analysis[field], str)
            self.assertGreaterEqual(len(analysis[field]), minimum, field)
            self.assertNotRegex(analysis[field], r"\b(?:None|nan|undefined)\b")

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

    def test_category_median_leader_is_not_called_a_non_leader(self):
        median = self.query("analysis/category", metric="median_online")["analysis"]["conclusion"]
        self.assertIn("热度领先的是沙盒类", median)
        self.assertIn("其中沙盒类同时是在线中位数第一", median)
        self.assertNotIn("不是单项第一", median)
        # 平均在线口径下，兼顾项没有单项第一：直接写出两项名次，不再用“不是单项第一”。
        average = self.query("analysis/category")["analysis"]["conclusion"]
        self.assertIn("两项兼顾的是沙盒类：平均在线第 2、好评率第 3。", average)
        self.assertNotIn("不是单项第一", average)

    def test_category_balanced_ranks_follow_the_selected_filters(self):
        cases = [
            ({}, "两项兼顾的是沙盒类：平均在线第 2、好评率第 3。"),
            ({"metric": "median_online"}, "两项兼顾的是沙盒类，其中沙盒类同时是在线中位数第一。"),
            ({"batch_range": "wave2", "price_band": "50-100"}, "两项兼顾的是卡牌类：平均在线第 3、好评率第 2。"),
            ({"price_band": "0-50", "category_ids": "沙盒类,开放世界"},
             "两项兼顾的是沙盒类，其中沙盒类同时是两项第一。"),
        ]
        for params, expected in cases:
            with self.subTest(**params):
                conclusion = self.query("analysis/category", **params)["analysis"]["conclusion"]
                self.assertIn(expected, conclusion)
                self.assertNotIn("不是单项第一", conclusion)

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

    def test_price_review_r_squared_wording_matches_measured_fit(self):
        small = self.query("analysis/price-review", category_ids="开放世界", price_band="0-50")
        self.assertEqual(small["count"], 3)
        judgment = small["analysis"]["judgment"]
        self.assertIn("r²≈100.0%", judgment)
        self.assertIn("能解释约 100.0% 的好评率差异", judgment)
        self.assertNotIn("差异有限", judgment)
        self.assertIn("当前只有 3 款样本", judgment)

        medium = self.query(
            "analysis/price-review", category_ids="开放世界", release_year_to=2019
        )["analysis"]["judgment"]
        self.assertIn("r²≈47.0%", medium)
        self.assertIn("仍有大部分差异未被这个线性关系解释", medium)

    def test_price_review_does_not_invent_cross_category_comparison_for_one_group(self):
        single = self.query("analysis/price-review", category_ids="开放世界")["analysis"]["judgment"]
        self.assertNotIn("不同品类的方向和强度并不一致", single)
        self.assertIn("只有开放世界达到 10 款样本门槛", single)
        self.assertIn("没有第二个品类", single)
        full = self.query("analysis/price-review")["analysis"]["judgment"]
        self.assertIn("不同品类的相关方向并不一致", full)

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

    def test_price_box_conclusion_matches_group_count_and_gap(self):
        two = self.query("analysis/price-distribution", category_ids="卡牌类,沙盒类")
        conclusion = two["analysis"]["conclusion"]
        self.assertIn("最高的是沙盒类（¥81.50）", conclusion)
        self.assertIn("最低的是卡牌类（¥39.50）", conclusion)
        self.assertIn("约为最低的 2.1 倍", conclusion)
        self.assertNotIn("相对偏低", conclusion)
        self.assertNotIn("位于高位", conclusion)

        three = self.query("analysis/price-distribution", category_ids="卡牌类,沙盒类,体育类")
        self.assertNotIn("相对偏低", three["analysis"]["conclusion"])
        self.assertNotIn("位于高位", three["analysis"]["conclusion"])

        near = self.query("analysis/price-distribution", category_ids="体育类,开放世界")
        close = near["analysis"]["conclusion"]
        self.assertIn("仅相差 0.4%", close)
        self.assertIn("不能据此认定品类价格带明显分层", close)
        self.assertNotIn("约为最低的 1.0 倍", close)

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

    def test_monthly_trend_wording_matches_the_distribution_and_rates(self):
        sparse = self.query("analysis/time-trend", category_ids=ROGUE, release_year_to=2017)
        self.assertIn("最后两个月占 8.0%", sparse["insight"])
        self.assertNotIn("样本集中在近期", sparse["insight"])
        self.assertIn("不能据此推断长期趋势", sparse["insight"])
        self.assertNotIn("高度集中", sparse["analysis"]["conclusion"])
        self.assertNotIn("陡增", sparse["analysis"]["conclusion"])
        self.assertIn("合计 8.0%", sparse["analysis"]["conclusion"])
        self.assertIn("2026-06", sparse["analysis"]["conclusion"])

        flat = self.query(
            "analysis/time-trend", price_band="100+",
            release_year_from=2020, release_year_to=2021,
        )["analysis"]["conclusion"]
        self.assertIn("100.0%", flat)
        self.assertNotIn("明显月度波动", flat)
        self.assertIn("好评率均为 87.3%", flat)
        self.assertIn("没有可见的月度波动", flat)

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

    def test_project_summary_answers_three_client_questions_with_full_sample(self):
        # 即使 URL 带筛选参数，项目总结也固定用完整分析样本。
        data = self.query("analysis/project-summary", **NO_MATCH)
        self.assertEqual(
            (data["scope"]["games"], data["scope"]["reviews"], data["scope"]["valid_price_games"]),
            (240, 24000, 224),
        )
        by_id = {answer["id"]: answer for answer in data["answers"]}
        self.assertEqual([answer["id"] for answer in data["answers"]], ["game", "price", "type"])
        self.assertEqual(
            [answer["question"] for answer in data["answers"]],
            ["什么游戏更适合大众？", "什么价格更符合大众需求？", "什么类型更吸引大众？"],
        )
        self.assertEqual(by_id["game"]["headline"], "Stardew Valley、Palworld")
        self.assertIn("100.0%", by_id["game"]["summary"])
        self.assertIn("52,640 → 105,719", by_id["game"]["summary"])
        self.assertIn("0 < 现价 < 50 元", by_id["price"]["headline"])
        self.assertIn("89.5%", by_id["price"]["summary"])
        self.assertIn("r = -0.145", by_id["price"]["summary"])
        self.assertEqual(by_id["type"]["headline"], "沙盒类")
        self.assertIn("+2,589", by_id["type"]["summary"])
        self.assertEqual(
            [answer["jump"] for answer in data["answers"]],
            ["category", "price", "category"],
        )
        self.assertIn("类型先看沙盒类", data["lead"])
        self.assertIn("付费价格带先看「0 < 现价 < 50 元」", data["lead"])
        support = {item["label"]: item["text"] for item in data["support"]}
        self.assertEqual(list(support), ["两轮在线", "玩家口碑"])
        self.assertIn("186 款上升", support["两轮在线"])
        self.assertIn("+245.5", support["两轮在线"])
        self.assertIn("不能外推长期趋势", support["两轮在线"])
        self.assertIn("优化", support["玩家口碑"])
        self.assertIn("角色", support["玩家口碑"])
        self.assertIn("不等同于情感强度", support["玩家口碑"])
        self.assertEqual(len(data["recommendations"]), 4)
        self.assertTrue(all(isinstance(item, str) and len(item) > 10 for item in data["recommendations"]))
        self.assertIn("不代表真实受众画像", data["caveat"])

    def test_summary_findings_are_answered_in_their_research_tabs(self):
        category = self.query("analysis/category")
        self.assertIn("头部集中", category["insight"])
        self.assertIn("79.5%", category["insight"])
        price = self.query("analysis/price-review")
        self.assertIn("r = -0.145", price["insight"])
        self.assertIn("不能推断调价效果", price["insight"])
        self.assertIn("89.5%", price["bands_insight"])
        self.assertIn("57 款", price["bands_insight"])
        self.assertIn("免费组为 76.0%", price["bands_insight"])
        comparison = self.query("analysis/comparison")
        self.assertIn("+245.5", comparison["insight"])
        self.assertIn("186 款", comparison["insight"])
        heat_median = self.query("analysis/year-heatmap", mode="median")
        self.assertIn("至少有 3 款在线观测", heat_median["insight"])
        self.assertIn("不能说明同款游戏随年龄的变化", heat_median["insight"])
        heat_count = self.query("analysis/year-heatmap", mode="count")
        self.assertIn("样本量最大的发行组", heat_count["insight"])
        trend = self.query("analysis/time-trend")
        self.assertIn("90.6%", trend["insight"])
        self.assertIn("不能据此推断长期趋势", trend["insight"])
        words = self.query("analysis/word-frequency")
        self.assertIn("不等同于情感强度", words["insight"])
        online = self.query("snapshots/online")
        self.assertIn("仅为历史快照", online["insight"])

    def test_page_has_project_summary_tab_and_question_headings(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-tab=\"summary\"", page)
        self.assertIn("项目总结", page)
        self.assertNotIn("研究总结", page)
        self.assertEqual(page.count('class="analysis-block"'), 8)
        self.assertNotIn('class="verdict"', page)
        for label in ("图中数据", "分析结论", "判断与边界", "游戏开发启示"):
            self.assertEqual(page.count(">" + label + "</span>"), 8)
        for chart_id in ("category", "price_review", "bands", "price_box",
                         "year_heatmap", "trend", "wordcloud", "online"):
            self.assertIn('id="analysis-' + chart_id + '"', page)
        for old_id in ("insight-category", "insight-price_review", "insight-bands", "insight-price_box",
                       "insight-year_heatmap", "insight-trend", "insight-wordcloud", "insight-online"):
            self.assertNotIn('id="' + old_id + '"', page)
        for removed in ("leaders", "breakdown", "correlations", "paired", "topics",
                        "positive-words", "negative-words", "findings", "sample-method"):
            self.assertNotIn('id="' + removed + '"', page)
        for report_id in ("report-lead", "report-findings", "report-support",
                          "report-actions", "report-caveat"):
            self.assertIn('id="' + report_id + '"', page)
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("analysis/project-summary", script)
        self.assertIn("发行年份与评论时间，能说明长期趋势吗？", script)
        self.assertNotIn("function findings(", script)
        self.assertNotIn('table("correlations"', script)
        self.assertNotIn('table("paired"', script)
        self.assertNotIn('table("topics"', script)
        self.assertNotIn("insight-", script)
        self.assertIn('setAnalysis("online"', script)

    def test_realtime_section_declares_local_simulated_stream(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-tab="online"', page)
        for text in ("实时监控", "本地模拟流", "历史快照回放", "非当前实时数据",
                     "滑动均值", "相邻变化率", "阈值告警", "deque"):
            self.assertIn(text, page)
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("本地模拟流 · WebSocket 逐秒回放", script)

    def test_every_chart_has_four_part_analysis_with_live_numbers(self):
        category = self.query("analysis/category")["analysis"]
        self.assertAnalysis(category)
        self.assertIn("24,961", category["data"])
        self.assertIn("90.2%", category["data"])
        self.assertIn("沙盒类", category["direction"])
        self.assertIn("同一时点", category["judgment"])

        prices = self.query("analysis/price-review")
        self.assertAnalysis(prices["analysis"])
        self.assertAnalysis(prices["bands_analysis"])
        self.assertIn("224", prices["analysis"]["data"])
        self.assertIn("r = -0.145", prices["analysis"]["data"])
        self.assertIn("r²", prices["analysis"]["judgment"])
        self.assertIn("89.5%", prices["bands_analysis"]["data"])
        self.assertIn("76.0%", prices["bands_analysis"]["data"])
        self.assertIn("2.2", prices["bands_analysis"]["conclusion"])

        box = self.query("analysis/price-distribution")["analysis"]
        self.assertAnalysis(box)
        self.assertIn("248.50", box["data"])
        self.assertIn("39.50", box["data"])
        self.assertIn("箱线", box["judgment"])

        heat = self.query("analysis/year-heatmap")["analysis"]
        self.assertAnalysis(heat)
        self.assertIn("15,720", heat["data"])
        self.assertIn("开放世界", heat["data"])
        self.assertIn("不是同一款游戏", heat["judgment"])

        trend = self.query("analysis/time-trend")["analysis"]
        self.assertAnalysis(trend)
        self.assertIn("90.6%", trend["data"])
        self.assertIn("近期", trend["conclusion"])
        self.assertIn("最近 100 条", trend["judgment"])

        words = self.query("analysis/word-frequency")["analysis"]
        self.assertAnalysis(words)
        self.assertIn("1,784", words["data"])
        self.assertIn("剧情", words["data"])
        self.assertIn("待验证", words["direction"])

        online = self.query("snapshots/online")["analysis"]
        self.assertAnalysis(online)
        self.assertIn("145", online["data"])
        self.assertIn("41,787,216", online["data"])
        self.assertIn("历史快照", online["judgment"])
        self.assertIn("全站", online["conclusion"])

    def test_analysis_tracks_mode_basis_and_sentiment(self):
        median = self.query("analysis/category", metric="median_online")["analysis"]
        self.assertAnalysis(median)
        self.assertIn("在线中位数", median["data"])
        self.assertIn("沙盒类", median["data"])

        original = self.query("analysis/price-review", basis="original")["analysis"]
        self.assertAnalysis(original)
        self.assertIn("原价", original["data"])
        self.assertIn("r = -0.221", original["data"])
        negative = self.query("analysis/word-frequency", sentiment="negative")["analysis"]
        self.assertAnalysis(negative)
        self.assertIn("差评组", negative["data"])
        self.assertIn("地图", negative["data"])
        self.assertIn("排障", negative["direction"])

        counted = self.query("analysis/year-heatmap", mode="count")["analysis"]
        self.assertAnalysis(counted)
        self.assertIn("79 款", counted["data"])
        self.assertIn("样本构成", counted["conclusion"])
        self.assertNotEqual(median["data"], counted["data"])

    def test_analysis_handles_uniform_and_empty_samples_without_inventing_relations(self):
        free = self.query("analysis/price-review", price_band="free")
        self.assertAnalysis(free["analysis"])
        self.assertAnalysis(free["bands_analysis"])
        self.assertIn("¥0.00", free["analysis"]["data"])
        self.assertNotIn("r =", free["analysis"]["data"])
        self.assertIn("同价", free["analysis"]["conclusion"])
        self.assertIn("没有多个价格档", free["bands_analysis"]["conclusion"])

        for path in ("analysis/price-review", "analysis/price-distribution", "analysis/time-trend",
                     "analysis/year-heatmap", "analysis/word-frequency"):
            with self.subTest(path=path):
                data = self.query(path, **NO_MATCH)
                self.assertTrue(data["empty"])
                self.assertAnalysis(data["analysis"])
                self.assertTrue(any(word in data["analysis"]["data"] for word in ("没有", "暂无", "无")))

    def test_readability_floor_for_body_analysis_and_charts(self):
        css = Path("dashboard/static/css/dashboard.css").read_text(encoding="utf-8")
        script = Path("dashboard/static/js/charts.js").read_text(encoding="utf-8")
        self.assertRegex(css, r"body \{[^}]*font: 16px/1\.6")
        self.assertRegex(css, r"\.analysis-block \{[^}]*font-size:16px")
        self.assertRegex(css, r"\.analysis-item \{[^}]*grid-template-columns:86px")
        self.assertIn("fontSize: narrow ? 13 : 14", script)
        self.assertIn("sizeRange: [15, narrow ? 42 : 58]", script)

    def test_price_scatter_spans_top_row_above_distribution_and_bands(self):
        page = self.client.get("/").get_data(as_text=True)
        price = page.split('id="panel-price"', 1)[1].split("</section>", 1)[0]
        order = ("chart-price_review", "analysis-price_review", "chart-price_box",
                 "analysis-price_box", "bands", "analysis-bands")
        positions = [price.index(f'id="{name}"') for name in order]
        self.assertEqual(positions, sorted(positions))
        panels = [part.split("</article>", 1)[0] for part in price.split("<article ")
                  if "data-varied-price" in part]
        self.assertEqual(len(panels), 3)
        for panel, chart_id, wide in zip(panels, order[::2], (True, False, False)):
            self.assertIn(f'id="{chart_id}"', panel)
            self.assertEqual('class="panel wide"' in panel, wide)

    def test_responsive_filters_share_one_set_of_controls(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="filter-toggle" aria-controls="filters" aria-expanded="false"', page)
        for control_id in ("filters", "filter-summary", "category-chips", "year-from",
                           "year-to", "price-band", "batch", "reset"):
            self.assertEqual(page.count(f'id="{control_id}"'), 1, control_id)
        self.assertIn('id="method" aria-labelledby="method-title"', page)
        self.assertIn('id="method-title"', page)

    def test_chart_descriptions_point_to_their_own_analysis(self):
        page = self.client.get("/").get_data(as_text=True)
        for chart_id in ("category", "price_review", "price_box", "year_heatmap",
                         "trend", "wordcloud", "online"):
            with self.subTest(chart=chart_id):
                self.assertRegex(page, f'id="chart-{chart_id}"[^>]*aria-describedby="analysis-{chart_id}"')
                self.assertEqual(page.count(f'id="analysis-{chart_id}"'), 1)

    def test_tab_keyboard_handler_ignores_browser_modifier_shortcuts(self):
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn(
            "if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;", script
        )

    def test_skip_link_is_history_neutral_and_moves_focus(self):
        page = self.client.get("/").get_data(as_text=True)
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn(
            '<button type="button" class="skip" id="skip-link">跳至图表</button>', page
        )
        self.assertNotIn('href="#stage"', page)
        self.assertIn('$("skip-link").onclick = () => $("stage").focus();', script)

    def test_fullscreen_failure_preserves_existing_load_error(self):
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn("function fullscreenFailed() {", script)
        self.assertIn(
            'if (!$("feedback").hidden && $("feedback").classList.contains("error")) {',
            script,
        )
        self.assertIn(
            'if (!$("status").textContent.includes(note)) $("status").textContent += " " + note;',
            script,
        )
        self.assertIn("} else feedback(note);", script)
        self.assertNotIn('catch { feedback("浏览器未允许全屏，可使用 F11。"); }', script)

    def test_summary_jump_focuses_the_target_tab(self):
        script = Path("dashboard/static/js/app.js").read_text(encoding="utf-8")
        self.assertIn(
            "tabs.find(tab => tab.dataset.tab === id)?.focus({ preventScroll: true });",
            script,
        )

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
