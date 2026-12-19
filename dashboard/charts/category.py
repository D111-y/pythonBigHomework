# -*- coding: utf-8 -*-
"""图1：六品类口碑与热度对比（柱状 + 折线双轴）。"""
from pyecharts import options as opts
from pyecharts.charts import Bar, Line

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, init_opts


def build(payload):
    rows = payload["rows"]
    cats = [r["category"] for r in rows]
    online = [r["avg_online"] for r in rows]
    rate = [r["positive_rate_pct"] if r["positive_rate_pct"] is not None else 0 for r in rows]
    online_items = [
        opts.BarItem(
            name=cat,
            value=value,
            itemstyle_opts=opts.ItemStyleOpts(
                color=config.CATEGORY_COLORS.get(cat, config.ACCENT_2),
                border_radius=[2, 2, 0, 0],
            ),
        )
        for cat, value in zip(cats, online)
    ]

    bar = Bar(init_opts=init_opts())
    bar.add_xaxis(cats)
    bar.add_yaxis(
        "平均在线人数",
        online_items,
        yaxis_index=0,
        bar_width="42%",
        itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT_2),
        label_opts=opts.LabelOpts(is_show=False),
    )
    bar.extend_axis(yaxis=axis_opts("好评率（%）", min_=0, max_=110))

    global_opts = base_global_opts("")
    global_opts["xaxis_opts"] = opts.AxisOpts(
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=11, interval=0),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["yaxis_opts"] = axis_opts("平均在线人数")
    bar.set_global_opts(**global_opts)

    line = (
        Line()
        .add_xaxis(cats)
        .add_yaxis(
            "好评率",
            rate,
            yaxis_index=1,
            is_smooth=True,
            symbol_size=7,
            linestyle_opts=opts.LineStyleOpts(width=2.4, color=config.ACCENT),
            itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT),
            label_opts=opts.LabelOpts(
                is_show=True, color=config.ACCENT, font_size=11, formatter="{c}%", position="top"
            ),
        )
    )
    chart = bar.overlap(line)
    chart.options["series"][-1]["z"] = 5
    apply_grid(chart, "5%", "9%", "16%", "10%")
    return chart
