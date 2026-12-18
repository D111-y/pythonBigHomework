# -*- coding: utf-8 -*-
"""图4：发行年份 × 品类 样本分布热力图（颜色=游戏数，悬浮看平均好评率）。"""
from pyecharts import options as opts
from pyecharts.charts import HeatMap

from dashboard import config
from dashboard.services.options import apply_grid, base_global_opts, init_opts


def build(payload):
    heat = HeatMap(init_opts=init_opts())
    heat.add_xaxis(payload["x"])
    heat.add_yaxis(
        "游戏数",
        payload["y"],
        payload["data"],
        label_opts=opts.LabelOpts(is_show=True, color=config.TITLE_COLOR, font_size=10, position="inside"),
    )
    global_opts = base_global_opts("", legend_show=False, toolbox=False)
    global_opts["yaxis_opts"] = opts.AxisOpts(
        type_="category",
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=11),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["xaxis_opts"] = opts.AxisOpts(
        type_="category",
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=11),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["visualmap_opts"] = opts.VisualMapOpts(
        is_show=True,
        is_piecewise=True,
        pieces=[dict(piece) for piece in config.HEAT_PIECES],
        orient="horizontal",
        pos_left="center",
        pos_bottom="0%",
        dimension=2,
        item_width=14,
        item_height=9,
        textstyle_opts=opts.TextStyleOpts(color=config.TEXT_COLOR, font_size=10),
    )
    heat.set_global_opts(**global_opts)
    apply_grid(heat, "12%", "4%", "8%", "18%")
    return heat
