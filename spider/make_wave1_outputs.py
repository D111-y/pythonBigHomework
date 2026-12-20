# -*- coding: utf-8 -*-
"""一次性脚本：由 detail.csv / players_long.csv 生成 data/wave1/ 中文表头交付表。

产物：
    data/wave1/游戏详情_wave1.csv    中文表头，拼上品类/角色，按 品类→品类内排名→游戏ID 排序
    data/wave1/在线人数_wave1.csv   中文表头，同上排序

约定（与 wave1 已有三件套一致）：
    - utf-8-sig（带 BOM，Excel 直接打开不乱码）
    - 多品类游戏品类列用 "|" 连接（沿用 游戏清单_246款.csv 的写法）
"""
import os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WAVE1 = os.path.join(ROOT, "data", "wave1")

# 六品类固定顺序（README 口径），映射里出现的新品类排在最后
CAT_ORDER = ["卡牌类", "沙盒类", "体育类", "动作冒险类",
             "Roguelike卡牌构建类", "开放世界类"]

# ---- 品类信息：一款一行（游戏清单），品类内排名取映射里该款最小排名 ----
games = pd.read_csv(os.path.join(WAVE1, "游戏清单_246款.csv"),
                    encoding="utf-8-sig")
mapping = pd.read_csv(os.path.join(WAVE1, "品类映射_300行.csv"),
                      encoding="utf-8-sig")
min_rank = (mapping.groupby("游戏ID")["品类内排名"].min()
            .rename("品类内排名最小"))
games = games.merge(min_rank, on="游戏ID", how="left")
# 主品类 = 拼接串里的第一个，用于排序
games["_主品类"] = games["品类"].str.split("|").str[0]
games["_品类序"] = games["_主品类"].map(
    {c: i for i, c in enumerate(CAT_ORDER)}).fillna(len(CAT_ORDER))
key = games[["游戏ID", "品类", "角色", "品类内排名最小", "_品类序"]]


def sort_by_category(df):
    if df.empty or not df["游戏ID"].isin(key["游戏ID"]).all():
        raise ValueError("wave1 输入为空或包含名单外游戏")
    df = df.merge(key, on="游戏ID", how="left", validate="one_to_one")
    df = df.sort_values(["_品类序", "品类内排名最小", "游戏ID"])
    return df


# ---- 游戏详情 ----
DETAIL_COLS = {
    "appid": "游戏ID", "name": "游戏名称", "type": "类型",
    "is_free": "是否免费", "price_cny": "现价(¥)",
    "price_initial_cny": "原价(¥)", "discount_pct": "折扣(%)",
    "currency": "货币", "release_date_raw": "发行日期(原文)",
    "release_year": "发行年份", "coming_soon": "即将推出",
    "developers": "开发商", "publishers": "发行商",
    "genres": "商店流派标签", "categories": "功能特性",
    "platform_windows": "支持Windows", "platform_mac": "支持Mac",
    "platform_linux": "支持Linux", "metacritic_score": "Metacritic评分",
    "recommendations_total": "商店总评测数",
}
detail = pd.read_csv(os.path.join(HERE, "detail.csv"), encoding="utf-8-sig")
detail = detail.rename(columns=DETAIL_COLS)
detail = sort_by_category(detail)
detail = detail[["品类", "角色"] + [c for c in detail.columns
                                   if c not in ("品类", "角色",
                                                "品类内排名最小", "_品类序")]]
out1 = os.path.join(WAVE1, "游戏详情_wave1.csv")

# ---- 在线人数 ----
PLAYERS_COLS = {"captured_at": "采集时间", "captured_ts": "采集时间戳(Unix)",
                "appid": "游戏ID", "name_cn": "游戏名称",
                "player_count": "在线人数", "batch": "批次"}
players = pd.read_csv(os.path.join(HERE, "players_long.csv"),
                      encoding="utf-8-sig")
players = players.rename(columns=PLAYERS_COLS)
players = players.loc[players["批次"] == "wave1"]
players = sort_by_category(players)
players = players[["品类", "采集时间", "采集时间戳(Unix)", "游戏ID",
                   "游戏名称", "在线人数", "批次"]]
out2 = os.path.join(WAVE1, "在线人数_wave1.csv")
# 两张表均通过校验后再写出，防止新批次或重复采样污染 wave1。
detail.to_csv(out1, index=False, encoding="utf-8-sig")
print(f"写出 {out1}：{len(detail)} 行")
players.to_csv(out2, index=False, encoding="utf-8-sig")
print(f"写出 {out2}：{len(players)} 行")
