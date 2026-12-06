# -*- coding: utf-8 -*-
"""W3 清洗管道：wave1 原始层 → clean 清洗层。

输入（data/wave1/，只读）：
    评论数据_wave1_按品类排序.csv / 游戏清单_246款.csv / 品类映射_300行.csv
    游戏详情_wave1.csv / 在线人数_wave1.csv

输出（data/clean/）：
    dim_games.csv      游戏维表：一款一行，含有效性标记
    fact_reviews.csv   评论事实表：补批次字段、时间戳转日期、派生字段
    清洗报告.md         每条规则"怎么处理 + 为什么" + 前后条数对照

清洗规则（编号对应清洗报告）：
    R1 品类字符串去重      Fallout 4 的"沙盒类|沙盒类|开放世界" → "沙盒类|开放世界"
                           原因：品类映射 rank15/39 重复导致的连锁错误
    R2 is_valid 标记       Fable（未发售）、EA Play（订阅服务非游戏）→ false
    R3 sample_insufficient 评论不足 100 条的游戏打标记（5 款，体检表实测）
    R4 补 batch_id          评论表缺批次字段，统一补 wave1（五口径第 1 条）
    R5 时间戳转日期         Unix 秒 → datetime，新增评测日期列，原列保留
    R6 空正文标记           has_text=false，不删行（文本分析时过滤）
    R7 派生字段             文本长度、是否中文
    R8 时长字段不动         极端值留给 EDA 截尾，清洗层不丢信息
"""
import os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WAVE1 = os.path.join(ROOT, "data", "wave1")
CLEAN = os.path.join(ROOT, "data", "clean")
os.makedirs(CLEAN, exist_ok=True)

BATCH_ID = "wave1"
CAPTURED_AT = "2026-12-03"          # 评论采集完成日（spider.log 口径）
INVALID_GAMES = {2769570: "Fable 未发售", 1289670: "EA Play 订阅服务非游戏"}

report = []


def sec(t):
    report.append(f"\n## {t}\n")


def dedup_cat(s):
    """R1：品类串去重保序。"""
    if pd.isna(s):
        return s
    seen, out = set(), []
    for c in str(s).split("|"):
        if c not in seen:
            seen.add(c)
            out.append(c)
    return "|".join(out)


# ================= dim_games =================
games = pd.read_csv(os.path.join(WAVE1, "游戏清单_246款.csv"), encoding="utf-8-sig")
det = pd.read_csv(os.path.join(WAVE1, "游戏详情_wave1.csv"), encoding="utf-8-sig")
pl = pd.read_csv(os.path.join(WAVE1, "在线人数_wave1.csv"), encoding="utf-8-sig")
rev = pd.read_csv(os.path.join(WAVE1, "评论数据_wave1_按品类排序.csv"),
                  encoding="utf-8-sig")

dim = games.copy()
n_before = (dim["品类"] != dim["品类"].map(dedup_cat)).sum()
dim["品类"] = dim["品类"].map(dedup_cat)

# R2：有效性
dim["is_valid"] = ~dim["游戏ID"].isin(INVALID_GAMES)
dim["invalid_reason"] = dim["游戏ID"].map(INVALID_GAMES)

# R3：样本不足（评论 <100 条）
cnt = rev.groupby("游戏ID").size().rename("评论条数")
dim = dim.merge(cnt, on="游戏ID", how="left")
dim["评论条数"] = dim["评论条数"].fillna(0).astype(int)
dim["sample_insufficient"] = dim["评论条数"] < 100

# 详情 join（R 列后缀统一英文列名已有中文，这里保留中文列）
det_keep = det[["游戏ID", "类型", "是否免费", "现价(¥)", "原价(¥)", "折扣(%)",
                "发行日期(原文)", "发行年份", "即将推出", "开发商", "发行商",
                "商店流派标签", "Metacritic评分", "商店总评测数"]]
