# -*- coding: utf-8 -*-
"""路径、品类口径与全局常量。

口径约定（见 dashboard/README.md 的 HTTP 接口）：
- 品类是多值字段，原始值形如 "卡牌类|Roguelike卡牌构建"，统计前必须拆分。
- 现价(¥) 为 NaN 表示"详情未采到"，不等于免费；免费游戏现价为 0。
- 好评率统一为 0—100 的百分数，字段名带 _pct。
"""
import os

from analysis.clean import RULE_VERSION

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


ONLINE_WAVE2 = os.path.join(DATA_DIR, "wave2", "在线人数_wave2.csv")
BATCH_ID = "wave1"
PRICE_BANDS = {
    "all": "全部价格",
    "free": "免费",
    "0-50": "0 < 现价 < 50 元",
    "50-100": "50 ≤ 现价 < 100 元",
    "100+": "现价 ≥ 100 元",
}

PALETTE = ["#b094ff", "#61d4f1", "#ffb879", "#fa8eb5", "#c1f574", "#60dec1"]
CATEGORY_COLORS = dict(zip(CATEGORIES, PALETTE))
ACCENT = "#c1f574"
ACCENT_2 = "#a38bff"
TEXT_COLOR = "#a8adbf"
TITLE_COLOR = "#f5f5fa"
GRID_LINE_COLOR = "rgba(180, 190, 225, .12)"
TOOLTIP_BG = "rgba(22, 23, 35, .98)"
TOOLTIP_BORDER = "#414356"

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


STOPWORDS.update("还有 需要 很多 不过 不能 只是 虽然 一点 这么 以及 一样 只能 那么 这种 可能 起来 其他 作为 这些 怎么 为什么 部分 甚至 不管 这样 所以 并且 有些 已经 还是".split())
