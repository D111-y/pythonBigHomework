"""从清洗表复算网页的统计依据。若第二轮已采集，则同时给出配对结果。"""
import pandas as pd

if __package__:
    from .clean import CLEAN, DATA, DURATIONS, ORIGINAL, PRICE, RULE_VERSION, clean_players
else:
    import sys

    from clean import CLEAN, DATA, DURATIONS, ORIGINAL, PRICE, RULE_VERSION, clean_players
    sys.path.insert(0, str(DATA.parent))

from dashboard.services.words import word_profile


def by_category(games):
    tags = games["品类"].str.split("|", regex=False)
    return games.assign(品类=tags).explode("品类").groupby("品类", sort=False)


def correlation(games, price=PRICE):
    pairs = games[[price, "好评率"]].dropna()
    if len(pairs) < 3 or pairs.nunique().min() < 2:
        return "—"
    return f"{pairs[price].corr(pairs['好评率']):.3f}"


def comparison(games, second):
    if second is None:
        return ["当前仅有第一轮观测，暂不比较跨期变化。"]
    joined = games.merge(clean_players(second, "wave2"), on="游戏ID", validate="one_to_one",
                         suffixes=("_1", "_2")).dropna(subset=["在线人数_1", "在线人数_2"])
    if joined.empty:
        return ["没有两轮都成功采到的正式样本。"]
    stamps = pd.to_datetime(joined["人数采集时间_2"])
    first = pd.to_datetime(joined["人数采集时间_1"])
    if stamps.le(first).any():
        raise ValueError("第二轮采集时刻必须晚于同款游戏的第一轮")
    joined["差值"] = joined["在线人数_2"] - joined["在线人数_1"]
    rows = [
        f"按游戏 ID 配对得到 {len(joined)} 款，其中 {joined['差值'].gt(0).sum()} 款在线人数上升、"
        f"{joined['差值'].lt(0).sum()} 款下降、{joined['差值'].eq(0).sum()} 款持平。"
        f"逐款计算次轮减首轮，差值中位数为 {joined['差值'].median():+,.1f} 人。"
        f"按北京时间，第一轮为 {first.min()} 至 {first.max()}，第二轮为 {stamps.min()} 至 {stamps.max()}。"
        "两轮观测时段不同，差异可能受日内活跃节奏影响。仅凭两个时点无法判断长期趋势。",
        "",
        "| 品类 | 配对款数 | 首轮中位数 | 次轮中位数 | 逐款差值的中位数 | 上升款数 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, group in by_category(joined):
        rows.append(f"| {name} | {len(group)} | {group['在线人数_1'].median():,.1f} | "
                    f"{group['在线人数_2'].median():,.1f} | {group['差值'].median():+,.1f} | "
                    f"{group['差值'].gt(0).sum()} |")
    return rows


def summarize(dim, fact, second=None):
    if not dim["游戏ID"].is_unique or not fact["评测ID"].is_unique:
        raise ValueError("游戏维表或同批次评测含重复主键，请先重跑清洗")
    metrics = fact.groupby("游戏ID")["是否好评"].agg(["size", "sum"])
    games = dim.join(metrics, on="游戏ID")
    if not games["评论条数"].eq(games["size"].fillna(0)).all():
        raise ValueError("维表与事实表评论数不一致，请一起重跑清洗")
    games["好评率"] = games["sum"] * 100 / games["size"]
    valid = games[games["is_valid"]]
    sample = valid[~valid["sample_insufficient"]]
    reviews = fact[fact["游戏ID"].isin(sample["游戏ID"])]
    texts = reviews[reviews["是否中文"] & reviews["has_text"] & reviews["文本长度"].ge(8)]
    lines = [
        "# Steam 六品类探索性分析",
        "",
        f"清洗规则 {RULE_VERSION}。在仓库根目录运行 python analysis/eda.py 即可复算。"
        "正式样本使用有效且评论达到门槛的游戏。按品类拆分标签，同款在同一品类只计一次，全局统计按游戏去重。"
        "以下单轮在线统计采用第一轮，观测缺失保留为空。",
        "",
        "## 样本条件对结果的影响",
        "",
        "| 范围 | 游戏数 | 评论数 | 评论好评率 | 价格与好评率配对款数 | Pearson r |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for label, group in [("全部", games), ("有效游戏", valid), ("正式样本", sample)]:
        count = int(group["size"].sum())
        n = len(group.dropna(subset=[PRICE, "好评率"]))
        lines.append(f"| {label} | {len(group)} | {count:,} | {group['sum'].sum()/count:.2%} | "
                     f"{n} | {correlation(group)} |")

    lines += [
        "",
        "## Q1　口碑与在线热度是否集中？",
        "",
        "品类好评率按评论数加权。头部占比为该品类单款最高在线人数除以该类观测总数。"
        "将平均值与中位数并列可以判断少数头部作品对平均值的影响。",
        "",
        "| 品类 | 游戏数 | 好评率 | 有在线数据 | 平均在线 | 在线中位数 | 在线最多的游戏 | 头部占比 |",
        "|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for name, group in by_category(sample):
        online = group["在线人数"].dropna()
        top = group.loc[online.idxmax(), "游戏名称"] if len(online) else "—"
        share = f"{online.max() / online.sum():.1%}" if online.sum() else "—"
        lines.append(f"| {name} | {len(group)} | {group['sum'].sum()/group['size'].sum():.1%} | "
                     f"{len(online)} | {online.mean():,.0f} | {online.median():,.1f} | {top} | {share} |")

    paired = sample.dropna(subset=[PRICE, "好评率"])
    paid = paired[paired[PRICE].gt(0)]
    lines += [
        "",
        "## Q2　价格与评价有什么关系？",
        "",
        f"正式样本中 {sample[PRICE].isna().sum()} 款缺少现价。可比较的 {len(paired)} 款中，"
        f"{paired['折扣(%)'].gt(0).sum()} 款有折扣。按现价计算 r 为 {correlation(paired)}，"
        f"仅看 {len(paid)} 款付费游戏为 {correlation(paid)}，改用原价为 {correlation(sample, ORIGINAL)}。"
        "每款游戏权重相同，未使用样本量为零的游戏。价格取自采集时点，不能据此推断玩家实付金额或调价的因果效果。",
        "",
        "| 现价区间 | 游戏数 | 平均好评率 | 好评率中位数 |",
        "|---|---:|---:|---:|",
    ]
    labels = ["免费", "大于 0 且低于 50 元", "50 元至不足 100 元", "100 元及以上"]
    bands = pd.cut(paired[PRICE], [0, 50, 100, float("inf")], right=False, labels=labels[1:])
    bands = bands.cat.add_categories(["免费"]).cat.reorder_categories(labels)
    bands = bands.mask(paired[PRICE].eq(0), "免费")
    for name, group in paired.groupby(bands, observed=True):
        lines.append(f"| {name} | {len(group)} | {group['好评率'].mean():.1f}% | "
                     f"{group['好评率'].median():.1f}% |")
    lines += [
        "",
        "| 品类 | 现价有效款数 | 现价 r | 仅付费 r | 原价 r |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, group in by_category(sample):
        lines.append(f"| {name} | {group[PRICE].count()} | {correlation(group)} | "
                     f"{correlation(group[group[PRICE].gt(0)])} | {correlation(group, ORIGINAL)} |")

    dates = pd.to_datetime(reviews["评测日期"])
    spans = dates.groupby(reviews["游戏ID"]).agg(["min", "max"])
    days = (spans["max"] - spans["min"]).dt.total_seconds() / 86400
    lines += [
        "",
        "## Q3　发行年份分组与跨期变化",
        "",
        f"{sample['发行年份'].notna().sum()} 款有发行年份。分组比较同一时点不同年份发行的作品，"
        "老游戏的幸存者偏差可能影响结果，不能推断游戏随年龄增长会升温或降温。",
        "",
        "| 发行年份 | 游戏数 | 有在线数据 | 在线中位数 | 平均好评率 |",
        "|---|---:|---:|---:|---:|",
    ]
    periods = pd.cut(sample["发行年份"], [0, 2022, 2024, 2025, 2026],
                     labels=["截至 2022 年", "2023–2024", "2025", "2026"])
    for name, group in sample.groupby(periods, observed=True):
        online = group["在线人数"].dropna()
        lines.append(f"| {name} | {len(group)} | {len(online)} | {online.median():,.1f} | "
                     f"{group['好评率'].mean():.1f}% |")
    lines += ["", *comparison(sample, second)]

    total, _, recent = DURATIONS
    duration = reviews.loc[~reviews[recent].gt(reviews[total]), total].dropna()
    stats = duration.describe(percentiles=[.5, .99])
    lines += [
        "",
        "## 评论范围与时长异常",
        "",
        f"- 评测时间从 {dates.min()} 至 {dates.max()}（UTC）。逐款最早到最晚的评论跨度为 "
        f"{days.min():.2f} 至 {days.max():.2f} 天，中位数 {days.median():.2f} 天。每款抽取最近评论，"
        "覆盖天数并不一致，末月也未采满，月度条数只能描述采样结构。",
        f"- 有效简体中文评论 {len(texts):,} 条，其中推荐 {texts['是否好评'].sum():,} 条，"
        f"不推荐 {(~texts['是否好评']).sum():,} 条。分组比较时按提及某词的评论条数除以该组评论数，"
        "单条正文重复出现的词仅计一次覆盖。",
        f"- 时长对照排除近期时长超过累计时长或累计时长缺失的 {len(reviews)-len(duration):,} 条，"
        f"剩 {int(stats['count']):,} 条。累计时长中位数 {stats['50%']:,.0f} 分钟，"
        f"均值 {stats['mean']:,.0f} 分钟。仅将超过 P99（{stats['99%']:,.0f} 分钟）的部分截去后，"
        f"均值为 {duration.clip(upper=stats['99%']).mean():,.0f} 分钟。缩尾仅用于此处对照，原始数据保持不变。",
    ]
    profile = word_profile(reviews, "all")
    lines += [
        "",
        "## 好评和差评提及的主题",
        "",
        "用与大屏相同的分词规则，对照六个指定词。这些词用于比较讨论内容，未按组间差值挑选。"
        "例如，一条差评也可能称赞游戏的剧情，覆盖率只反映讨论频率。",
        "",
        "| 关键词 | 好评覆盖率 | 差评覆盖率 |",
        "|---|---:|---:|",
    ]
    for topic in profile["topics"]:
        rates = ["—" if topic[key] is None else f"{topic[key]:.1f}%" for key in ("positive", "negative")]
        lines.append(f"| {topic['term']} | {rates[0]} | {rates[1]} |")
    return "\n".join(lines) + "\n"


def main():
    dim = pd.read_csv(CLEAN / "dim_games.csv")
    fact = pd.read_csv(CLEAN / "fact_reviews.csv", low_memory=False)
    snapshot = DATA / "wave2" / "在线人数_wave2.csv"
    second = pd.read_csv(snapshot) if snapshot.exists() else None
    destination = CLEAN / "探索性分析.md"
    destination.write_text(summarize(dim, fact, second), encoding="utf-8")
    print(f"统计摘要已写入 {destination}")


if __name__ == "__main__":
    main()
