"""只读样本、统一分母和聚合。所有比较以游戏 ID 为单位，绝不把快照拼到评论行。"""
from functools import lru_cache
from pathlib import Path

import pandas as pd

from analysis.clean import clean_players
from dashboard import config
from dashboard.services.words import word_profile


def ratio(value, total):
    return round(float(value) * 100 / total, 1) if total else None


def price_band(price):
    if pd.isna(price):
        return None
    if price == 0:
        return "free"
    if price < 50:
        return "0-50"
    return "50-100" if price < 100 else "100+"


def story(headline, caveat, facts=()):
    return {
        "headline": headline, "caveat": caveat,
        "evidence": [{"label": k, "value": str(v)} for k, v in facts],
    }


def groups(games, categories):
    for name in categories:
        yield name, games[games["品类列表"].map(lambda tags: name in tags).astype(bool)]


def correlation(games):
    if len(games) < 3 or games["分析价"].nunique() < 2 or games["好评率"].nunique() < 2:
        return None
    return round(float(games["分析价"].corr(games["好评率"])), 3)


def leaders(rows, key, label, unit, minimum=1):
    eligible = [r for r in rows if r[key] is not None and r["games"] >= minimum]
    if not eligible:
        return f"{label}暂无足够样本"
    top = max(r[key] for r in eligible)
    names = "、".join(r["category"] for r in eligible if r[key] == top)
    qualifier = "最高" if len(eligible) > 1 else ""
    return f"{names}{label}{qualifier}（{top:,}{unit}）"


def observations(path, batch):
    """一轮每款仅取最后的有效观测。不同轮次以 ID 配对，未取得数据的项为空。"""
    return clean_players(pd.read_csv(path), batch).set_index("游戏ID")


def window(frame):
    if frame is None or frame.empty:
        return None
    stamps = frame["人数采集时间"]
    return {"start": str(stamps.min()), "end": str(stamps.max()), "count": len(frame)}


def paired_summary(games):
    """先按 ID 计算变化量。各期中位数之差可能与逐款差值的中位数方向相反。"""
    delta = games.wave2 - games.wave1
    return {
        "count": len(games),
        "first": float(games.wave1.median()), "second": float(games.wave2.median()),
        "delta": float(delta.median()),
        "increased": int(delta.gt(0).sum()), "decreased": int(delta.lt(0).sum()),
        "unchanged": int(delta.eq(0).sum()),
    }


