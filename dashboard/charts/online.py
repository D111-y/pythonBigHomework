# -*- coding: utf-8 -*-
"""全站历史快照。开始回放后，前端以 WebSocket 推送的观测点更新此图。"""
from pyecharts import options as opts
from pyecharts.charts import Line

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, datazoom_slider, init_opts


def build(payload):
    labels = payload["labels"]
    values = payload["values"]

    line = Line(init_opts=init_opts())
    line.add_xaxis(labels)
    line.add_yaxis(
        "全球在线人数",
        values,
        is_smooth=False,
        symbol_size=0,
        is_symbol_show=False,
        linestyle_opts=opts.LineStyleOpts(width=2, color=config.ACCENT_2),
        itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT_2),
        areastyle_opts=opts.AreaStyleOpts(opacity=0.15, color=config.ACCENT_2),
        label_opts=opts.LabelOpts(is_show=False),
    )
    line.set_global_opts(
        xaxis_opts=opts.AxisOpts(
            type_="category",
            axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=10),
            axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
            splitline_opts=opts.SplitLineOpts(is_show=False),
        ),
        yaxis_opts=axis_opts("在线人数"),
        **base_global_opts("", legend_show=False, datazoom=datazoom_slider(0, 100)),
    )
    apply_grid(line, "6%", "4%", "16%", "12%")
    return line
