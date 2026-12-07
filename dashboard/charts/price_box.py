# -*- coding: utf-8 -*-
"""图3：各品类价格分布（箱线图，含免费游戏按 0 计）。"""
from pyecharts import options as opts
from pyecharts.charts import Boxplot

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, init_opts


def build(payload):
    box = Boxplot(init_opts=init_opts())
    box.add_xaxis(payload["categories"])
    box.add_yaxis(
        "价格分布",
        payload["boxes"],
        itemstyle_opts=opts.ItemStyleOpts(color="#818cf8", border_color="#c7d2fe"),
        label_opts=opts.LabelOpts(is_show=False),
    )
    global_opts = base_global_opts("")
    global_opts["xaxis_opts"] = opts.AxisOpts(
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=11, interval=0),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["yaxis_opts"] = axis_opts("现价（¥）", min_=0, max_=420)
    global_opts["tooltip_opts"] = opts.TooltipOpts(
        trigger="item",
        background_color="rgba(15, 23, 42, 0.92)",
        border_color="rgba(56, 189, 248, 0.35)",
        textstyle_opts=opts.TextStyleOpts(color="#e2e8f0", font_size=12),
    )
    box.set_global_opts(**global_opts)
    apply_grid(box, "5%", "5%", "16%", "14%")
    return box
