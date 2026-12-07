# 可视化大屏（W4）

对应任务书「模块 4：Python ECharts 前端可视化大屏」的**进阶路线**：
FastAPI / Flask + Pandas + Pyecharts + HTML/JS，后端用 `dump_options_with_quotes()` 输出图表 JSON，前端用下拉与标签筛选实现无刷新联动。

> 说明：任务书把进阶路线写成「FastAPI / Flask」二选一，本模块选 Flask，原因是组内环境已装 Flask，少一层依赖；
> 加分项要求的 WebSocket 服务在 W5 单独起 FastAPI（见文末计划），两者互不影响。

## 一、目录结构

```text
dashboard/
├── app.py                 Flask 应用：7 个只读接口 + 统一响应封装
├── serve.py               一键启动（python dashboard/serve.py）
├── config.py              路径、六品类、价格档、配色、停用词
├── services/
│   ├── data_store.py      读 clean 层 CSV，统一筛选与聚合（进程内单例）
│   └── options.py         主题样式、grid、tooltip、option 序列化
├── charts/
│   ├── category.py        图1 品类口碑与热度（柱 + 折线双轴）
│   ├── price_review.py    图2 价格与好评率（散点，按主品类分色）
│   ├── price_box.py       图3 各品类价格分布（箱线）
│   ├── year_heatmap.py    图4 发行年份 × 品类 样本分布（热力）
│   ├── trend.py           图5 月度评论量与好评率（柱 + 折线）
│   ├── wordcloud.py       图6 中文评论高频词（词云）
│   └── online.py          图7 全球在线快照（实时专区占位）
├── templates/index.html   大屏页面
└── static/
    ├── css/dashboard.css  深色商务风样式
    ├── js/api.js          请求封装（取消过期请求、统一错误）
    ├── js/charts.js       图表容器、tooltip 增强、resize 节流、销毁
    ├── js/app.js          筛选状态、卡片状态、整体刷新
    └── vendor/            本地 ECharts 5.5.1 + echarts-wordcloud 2.1.0（离线可用）
```

## 二、运行

```bash
pip install -r requirements.txt

# 在仓库根目录
python dashboard/serve.py            # 默认 http://127.0.0.1:8765
python dashboard/serve.py --port 9000
```

页面不依赖外网：ECharts 与词云扩展都在 `static/vendor/`，断网也能演示。

## 三、接口（与根 README 第六节契约一致）

| 接口 | 说明 |
|---|---|
| `GET /api/v1/meta/categories` | 六品类、价格档、批次、年份范围、总量 |
| `GET /api/v1/dashboard/summary` | 4 个指标卡：游戏数、有效评论、综合好评率、在线峰值 |
| `GET /api/v1/analysis/category` | 图1 |
| `GET /api/v1/analysis/price-review` | 图2 |
| `GET /api/v1/analysis/price-distribution` | 图3（契约外的补充接口） |
| `GET /api/v1/analysis/year-heatmap` | 图4（契约外的补充接口） |
| `GET /api/v1/analysis/time-trend` | 图5 |
| `GET /api/v1/analysis/word-frequency` | 图6 |
| `GET /api/v1/snapshots/online` | 图7 |
| `GET /api/v1/health` | 健康检查 |

公共筛选参数：`category_ids`（逗号分隔）、`release_year_from`、`release_year_to`、`price_band`（`all/free/0-50/50-100/100+`）、`batch_range`。
非法参数返回 `code=400` 与中文原因，不静默忽略。

响应统一为：

```json
{"code": 0, "message": "success", "data": {"option": {}, "insight": "…", "chart": "category"}, "meta": {"batch_id": "wave1", "rule_version": "w3-r1-r8", "generated_at": "…"}}
```

`data.option` 就是 pyecharts dump 出来的 ECharts option，前端直接 `setOption`。

## 四、六张图的口径

