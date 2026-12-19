"""清洗回归测试。只读已提交的原始表及清洗表。"""
import unittest

import pandas as pd

from analysis import clean, eda


class CleaningTests(unittest.TestCase):
    def test_review_validation_and_latest_update(self):
        source = pd.read_csv(clean.WAVE1 / "评论数据_wave1_按品类排序.csv", nrows=6)
        source.loc[1, ["评测ID", "游戏ID"]] = source.loc[0, ["评测ID", "游戏ID"]]
        source.loc[1, "评测更新时间(Unix)"] = source.loc[0, "评测更新时间(Unix)"] + 1
        source.loc[1, "评测正文"] = "a\r\nb\rc"
        source.loc[2, "评测时间(Unix)"] = 0
        source["是否好评"] = source["是否好评"].astype(object)
        source.loc[3, "是否好评"] = "未知"
        source.loc[4, "评测ID"] = -1
        source.loc[5, clean.DURATIONS] = [10, 11, 20161]
        result, invalid, duplicates = clean.clean_reviews(source, source["游戏ID"])

        self.assertEqual((invalid, duplicates), (3, 1))
        self.assertEqual(result.index.tolist(), [1, 5])
        self.assertEqual(result.at[1, "评测正文"], "a\nb\nc")
        self.assertEqual(result.at[1, "文本长度"], 5)
        self.assertTrue(result.loc[5, clean.DURATIONS[1:]].isna().all())

    def test_free_unknown_and_bad_prices(self):
        source = pd.read_csv(clean.WAVE1 / "游戏详情_wave1.csv", nrows=4)
        source[clean.PRICE] = [0, None, -1, 10]
        source.loc[3, "货币"] = "USD"
        source["发行年份"] = None
        details = clean.clean_details(source)
        self.assertEqual(details.loc[0, "是否免费"], 1)
        self.assertTrue(details.loc[1:, [clean.PRICE, "是否免费"]].isna().all().all())
        self.assertTrue(details["发行年份"].notna().all())

    def test_latest_valid_observation_in_one_batch(self):
        source = pd.DataFrame({
            "游戏ID": [1, 1, 1, 1, 2],
            "批次": ["wave1", "wave2", "wave1", "wave1", "wave1"],
            "采集时间": ["2026-12-05", "2026-12-19", "2026-12-03", "2026-12-06", None],
            "在线人数": [0, 400, 120, -1, 300],
        })
        latest = clean.clean_players(source)
        self.assertEqual(latest["游戏ID"].tolist(), [1])
        self.assertEqual(latest["在线人数"].tolist(), [0])
        self.assertEqual(clean.clean_players(source, "wave2")["在线人数"].tolist(), [400])

    def test_bundled_wave_is_reproducible(self):
        dim, fact, report = clean.build_tables()
        self.assertEqual((len(dim), len(fact)), (246, 24182))
        self.assertTrue(dim["游戏ID"].is_unique and fact["评测ID"].is_unique)
        sample = dim[dim["is_valid"] & ~dim["sample_insufficient"]]
        self.assertEqual((len(sample), sample["评论条数"].sum()), (240, 24000))
        self.assertEqual(sample[clean.PRICE].isna().sum(), 16)
        self.assertIn(clean.RULE_VERSION, report)
        self.assertIn("1,784 条", eda.summarize(dim, fact))

    def test_comparison_uses_pairs_and_individual_deltas(self):
        games = pd.DataFrame({
            "游戏ID": [1, 2, 3, 4], "品类": ["测试"] * 4,
            "在线人数": [2, 5, 100, 200], "人数采集时间": ["2026-12-05"] * 4,
        })
        second = pd.DataFrame({
            "游戏ID": [3, 2, 1], "批次": ["wave2"] * 3,
            "在线人数": [120, 7, 9], "采集时间": ["2026-12-19"] * 3,
        })
        # 各自中位数之差是 4，但三款游戏的变化分别为 +7、+2、+20。
        self.assertIn("| 测试 | 3 | 5.0 | 9.0 | +7.0 | 3 |", eda.comparison(games, second))


if __name__ == "__main__":
    unittest.main()
