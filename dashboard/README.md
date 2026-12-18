# 可视化大屏：Steam 暗房 × 调研档案

对应任务书「模块 4：Python ECharts 前端可视化大屏」的**进阶路线**：
Flask + Pandas + Pyecharts + HTML/JS。后端用 `dump_options_with_quotes()` 输出图表 JSON，前端用原生 `fetch`、全局筛选器和 `setOption()` 实现无刷新联动。

> 2026-12-18 改版说明：页面从“4 个 KPI + 7 张图纵向堆叠”改为**五个问题主题页**，顶部固定研究问题、4 个 KPI 与全局筛选器。所有硬性得分项保留，实时区仍为离线快照，WebSocket 加分项留到下一阶段。

## 一、页面结构

```text
dashboard/
├── app.py                 Flask 应用：只读接口 + 统一响应封装（图表接口附带 story）
├── serve.py               一键启动（python dashboard/serve.py）
├── config.py              路径、六品类、价格档、品类固定色、叙事口径常量
├── services/
│   ├── data_store.py      读取 clean 层 CSV，统一筛选、聚合与展示用 story
│   └── options.py         主题样式、grid、tooltip、option 序列化
├── charts/
│   ├── category.py        图1 六品类口碑与热度（柱 + 折线双轴）
│   ├── price_review.py    图2 价格与好评率（散点，按主品类分色）
│   ├── price_box.py       图3 各品类价格分布（箱线图）
│   ├── year_heatmap.py    图4 发行年份 × 品类 样本分布（热力图）
│   ├── trend.py           图5 评论月度分布与好评率（柱 + 折线）
│   ├── wordcloud.py       图6 中文评论高频词（jieba 分词 + 词云）
│   └── online.py          图7 全球在线快照（实时区占位）
├── templates/index.html   固定页头 + 五章导航 + 五个主题面板 + 证据栏
└── static/
    ├── css/dashboard.css  「Steam 暗房 × 调研档案」视觉系统
    ├── js/api.js          请求封装（取消过期请求、统一错误）
    ├── js/charts.js       图表主题补丁、tooltip 增强、安全 resize、销毁
    ├── js/app.js          章节切换、懒加载、筛选状态、证据栏与空/错状态
    └── vendor/            本地 ECharts 5.5.1 + echarts-wordcloud 2.1.0（离线可用）
```

### 五个问题主题页

| 导航 / hash | 页面要回答的问题 | 图表 |
|---|---|---|
| `01 品类` / `#category` | 哪类游戏更受认可，哪类更热？ | 六品类口碑与在线热度 |
| `02 价格` / `#price` | 价格越高，评价就越好吗？ | 价格—好评率散点 + 品类价格箱线 |
| `03 时间` / `#time` | 评论的时间分布，能说明长期趋势吗？ | 月度评论柱 + 折线、发行年份热力图 |
| `04 口碑` / `#wordcloud` | 玩家反复在说的，是什么？ | 中文评论词云 + 高频词榜 |
| `05 实时` / `#online` | 此刻的 Steam，同时在线是什么水位？ | 全球在线人数快照（离线） |

每页固定结构：**问题**（章节标题）→ **结论**（证据栏大号一句话）→ **主证据图** → **证据数字 / 口径边界**。价格与时间页有一张主图和一张补充图，补充图的摘要显示在图表下方；其余页面为一张主图 + 证据栏。

### 交互约定