dim = dim.merge(det_keep, on="游戏ID", how="left")

# 在线人数 join（取该批次的行）
pl_keep = pl[["游戏ID", "采集时间", "在线人数"]].rename(
    columns={"采集时间": "人数采集时间"})
dim = dim.merge(pl_keep, on="游戏ID", how="left")

dim.to_csv(os.path.join(CLEAN, "dim_games.csv"),
           index=False, encoding="utf-8-sig")

sec("R1 品类字符串去重")
report.append(f"- 修正 {n_before} 款（含 Fallout 4「沙盒类|沙盒类|开放世界」）\n"
              f"- 为什么：映射表 rank 重复导致同一品类出现两次，统计时会重复计数")

sec("R2 is_valid 标记")
report.append(f"- 打 false：{len(INVALID_GAMES)} 款（Fable 未发售、EA Play 订阅服务）\n"
              f"- 为什么不删行：保留原始证据，分析层按标记剔除")

sec("R3 sample_insufficient 标记")
insuf = dim[dim["sample_insufficient"]]
report.append(f"- 打标记 {len(insuf)} 款：" +
              "、".join(f"{r['游戏名称']}({r['评论条数']}条)"
                        for _, r in insuf.iterrows()))

# ================= fact_reviews =================
fact = rev.copy()
fact.insert(0, "batch_id", BATCH_ID)              # R4
fact.insert(1, "captured_at", CAPTURED_AT)
fact.insert(2, "评测日期",                        # R5
            pd.to_datetime(fact["评测时间(Unix)"], unit="s"))
txt = fact["评测正文"].fillna("").astype(str)
fact["has_text"] = txt.str.strip() != ""          # R6
fact["文本长度"] = txt.str.len()                  # R7
fact["是否中文"] = fact["语言"] == "schinese"

fact.to_csv(os.path.join(CLEAN, "fact_reviews.csv"),
            index=False, encoding="utf-8-sig")

sec("R4 补 batch_id / captured_at")
report.append(f"- 全部 {len(fact):,} 条补 batch_id=wave1、captured_at={CAPTURED_AT}\n"
              f"- 为什么：五口径第 1 条，W4 跨期对比的前提，现在不补以后补不回来")

sec("R5-R7 派生字段")
report.append(f"- 评测日期：Unix 秒 → datetime（原列保留）\n"
              f"- has_text：空正文 {int((~fact['has_text']).sum())} 条标记 false，不删行\n"
              f"- 文本长度：中位 {int(fact['文本长度'].median())} 字符\n"
              f"- 是否中文：schinese {int(fact['是否中文'].sum()):,} 条"
              f"（{fact['是否中文'].mean()*100:.1f}%）")

sec("前后条数对照")
report.append(f"| 表 | 清洗前 | 清洗后 | 说明 |\n|---|---|---|---|\n"
              f"| dim_games | 246 | {len(dim)} | 只加列不删行 |\n"
              f"| fact_reviews | 24,182 | {len(fact):,} | 只加列不删行 |")

sec("R8 不做的事（留给 EDA）")
report.append("- 时长字段极端值（max≈265 万分钟）不截尾：EDA 阶段 winsorize，\n"
              "  清洗层保留原始值以便复现\n"
              "- Metacritic 缺失 74% 不填补：Q2 使用时声明口径即可")

with open(os.path.join(CLEAN, "清洗报告.md"), "w", encoding="utf-8") as f:
    f.write("# W3 清洗报告（clean.py 骨架第一遍）\n")
    f.write("输入：data/wave1/ 五份原始表；输出：data/clean/。\n")
    f.write("\n".join(report) + "\n")

print(f"dim_games.csv：{len(dim)} 行 × {dim.shape[1]} 列")
print(f"fact_reviews.csv：{len(fact)} 行 × {fact.shape[1]} 列")
print(f"清洗报告.md 写出 → {CLEAN}")
