"""只读样本、统一分母和聚合。所有比较以游戏 ID 为单位，绝不把快照拼到评论行。"""
from functools import lru_cache
from pathlib import Path
import threading

import pandas as pd

from analysis.clean import clean_players, release_groups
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


def analysis_section(data, conclusion, judgment, direction):
    """每张图的四段读图：先摆数据，再下判断，再说明边界，最后给开发启示。"""
    return {"data": data, "conclusion": conclusion, "judgment": judgment, "direction": direction}


def groups(games, categories):
    for name in categories:
        yield name, games[games["品类列表"].map(lambda tags: name in tags).astype(bool)]


def raw_correlation(games):
    if len(games) < 3 or games["分析价"].nunique() < 2 or games["好评率"].nunique() < 2:
        return None
    return float(games["分析价"].corr(games["好评率"]))


def correlation(games):
    value = raw_correlation(games)
    return round(value, 3) if value is not None else None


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
        self.reviews = pd.read_csv(config.FACT_REVIEWS, low_memory=False, converters={"评测正文": str})
        if not self.reviews["评测ID"].is_unique:
            raise ValueError("评测 ID 重复，请重新清洗")
        self.reviews["评测日期"] = pd.to_datetime(self.reviews["评测日期"], errors="coerce")
        games = self.games.loc[self.games.is_valid & ~self.games.sample_insufficient].copy()
        if not games["游戏ID"].is_unique:
            raise ValueError("游戏维表须按游戏 ID 唯一")
        counts = self.reviews.groupby("游戏ID").size()
        if not games["游戏ID"].map(counts).fillna(0).eq(games["评论条数"]).all():
            raise ValueError("维表与事实表评论数不一致")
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
            try:
                second = observations(config.ONLINE_WAVE2, "wave2")
            except pd.errors.EmptyDataError:
                second = pd.DataFrame()
            if not second.empty:
                first = self.waves["wave1"]
                ids = second.index.intersection(first.index)
                if (second.loc[ids, "人数采集时间"] <= first.loc[ids, "人数采集时间"]).any():
                    raise ValueError("第二轮采集时间须晚于同款游戏的第一轮")
                self.waves["wave2"] = second
        for key, frame in self.waves.items():
            games[key] = games["游戏ID"].map(frame["在线人数"])
        if "wave2" not in self.waves:
            games["wave2"] = float("nan")
        self.sample = games
        self._project_summary_lock = threading.Lock()
        self._project_summary_cache = None
        self.global_history = pd.DataFrame(columns=["stat_ts", "stat_time", "online_users"])
        if Path(config.GLOBAL_ONLINE_HISTORY).is_file():
            try:
                self.global_history = pd.read_csv(config.GLOBAL_ONLINE_HISTORY).sort_values("stat_ts")
            except pd.errors.EmptyDataError:
                pass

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
            "year_range": {"from": int(years.min()) if len(years) else None, "to": int(years.max()) if len(years) else None},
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
            "global_online_peak": int(self.global_history.online_users.max()) if len(self.global_history) else None,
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
        elif any(r.get("share_pct") is not None for r in rows):
            head = max(
                (r for r in rows if r.get("share_pct") is not None),
                key=lambda r: r["share_pct"],
            )
            text += (
                f"{head['category']}的头部集中最明显：{head['leader']} 一款占该类在线人数的 "
                f"{head['share_pct']}%。"
            )

        has_games = any(r["games"] for r in rows)
        chosen_empty = bool(chosen) and not any(r["games"] for r in chosen)
        if not has_games:
            chart_analysis = analysis_section(
                "筛选后六个品类均无游戏样本，图中没有可比较的数值。",
                "当前条件下无法判断哪类更受认可或更热。",
                "空结果来自筛选条件，不代表品类本身没有需求。",
                "先放宽发行年份、价格或在线轮次后再判断，不要用空样本立项。",
            )
        elif chosen_empty:
            chart_analysis = analysis_section(
                "当前所选品类在该条件下没有匹配样本，图中保留其他品类作参照。",
                "无法评价所选品类；其他品类只能作基准，不能替代所选品类的结论。",
                "选中的品类被筛选条件清空，不等于这个品类整体没有玩家。",
                "放宽年份或价格条件后重看，再决定是否把所选品类列为开发方向。",
            )
        else:
            comparable = [
                r for r in rows
                if r["games"] and r[metric] is not None and r["positive_rate_pct"] is not None
            ]
            if not comparable:
                chart_analysis = analysis_section(
                    "当前范围虽有游戏，但缺少足够的在线或好评率数值，无法比较六个品类。",
                    "没有完整的指标对，不能判断哪类更热或口碑更好。",
                    "这可能是筛选后样本太少或在线观测缺失，不等于品类没有表现差异。",
                    "先放宽筛选或补采在线观测，再决定品类方向。",
                )
            else:
                top_metric = max(comparable, key=lambda r: (r[metric], r["games"]))
                top_rate = max(comparable, key=lambda r: (r["positive_rate_pct"], r["games"]))
                hot = [r["category"] for r in comparable if r[metric] == top_metric[metric]]
                liked = [r["category"] for r in comparable if r["positive_rate_pct"] == top_rate["positive_rate_pct"]]
                balanced_cats = []
                metric_rank = {}
                rate_rank = {}
                if len(comparable) > 1:
                    rank_totals = {}
                    # 分项保留各自名次（同值并列），后文直接引用，避免手写“第几名”。
                    for key, bucket in ((metric, metric_rank), ("positive_rate_pct", rate_rank)):
                        ordered = sorted({r[key] for r in comparable}, reverse=True)
                        for position, value in enumerate(ordered, 1):
                            for row in comparable:
                                if row[key] == value:
                                    bucket[row["category"]] = position
                    for name in metric_rank:
                        rank_totals[name] = metric_rank[name] + rate_rank[name]
                    best_sum = min(rank_totals.values())
                    balanced_cats = [
                        row["category"] for row in comparable
                        if rank_totals.get(row["category"]) == best_sum
                    ]

                if top_metric["category"] == top_rate["category"]:
                    data_text = (
                        f"按{label}，{top_metric['category']}最高（{top_metric[metric]:,.0f} 人，"
                        f"好评率 {top_rate['positive_rate_pct']}%），它同时也是好评率最高的品类。"
                    )
                else:
                    data_text = (
                        f"按{label}，{top_metric['category']}最高（{top_metric[metric]:,.0f} 人，"
                        f"好评率 {top_metric['positive_rate_pct']}%）；按好评率，"
                        f"{top_rate['category']}最高（{top_rate['positive_rate_pct']}%，"
                        f"{label} {top_rate[metric]:,.0f} 人）。"
                    )
                if len(hot) > 1 or len(liked) > 1:
                    data_text = leaders(comparable, metric, label, " 人") + "，" + leaders(
                        comparable, "positive_rate_pct", "好评率", "%"
                    ) + "。"
                if balanced_cats:
                    data_text += "两项排名合计最靠前的是" + "、".join(balanced_cats) + "。"

                if top_metric["category"] == top_rate["category"]:
                    conclusion = (
                        f"{top_metric['category']}在热度和口碑两项都领先，"
                        "两者在这个样本里指向同一个方向。"
                    )
                else:
                    conclusion = (
                        f"口碑领先的是{top_rate['category']}，热度领先的是{top_metric['category']}；"
                        "两类冠军不重合，说明“口碑好”和“玩的人多”不是同一个维度。"
                    )
                if len(hot) > 1 or len(liked) > 1:
                    conclusion = f"{label}第一为{'、'.join(hot)}，好评率第一为{'、'.join(liked)}。存在并列第一。"
                head = max(
                    (r for r in rows if r.get("share_pct") is not None),
                    key=lambda r: r["share_pct"], default=None,
                )
                if head:
                    if head["share_pct"] >= 50:
                        conclusion += (
                            f"{head['category']}的在线尤其依赖头部：{head['leader']} 一款占 "
                            f"{head['share_pct']}%。"
                        )
                    else:
                        conclusion += (
                            f"头部集中度最高的是{head['category']}，"
                            f"{head['leader']}占 {head['share_pct']}%。"
                        )
                if balanced_cats:
                    top_names = set(hot + liked)
                    prefix = "两项兼顾的是" + "、".join(balanced_cats)
                    if all(name not in top_names for name in balanced_cats):
                        # 兼顾项没有拿到任何单项第一时，直接写出它在两项里的名次：
                        # 这既说明它凭什么“两项兼顾”，也避免“不是单项第一”的否定说法；
                        # 名次随当前指标、轮次和品类筛选实时计算，切换任意标签后都成立。
                        if len(balanced_cats) == 1:
                            name = balanced_cats[0]
                            detail = f"{label}第 {metric_rank[name]}、好评率第 {rate_rank[name]}"
                        else:
                            detail = "；".join(
                                f"{name}（{label}第 {metric_rank[name]}、好评率第 {rate_rank[name]}）"
                                for name in balanced_cats
                            )
                        conclusion += prefix + "：" + detail + "。"
                    else:
                        notes = []
                        for name in balanced_cats:
                            if name in hot and name in liked:
                                notes.append(f"{name}同时是两项第一")
                            elif name in hot:
                                notes.append(f"{name}同时是{label}第一")
                            elif name in liked:
                                notes.append(f"{name}同时是好评率第一")
                            else:
                                notes.append(
                                    f"{name}（{label}第 {metric_rank[name]}、"
                                    f"好评率第 {rate_rank[name]}）"
                                )
                        conclusion += prefix + "，其中" + "；".join(notes) + "。"

                metric_note = (
                    "当前按平均在线，头部单品会抬高品类热度；切到在线中位数可看典型游戏的体量。"
                    if metric == "avg_online" else
                    "当前按在线中位数，能减少头部单品的影响，但看不到头部对总量的贡献。"
                )
                judgment = (
                    "这是同一时点的品类横截面，不是开发某类后的收益预测。品类标签并不互斥，"
                    "同一游戏可进入多个品类。" + metric_note +
                    " 口碑是样本评论的好评占比，不能替代留存、销量或用户画像。"
                )
                if balanced_cats:
                    direction = (
                        "若面向大众立项，先把" + "、".join(balanced_cats) +
                        "当作优先验证方向：做小规模可玩原型，用口碑与典型游戏在线（看中位数）"
                        "设验收线，再对照头部竞品。"
                    )
                    if len(liked) == 1 and top_rate["category"] not in balanced_cats:
                        direction += (
                            f"{top_rate['category']}可作为高口碑垂类备选，"
                            "同时验证付费规模与获客成本。"
                        )
                else:
                    direction = (
                        f"如果当前只有一个品类可比较，先把它作为待验证方向而不是定论；"
                        "补采同类竞品与更多在线观测后再决定研发投入。"
                    )
                chart_analysis = analysis_section(
                    data_text, conclusion, judgment, direction
                )

        return {
            "rows": rows, "metric": metric, "insight": text, "analysis": chart_analysis,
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
        corr = raw_correlation(games)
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
        if len(games) and uniform is None:
            text += " 相关系数只说明线性关联，不能推断调价效果。"
        bands = []
        band_key = games.分析价.map(price_band)
        for key, name in list(config.PRICE_BANDS.items())[1:]:
            sub = games[band_key.eq(key)]
            bands.append({"label": name.replace("现价", column), "count": len(sub),
                          "rate": round(float(sub.好评率.mean()), 1) if len(sub) else None})
        paid_bands = [
            band for band in bands
            if band["count"] and band["rate"] is not None and band["label"] != "免费"
        ]
        if paid_bands and uniform is None:
            best_band = max(paid_bands, key=lambda band: (band["rate"], band["count"]))
            others = [band for band in paid_bands if band is not best_band]
            bands_insight = (
                f"付费档中「{best_band['label']}」平均好评率最高："
                f"{best_band['rate']}%（{best_band['count']} 款）"
            )
            if others:
                bands_insight += "；" + "，".join(
                    f"{band['label']} {band['rate']}%" for band in others
                )
            bands_insight += "。"
            free = next(
                (band for band in bands if band["label"] == "免费" and band["count"] and band["rate"] is not None),
                None,
            )
            if free:
                bands_insight += f"免费组为 {free['rate']}%（{free['count']} 款）。"
            bands_insight += " 每款游戏权重相同；相关不等于因果。"
        elif uniform is not None:
            bands_insight = "当前价格没有差异，无法比较价格档。"
        else:
            bands_insight = "当前筛选范围内没有足够的价格档样本。"

        discounted = int(games["折扣(%)"].gt(0).sum())
        cat_rows = [
            {"category": c, "count": len(g), "r": correlation(g),
             "rate": round(float(g.好评率.mean()), 1) if len(g) else None}
            for c, g in groups(games, scope["categories"])
        ]
        free = next(
            (band for band in bands
             if band["label"] == "免费" and band["count"] and band["rate"] is not None),
            None,
        )
        if games.empty:
            price_analysis = analysis_section(
                f"当前筛选范围内没有同时具备{column}和评价的游戏，散点图没有数据。",
                f"没有数据，无法判断{column}与好评率的关系。",
                "这是筛选后没有样本，不代表价格与口碑无关。",
                "先放宽筛选条件再分析；不要用空样本做定价决策。",
            )
        elif uniform is not None:
            price_analysis = analysis_section(
                f"{len(games)} 款游戏的{column}均为 ¥{uniform:.2f}，平均好评率 "
                f"{games.好评率.mean():.1f}%；所有点落在同一价格上。",
                "同价样本只能显示口碑差异，不能回答价格高低是否影响评价。",
                "价格没有变化，相关系数不适用；同价组里仍可能混合不同品类和品质。",
                "若评估定价，需要纳入不同价位的同类游戏；当前数据更适合比较玩法与口碑。",
            )
        elif corr is None:
            price_analysis = analysis_section(
                f"{len(games)} 款游戏同时有{column}和好评率，但样本不足三款或数值没有变化，"
                "无法估计相关系数。",
                f"样本不足以判断{column}与好评率的关系。",
                "不是相关为零，而是当前样本没有提供可估计的变异。",
                "放宽价格、品类或年份筛选后再看；不要把这组数据当成定价依据。",
            )
        else:
            price_min = float(games.分析价.min())
            price_max = float(games.分析价.max())
            strength = "很弱" if abs(corr) < .2 else "中等" if abs(corr) < .5 else "较强"
            data_text = (
                f"{len(games)} 款游戏同时有{column}和好评率，{column}范围 "
                f"¥{price_min:,.2f}–¥{price_max:,.2f}；Pearson r = {corr:.3f}。"
            )
            if basis == "current" and discounted:
                data_text += f"其中 {discounted} 款有折扣。"
            if abs(corr) < .005:
                conclusion = (
                    "线性相关系数接近 0，价格高低与好评率几乎看不出线性关系；"
                    "既不能判断“越贵越好”，也不能断言降价能换好评。"
                )
            elif abs(corr) < .2:
                conclusion = (
                    "线性关系" + ("为正" if corr > 0 else "为负") +
                    f"但{strength}，说明价格高低只能对应很少的口碑差异；"
                    "本样本既不支持“越贵越好”，也不足以断言降价就能换好评。"
                )
            elif corr < 0:
                conclusion = (
                    f"价格更高的游戏，好评率有{strength}的下降倾向；"
                    "但这是样本内的线性关联，不能当成调价效果。"
                )
            else:
                conclusion = (
                    f"价格更高的游戏，好评率有{strength}的上升倾向；"
                    "但这是样本内的线性关联，不能当成涨价就能提升口碑的证据。"
                )
            r2 = corr * corr * 100
            if r2 >= 10:
                explained = (
                    f"r²≈{r2:.1f}%，在本样本内线性关系能解释约 {r2:.1f}% 的好评率差异"
                    + ("，仍有大部分差异未被这个线性关系解释。" if r2 < 50 else "。")
                )
            else:
                explained = f"r²≈{r2:.1f}%，线性关系能解释的差异很少。"
            judgment = (
                explained +
                "这是一轮采样的横截面，不是调价实验；品类、品质、折扣、受众和上线时间"
                "会一起影响价格与口碑。"
            )
            if len(games) < 10:
                judgment += (
                    f"当前只有 {len(games)} 款样本，r 和 r² 对个别点敏感，不能视为总体规律。"
                )
            split = [row for row in cat_rows if row["r"] is not None and row["count"] >= 10]
            if len(split) >= 2:
                extreme = max(split, key=lambda row: abs(row["r"]))
                signs = {1 if row["r"] > 0 else -1 for row in split if row["r"] != 0}
                if len(signs) > 1:
                    direction_note = "不同品类的相关方向并不一致。"
                elif signs:
                    direction_note = "可估计的品类相关方向一致，但各品类的 r 仍应分别解读。"
                else:
                    direction_note = "各品类的 r 都在 0 附近，未见稳定的线性方向。"
                judgment += (
                    f"按品类拆开后，{extreme['category']}的绝对相关最强"
                    f"（r = {extreme['r']:.3f}，{extreme['count']} 款）；{direction_note}"
                )
            elif len(split) == 1:
                only = split[0]
                judgment += (
                    f"按品类拆开后，只有{only['category']}达到 10 款样本门槛并可估计"
                    f"（r = {only['r']:.3f}，{only['count']} 款），"
                    "没有第二个品类可作方向或强度对照。"
                )
            direction_text = (
                f"不要用这个 r 直接决定涨价或降价。研发上先把内容完成度和首发稳定性做好，"
                "再把定价当作独立假设：按品类分层，用相邻价位做小范围测试，"
                "同时观察愿望单转化、退款、销量和后续好评。"
            )
            price_analysis = analysis_section(
                data_text, conclusion, judgment, direction_text
            )

        if len(games) == 0:
            bands_analysis = analysis_section(
                "当前范围没有可比较的价格档样本。",
                "无法比较不同价格档的平均好评率。",
                "空筛选不代表某一价格档的口碑更差。",
                "先放宽筛选条件，再进行定价研究。",
            )
        elif uniform is not None:
            bands_analysis = analysis_section(
                f"当前 {len(games)} 款游戏的{column}相同，只能放在同一个价格档里看。",
                "没有多个价格档，不能比较档位差异。",
                "同价样本不能回答“定价多少更合适”。",
                "需要不同价位的样本，或直接做小范围价格测试。",
            )
        elif not paid_bands:
            if free:
                data_text = f"当前只有免费组有可比数据：{free['rate']}%（{free['count']} 款）。"
            else:
                data_text = "当前范围没有足够的付费档样本，无法比较平均好评率。"
            bands_analysis = analysis_section(
                data_text,
                "没有付费档之间的对照，不能判断哪一个付费价格带更合适。",
                "免费组只代表当前这批样本，不能推断免费模式整体更好。",
                "若要决定免费或买断，先补齐付费档样本，再分别验证变现方式。",
            )
        else:
            ranked = sorted(paid_bands, key=lambda band: (-band["rate"], -band["count"]))
            leader = ranked[0]
            data_text = "付费档平均好评率从高到低：" + "；".join(
                f"「{band['label']}」{band['rate']}%（{band['count']} 款）"
                for band in ranked
            ) + "。"
            if free:
                data_text += f"免费组为 {free['rate']}%（{free['count']} 款）。"

            if len(ranked) >= 2:
                gap = leader["rate"] - ranked[1]["rate"]
                if gap == 0:
                    conclusion = "按展示精度，最高付费档并列，无法据此判断哪一档更优。"
                elif gap <= 3:
                    conclusion = (
                        f"最高与次高只差 {gap:.1f} 个百分点，领先幅度不大；"
                        f"「{leader['label']}」只是略占优，不能据此锁定唯一价格。"
                    )
                else:
                    conclusion = (
                        f"「{leader['label']}」比次高档高 {gap:.1f} 个百分点，"
                        "价格档之间的差异更明显。"
                    )
                highest_price = paid_bands[-1]
                if highest_price["rate"] < leader["rate"]:
                    conclusion += (
                        f" 最高价档「{highest_price['label']}」为 {highest_price['rate']}%，"
                        "低于好评率最高的档，看不出“越贵口碑越好”。"
                    )
                else:
                    conclusion += " 最高价档同时也是最高好评率档，但样本仍只是相关。"
            else:
                conclusion = (
                    "只有一个付费档可看，无法判断相邻价格带之间的口碑差异。"
                )
            if free:
                if free["rate"] < leader["rate"]:
                    conclusion += "免费组的好评率也低于好评率最高的付费档。"
                else:
                    conclusion += "免费组并不低于最高付费档，价格之外的因素可能更重要。"

            judgment = (
                "每个游戏权重相同，不是收入加权；免费、50 元、100 元的档位边界是人为划分。"
                "同一价格档里混合了不同品类、品质和折扣，平均值也看不到档内离散度。"
                "这是横截面比较，不是价格实验。"
            )
            if len(ranked) >= 2 and gap == 0:
                direction_text = "对并列档位分别测试转化与收入，补充样本后再做定价决策。"
                bands_insight = data_text + conclusion
            elif len(ranked) >= 2:
                direction_text = (
                    f"若走付费买断，把「{leader['label']}」作为首发优先验证带，"
                    "并选相邻档做对照；用真实转化、退款、好评和收入确认，而不是只看均分差。"
                )
                if free:
                    direction_text += (
                        "若考虑免费，先单独验证内购或 DLC 的变现，"
                        "不要把免费组的好评直接当成收入结论。"
                    )
            else:
                direction_text = (
                    "补齐相邻付费档的同类游戏样本，再验证价格变化与转化、退款和口碑的关系。"
                )
            bands_analysis = analysis_section(
                data_text, conclusion, judgment, direction_text
            )

        return {
            "series": [{"name": c, "data": pts} for c, pts in series.items()],
            "x_name": column, "insight": text, "analysis": price_analysis,
            "bands_analysis": bands_analysis, "count": len(games), "r": round(corr, 3) if corr is not None else None, "uniform_price": uniform,
            "discounted": discounted,
            "paid_r": correlation(games[games.分析价 > 0]), "bands": bands, "bands_insight": bands_insight,
            "correlations": cat_rows,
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

        if g.empty:
            box_analysis = analysis_section(
                f"当前范围没有可用的{column}，箱线图没有数据。",
                "无法比较品类之间的价格分布。",
                "空结果来自筛选条件，不代表该品类没有价格差异。",
                "先放宽筛选条件，再做品类价格定位。",
            )
        elif g[column].nunique() == 1:
            box_analysis = analysis_section(
                f"{len(g)} 款游戏的{column}都为 ¥{g[column].iloc[0]:.2f}，价格没有差异。",
                "没有不同的价格，画不出有意义的箱线图，也无法比较品类价格带。",
                "这是同价样本，不能说明品类之间没有定价差异。",
                "若要比较品类定位，纳入不同价位的游戏后再看。",
            )
        elif not boxes:
            box_analysis = analysis_section(
                "当前没有任何品类达到 5 款有价格的游戏，箱线图被隐藏。",
                "样本不足，无法比较品类价格分布。",
                "这是每个品类的样本门槛，不是品类没有价格数据。",
                "放宽筛选条件或补充样本后，再判断各品类的价格带。",
            )
        else:
            ordered = sorted(
                [{"category": c, "box": box, "count": n}
                 for c, box, n in zip(cats, boxes, counts)],
                key=lambda row: row["box"][2],
            )
            lowest, highest = ordered[0], ordered[-1]
            if len(ordered) == 1:
                data_text = (
                    f"只有「{lowest['category']}」达到 5 款门槛：中位{column} "
                    f"¥{lowest['box'][2]:,.2f}，中间 50% 为 ¥{lowest['box'][1]:,.2f}–"
                    f"¥{lowest['box'][3]:,.2f}（{lowest['count']} 款）。"
                )
                conclusion = "当前只有一个品类可比较，无法判断品类间的价格带差异。"
            else:
                data_text = (
                    f"{len(ordered)} 个至少有 5 款样本的品类中，{highest['category']}的中位{column}"
                    f"最高：¥{highest['box'][2]:,.2f}（中间 50% 为 ¥{highest['box'][1]:,.2f}–"
                    f"¥{highest['box'][3]:,.2f}，{highest['count']} 款）；"
                    f"{lowest['category']}最低：¥{lowest['box'][2]:,.2f}"
                    f"（¥{lowest['box'][1]:,.2f}–¥{lowest['box'][3]:,.2f}，{lowest['count']} 款）。"
                )
                low_mid, high_mid = lowest["box"][2], highest["box"][2]
                gap_pct = (high_mid - low_mid) * 100 / low_mid if low_mid > 0 else None
                advice = "定价要先匹配目标品类的内容体量和玩家预期，不能套用全站统一价格。"
                if high_mid == low_mid:
                    conclusion = (
                        f"中位{column}最高与最低相同（均为 ¥{high_mid:,.2f}），"
                        "看不出品类价格带差异。" + advice
                    )
                elif gap_pct is not None and gap_pct < 10:
                    conclusion = (
                        f"中位{column}最高的是{highest['category']}（¥{high_mid:,.2f}），"
                        f"最低的是{lowest['category']}（¥{low_mid:,.2f}），仅相差 {gap_pct:.1f}%；"
                        "不能据此认定品类价格带明显分层。" + advice
                    )
                else:
                    ratio_text = (
                        f"最高中位价约为最低的 {high_mid / low_mid:.1f} 倍。"
                        if low_mid > 0 else "最低中位价为 0，无法计算倍率。"
                    )
                    conclusion = (
                        f"中位{column}最高的是{highest['category']}（¥{high_mid:,.2f}），"
                        f"最低的是{lowest['category']}（¥{low_mid:,.2f}）。"
                        + ratio_text + advice
                    )

            judgment = (
                "箱线只描述样本分布，不说明价格合理或能卖得动。每个品类至少要有 5 款才展示，"
                "但组内仍混合了制作规模、品牌和上线年份；箱体取中间 50%，须线取最小值和最大值。"
                "样本来自榜单头部，不是全市场价格普查。"
            )
            if len(ordered) == 1:
                direction_text = (
                    "先放宽筛选并补采同品类竞品，再做价格带判断。"
                )
            else:
                direction_text = (
                    f"研发投入要匹配品类价格锚点：做{lowest['category']}时，可先把约 "
                    f"¥{lowest['box'][2]:,.0f} 作为竞品访谈的起点，重点验证核心循环和内容成本；"
                    f"做{highest['category']}时，需要先证明内容规模、品质或品牌足以支撑 "
                    f"¥{highest['box'][2]:,.0f} 级的价格。上线前按目标品类拆解 3 至 5 款直接竞品"
                    "并做支付意愿测试，不要套用全站中位价。"
                )
            box_analysis = analysis_section(
                data_text, conclusion, judgment, direction_text
            )

        return {"categories": cats, "boxes": boxes, "counts": counts, "column": column, "insight": text,
                "analysis": box_analysis,
                "story": story(text, "箱体表示中间 50% 的价格，须线表示极值。仅展示至少 5 款的品类。")}

    def year_heatmap(self, scope, mode="median"):
        games = scope["games"].dropna(subset=["发行年份"])
        period = release_groups(games.发行年份)
        buckets = period.cat.categories.tolist()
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
                    cells.append([x, y, value, len(sub), median, round(float(sub.好评率.mean()), 1) if sub.好评率.notna().any() else None, len(online)])
        old = int(games.发行年份.le(2022).sum())
        text = (f"有发行年份的 {len(games)} 款中，{old} 款于 2022 年及以前发行（{ratio(old, len(games))}%）。"
                if len(games) else "此范围内没有可用的发行年份。")
        if len(games):
            if mode == "median":
                reliable = [cell for cell in cells if cell[6] >= 3]
                if reliable:
                    best = max(reliable, key=lambda cell: (cell[4], cell[3]))
                    text += (
                        f" 在至少有 3 款在线观测的格子里，{scope['categories'][best[1]]}的"
                        f"「{buckets[best[0]]}」发行组中位在线最高（{best[4]:,.0f} 人，{best[6]} 款有观测）。"
                    )
            else:
                counts_by_period = period.value_counts()
                if len(counts_by_period):
                    text += (
                        f" 样本量最大的发行组是「{counts_by_period.idxmax()}」"
                        f"（{int(counts_by_period.max())} 款）。"
                    )
            text += " 这是同一轮内不同发行组的横截面，不能说明同款游戏随年龄的变化。"

        year_prefix = (
            f"有发行年份的 {len(games)} 款中，{old} 款于 2022 年及以前发行"
            f"（{ratio(old, len(games))}%）。"
            if len(games) else
            "当前范围没有可用的发行年份。"
        )
        if len(games) == 0:
            heat_analysis = analysis_section(
                "当前范围没有可用的发行年份，热力图没有数据。",
                "无法判断发行年份与品类热度或样本量的关系。",
                "缺少发行年份不等于没有样本，先补数据再比较。",
                "补全发行年份后再看；不要用空格子判断某个年份不值得进入。",
            )
        elif mode == "median":
            reliable = [
                cell for cell in cells
                if cell[6] >= 3 and cell[4] is not None
            ]
            if reliable:
                best = max(reliable, key=lambda cell: (cell[4], cell[3]))
                best_category = scope["categories"][best[1]]
                best_period = buckets[best[0]]
                data_text = (
                    year_prefix +
                    f" 在至少有 3 款在线观测的 {len(reliable)} 个格子里，{best_category}的"
                    f"「{best_period}」发行组中位在线最高：{best[4]:,.0f} 人"
                    f"（{best[3]} 款游戏，{best[6]} 款有在线观测）。"
                )
                conclusion = (
                    f"{best_category} × {best_period} 是这张图里最可靠的最高格；"
                    "它说明这个组合中的典型游戏在线较高，但不等同于所有该品类游戏都能达到。"
                )
                direction_text = (
                    f"若准备切入{best_category}，可把「{best_period}」组的 "
                    f"{best[4]:,.0f} 人中位在线当作样本内的竞争门槛，而不是收益承诺。"
                    "研发上先做可玩原型和小规模测试，再用同款多轮在线与留存验证能否维持；"
                    "横截面不能证明“越新越热”。"
                )
            else:
                data_text = year_prefix + " 但没有任何格子达到“至少 3 款在线观测”的门槛。"
                conclusion = "没有足够可靠的格子，不能判断哪一个发行组更热。"
                direction_text = (
                    "先补采在线观测，再用同款多轮数据验证发行年份的作用；"
                    "不要用不足 3 款观测的格子立项。"
                )
            judgment = (
                "每格是同一轮中不同发行组的中位在线，不是同一款游戏随年龄的变化。"
                "只有至少 3 款在线观测的格子才用于判断，星号表示不足；新作组受首发窗口影响，"
                "老游戏组可能有幸存者偏差，多标签游戏还会在多个品类各计一次。"
            )
            heat_analysis = analysis_section(
                data_text, conclusion, judgment, direction_text
            )
        else:
            counts_by_period = period.value_counts()
            if len(counts_by_period):
                top_period = str(counts_by_period.idxmax())
                top_count = int(counts_by_period.max())
                data_text = (
                    year_prefix +
                    f" 按游戏去重后，样本量最大的发行组是「{top_period}」"
                    f"（{top_count} 款，占带年份样本的 {ratio(top_count, len(games))}%）。"
                )
                conclusion = (
                    f"发行年份样本向「{top_period}」集中，这张图主要反映研究名单的样本构成；"
                    "格子里的游戏数不是市场热度或机会大小。"
                )
                direction_text = (
                    "不要把某个年份或品类的样本多直接当作拥挤或机会。立项前要补全市场供给量、"
                    "销量、收入和成本，并切回“在线中位数”检验需求；"
                    "要判断新作窗口，还需同款后续数据。"
                )
            else:
                data_text = year_prefix
                conclusion = "当前没有足够的发行组样本可供比较。"
                direction_text = "先补全发行年份和样本，再判断各发行组的机会。"
            judgment = (
                "计数模式中的每个格子是所选样本里的游戏数。多标签游戏会在多个品类各计一次，"
                "所以行或列相加可能超过游戏总数；样本来自头部榜单，不是全市场供给。"
            )
            heat_analysis = analysis_section(
                data_text, conclusion, judgment, direction_text
            )

        return {
            "x": buckets, "y": scope["categories"], "data": cells, "mode": mode,
            "max": max([1] + [c[2] for c in cells]), "insight": text, "analysis": heat_analysis,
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
                f"{overall['decreased']} 款下降、{overall['unchanged']} 款持平；"
                f"逐款在线变化中位数为 {overall['delta']:+,.1f} 人。")
        return {"waves": waves, "rows": rows, "paired": len(games), "overall": overall, "insight": text}

    def monthly_trend(self, scope):
        rev = self.reviews_in(scope).dropna(subset=["评测日期"])
        if rev.empty:
            return {
                "months": [], "insight": "没有可用的评论样本。",
                "analysis": analysis_section(
                    "当前筛选范围没有带日期的评论，月度图没有数据。",
                    "无法判断评论数量的月度分布或好评率变化。",
                    "没有评论日期不等于玩家没有反馈，可能是筛选后无样本。",
                    "先放宽筛选或补充评论数据，再做月度观察。",
                ),
            }
        end = self.reviews["评测日期"].max().to_period("M")
        idx = pd.period_range(end=end, periods=18, freq="M")
        grouped = rev.groupby(rev.评测日期.dt.to_period("M")).是否好评.agg(["size", "sum"])
        grouped = grouped.reindex(idx, fill_value=0)
        counts = grouped["size"].tolist()
        rates = [ratio(p, c) if c >= 10 else None for p, c in zip(grouped["sum"], counts)]
        total = sum(counts)
        two_share = ratio(sum(counts[-2:]), total)
        if total:
            recent_text = (
                "样本集中在近期，不能据此推断长期趋势。"
                if two_share is not None and two_share >= 50 else
                "最后两个月的评论占比不足一半，不能据此推断长期趋势。"
            )
            text = f"图中覆盖 {total:,} 条评论，最后两个月占 {two_share}%。 {recent_text}"
        else:
            text = "近 18 个月无评论。"
        months = [str(p) for p in idx] if total else []
        if total:
            peak_index = max(range(len(counts)), key=lambda i: counts[i])
            data_text = (
                f"近 18 个月共 {total:,} 条有日期的评论，峰值在 {months[peak_index]}"
                f"（{counts[peak_index]:,} 条）；最后两个月合计占 {two_share}%。"
            )
            valid_rates = [
                rate for rate in rates if rate is not None
            ]
            if valid_rates:
                last_rate = (
                    f"末月为 {rates[-1]:.1f}%。"
                    if rates[-1] is not None else "末月样本不足 10 条，不显示好评率。"
                )
                data_text += (
                    f" 月样本至少 10 条时，好评率在 {min(valid_rates):.1f}%–"
                    f"{max(valid_rates):.1f}% 之间，{last_rate}"
                )
                if len(valid_rates) == 1:
                    rate_conclusion = "；只有 1 个月达到 10 条门槛，无法判断月度好评率波动。"
                elif min(valid_rates) == max(valid_rates):
                    rate_conclusion = (
                        f"；达到 10 条门槛的 {len(valid_rates)} 个月里，好评率均为 "
                        f"{valid_rates[0]:.1f}%，没有可见的月度波动。"
                    )
                else:
                    rate_conclusion = (
                        f"；达到 10 条门槛的 {len(valid_rates)} 个月里，好评率在 "
                        f"{min(valid_rates):.1f}%–{max(valid_rates):.1f}% 之间，"
                        "存在月度差异，但不能据此判断长期趋势。"
                    )
            else:
                rate_conclusion = "；但月样本不足以判断好评率变化。"
            if two_share is not None and two_share >= 50:
                volume_conclusion = (
                    f"评论量主要集中在最后两个月（{two_share}%）；这首先是近期样本窗口"
                    "（每款截取最近 100 条）的结果，不能读成玩家兴趣在快速上升"
                )
            elif peak_index >= len(counts) - 2:
                volume_conclusion = (
                    f"最后两个月合计占 {two_share}%，峰值出现在 {months[peak_index]}"
                    f"（{counts[peak_index]:,} 条）；近期样本较多不等于玩家兴趣在持续上升"
                )
            else:
                volume_conclusion = (
                    f"评论量并未集中在最后两个月（合计 {two_share}%），峰值出现在 "
                    f"{months[peak_index]}（{counts[peak_index]:,} 条）；"
                    "不能把样本窗口内的月度起伏读成玩家兴趣在持续上升"
                )
            trend_analysis = analysis_section(
                data_text,
                volume_conclusion + rate_conclusion,
                "每款游戏只取最近 100 条评论，最近月份天然更容易累积样本，末月只到 12 月 3 日；"
                "月样本少于 10 条不显示好评率。不同月份的游戏构成会变化，单月好评率是混合值，"
                "不能当作同一批游戏的口碑趋势。",
                "把这张图当近期口碑脉搏：先处理最新评论暴露的问题，再记录版本更新时间，"
                "连续跟踪同款游戏至少 3 个月的好评率、在线与留存。要判断长期趋势，"
                "需要完整日期范围与同款重复观测，而不是这张被截断的样本。",
            )
        else:
            trend_analysis = analysis_section(
                "近 18 个月没有可用评论。",
                "无法判断评论数量与好评率的变化。",
                "这可能来自筛选条件或评论日期缺失，不代表整体市场无评论。",
                "调整筛选或补充数据后再观察，不要据空图判断趋势。",
            )
        return {"months": months, "counts": counts, "positive": rates,
                "insight": text, "analysis": trend_analysis,
                "story": story(text, "每款截取近期评论，最后一月只到 12 月 3 日。月样本不足 10 条不计算好评率。")}

    def word_freq(self, scope, sentiment="all"):
        return word_profile(self.reviews_in(scope), sentiment)

    def project_summary(self):
        """全量口径的甲方三问，结果按 DataStore 实例缓存一次。

        样本在服务启动时已一次性读入内存，且本方法固定全量口径不随筛选变化，
        因此重复请求可直接复用首次计算结果（含分词结果）；返回浅拷贝避免
        Flask 视图写入 chart 字段时污染缓存。
        """
        if self._project_summary_cache is None:
            with self._project_summary_lock:
                if self._project_summary_cache is None:
                    self._project_summary_cache = self._compute_project_summary()
        return dict(self._project_summary_cache)

    def _compute_project_summary(self):
        """按完整分析样本实时计算答案与证据，不作写死的结论。"""
        scope = self.filter_scope()
        categories = self.category_profile(scope, (), "avg_online")
        comparison = self.comparison(scope)
        current = self.price_review(scope, "current", False)
        original = self.price_review(scope, "original", False)

        # 类型：好评率、平均在线、在线中位数、两轮逐款增幅中位数四项分别排名，
        # 取秩和最小者；平手时再看中位在线和好评率。
        paired = {row["category"]: row for row in comparison["rows"] if row["category"]}
        candidates = []
        for row in categories["rows"]:
            pair = paired.get(row["category"])
            if pair is None or any(
                row.get(key) is None for key in ("positive_rate_pct", "avg_online", "median_online")
            ) or pair.get("delta") is None:
                continue
            candidates.append({
                "category": row["category"],
                "positive_rate_pct": row["positive_rate_pct"],
                "avg_online": row["avg_online"],
                "median_online": row["median_online"],
                "delta": pair["delta"],
            })
        for field in ("positive_rate_pct", "avg_online", "median_online", "delta"):
            ordered = sorted({row[field] for row in candidates}, reverse=True)
            ranks = {value: index + 1 for index, value in enumerate(ordered)}
            for row in candidates:
                row.setdefault("ranks", {})[field] = ranks[row[field]]
        for row in candidates:
            row["rank_sum"] = sum(row["ranks"].values())
        if candidates:
            best_sum = min(row["rank_sum"] for row in candidates)
            winners = [row for row in candidates if row["rank_sum"] == best_sum]
            leaders = "、".join(row["category"] for row in winners)
            lead = min(winners, key=lambda row: (-row["median_online"], -row["positive_rate_pct"]))
            type_summary = (
                f"{leaders}在好评率、平均在线、在线中位数和两轮逐款增幅中位数四项综合排名中领先；"
                f"好评率 {lead['positive_rate_pct']}%，平均在线 {lead['avg_online']:,.0f} 人，"
                f"在线中位数 {lead['median_online']:,.0f} 人，逐款增幅中位数 {lead['delta']:+,.0f} 人。"
            )
            type_headline = leaders
        else:
            type_headline = "暂无足够样本"
            type_summary = "当前完整样本不足以比较六品类的口碑与两轮在线变化。"

        # 价格：只在付费档中比较平均好评率，再用原价口径复核并提示相关不等于因果。
        def best_paid_band(bands):
            eligible = [
                band for band in bands
                if band["count"] and band["rate"] is not None and band["label"] != "免费"
            ]
            return max(eligible, key=lambda band: (band["rate"], band["count"])) if eligible else None

        best_band = best_paid_band(current["bands"])
        original_band = best_paid_band(original["bands"])
        if best_band:
            paid_bands = [
                band for band in current["bands"]
                if band["count"] and band["rate"] is not None and band["label"] != "免费"
            ]
            others = [band for band in paid_bands if band is not best_band]
            tied = [b["label"] for b in paid_bands if b["rate"] == best_band["rate"]]
            price_headline = "、".join(tied)
            price_summary = (
                f"付费档中「{best_band['label']}」的平均好评率最高："
                f"{best_band['rate']}%（{best_band['count']} 款）"
            )
            if others:
                price_summary += "；" + "，".join(
                    f"{band['label']} {band['rate']}%" for band in others
                )
            price_summary += "。"
            free = next(
                (band for band in current["bands"]
                 if band["label"] == "免费" and band["count"] and band["rate"] is not None),
                None,
            )
            if free:
                price_summary += f"免费组为 {free['rate']}%（{free['count']} 款）。"
            if current["r"] is not None:
                strength = "很弱" if abs(current["r"]) < .2 else "中等" if abs(current["r"]) < .5 else "较强"
                price_summary += (
                    f" 全样本相关系数 r = {current['r']:.3f}，只能说明{strength}相关，不能推断调价效果。"
                )
            if len(tied) > 1:
                price_summary = current["bands_insight"]
            if original_band:
                original_names = "、".join(b["label"] for b in original["bands"]
                                          if b["label"] != "免费" and b["rate"] == original_band["rate"])
                price_summary += (
                    f" 按原价口径复核，最高档为「{original_names}」"
                    f"（{original_band['rate']}%）。"
                )
        else:
            price_headline = "暂无足够样本"
            price_summary = "当前完整样本不足以比较付费档的好评率。"

        # 游戏：只在高口碑且两轮在线都高于中位数、第二轮继续上升的样本里点名。
        games = scope["games"].dropna(subset=["好评率", "wave1", "wave2"]).copy()
        wave1_median = float(games["wave1"].median()) if len(games) else None
        wave2_median = float(games["wave2"].median()) if len(games) else None
        picks = games.iloc[0:0]
        if wave1_median is not None and wave2_median is not None:
            picks = games[
                games["好评率"].ge(90)
                & games["wave1"].gt(wave1_median)
                & games["wave2"].gt(wave2_median)
                & games["wave2"].gt(games["wave1"])
            ].sort_values(["wave2", "好评率", "游戏名称"], ascending=[False, False, True]).head(2)
        if len(picks):
            names = "、".join(picks["游戏名称"].tolist())
            details = "；".join(
                f"{row['游戏名称']}：{row['好评率']:.1f}% 好评，"
                f"{int(row['wave1']):,} → {int(row['wave2']):,} 人"
                for _, row in picks.iterrows()
            )
            game_summary = (
                f"筛选规则：好评率 ≥ 90%，两轮在线均高于全样本中位数"
                f"（{wave1_median:,.1f} → {wave2_median:,.1f} 人），且第二轮继续上升。"
                f"按第二轮在线排序取前 {len(picks)} 名：{details}。"
            )
            game_headline = names
        else:
            game_headline = "暂无同时满足双高条件的样本"
            game_summary = (
                "完整样本中没有同时满足好评率 ≥ 90%、两轮在线高于中位数且第二轮上升的游戏，"
                "因此不在这里点名推荐。"
            )

        if not comparison["paired"]:
            game_headline = "暂无两轮配对数据"
            game_summary = "缺少两轮共同观测，暂不能按双高规则推荐游戏。"
        answers = [
            {
                "id": "game", "label": "01 · 游戏选择",
                "question": "什么游戏更适合大众？",
                "headline": game_headline, "summary": game_summary,
                "jump": "category", "link_label": "查看品类分析 →",
            },
            {
                "id": "price", "label": "02 · 价格策略",
                "question": "什么价格更符合大众需求？",
                "headline": price_headline, "summary": price_summary,
                "jump": "price", "link_label": "查看价格分析 →",
            },
            {
                "id": "type", "label": "03 · 类型机会",
                "question": "什么类型更吸引大众？",
                "headline": type_headline, "summary": type_summary,
                "jump": "category", "link_label": "查看品类分析 →",
            },
        ]
        support = []
        overall = comparison.get("overall")
        if overall:
            support.append({
                "label": "两轮在线",
                "text": (
                    f"配对的 {overall['count']} 款游戏中，{overall['increased']} 款上升、"
                    f"{overall['decreased']} 款下降、{overall['unchanged']} 款持平；"
                    f"逐款变化中位数为 {overall['delta']:+,.1f} 人。"
                    "两次采样时刻不同，只能说明这两个时点的差异，不能外推长期趋势。"
                ),
            })

        voices = self.word_freq(scope, "all")
        positive = voices["groups"]["positive"]
        negative = voices["groups"]["negative"]
        topics = [
            topic for topic in voices["topics"]
            if topic["positive"] is not None and topic["negative"] is not None
        ]
        negative_gaps = sorted(
            topics, key=lambda topic: topic["negative"] - topic["positive"], reverse=True
        )
        positive_gaps = sorted(
            topics, key=lambda topic: topic["positive"] - topic["negative"], reverse=True
        )
        negative_parts = [
            f"「{topic['term']}」（差评 {topic['negative']}% / 好评 {topic['positive']}%）"
            for topic in negative_gaps[:2] if topic["negative"] > topic["positive"]
        ]
        positive_parts = [
            f"「{topic['term']}」（好评 {topic['positive']}% / 差评 {topic['negative']}%）"
            for topic in positive_gaps[:1] if topic["positive"] > topic["negative"]
        ]
        if positive["count"] and negative["count"] and topics:
            voice_text = (
                f"有效简中评论 {voices['sample_reviews']:,} 条，"
                f"其中好评 {positive['count']:,} 条、差评 {negative['count']:,} 条。"
                "对照固定主题词的提及评论占比："
            )
            if negative_parts:
                voice_text += "差评组更常提" + "、".join(negative_parts) + "；"
            if positive_parts:
                voice_text += "好评组更常提" + "、".join(positive_parts) + "；"
            voice_text += "词频只表示被提及的比例，不等同于情感强度。"
        else:
            voice_text = "当前样本没有足够的中文评论进行口碑对照。"
        support.append({"label": "玩家口碑", "text": voice_text})

        recommendations = [
            (
                f"类型：优先验证{type_headline}。用同类中位在线而不是头部单品的峰值来估算市场体量，"
                "并结合成本与竞品供给复核。"
            ),
            (
                f"定价：先验证「{price_headline}」；把相邻付费档作为对照，通过小范围测试确认"
                "价格与口碑、转化的关系，不能把相关当因果。"
            ),
            (
                f"游戏参照：把 {game_headline} 当作口碑与两轮在线双高的样本参照，不直接照搬名单；"
                "上线前补做同类竞品、成本与真实用户访谈。"
            ),
        ]
        if not comparison["paired"]:
            recommendations = [recommendations[1], "先补齐两轮在线观测，再比较类型和代表游戏。"]
        if negative_parts:
            second_terms = [part.split("（", 1)[0] for part in negative_parts]
            recommendations.append(
                "口碑排查：优先核查差评中更常被提及的" + "、".join(second_terms) +
                "相关问题，再用用户测试确认原因。"
            )
        lead = (
            f"综合完整样本，面向大众的组合指向是：类型先看{type_headline}，"
            f"付费价格带先看「{price_headline}」，样本内可重点参照 {game_headline}。"
        )
        caveat = (
            f"结论仅描述完整分析样本（{len(scope['games'])} 款、"
            f"{int(scope['games'].评论数.sum()):,} 条评论、"
            f"{int(scope['games'].现价.notna().sum())} 款有现价）。"
            "样本来自 Steam 榜单头部游戏，不是全市场抽样；好评率来自每款最多 100 条近期评论，"
            "在线人数是观测时点值，价格为采样时国区价格。“更适合大众”以样本口碑和在线热度为代理，"
            "不代表真实受众画像、销量、利润或因果。"
        )
        return {
            "scope": {
                "games": len(scope["games"]),
                "reviews": int(scope["games"].评论数.sum()),
                "valid_price_games": int(scope["games"].现价.notna().sum()),
                "waves": comparison["waves"],
            },
            "lead": lead,
            "answers": answers,
            "support": support,
            "recommendations": recommendations,
            "caveat": caveat,
        }

    def online_snapshot(self):
        hist = self.global_history
        labels = hist["stat_time"].astype(str).tolist()
        values = hist["online_users"].astype(int).tolist()
        if values:
            peak = values.index(max(values))
            low = values.index(min(values))
            text = f"全站观测峰值为 {values[peak]:,} 人，出现在 {labels[peak]}；仅为历史快照，不代表当前实时水位。"
            peak_gap = (
                (values[peak] - values[low]) * 100 / values[low] if values[low] else None
            )
            net_change = (
                (values[-1] - values[0]) * 100 / values[0] if values[0] else None
            )
            data_text = (
                f"共 {len(values)} 个观测点，覆盖 {labels[0]} 至 {labels[-1]}（北京时间）；"
                f"最高 {values[peak]:,} 人（{labels[peak]}），最低 {values[low]:,} 人"
                f"（{labels[low]}），末次 {values[-1]:,} 人。"
            )
            movement = (
                f"最高点比最低点高 {peak_gap:.1f}%"
                if peak_gap is not None else "最高与最低的差距无法计算"
            )
            if net_change is None:
                net_text = "首次的在线人数为 0，无法计算相对变化"
            elif net_change > 0:
                net_text = f"末次比首次高 {net_change:.1f}%"
            elif net_change < 0:
                net_text = f"末次比首次低 {abs(net_change):.1f}%"
            else:
                net_text = "末次与首次持平"
            conclusion = (
                f"观测期内{movement}，{net_text}；全站同时在线存在明显的时段波动。"
                "这条曲线描述的是平台活跃度，不是某一款游戏的需求。"
            )
            online_analysis = analysis_section(
                data_text, conclusion,
                f"这是 Steam 全站的历史快照，和六品类样本独立；只有 {len(values)} 个观测点，"
                f"覆盖 {labels[0][5:16]} 至 {labels[-1][5:16]} 的短窗口，"
                "既不代表当前实时水位，也不能用来推断单款游戏或品类的在线、销量。"
                "峰值出现在什么时段、为何出现，当前数据没有给出原因。",
                "做发行、测试或公告排期时，可以把高峰时段当作平台曝光参考，并在峰值前"
                "做容量与稳定性压测；但要用同款游戏的多轮在线与更新记录验证效果，"
                "不能直接用全站曲线预测单品表现。",
            )
        else:
            text = "全站历史快照暂无在线观测。"
            online_analysis = analysis_section(
                "当前没有可用的全站在线观测点。",
                "无法判断平台同时在线水平或时段波动。",
                "没有观测不等于在线人数为零。",
                "先恢复或补采历史快照，再做平台时段与容量规划。",
            )
        return {"labels": labels, "values": values, "insight": text, "analysis": online_analysis,
                "story": story(text, "每 30 分钟一个历史观测，独立于六品类样本。")}


@lru_cache(maxsize=1)
def get_store():
    return DataStore()
