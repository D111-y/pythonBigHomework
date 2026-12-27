"""用 wave1 的原始 CSV 生成游戏维表、评论事实表及可复核的清洗报告。"""
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
WAVE1 = DATA / "wave1"
CLEAN = DATA / "clean"
BATCH_ID = "wave1"
RULE_VERSION = "w5-r3"
CAPTURED_AT = "2026-12-03"  # 这批评论的采集完成日，不是逐行抓取时刻
MIN_REVIEWS = 100
INVALID_GAMES = {2769570: "Fable 未发售", 1289670: "EA Play 订阅服务非游戏"}
PRICE = "现价(¥)"
ORIGINAL = "原价(¥)"
DURATIONS = ["总时长(分钟)", "评测时已玩时长(分钟)", "近两周时长(分钟)"]
DETAIL_COLUMNS = [
    "游戏ID", "类型", "是否免费", PRICE, ORIGINAL, "折扣(%)", "发行日期(原文)",
    "发行年份", "即将推出", "开发商", "发行商", "商店流派标签", "Metacritic评分", "商店总评测数",
]


def whole_numbers(values):
    """负数、非整数和无穷值视为缺失，避免将非法数据取整为真实值。"""
    numbers = pd.to_numeric(values, errors="coerce")
    return numbers.where(numbers.ge(0) & numbers.mod(1).eq(0))


def clean_reviews(raw, game_ids):
    fact = raw.copy()
    for column in ["游戏ID", "评测ID", "评测时间(Unix)", "评测更新时间(Unix)"]:
        fact[column] = whole_numbers(fact[column])
    ratings = fact["是否好评"].astype(str).str.strip().str.lower()
    fact["是否好评"] = ratings.map({"true": True, "false": False, "1": True, "0": False,
                                "1.0": True, "0.0": False})
    dates = pd.to_datetime(fact["评测时间(Unix)"], unit="s", utc=True, errors="coerce")
    end = datetime.fromisoformat(CAPTURED_AT + "T00:00+08:00") + timedelta(days=1)
    valid = (fact["游戏ID"].isin(game_ids) & fact["评测ID"].gt(0) &
             fact["是否好评"].notna() & fact["评测时间(Unix)"].gt(0) & dates.lt(end))
    updated = pd.to_datetime(fact["评测更新时间(Unix)"], unit="s", utc=True, errors="coerce")
    fact["评测更新时间(Unix)"] = fact["评测更新时间(Unix)"].where(updated.ge(dates) & updated.lt(end))
    fact = fact.loc[valid].copy()
    for column in ["游戏ID", "评测ID", "评测时间(Unix)"]:
        fact[column] = fact[column].astype("int64")
    fact["是否好评"] = fact["是否好评"].astype(bool)
    if fact.groupby("评测ID")["游戏ID"].nunique().gt(1).any():
        raise ValueError("同一评测 ID 对应了多个游戏，请核查原始数据")
    # 同一批次保留最近更新的版本，同秒更新以最后一条为准，再恢复原始次序。
    fact = (fact.sort_values("评测更新时间(Unix)", kind="stable", na_position="first")
            .drop_duplicates("评测ID", keep="last").sort_index())
    fact.insert(0, "batch_id", BATCH_ID)
    fact.insert(1, "captured_at", CAPTURED_AT)
    fact.insert(2, "评测日期", dates.loc[fact.index].dt.tz_localize(None))

    # CSV 单元格内的换行可能被 Git 转成 CRLF，统一后再计算长度。
    fact["评测正文"] = fact["评测正文"].astype("string").str.replace(r"\r\n?", "\n", regex=True)
    text = fact["评测正文"].fillna("")
    fact["has_text"] = text.str.strip().ne("")
    fact["文本长度"] = text.str.len()
    fact["是否中文"] = fact["语言"].eq("schinese")

    for column in DURATIONS:
        fact[column] = whole_numbers(fact[column])
    total, at_review, recent = DURATIONS
    fact[at_review] = fact[at_review].mask(fact[at_review].gt(fact[total]))
    fact[recent] = fact[recent].mask(fact[recent].gt(14 * 24 * 60))
    return fact, int((~valid).sum()), int(valid.sum() - len(fact))