- 顶部导航是标准的 `role="tablist"`：鼠标点击、键盘 `←/→/↑/↓`、`Home/End` 均可切换；`hash` 支持刷新保留与浏览器前进/后退（如 `/#price`）。
- **只有当前主题页加载并重绘**；离开旧页时取消它的请求，返回时若筛选没有变化就复用图实例并 `resize`。全局筛选条件跨页保留。
- 改变任一筛选后：KPI 与当前主题页的图一起刷新；切换主题不会丢筛选；「重置筛选」恢复全量。
- 每张图保留 `Tooltip`。`DataZoom` 用于价格散点、月度趋势和在线快照；`VisualMap` 用于发行年份热力图；`Toolbox` 位于品类、价格散点、价格箱线、趋势、在线快照。
- 词云本身是任务书要求的特色交互图，悬停可看词频；高频词榜给出前五名精确次数和条形长度。
- 顶部 4 张 KPI：样本游戏、样本评论、样本综合好评率、样本游戏在线峰值，全部随当前筛选重算。
- 加载、空数据、请求失败、证据缺失均有独立提示；空数据时不会继续展示旧结论。
- 所有资源在本地：不加载外部字体、图片、CDN 或遥测脚本。

### 视觉口径

- **底色**：深墨蓝（`#081219` 一带）；**正文**：纸白；**章节标识与结论重点**：暖琥珀。
- **六品类固定色**：卡牌类 `#e1a45b`、沙盒类 `#63ad98`、体育类 `#68a9d2`、动作冒险类 `#c97a68`、Roguelike 卡牌构建 `#9f8dc8`、开放世界 `#9cac76`。在柱状、散点、箱线等图中保持同一映射。
- 采用细分隔线、大号数字、章节编号、宽留白的研究简报排版，减少“圆角发光卡片”感。
- 动画、过渡和 `prefers-reduced-motion` 已处理；图表 canvas 有随数据更新的 `aria-label`。

## 二、运行

```bash
pip install -r requirements.txt

# 在仓库根目录
python dashboard/serve.py            # 默认 http://127.0.0.1:8765
python dashboard/serve.py --port 9000
```

页面不依赖外网，ECharts 与词云扩展都在 `static/vendor/`，断网也能演示。启动后可直接打开 `http://127.0.0.1:8765/#category`，或改 hash 进入任意主题页。

## 三、接口（与根 README 第六节契约一致）

| 接口 | 说明 |
|---|---|
| `GET /api/v1/meta/categories` | 六品类、价格档、批次、年份范围、总量 |
| `GET /api/v1/dashboard/summary` | 4 个 KPI：样本游戏、样本评论、综合好评率、在线峰值 |
| `GET /api/v1/analysis/category` | 图1 |
| `GET /api/v1/analysis/price-review` | 图2 |
| `GET /api/v1/analysis/price-distribution` | 图3（契约外的补充接口） |
| `GET /api/v1/analysis/year-heatmap` | 图4（契约外的补充接口） |
| `GET /api/v1/analysis/time-trend` | 图5 |
| `GET /api/v1/analysis/word-frequency` | 图6，另返回 `words`（前 30）与 `sample_reviews` |
| `GET /api/v1/snapshots/online` | 图7（离线快照） |
| `GET /api/v1/health` | 健康检查 |

公共筛选参数：`category_ids`（逗号分隔）、`release_year_from`、`release_year_to`、`price_band`（`all/free/0-50/50-100/100+`）、`batch_range`。
非法参数返回 `code=400` 与中文原因，不静默忽略。

