# -*- coding: utf-8 -*-
"""数据服务：读取清洗层，按统一筛选条件聚合各图数据。

为什么单独一层：
- 六张图共享同一份筛选结果，避免每个接口各算一遍导致口径打架；
- 品类是多值字段，先拆成 bridge 长表，后续聚合才不会重复计数；
- 词云分词较重，按筛选条件加一层小缓存。
"""
from __future__ import annotations

import math
import threading
from collections import OrderedDict
from datetime import datetime

import pandas as pd

from dashboard import config


def split_categories(value):
    """拆分多值品类并去重，保留原始顺序。"""
    if not isinstance(value, str):
        return []
    seen = []
    for part in value.split("|"):
        item = part.strip()
        if item and item not in seen:
            seen.append(item)
    return seen


def _pct(numerator, denominator):
    if not denominator:
        return None
    return round(numerator * 100.0 / denominator, 1)


def _num(value):
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


class DataStore:
    """进程内单例，首次导入时加载三份 CSV。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._word_cache = OrderedDict()
        self._load()

    # ------------------------------------------------------------------ 加载
    def _load(self):
        games = pd.read_csv(config.DIM_GAMES)
        reviews = pd.read_csv(config.FACT_REVIEWS, low_memory=False)
        reviews["评测日期"] = pd.to_datetime(reviews["评测日期"], errors="coerce")

        games["品类列表"] = games["品类"].map(split_categories)
        games["主品类"] = games["品类列表"].map(lambda cs: cs[0] if cs else None)
        games["现价"] = pd.to_numeric(games["现价(¥)"], errors="coerce")
        games["发行年份"] = pd.to_numeric(games["发行年份"], errors="coerce")
        games["在线人数"] = pd.to_numeric(games["在线人数"], errors="coerce")
        games["是否免费"] = games["是否免费"].fillna(0).astype(int)

        # 评论按游戏聚合：好评率与样本量
        agg = reviews.groupby("游戏ID").agg(
            评论数=("评测ID", "nunique"),
            好评数=("是否好评", "sum"),
        )
        agg["好评率"] = (agg["好评数"] / agg["评论数"] * 100).round(1)
        games = games.merge(agg.reset_index(), on="游戏ID", how="left")
        games["评论数"] = games["评论数"].fillna(0).astype(int)

        self.games = games
        self.reviews = reviews
        self.bridge = (
            games[["游戏ID", "品类列表"]]
            .explode("品类列表")
            .rename(columns={"品类列表": "品类"})
            .dropna(subset=["品类"])
        )
        self.review_bridge = reviews[
            ["评测ID", "游戏ID", "是否好评", "评测日期", "评测正文", "是否中文", "has_text", "文本长度"]
        ].merge(self.bridge[["游戏ID", "品类"]], on="游戏ID", how="inner")

        online = pd.read_csv(config.ONLINE_WAVE1)
        self.online = online
        self.global_history = pd.read_csv(config.GLOBAL_ONLINE_HISTORY)
        self._word_lock = threading.Lock()

    # ------------------------------------------------------------------ 元信息
    def meta(self):
        years = self.games["发行年份"].dropna()
        return {
            "categories": [
                {"category_id": c, "name": c, "game_count": int((self.bridge["品类"] == c).sum())}
                for c in config.CATEGORIES
            ],
            "price_bands": [
                {"value": "all", "label": "全部价格"},
                {"value": "free", "label": "免费"},
                {"value": "0-50", "label": "¥0–50"},
                {"value": "50-100", "label": "¥50–100"},
                {"value": "100+", "label": "¥100+"},
            ],
            "batches": [{"value": config.BATCH_ID, "label": "wave1（2026-12-03 采集）"}],
            "year_range": {
                "from": int(years.min()) if len(years) else None,
                "to": int(years.max()) if len(years) else None,
            },
            "totals": {
                "games": int(len(self.games)),
                "reviews": int(self.reviews["评测ID"].nunique()),
                "games_missing_detail": int(self.games["现价"].isna().sum()),
            },
        }

    # ------------------------------------------------------------------ 筛选
    def filter_scope(self, category_ids=None, year_from=None, year_to=None, price_band="all"):
        """返回本次筛选下的 games / reviews / review_bridge。"""
        games = self.games
        if category_ids:
            wanted = set(category_ids)
            mask = games["品类列表"].map(lambda cs: any(c in wanted for c in cs)).astype(bool)
            games = games[mask]
        if year_from is not None:
            games = games[games["发行年份"].notna() & (games["发行年份"] >= year_from)]
        if year_to is not None:
            games = games[games["发行年份"].notna() & (games["发行年份"] <= year_to)]

        band = config.PRICE_BANDS.get(price_band)
        if band is not None:
            low, high = band
            price = games["现价"]
            games = games[price.notna() & (price >= low) & (price < high)]

        game_ids = set(games["游戏ID"])
        reviews = self.reviews[self.reviews["游戏ID"].isin(game_ids)]
        review_bridge = self.review_bridge[self.review_bridge["游戏ID"].isin(game_ids)]
        if category_ids:
            review_bridge = review_bridge[review_bridge["品类"].isin(set(category_ids))]

        return {
            "category_ids": list(category_ids or []),
            "year_from": year_from,
            "year_to": year_to,
            "price_band": price_band,
            "games": games,
            "reviews": reviews,
            "review_bridge": review_bridge,
            "game_ids": game_ids,
        }

    # ------------------------------------------------------------------ KPI
    def kpi(self, scope):
        games = scope["games"]
        reviews = scope["reviews"]
        total = len(reviews)
        positive = int(reviews["是否好评"].sum()) if total else 0
        online = games["在线人数"].dropna()
        peak = int(online.max()) if len(online) else 0
        peak_game = ""
        if len(online):
            peak_game = str(games.loc[online.idxmax(), "游戏名称"])
        history = self.global_history["online_users"]
        return {
            "games_count": int(len(games)),
            "reviews_count": int(total),
            "positive_rate_pct": _pct(positive, total),
            "avg_online": int(online.mean()) if len(online) else 0,
            "peak_online": peak,
            "peak_online_game": peak_game,
            "global_online_peak": int(history.max()) if len(history) else 0,
            "valid_price_games": int(games["现价"].notna().sum()),
            "missing_detail_games": int(games["现价"].isna().sum()),
        }

    # ------------------------------------------------------------------ 图1 品类格局
    def category_profile(self, scope):
        """六品类横向对比：不受品类筛选影响，只受年份/价格筛选影响。"""
        bridge = self.bridge[self.bridge["游戏ID"].isin(scope["game_ids"])]
        games = scope["games"]
        review_bridge = scope["review_bridge"]
        if scope["category_ids"]:
            # 品类筛选下仍要对比六类，因此用全量品类口径重算评论侧
            review_bridge = self.review_bridge[self.review_bridge["游戏ID"].isin(scope["game_ids"])]

        rows = []
        for cate in config.CATEGORIES:
            cate_games = games[games["游戏ID"].isin(set(bridge.loc[bridge["品类"] == cate, "游戏ID"]))]
            rev = review_bridge[review_bridge["品类"] == cate]
            rev_count = int(rev["评测ID"].nunique())
            pos = int(rev.drop_duplicates("评测ID")["是否好评"].sum())
            prices = cate_games["现价"].dropna()
            online = cate_games["在线人数"].dropna()
            rows.append(
                {
                    "category": cate,
                    "games": int(len(cate_games)),
                    "reviews": rev_count,
                    "positive_rate_pct": _pct(pos, rev_count),
                    "avg_online": int(online.mean()) if len(online) else 0,
                    "median_price": round(float(prices.median()), 1) if len(prices) else None,
                }
            )
        ranked = sorted(rows, key=lambda r: (r["positive_rate_pct"] or 0), reverse=True)
        if not any(r["reviews"] for r in rows):
            return {"rows": [], "insight": "当前筛选条件下没有评论样本，无法比较六品类。"}
        best, worst = ranked[0], ranked[-1]
        insight = (
            "六品类中 %s 好评率最高（%s%%），%s 最低（%s%%）；在线人数均值最高的是 %s。"
            % (
                best["category"],
                best["positive_rate_pct"],
                worst["category"],
                worst["positive_rate_pct"],
                max(rows, key=lambda r: r["avg_online"])["category"],
            )
        )
        return {"rows": rows, "insight": insight}

    # ------------------------------------------------------------------ 图2 价格-好评率
    def price_review(self, scope):
        games = scope["games"]
        usable = games[games["现价"].notna() & games["好评率"].notna()]
        usable = usable[usable["评论数"] > 0]
        by_category = {c: [] for c in config.CATEGORIES}
        for _, row in usable.iterrows():
            points = by_category.setdefault(row["主品类"], [])
            points.append(
                [
                    round(float(row["现价"]), 1),
                    float(row["好评率"]),
                    int(row["评论数"]),
                    str(row["游戏名称"]),
                    int(row["游戏ID"]),
                ]
            )
        series = [{"name": c, "data": pts} for c, pts in by_category.items() if pts]
        free = usable[usable["是否免费"] == 1]
        paid = usable[usable["是否免费"] == 0]
        insight = (
            "共 %d 款有效样本（免费 %d 款）；免费游戏平均好评率 %s%%，付费游戏 %s%%。"
            % (
                len(usable),
                len(free),
                round(float(free["好评率"].mean()), 1) if len(free) else "-",
                round(float(paid["好评率"].mean()), 1) if len(paid) else "-",
            )
        )
        if len(usable) >= 3:
            corr = usable["现价"].corr(usable["好评率"])
            if pd.notna(corr):
                insight += " 价格与好评率的相关系数 r=%.2f。" % corr
        return {"series": series, "insight": insight, "x_name": "现价（¥）", "y_name": "好评率（%）"}

    # ------------------------------------------------------------------ 图3 价格分布
    def price_box(self, scope):
        games = scope["games"]
        usable = games[games["现价"].notna()]
        cats, boxes, counts = [], [], []
        empty = {
            "categories": [],
            "boxes": [],
            "counts": [],
            "insight": "当前筛选条件下样本不足，无法绘制箱线图。",
        }
        if usable.empty:
            return empty
        for cate in config.CATEGORIES:
            sub = usable[usable["品类列表"].map(lambda cs: cate in cs).astype(bool)]
            prices = sub["现价"].tolist()
            if len(prices) < 5:
                continue
            s = pd.Series(prices)
            boxes.append(
                [
                    round(float(s.min()), 1),
                    round(float(s.quantile(0.25)), 1),
                    round(float(s.median()), 1),
                    round(float(s.quantile(0.75)), 1),
                    round(float(s.max()), 1),
                ]
            )
            cats.append(cate)
            counts.append(len(prices))
        if not boxes:
            return {"categories": [], "boxes": [], "counts": [], "insight": "当前筛选条件下样本不足，无法绘制箱线图。"}
        insight = "各品类价格中位数差异明显：%s 最高（¥%s），%s 最低（¥%s）；箱体越短说明定价越集中。" % (
            cats[boxes.index(max(boxes, key=lambda b: b[2]))],
            max(b[2] for b in boxes),
            cats[boxes.index(min(boxes, key=lambda b: b[2]))],
            min(b[2] for b in boxes),
        )
        return {"categories": cats, "boxes": boxes, "counts": counts, "insight": insight}

    # ------------------------------------------------------------------ 图4 发行年份×品类
    def year_heatmap(self, scope):
        """发行年份 × 品类：颜色=样本游戏数，悬浮显示该组平均好评率。

        为什么用发行年份而不是评测年份：本批评论 99.6% 落在 2026 年（采集页只给近期评价），
        按评测年份做热力图会变成一个整列，信息量为零；发行年份才是六品类的真实结构。
        """
        games = scope["games"]
        g = games[games["发行年份"].notna()]
        if g.empty:
            return {"x": [], "y": [], "data": [], "insight": "当前筛选条件下没有可用的发行年份。"}
        years = list(range(int(g["发行年份"].min()), int(g["发行年份"].max()) + 1))
        cats = config.CATEGORIES
        data = []
        for yi, cate in enumerate(cats):
            sub = g[g["品类列表"].map(lambda cs: cate in cs).astype(bool)]
            grouped = sub.groupby(sub["发行年份"].astype(int))
            for year, group in grouped:
                if year not in years:
                    continue
                rates = group["好评率"].dropna()
                data.append(
                    [
                        years.index(year),
                        yi,
                        int(len(group)),
                        round(float(rates.mean()), 1) if len(rates) else None,
                    ]
                )
        total = int(len(g))
        by_year = g["发行年份"].astype(int).value_counts().sort_index()
        top_year = int(by_year.idxmax())
        share = by_year.loc[top_year] * 100.0 / total if total else 0
        top_row = [d for d in data if d[0] == years.index(top_year)]
        top_cate = max(top_row, key=lambda d: d[2])[1] if top_row else 0
        insight = "样本共 %d 款；%d 年 %d 款（占 %.1f%%），其中 %s 最多；2022 年及以前合计 %d 款，老游戏占比偏低。" % (
            total,
            top_year,
            int(by_year.loc[top_year]),
            share,
            cats[top_cate],
            int(by_year.loc[by_year.index <= 2022].sum()),
        )
        return {
            "x": [str(y) for y in years],
            "y": cats,
            "data": data,
            "max": int(by_year.max()) if len(by_year) else 0,
            "insight": insight,
        }

    # ------------------------------------------------------------------ 图5 月度趋势
    def monthly_trend(self, scope):
        rev = scope["reviews"].dropna(subset=["评测日期"])
        if rev.empty:
            return {"months": [], "counts": [], "positive": [], "insight": "当前筛选条件下没有可用的评论日期。"}
        months = rev["评测日期"].dt.to_period("M")
        grouped = rev.groupby(months).agg(count=("评测ID", "nunique"), positive=("是否好评", "sum"))
        idx = pd.period_range(grouped.index.min(), grouped.index.max(), freq="M")
        grouped = grouped.reindex(idx, fill_value=0)
        # 评论集中在采集前的近期窗口；只展示最近 18 个月，避免 70 多个空月份挤压坐标
        if len(idx) > 18:
            idx = idx[-18:]
            grouped = grouped.iloc[-18:]
        labels = [str(p) for p in idx]
        counts = [int(v) for v in grouped["count"].tolist()]
        positive = [
            round(float(p) * 100 / c, 1) if c >= 10 else None
            for p, c in zip(grouped["positive"].tolist(), grouped["count"].tolist())
        ]
        peak_idx = counts.index(max(counts))
        total = sum(counts)
        insight = "评论月度峰值在 %s（%d 条）；最近 18 个月合计 %d 条，其中最后两个月占 %.0f%%，说明采集窗口集中在近期评价。" % (
            labels[peak_idx],
            counts[peak_idx],
            total,
            (counts[-1] + counts[-2]) * 100.0 / total if total and len(counts) > 1 else 0,
        )
        return {"months": labels, "counts": counts, "positive": positive, "insight": insight}

    # ------------------------------------------------------------------ 图6 词云
    def word_freq(self, scope):
        key = (
            tuple(sorted(scope["category_ids"])),
            scope["year_from"],
            scope["year_to"],
            scope["price_band"],
        )
        with self._word_lock:
            if key in self._word_cache:
                self._word_cache.move_to_end(key)
                return self._word_cache[key]

        import jieba

        rev = scope["reviews"]
        texts = rev[
            (rev["是否中文"] == True)  # noqa: E712
            & (rev["has_text"] == True)  # noqa: E712
            & (rev["文本长度"].fillna(0) >= 8)
        ]["评测正文"].dropna().astype(str)

        counter = {}
        joined = " ".join(texts.tolist())
        for word in jieba.cut(joined):
            word = word.strip()
            if len(word) < 2 or word in config.STOPWORDS:
                continue
            if word.isdigit():
                continue
            counter[word] = counter.get(word, 0) + 1

        top = sorted(counter.items(), key=lambda kv: kv[1], reverse=True)[:120]
        result = {
            "words": [[w, int(c)] for w, c in top],
            "sample_reviews": int(len(texts)),
            "insight": "基于 %d 条中文有效评论分词，高频词前三位：%s。"
            % (len(texts), "、".join(w for w, _ in top[:3]) if top else "无"),
        }
        with self._lock:
            self._word_cache[key] = result
            while len(self._word_cache) > 6:
                self._word_cache.popitem(last=False)
        return result

    # ------------------------------------------------------------------ 图7 全球在线快照
    def online_snapshot(self):
        hist = self.global_history.copy()
        labels = hist["stat_time"].astype(str).tolist()
        values = [int(v) for v in hist["online_users"].tolist()]
        peak_idx = values.index(max(values)) if values else 0
        insight = "全球在线快照 %d 个点（30 分钟粒度），峰值 %s 出现在 %s。" % (
            len(values),
            "{:,}".format(max(values)) if values else "-",
            labels[peak_idx] if labels else "-",
        )
        return {"labels": labels, "values": values, "insight": insight, "source": "spider/realtime/global_online_history.csv"}


_store = None
_store_lock = threading.Lock()


def get_store():
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = DataStore()
    return _store
