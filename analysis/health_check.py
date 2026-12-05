# -*- coding: utf-8 -*-
"""脏数据体检表：wave1 三份数据的缺失/重复/异常体检。

产出 data/wave1/脏数据体检表.md，供 12/14 汇报 2 使用。
只读不写，不动原始数据。
"""
import os
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WAVE1 = os.path.join(ROOT, "data", "wave1")
OUT = os.path.join(WAVE1, "脏数据体检表.md")

L = []  # report lines


def sec(t):
    L.append(f"\n## {t}\n")


def table(rows, header):
    L.append("| " + " | ".join(header) + " |")
    L.append("|" + "---|" * len(header))
    for r in rows:
        L.append("| " + " | ".join(str(x) for x in r) + " |")


# ================= 评论数据 =================
rev = pd.read_csv(os.path.join(WAVE1, "评论数据_wave1_按品类排序.csv"),
                  encoding="utf-8-sig")
sec("1. 评论数据（评论数据_wave1_按品类排序.csv）")
L.append(f"- 总行数：**{len(rev):,}**；涉及游戏：**{rev['游戏ID'].nunique()}** 款")
L.append(f"- 评测ID 重复数：**{rev['评测ID'].duplicated().sum()}**（唯一性验证）")
L.append("- ⚠️ 无 `captured_at` / `batch_id` 字段——五口径第 1 条未满足，"
         "W3 清洗时需补批次标记，否则 W4 跨期对比做不了")

sec("1.1 各列缺失率（只列 >0 的列，按缺失率降序）")
miss = rev.isna().mean().mul(100).round(2)
miss = miss[miss > 0].sort_values(ascending=False)
if len(miss):
    table([(c, f"{v}%") for c, v in miss.items()], ["列", "缺失率"])
else:
    L.append("全部列无缺失。")

sec("1.2 品类样本量")
g = rev.groupby("所属品类")
cat = pd.DataFrame({
    "评论条数": g.size(),
    "游戏款数": g["游戏ID"].nunique(),
    "每款最少": g.size() // 1,  # placeholder
})
per_game = rev.groupby(["所属品类", "游戏ID"]).size().reset_index(name="n")
agg = per_game.groupby("所属品类")["n"].agg(["min", "median", "max"])
rows = []
for c in cat.index:
    rows.append([c, f"{cat.loc[c,'评论条数']:,}", int(cat.loc[c, "游戏款数"]),
                 int(agg.loc[c, "min"]), int(agg.loc[c, "median"]),
                 int(agg.loc[c, "max"])])
table(rows, ["品类", "评论条数", "游戏款数", "每款最少", "每款中位", "每款最多"])
L.append("\n不足 100 条的游戏（sample_insufficient 候选）：")
insuf = per_game[per_game["n"] < 100].merge(
    rev[["游戏ID", "游戏名称"]].drop_duplicates(), on="游戏ID")
table(insuf[["所属品类", "游戏ID", "游戏名称", "n"]].values.tolist(),
      ["品类", "游戏ID", "游戏名称", "条数"])

sec("1.3 语言分布 Top10")
lang = rev["语言"].value_counts().head(10)
table([(k, f"{v:,}", f"{v/len(rev)*100:.1f}%") for k, v in lang.items()],
      ["语言", "条数", "占比"])

sec("1.4 好评与文本")
up = rev["是否好评"].mean() * 100
L.append(f"- 好评率：**{up:.1f}%**（0–100 口径）")
empty = rev["评测正文"].isna() | (rev["评测正文"].astype(str).str.strip() == "")
L.append(f"- 空评测正文：**{empty.sum():,}** 条（{empty.mean()*100:.1f}%）")
tl = rev["评测正文"].astype(str).str.len()
L.append(f"- 文本长度：中位 {int(tl.median())}，P95 {int(tl.quantile(.95))}，"
         f"最大 {int(tl.max())}")

sec("1.5 时间戳范围")
t0 = pd.to_datetime(rev["评测时间(Unix)"], unit="s")
L.append(f"- 评测时间：{t0.min()} ~ {t0.max()}")
L.append(f"- ⚠️ filter=recent 采样，时间集中在近期；跨期对比只能靠 W4 第二批")

sec("1.6 时长字段异常")
for col in ["总时长(分钟)", "评测时已玩时长(分钟)", "近两周时长(分钟)"]:
    s = rev[col]
    neg = (s < 0).sum()
    L.append(f"- {col}：缺失 {s.isna().sum():,}，负值 {neg}，"
             f"P99 {s.quantile(.99):,.0f}，最大 {s.max():,.0f}")

# ================= 游戏详情 =================
sec("2. 游戏详情（游戏详情_wave1.csv）")
det = pd.read_csv(os.path.join(WAVE1, "游戏详情_wave1.csv"), encoding="utf-8-sig")
L.append(f"- 行数：**{len(det)}** / 246（16 款锁区/未发售缺失，见字段说明）")
L.append(f"- 免费游戏：{int(det['是否免费'].sum())} 款（价格记 0）")
paid = det[det["是否免费"] == 0]
L.append(f"- 付费价格(¥)：中位 {paid['现价(¥)'].median():.0f}，"
         f"最小 {paid['现价(¥)'].min():.0f}，最大 {paid['现价(¥)'].max():.0f}")
L.append(f"- 发行年份范围：{int(det['发行年份'].min())} ~ {int(det['发行年份'].max())}")
mc = det["Metacritic评分"]
L.append(f"- Metacritic 缺失：{mc.isna().sum()} 款（{mc.isna().mean()*100:.0f}%）"
         f"——Q2 用评分时需注意样本口径")

# ================= 在线人数 =================
sec("3. 在线人数（在线人数_wave1.csv）")
pl = pd.read_csv(os.path.join(WAVE1, "在线人数_wave1.csv"), encoding="utf-8-sig")
L.append(f"- 行数：**{len(pl)}** / 246（Fable 未发售 404）")
L.append(f"- 采样轮次：1（2026-12-05 19:12–19:16）——瞬时值，"
         f"Q3 若要时间序列需多轮追加")
zero = (pl["在线人数"] == 0).sum()
L.append(f"- 在线人数为 0：{zero} 款（冷门/未发售）")
top = pl.nlargest(5, "在线人数")
table(top[["游戏名称", "在线人数"]].values.tolist(), ["在线 Top5", "人数"])

sec("4. 体检结论（清洗优先级）")
L.append("""1. **补 captured_at / batch_id**：评论表缺批次字段，W3 清洗必须补（口径第 1 条）
2. **空评测正文** 与语言过滤：中文占比、空文本剔除规则待定，影响 Q1
3. **时长字段极端值**：P99 已远超正常范围，EDA 需截尾或 winsorize
4. **Metacritic 缺失率高**：Q2 若用它做指标，要在报告里声明口径
5. **样本不足 4 款 + Fable/EA Play**：打标记，不进统计""")

with open(OUT, "w", encoding="utf-8") as f:
    f.write("# wave1 脏数据体检表\n")
    f.write("生成时间：2026-12-05，脚本：analysis/health_check.py\n")
    f.write("\n".join(L) + "\n")
print(f"写出 {OUT}")