响应统一为：

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "option": {},
    "chart": "price_review",
    "insight": "共 229 款有效样本……",
    "story": {
      "headline": "免费并不等于更受好评",
      "evidence": [
        {"label": "免费样本 · 平均好评率", "value": "76.0%", "note": "19 款 · 按游戏简单平均"}
      ],
      "caveat": "仅纳入有现价且至少有 1 条评论的游戏……"
    }
  },
  "meta": {"batch_id": "wave1", "rule_version": "w3-r1-r8", "generated_at": "…"}
}
```

- `data.option` 是 pyecharts dump 出来的 ECharts option，前端直接 `setOption`。
- `insight` 保留原字段；`story` 是给大屏证据栏用的展示结构，不改变任何筛选或聚合结果。`headline`、`evidence`、`caveat` 均随当前筛选重新计算。
- 无数据时 `option` 为 `null`、`empty: true`，仍保留 `insight` 与 `story`，前端据此切换空态并在证据栏说明原因。
- 数值单位与口径仍以原字段为准；`story` 只是把已有聚合结果转成适合投影阅读的句式。

## 四、七张图的口径

| 图 | 数据来源 | 口径与陷阱 |
|---|---|---|
| 品类口碑与热度 | `dim_games` + `fact_reviews` 的品类桥表 | 好评率=该品类游戏评论的好评占比；`品类` 是多值字段，按 `|` 拆成 bridge 长表，多品类游戏会在各品类同时计入。**本图始终对比六品类，不受品类筛选影响**，否则筛选后只剩一根柱子；页面内已注明。 |
| 价格与好评率 | `dim_games.现价` + 每游戏好评率 | 现价 `NaN` = 详情未采到（16 款），**不等于免费**；免费游戏现价 0，单独统计。相关系数用可计算的有效样本；不足 3 款、或价格/好评率无变异时不计算相关。相关不等于因果。 |
| 价格分布 | `dim_games.现价` | 箱线图 5 数概括自算；某品类不足 5 款则不出箱体。多品类游戏在各品类分别计入。 |
| 发行年份 × 品类 | `dim_games.发行年份` | 颜色=样本游戏数，悬浮显示该组平均好评率；不用评测年份，因为 99.6% 评论集中在 2026 年，按评测年份会退化成一整列。颜色只编码样本量，不代表销量或在线热度。 |
| 评论月度分布 | `fact_reviews.评测日期` | 只展示最近 18 个月；**评论数 <10 的月份不出好评率**（样本太小时好评率会 0/100 跳变）。Steam 评论页以近期评论为主，页面明确提示不能外推长期趋势。 |
| 中文词云 | `fact_reviews.评测正文` | 仅 `是否中文=true` 且有正文（≥8 字）的评论，jieba 分词 + 停用词，取 Top120；按筛选条件缓存。词频不是情感倾向。 |
| 全球在线快照 | `spider/realtime/global_online_history.csv` | 145 个 30 分钟粒度点。**离线快照，不是 WebSocket 实时流**；不参与前四页统计。 |

## 五、已知限制（报告里要写清楚）

1. **单批次**：目前只有 `wave1`（2026-12-03），所以没有真正的跨期对比，图5 只能叫“月度评论样本分布”。补抓第二期后，接口加 `batch_range` 即可做同口径对比。
2. **评论时间高度集中**：24,182 条评论中 99.6% 落在 2026 年，Steam 评价页只返回近期评价，属于采集口径限制，不能当作“热度逐年上升”的证据。
3. **详情缺失 16 款**：这 16 款没有价格/发行年份，价格与年份相关的图会自动少这 16 款，页面和证据栏有缺失说明。
4. **评论按游戏截断**：每款游戏最多取 100 条评论，好评率是“样本好评率”，不是全站真实好评率。
5. **品类是多标签字段**：除品类格局图外，其他图在筛选范围内按各自口径统计，多品类游戏会在相应品类中重复计入；看数字时以图下口径为准。

## 六、验收记录与演示清单

### 已实现并验证（2026-12-18）

- 1920×1080：五个主题页每页 `scrollHeight = 1080`，无横向溢出、无文字越界；全部图表渲染成功。
- 1366×768：无横向溢出、无文字越界；页面保持可读可操作，个别页需短距离纵向滚动（词云页最长）。
- 图形类型：柱 + 折线、散点、箱线、热力、词云、折线共 6 类有效图形，已全部渲染。
- 4 个 KPI、Tooltip（全部图）、DataZoom（散点/趋势/在线）、VisualMap（热力图）、Toolbox（品类/散点/箱线/趋势/在线）均存在。
- 真实浏览器交互验证：点击筛选「卡牌类」→ KPI 变为 50 款，切到价格页后筛选仍在；「重置筛选」恢复 246 款。
- 空态：`Roguelike卡牌构建 + ¥100+` 下切到口碑页显示空态与“当前范围没有可分析的中文评论”，KPI 显示 0 款/0 条/—/0，证据栏不残留旧结论。
- 键盘 tab 逻辑：`ArrowRight`、`End`、`Home` 切换有效，hash 同步更新；`history` 监听已接入。
- 浏览器运行时 `error` 与 `unhandledrejection` 未捕获到异常；接口在 12 组正常/边界筛选组合下均返回 200，无 `None/nan/-%` 文案。
- 原有未提交的 `sql/README.md` 未触碰；仅在新本地分支 `feat/dashboard-story` 修改 dashboard。

### 现场演示顺序（建议 2–3 分钟）

1. 打开首页 `/#category`：先让观众看到顶部问题、4 个 KPI 和第一页结论“口碑冠军 ≠ 在线热度冠军”，停留 10 秒说明“总问题是做什么游戏更容易被接受”。
2. 按 `02 价格`：指出散点与箱线的分工，说清“免费样本平均好评率更低，但 r 只表示弱相关，不等于因果”。
3. 按 `03 时间`：先读证据栏“评论高度集中在近期，不能外推长期趋势”，再指热力图说明发行年份是供给侧结构，不拿它冒充评测热度。
4. 按 `04 口碑`：悬停词云 + 看右侧高频词榜，说明词频不是情感；只统计 1,795 条中文有效评论。
5. 按 `05 实时`：主动说明这是离线快照，不是实时流，不计加分；下一阶段才是 WebSocket + 流式计算。
6. 回到品类页，点一个品类筛选，例如「卡牌类」：KPI 和价格/时间/口碑页随筛选变化，顶部 `重置筛选` 恢复。注意品类页固定对比六类，页面已有说明。
7. 可展示键盘 `←/→` 切页、URL hash 保留页面；断网刷新仍能打开（vendor 全部本地）。