| 图 | 数据来源 | 口径与陷阱 |
|---|---|---|
| 品类口碑与热度 | `dim_games` + `fact_reviews` | 好评率=该品类游戏评论的好评占比；`品类` 是多值字段，按 `|` 拆成 bridge 长表，多品类游戏会在各品类同时计入。**本图始终对比六品类，不受品类筛选影响**，否则筛选后只剩一根柱子 |
| 价格与好评率 | `dim_games.现价` + 每游戏好评率 | 现价 `NaN` = 详情未采到（16 款），**不等于免费**；免费游戏现价 0，单独统计 |
| 价格分布 | `dim_games.现价` | 箱线图 5 数概括自算；某品类不足 5 款则不出箱体 |
| 发行年份 × 品类 | `dim_games.发行年份` | 颜色=样本游戏数，悬浮显示该组平均好评率；不用评测年份，因为 99.6% 评论集中在 2026 年，按评测年份会退化成一整列 |
| 月度趋势 | `fact_reviews.评测日期` | 只展示最近 18 个月；**评论数 <10 的月份不出好评率**（样本太小时好评率会 0/100 跳变） |
| 中文词云 | `fact_reviews.评测正文` | 仅 `是否中文=true` 且有正文（≥8 字）的评论，jieba 分词 + 停用词，取 Top120；按筛选条件缓存 |

## 五、已知限制（报告里要写清楚）

1. **单批次**：目前只有 `wave1`（2026-12-03），所以没有真正的跨期对比，图5 只能叫"月度趋势"。补抓第二期后，接口加 `batch_range` 即可做同口径对比。
2. **评论时间高度集中**：24,182 条评论中 99.6% 落在 2026 年，Steam 评价页只返回近期评价，属于采集口径限制，不能当作"热度逐年上升"的证据。
3. **详情缺失 16 款**：这 16 款没有价格/发行年份，价格与年份相关的图会自动少这 16 款，指标卡里单独标注。
4. **评论按游戏截断**：每款游戏最多取 100 条评论，好评率是"样本好评率"，不是全站真实好评率。

## 六、W5 计划（加分项）

- 新增 `realtime/ws_server.py`：FastAPI WebSocket，回放 `spider/realtime/` 的在线人数序列；
  后端做 2 项流式计算：滑动窗口均值（deque 定长缓冲）、每秒事件数 TPS + 阈值告警。
- 前端 `services/realtime`：`connect / subscribe / stop / disconnect` 四个方法，业务组件不直接碰定时器；
  收到聚合结果后 1s 节流 `setOption`，断线自动重连、页面隐藏时断开。
- 现有「实时监控专区」结构与样式已就位，只需把 `online.js` 的快照数据换成订阅结果。

## 七、现场演示检查清单

1. 先 `python dashboard/serve.py`，浏览器打开 `http://127.0.0.1:8765`，确认 4 张指标卡与 6 张图都有数据。
2. 点两个品类 → 除图1 外全部联动；点「重置筛选」恢复全量。
3. 价格档切 `¥100+`、年份选 `2024—2026`，确认图2/图3 样本数变化且不报错。
4. 把品类全取消再全选，确认空态提示与恢复都正常（空态是 `.is-empty` 覆盖层）。
5. 按 F12 看 Console 无报错；缩窗口验证图表能自适应。
6. 断网后刷新，确认页面仍能打开（vendor 本地化）。

## 八、常见问题

| 现象 | 原因与处理 |
|---|---|
| `ModuleNotFoundError: pyecharts` | 没装依赖，`pip install -r requirements.txt` |
| 端口被占用 | `python dashboard/serve.py --port 8766` |
| 页面空白但接口有数据 | 检查 `static/vendor/echarts.min.js` 是否存在，Console 会有 404 |
| 词云不显示 | 词云扩展 `echarts-wordcloud.min.js` 未加载，或当前筛选下没有中文评论 |
| 中文乱码 | 数据文件需 UTF-8；本机已验证 Flask 默认 UTF-8 响应 |