def clean_details(raw):
    details = raw[DETAIL_COLUMNS].copy()
    for column in [PRICE, ORIGINAL]:
        price = pd.to_numeric(details[column], errors="coerce")
        details[column] = price.where(raw["货币"].eq("CNY") & price.ge(0) & price.lt(float("inf")))
    # 即使来源的免费标签有误，也不能把现价未知当成免费。
    details["是否免费"] = details[PRICE].eq(0).astype(int).where(details[PRICE].notna())
    discount = pd.to_numeric(details["折扣(%)"], errors="coerce")
    details["折扣(%)"] = discount.where(discount.between(0, 100))
    year = raw["发行日期(原文)"].astype(str).str.extract(r"((?:19|20)\d{2})", expand=False)
    supplied = whole_numbers(details["发行年份"])
    parsed = pd.to_numeric(year)
    supplied = supplied.where(supplied.between(1900, 2099))
    if (parsed.notna() & supplied.notna() & parsed.ne(supplied)).any():
        raise ValueError("发行日期原文和发行年份冲突，请核查详情")
    details["发行年份"] = parsed.fillna(supplied)
    return details.drop_duplicates()


def release_groups(years):
    edges = [0, 2022, 2024, 2025, 2026]
    labels = ["≤ 2022", "2023–24", "2025", "2026"]
    if years.gt(2026).any():
        edges.append(float("inf"))
        labels.append("≥ 2027")
    return pd.cut(years, edges, labels=labels)


def clean_players(raw, batch=BATCH_ID):
    players = raw.loc[raw["批次"].eq(batch), ["游戏ID", "采集时间", "在线人数"]].copy()
    players["在线人数"] = whole_numbers(players["在线人数"])
    players["采集时间"] = pd.to_datetime(players["采集时间"], errors="coerce")
    # 维度表只挂 wave1 中每个游戏的最新有效观测。多期比较另读快照长表。
    return (players.dropna().sort_values("采集时间", kind="stable")
            .drop_duplicates("游戏ID", keep="last")
            .rename(columns={"采集时间": "人数采集时间"}))


