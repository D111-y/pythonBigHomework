"""审查回归。采集测试只使用临时目录和模拟响应。"""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from analysis import clean
from dashboard import config
from dashboard.app import create_app
from dashboard.realtime import replay_points
from dashboard.services.data_store import DataStore
from spider import detail, sample_wave2, spider


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = create_app().test_client()

    def query(self, path, **params):
        response = self.client.get("/api/v1/" + path, query_string=params)
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_category_tie(self):
        result = self.query("analysis/category", release_year_from=2019,
                            release_year_to=2019, price_band="0-50")["data"]["analysis"]
        self.assertIn("并列第一", result["conclusion"])
        self.assertNotIn("不是单项第一", result["conclusion"])

    def test_price_tie_and_precision(self):
        result = self.query("analysis/price-review", release_year_to=2014)["data"]
        self.assertIn("并列", result["bands_analysis"]["conclusion"])
        self.assertNotIn("略占优", result["bands_insight"])
        prices = self.query("analysis/price-review", price_band="0-50")["data"]
        self.assertIn("¥5.60–¥49.60", prices["analysis"]["data"])

    def test_repeated_filters(self):
        for key in ["price_band", "category_ids", "release_year_to", "batch_range"]:
            response = self.client.get("/api/v1/dashboard/summary", query_string=[(key, ""), (key, "bad")])
            self.assertEqual(response.status_code, 400)

    def test_metadata(self):
        for path, batch in [("analysis/price-review", "wave1"), ("analysis/comparison", "wave1+wave2"),
                            ("snapshots/online", "global_history"), ("dashboard/summary", "wave2")]:
            self.assertEqual(self.query(path, batch_range="wave2")["meta"]["batch_id"], batch)

    def test_missing_optional_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            empty = Path(folder) / "empty.csv"
            empty.touch()
            with patch.object(config, "ONLINE_WAVE2", empty), patch.object(config, "GLOBAL_ONLINE_HISTORY", empty):
                store = DataStore()
        self.assertIsNone(store.kpi(store.filter_scope())["global_online_peak"])
        self.assertIn("暂无", store.project_summary()["answers"][0]["headline"])
        self.assertFalse(store.online_snapshot()["values"])
        store.sample["发行年份"] = float("nan")
        self.assertIsNone(store.meta()["year_range"]["from"])

    def test_release_years(self):
        raw = pd.read_csv(clean.WAVE1 / "游戏详情_wave1.csv", nrows=1)
        raw["发行年份"] = 2020
        raw["发行日期(原文)"] = "2027年1月"
        with self.assertRaises(ValueError):
            clean.clean_details(raw)
        self.assertEqual(clean.release_groups(pd.Series([2027])).iloc[0], "≥ 2027")

    def test_text_and_sample_limit(self):
        dim, fact, _ = clean.build_tables()
        self.assertEqual(fact.loc[fact.评测ID == 242797908, "评测正文"].item(), "n/a")
        self.assertEqual(int((~fact.has_text).sum()), 81)
        self.assertEqual(dim.评论条数.max(), 100)

    def test_future_update(self):
        raw = pd.read_csv(clean.WAVE1 / "评论数据_wave1_按品类排序.csv", nrows=1)
        duplicate = pd.concat([raw, raw], ignore_index=True)
        duplicate.loc[1, "评测更新时间(Unix)"] = 4102444800
        self.assertEqual(clean.clean_reviews(duplicate, raw.游戏ID)[0].index.tolist(), [0])

    def test_alert_boundary(self):
        for count in [103999, 96001, 104000, 96000]:
            event = list(replay_points([(1, 100000), (2, count)]))[-1]
            self.assertEqual(event["alert"], abs(count - 100000) >= 4000)
            self.assertEqual(event["alert"], abs(event["change_pct"]) >= 4)

    def test_invalid_wave1(self):
        with (clean.WAVE1 / "在线人数_wave1.csv").open(encoding="utf-8-sig") as src:
            rows = list(csv.DictReader(src))
        games = {r["游戏ID"] for r in rows} | {"2769570"}
        with (clean.DATA / "wave2" / "在线人数_wave2.csv").open(encoding="utf-8-sig") as src:
            online = list(csv.reader(src))[1:]
        for row in online:
            row[2], row[5] = int(row[2]), int(row[5])
        for invalid in [rows[:1], rows + rows[:1], [dict(rows[0], 在线人数="999999")] + rows[1:]]:
            with self.assertRaises(ValueError):
                sample_wave2.verify_pairs(games, invalid, online)

    def test_resume_partial_page(self):
        def page(appid, cursor, *args):
            start = 1 if cursor == "*" else 101
            return 200, {"reviews": [{"recommendationid": i} for i in range(start, start+100)],
                         "cursor": "page2" if start == 1 else "page3"}

        with (tempfile.TemporaryDirectory() as folder, patch.object(spider, "RAW_DIR", folder),
              patch.object(spider, "STATE_DIR", folder), patch.object(spider, "build_review_url", page),
              patch.object(spider, "api_get", lambda response: response), patch.object(spider.time, "sleep")):
            for target in [130, 140]:
                spider.crawl_one(dict(appid="1", category="卡牌类", name_cn="测试"), target, 0, "test", 0, [])
            lines = (Path(folder) / "1_test.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(line)["recommendationid"] for line in lines], list(range(1, 141)))

    def test_detail_preview(self):
        with (tempfile.TemporaryDirectory() as folder, patch.object(detail, "HERE", folder),
              patch.object(detail, "RAW_DIR", folder), patch.object(detail, "pick_opener", return_value=True),
              patch.object(detail, "write_csv") as save):
            (Path(folder) / "1.json").write_text("{}", encoding="utf8")
            with patch.object(detail, "load_games", return_value=[dict(appid="1")]):
                detail.cmd_fetch(SimpleNamespace(limit=1, force=False))
            self.assertEqual(Path(save.call_args.args[0]).name, "detail_preview.csv")
