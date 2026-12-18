# -*- coding: utf-8 -*-
"""图5：月度评论量与好评率趋势（柱状 + 折线，含 DataZoom）。"""
from pyecharts import options as opts
from pyecharts.charts import Bar, Line

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, datazoom_slider, init_opts


def build(payload):
    months = payload["months"]
    counts = payload["counts"]
    positive = payload["positive"]

    # 默认只显示最近 24 个月，避免 76 个月标签挤在一起
    start = 0 if len(months) <= 24 else round((1 - 24.0 / len(months)) * 100, 1)

    bar = Bar(init_opts=init_opts())
    bar.add_xaxis(months)
    bar.add_yaxis(
        "评论数",
        counts,
        yaxis_index=0,
        bar_max_width=14,
        itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT_2, border_radius=[2, 2, 0, 0]),
        label_opts=opts.LabelOpts(is_show=False),
    )
    bar.extend_axis(yaxis=axis_opts("好评率（%）", min_=0, max_=100))

    global_opts = base_global_opts("", datazoom=datazoom_slider(start, 100))
    global_opts["xaxis_opts"] = opts.AxisOpts(
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=10, rotate=45),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["yaxis_opts"] = axis_opts("评论数")
    bar.set_global_opts(**global_opts)

    line = (
        Line()
        .add_xaxis(months)
        .add_yaxis(
            "好评率",
            positive,
            yaxis_index=1,
            is_smooth=True,
            symbol_size=0,
            linestyle_opts=opts.LineStyleOpts(width=2, color=config.ACCENT),
            itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT),
            label_opts=opts.LabelOpts(is_show=False),
        )
    )
    chart = bar.overlap(line)
    chart.options["series"][-1]["z"] = 5
    apply_grid(chart, "5%", "7%", "16%", "20%")
    return chart
