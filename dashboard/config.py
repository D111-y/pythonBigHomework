# -*- coding: utf-8 -*-
"""路径、品类口径与全局常量。

口径约定（与 README 第六节接口契约保持一致）：
- 品类是多值字段，原始值形如 "卡牌类|Roguelike卡牌构建"，统计前必须拆分。
- 现价(¥) 为 NaN 表示"详情未采到"，不等于免费；免费游戏现价为 0。
- 好评率统一为 0—100 的百分数，字段名带 _pct。
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE_DIR)

DATA_DIR = os.path.join(ROOT, "data")
CLEAN_DIR = os.path.join(DATA_DIR, "clean")
WAVE1_DIR = os.path.join(DATA_DIR, "wave1")
REALTIME_DIR = os.path.join(ROOT, "spider", "realtime")

DIM_GAMES = os.path.join(CLEAN_DIR, "dim_games.csv")
FACT_REVIEWS = os.path.join(CLEAN_DIR, "fact_reviews.csv")
ONLINE_WAVE1 = os.path.join(WAVE1_DIR, "在线人数_wave1.csv")
GLOBAL_ONLINE_HISTORY = os.path.join(REALTIME_DIR, "global_online_history.csv")

CATEGORIES = ["卡牌类", "沙盒类", "体育类", "动作冒险类", "Roguelike卡牌构建", "开放世界"]

# 价格档：左闭右开，free 单独一档
PRICE_BANDS = {
    "all": None,
    "free": (0.0, 0.01),
    "0-50": (0.01, 50.0),
    "50-100": (50.0, 100.0),
    "100+": (100.0, float("inf")),
}

BATCH_ID = "wave1"
RULE_VERSION = "w3-r1-r8"  # 对应 analysis/clean.py 的 R1—R8

PALETTE = ["#38bdf8", "#818cf8", "#f472b6", "#34d399", "#fbbf24", "#fb7185"]

TEXT_COLOR = "#94a3b8"
TITLE_COLOR = "#e2e8f0"
GRID_LINE_COLOR = "rgba(148, 163, 184, 0.15)"

# 词云停用词（中文评论里的高频虚词与 Steam 噪声词）
STOPWORDS = set(
    """
    的 了 是 我 也 在 就 不 都 一个 这 你 他 她 它 们 很 还 要 会 有 和 与 但 而 被 把 给 对 从 到 为 以 及
    因为 所以 但是 如果 就是 可以 没有 什么 这个 那个 我们 你们 他们 自己 觉得 感觉 真的 太 更 最 非常 比较
    一下 一些 一直 已经 现在 时候 游戏 玩 好玩 玩家 steam 有点 应该 还是 不是 不会 知道 看着 看着 内容 玩法
    时间 之后 之前 然后 而且 或者 其实 直接 确实 完全 基本 各种 东西 地方 问题 情况 版本 更新 bug 开发 制作
    作品 系列 部 个 种 款 买 卖 钱 价格 值 推荐 建议 希望 期待 目前 整体 来说 感觉 体验 方面 设计 系统
    """.split()
)