### 检查命令

```bash
# 语法
python -m compileall -q dashboard
node --check dashboard/static/js/app.js
node --check dashboard/static/js/charts.js

# 启动
python dashboard/serve.py
```

## 七、W5 计划（加分项，本轮未做）

- 新增 `realtime/ws_server.py`：FastAPI WebSocket，回放 `spider/realtime/` 的在线人数序列；
  后端做 2 项流式计算：滑动窗口均值（deque 定长缓冲）、每秒事件数 TPS + 阈值告警。
- 前端在 `services/realtime` 封装 `connect / subscribe / stop / disconnect`，业务组件不直接碰定时器；
  收到聚合结果后 1s 节流 `setOption`，断线自动重连、页面隐藏时断开。
- 当前「05 实时」页与证据栏已明确标注“离线快照”，后续把 `online.py` 的快照数据替换为订阅结果，并在页面改掉“未连接”状态后再宣称拿到加分。
- 当前环境的 Anaconda Python 中 fastapi 尚未安装；进入 W5 前需单独确认依赖安装位置与回滚方式，本轮没有新增依赖。

## 八、常见问题

| 现象 | 原因与处理 |
|---|---|
| `ModuleNotFoundError: pyecharts` | 没装依赖，`pip install -r requirements.txt` |
| 端口被占用 | `python dashboard/serve.py --port 8766` |
| 页面空白但接口有数据 | 检查 `static/vendor/echarts.min.js` 是否存在，Console 会有 404 |
| 词云不显示 | 词云扩展 `echarts-wordcloud.min.js` 未加载，或当前筛选下没有中文评论；页面会显示空态 |
| 切页后图表很窄 | 隐藏面板初始化后没有触发 resize；当前 `app.js` 会在显示后 `resizeByIds`，刷新页面即可验证 |
| 中文乱码 | 数据文件需 UTF-8；接口与模板均声明 UTF-8 |