class DataStore:
    def __init__(self):
        self.games = pd.read_csv(config.DIM_GAMES)
        self.reviews = pd.read_csv(config.FACT_REVIEWS, low_memory=False).drop_duplicates("评测ID")
        self.reviews["评测日期"] = pd.to_datetime(self.reviews["评测日期"], errors="coerce")
        games = self.games.loc[self.games.is_valid & ~self.games.sample_insufficient].copy()
        if not games["游戏ID"].is_unique:
            raise ValueError("游戏维表须按游戏 ID 唯一")
        games["品类列表"] = games["品类"].map(lambda x: list(dict.fromkeys(x.split("|"))))
        for name in ("现价", "原价"):
            games[name] = pd.to_numeric(games[name + "(¥)"], errors="coerce")
        games["价格档"] = games["现价"].map(price_band)
        agg = self.reviews.groupby("游戏ID")["是否好评"].agg(["size", "sum"])
        games["评论数"] = games["游戏ID"].map(agg["size"]).fillna(0).astype(int)
        games["好评数"] = games["游戏ID"].map(agg["sum"]).fillna(0).astype(int)
        games["好评率"] = games["好评数"] * 100 / games["评论数"].replace(0, float("nan"))
        self.waves = {"wave1": observations(config.ONLINE_WAVE1, "wave1")}
        if Path(config.ONLINE_WAVE2).is_file():
            second = observations(config.ONLINE_WAVE2, "wave2")
            if not second.empty:
                first = self.waves["wave1"]
                ids = second.index.intersection(first.index)
                if (second.loc[ids, "人数采集时间"] <= first.loc[ids, "人数采集时间"]).any():
                    raise ValueError("第二轮采集时间须晚于同款游戏的第一轮")
                self.waves["wave2"] = second
        for key, frame in self.waves.items():
            games[key] = games["游戏ID"].map(frame["在线人数"])
        self.sample = games
        self.global_history = pd.read_csv(config.GLOBAL_ONLINE_HISTORY).sort_values("stat_ts")

    def meta(self):
        years = self.sample["发行年份"].dropna()
        return {
            "categories": [
                {"category_id": c, "name": c, "game_count": len(g), "color": config.CATEGORY_COLORS[c]}
                for c, g in groups(self.sample, config.CATEGORIES)
            ],
            "price_bands": [{"value": k, "label": v} for k, v in config.PRICE_BANDS.items()],
            "batches": [
                {"value": k, "label": f"第{i}轮 · {str(frame['人数采集时间'].min())[5:10]}",
                 **window(frame)} for i, (k, frame) in enumerate(self.waves.items(), 1)
            ],
            "year_range": {"from": int(years.min()), "to": int(years.max())},
            "totals": {"games": len(self.games), "reviews": len(self.reviews),
                       "analysis_games": len(self.sample), "analysis_reviews": int(self.sample.评论数.sum()),
                       "games_missing_detail": int(self.sample.现价.isna().sum())},
        }

    def filter_scope(self, category_ids=None, year_from=None, year_to=None,
                     price_band="all", batch_range="wave1"):
        games = self.sample
        if category_ids:
            wanted = set(category_ids)
            games = games[games["品类列表"].map(lambda cs: bool(wanted.intersection(cs)))]
        if year_from is not None:
            games = games[games["发行年份"].ge(year_from)]
        if year_to is not None:
            games = games[games["发行年份"].le(year_to)]
        if price_band != "all":
            games = games[games["价格档"].eq(price_band)]
        batch = "wave1" if batch_range == "all" else batch_range
        games = games.assign(在线人数=games[batch])
        return {"games": games, "categories": category_ids or config.CATEGORIES, "batch": batch}

    def reviews_in(self, scope):
        return self.reviews[self.reviews["游戏ID"].isin(scope["games"]["游戏ID"])]

    def kpi(self, scope):
        games = scope["games"]
        count = int(games.评论数.sum())
        online = games["在线人数"].dropna()
        return {
            "games_count": len(games), "reviews_count": count,
            "positive_rate_pct": ratio(games.好评数.sum(), count),
            "positive_count": int(games.好评数.sum()),
            "avg_online": round(float(online.mean()), 1) if len(online) else None,
            "peak_online": int(online.max()) if len(online) else None,
            "peak_online_game": games.loc[online.idxmax(), "游戏名称"] if len(online) else "",
            "global_online_peak": int(self.global_history.online_users.max()),
            "online_count": len(online),
            "valid_price_games": int(games.现价.notna().sum()),
            "missing_detail_games": int(games.现价.isna().sum()),
        }

    def category_profile(self, scope, selected=(), metric="avg_online"):
        rows = []
        for name, g in groups(scope["games"], config.CATEGORIES):
            online = g["在线人数"].dropna()
            n = int(g.评论数.sum())
            rows.append({
                "category": name, "games": len(g), "reviews": n,
                "selected": name in selected, "online_count": len(online),
                "positive_rate_pct": ratio(g.好评数.sum(), n),
                "avg_online": round(float(online.mean())) if len(online) else None,
                "median_online": float(online.median()) if len(online) else None,
                "leader": g.loc[online.idxmax(), "游戏名称"] if len(online) else None,
                "leader_online": int(online.max()) if len(online) else None,
                "share_pct": ratio(online.max(), online.sum()) if len(online) else None,
                "median_price": round(float(g.现价.median()), 2) if g.现价.notna().any() else None,
            })
        label = "平均在线" if metric == "avg_online" else "在线中位数"
        text = leaders(rows, "positive_rate_pct", "好评率", "%") + "，" + leaders(rows, metric, label, " 人") + "。"
        chosen = [r for r in rows if r["selected"]]
        if not any(r["games"] for r in rows):
            text = "此范围内六个品类均无样本，请放宽发行年份或价格条件。"
        elif chosen and not any(r["games"] for r in chosen):
            text = "所选品类没有匹配样本，图中保留相同年份与价格范围的其他品类作参照。"
        return {
            "rows": rows, "metric": metric, "insight": text,
            "story": story(text, "基准只受发行年、现价和在线轮次影响。多标签游戏在各类各计一次，卡片按游戏去重。"),
        }

    def price_review(self, scope, basis="current", paid_only=False):
        column = "原价" if basis == "original" else "现价"
        games = scope["games"].assign(分析价=scope["games"][column]).dropna(subset=["分析价", "好评率"])
        if paid_only:
            games = games[games.分析价 > 0]
        series = {}
        for _, row in games.iterrows():
            # 只按命中的标签上色，交叉样本仍然只显示一个点。
            tags = [c for c in row.品类列表 if c in scope["categories"]]
            name = tags[0] if len(tags) == 1 else "多品类"
            series.setdefault(name, []).append([
                float(row.分析价), round(row.好评率, 2), int(row.评论数),
                row.游戏名称, int(row.游戏ID), row.品类列表, float(row.现价) if pd.notna(row.现价) else None,
                float(row.原价) if pd.notna(row.原价) else None,
            ])
        corr = correlation(games)
        uniform = float(games.分析价.iloc[0]) if games.分析价.nunique() == 1 else None
        text = f"{len(games)} 款游戏有{column}和评价。"
        if games.empty:
            text = "当前筛选范围内没有可用于价格与好评率分析的游戏。"
        elif uniform is not None:
            text = (f"{len(games)} 款游戏的{column}均为 ¥{uniform:.2f}，平均好评率为 "
                    f"{games.好评率.mean():.1f}%。价格无变化，无法计算价格与好评率的相关系数。")
        elif corr is None:
            text += "样本不足三款或数值没有变化，无法估计相关系数。"
        elif len(games) < 10:
            text += f"r = {corr:.3f}，样本较少，谨慎解读。"
        else:
            strength = "很弱" if abs(corr) < .2 else "中等" if abs(corr) < .5 else "较强"
            direction = "正" if corr > 0 else "负"
            text += (f"{column}与好评率呈{strength}的{direction}相关（r = {corr:.3f}）。"
                     if abs(corr) >= .005 else "线性相关系数接近 0。")
        bands = []
        band_key = games.分析价.map(price_band)
        for key, name in list(config.PRICE_BANDS.items())[1:]:
            sub = games[band_key.eq(key)]
            bands.append({"label": name.replace("现价", column), "count": len(sub),
                          "rate": round(float(sub.好评率.mean()), 1) if len(sub) else None})
        return {
            "series": [{"name": c, "data": pts} for c, pts in series.items()],
            "x_name": column, "insight": text, "count": len(games), "r": corr, "uniform_price": uniform,
            "discounted": int(games["折扣(%)"].gt(0).sum()),
            "paid_r": correlation(games[games.分析价 > 0]), "bands": bands,
            "correlations": [{"category": c, "count": len(g), "r": correlation(g),
                              "rate": round(float(g.好评率.mean()), 1) if len(g) else None}
                             for c, g in groups(games, scope["categories"])],
            "story": story(text, "每款游戏权重相同。现价为采样时的国区价格，不能推断玩家实际付款金额和调价效果。"),
        }

    def price_box(self, scope, basis="current", paid_only=False):
        column = "原价" if basis == "original" else "现价"
        g = scope["games"].dropna(subset=[column])
        if paid_only:
            g = g[g[column] > 0]
        cats, boxes, counts = [], [], []
        for name, sub in groups(g, scope["categories"]):
            if len(sub) < 5:
                continue
            cats.append(name)
            counts.append(len(sub))
            boxes.append(sub[column].quantile([0, .25, .5, .75, 1]).round(2).tolist())
        if g.empty:
            text = "当前筛选范围内没有可用价格。"
        elif g[column].nunique() == 1:
            text = f"这 {len(g)} 款游戏的{column}均为 ¥{g[column].iloc[0]:.2f}，无需比较价格分布。"
            cats, boxes, counts = [], [], []
        elif not boxes:
            text = "每个品类至少需要 5 款有价格的游戏才能绘制箱线图。"
        elif len(boxes) == 1:
            text = f"{cats[0]}中位{column}为 ¥{boxes[0][2]:.2f}（{counts[0]} 款）。"
        else:
            mid = [b[2] for b in boxes]
            def tied(value):
                return "、".join(c for c, m in zip(cats, mid) if m == value)
            text = (f"各组中位价均为 ¥{mid[0]:.2f}。" if min(mid) == max(mid) else
                    f"中位价最高为{tied(max(mid))} ¥{max(mid):.2f}，最低为{tied(min(mid))} ¥{min(mid):.2f}。")
        return {"categories": cats, "boxes": boxes, "counts": counts, "column": column, "insight": text,
                "story": story(text, "箱体表示中间 50% 的价格，须线表示极值。仅展示至少 5 款的品类。")}

    def year_heatmap(self, scope, mode="median"):
        games = scope["games"].dropna(subset=["发行年份"])
        buckets = ["≤ 2022", "2023–24", "2025", "2026"]
        period = pd.cut(games.发行年份, [0, 2022, 2024, 2025, 2026], labels=buckets)
        cells = []
        for y, (_, group) in enumerate(groups(games, scope["categories"])):
            for x, name in enumerate(buckets):
                sub = group[period.loc[group.index] == name]
                online = sub.在线人数.dropna()
                if sub.empty:
                    continue
                median = float(online.median()) if len(online) else None
                value = len(sub) if mode == "count" else median
                if value is not None:
                    cells.append([x, y, value, len(sub), median, round(float(sub.好评率.mean()), 1), len(online)])
        old = int(games.发行年份.le(2022).sum())
        text = (f"有发行年份的 {len(games)} 款中，{old} 款于 2022 年及以前发行（{ratio(old, len(games))}%）。"
                if len(games) else "此范围内没有可用的发行年份。")
        return {
            "x": buckets, "y": scope["categories"], "data": cells, "mode": mode,
            "max": max([1] + [c[2] for c in cells]), "insight": text,
            "story": story(text, "同一轮中不同发行组的比较，不能说明同款游戏随年龄变化的趋势。"),
        }

    def comparison(self, scope):
        waves = [window(f) for f in self.waves.values()]
        empty = {"waves": waves, "rows": [], "paired": 0, "overall": None}
        if "wave2" not in self.waves:
            return {**empty, "insight": "尚无可配对的第二轮单款在线观测。"}
        games = scope["games"].dropna(subset=["wave1", "wave2"])
        if games.empty:
            return {**empty, "insight": "所选条件下没有两轮均成功采样的游戏。"}
        rows = [{"category": name, **paired_summary(g)}
                for name, g in groups(games, scope["categories"]) if not g.empty]
        overall = paired_summary(games)
        text = (f"配对的 {len(games)} 款游戏中，{overall['increased']} 款在线人数上升、"
                f"{overall['decreased']} 款下降、{overall['unchanged']} 款持平。")
        return {"waves": waves, "rows": rows, "paired": len(games), "overall": overall, "insight": text}

    def monthly_trend(self, scope):
        rev = self.reviews_in(scope).dropna(subset=["评测日期"])
        if rev.empty:
            return {"months": [], "insight": "没有可用的评论样本。"}
        end = self.reviews["评测日期"].max().to_period("M")
        idx = pd.period_range(end=end, periods=18, freq="M")
        grouped = rev.groupby(rev.评测日期.dt.to_period("M")).是否好评.agg(["size", "sum"])
        grouped = grouped.reindex(idx, fill_value=0)
        counts = grouped["size"].tolist()
        rates = [ratio(p, c) if c >= 10 else None for p, c in zip(grouped["sum"], counts)]
        total = sum(counts)
        text = f"图中覆盖 {total:,} 条评论，最后两个月占 {ratio(sum(counts[-2:]), total)}%。" if total else "近 18 个月无评论。"
        return {"months": [str(p) for p in idx] if total else [], "counts": counts, "positive": rates,
                "insight": text, "story": story(text, "每款截取近期评论，最后一月只到 12 月 3 日。月样本不足 10 条不计算好评率。")}

    def word_freq(self, scope, sentiment="all"):
        return word_profile(self.reviews_in(scope), sentiment)

    def online_snapshot(self):
        hist = self.global_history
        labels = hist["stat_time"].astype(str).tolist()
        values = hist["online_users"].astype(int).tolist()
        peak = values.index(max(values))
        text = f"全站观测峰值为 {values[peak]:,} 人，出现在 {labels[peak]}。"
        return {"labels": labels, "values": values, "insight": text,
                "story": story(text, "每 30 分钟一个历史观测，独立于六品类样本。")}


@lru_cache(maxsize=1)
def get_store():
    return DataStore()