def build_tables(source=WAVE1):
    def read(name):
        return pd.read_csv(source / name, encoding="utf-8-sig", dtype={"用户SteamID": "string"},
                           converters={"评测正文": str})

    games = read("游戏清单_246款.csv")
    details = read("游戏详情_wave1.csv")
    players = read("在线人数_wave1.csv")
    reviews = read("评论数据_wave1_按品类排序.csv")
    fact, rejected, repeated = clean_reviews(reviews, games["游戏ID"])
    # 在有效版本去重之后取最近 100 条，保留其在源文件中的相对次序。
    before_limit = len(fact)
    fact = (fact.sort_values(["评测时间(Unix)", "评测ID"], ascending=False)
            .groupby("游戏ID").head(MIN_REVIEWS).sort_index())
    dim = games.copy()
    dim["品类"] = games["品类"].map(lambda s: "|".join(dict.fromkeys(
        tag.strip() for tag in s.split("|") if tag.strip()
    )))
    dim["invalid_reason"] = dim["游戏ID"].map(INVALID_GAMES)
    counts = fact.groupby("游戏ID").size()
    dim["评论条数"] = dim["游戏ID"].map(counts).fillna(0).astype(int)
    dim["sample_insufficient"] = dim["评论条数"].lt(MIN_REVIEWS)
    for frame in [clean_details(details), clean_players(players)]:
        dim = dim.merge(frame, on="游戏ID", how="left", validate="one_to_one")

    dim.loc[dim["类型"].notna() & dim["类型"].ne("game"), "invalid_reason"] = "非游戏条目"
    dim.loc[dim["即将推出"].eq(1) & dim["invalid_reason"].isna(), "invalid_reason"] = "尚未发售"
    dim.insert(dim.columns.get_loc("invalid_reason"), "is_valid", dim["invalid_reason"].isna())
    formal = dim[dim["is_valid"] & ~dim["sample_insufficient"]]
    short = dim[dim["is_valid"] & dim["sample_insufficient"]]
    names = "、".join(f"{r['游戏名称']}（{r['评论条数']} 条）" for _, r in short.iterrows())
    total, at_review, recent = DURATIONS
    adjusted = sum(int((reviews.loc[fact.index, col].notna() & fact[col].isna()).sum())
                   for col in DURATIONS)
    report = f"""# 第一轮清洗报告

规则 {RULE_VERSION}。运行 analysis/clean.py 从 data/wave1 读取原始文件，输出到 data/clean。原始文件保持不变。

| 数据 | 输入行数 | 清洗后行数 | 纳入网页分析 |
|---|---:|---:|---:|
| 游戏 | {len(games):,} | {len(dim):,} | {len(formal):,} |
| 评论 | {len(reviews):,} | {len(fact):,} | {formal['评论条数'].sum():,} |

## 样本选择与重复记录

- 按原顺序去重品类标签，修正 {dim['品类'].ne(games['品类']).sum()} 款。游戏 ID 在维表中唯一，多标签只在按品类分组时展开。
- 评测 ID、游戏归属、好评标记或发表时间不合法的评论共剔除 {rejected:,} 条。同一批次的重复评测保留最新更新版本，去除 {repeated:,} 条。每款保留最近 {MIN_REVIEWS} 条，超出上限移除 {before_limit-len(fact)} 条。
- 维表中保留 {dim['invalid_reason'].notna().sum()} 款无效条目并标记 is_valid=false，具体为 {'、'.join(dim['invalid_reason'].dropna().unique()) or '无'}。
- 其余游戏有 {len(short)} 款评论少于 {MIN_REVIEWS} 条，标记 sample_insufficient，分别为 {names or '无'}。正式样本仅纳入有效且达到评论门槛的游戏，避免少数评论产生极端好评率。小众作品可能因此被低估，另见探索性分析中的敏感性对照。

## 价格、发行时间和在线观测

- 仅使用非负人民币标价，0 元为免费。全量表有 {dim[PRICE].isna().sum()} 款现价缺失，其中正式样本 {formal[PRICE].isna().sum()} 款。缺价游戏只退出涉及价格的分析。
- 从发行日期原文正则提取年份，无法提取时核验原年份字段。正式样本中 {formal['发行年份'].isna().sum()} 款缺少发行年份，不参与年份分组。
- 在线人数按游戏保留 {BATCH_ID} 内最近一次带有效时间的非负整数观测。输入 {len(players)} 行，维表匹配 {dim['在线人数'].notna().sum()} 款，缺失保持为空。时间采用北京时间。

## 评论、文本和异常时长

- 评论批次为 {BATCH_ID}，采集完成日为 {CAPTURED_AT}。评测日期由 Unix 秒转换为 UTC，保留原始秒数。
- 统一正文中的换行后计算文本长度。空白正文 {int((~fact['has_text']).sum()):,} 条仍可计入推荐率。简体中文 {fact['是否中文'].sum():,} 条，文本分析另筛有正文且长度不少于 8 字符。
- 时长字段将负值、非整数、评测时超过累计值或两周超过 20,160 分钟的异常值置空，共 {adjusted:,} 个单元格。评测时长缺失 {fact[at_review].isna().sum():,} 条，未用均值填补。
- 近两周时长超过累计时长的记录有 {fact[recent].gt(fact[total]).sum():,} 条。两个计数可能更新不同步，保留原值，排除在时长对照分析之外。累计时长 P99 为 {fact[total].quantile(.99):,.0f} 分钟，最高 {fact[total].max():,.0f} 分钟。极端值保留，探索性分析比较缩尾前后的均值。时长不参与网页主指标。
"""
    return dim, fact, report


def main():
    dim, fact, report = build_tables()
    CLEAN.mkdir(exist_ok=True)
    for name, frame in [("dim_games", dim), ("fact_reviews", fact)]:
        frame.to_csv(CLEAN / f"{name}.csv", index=False, encoding="utf-8-sig", lineterminator="\n")
        print(f"{name}.csv 已生成，共 {len(frame):,} 行")
    (CLEAN / "清洗报告.md").write_text(report, encoding="utf-8")
    print(f"清洗报告已写入 {CLEAN}")


if __name__ == "__main__":
    main()
