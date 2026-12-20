# -*- coding: utf-8 -*-
"""散点按筛选命中的标签分色，同时命中多个品类的游戏只画一次。"""
from pyecharts import options as opts
from pyecharts.charts import Scatter

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, datazoom_slider, init_opts


def build(payload):
    scatter = Scatter(init_opts=init_opts())
    scatter.add_xaxis([])
    for series in payload["series"]:
        color = config.CATEGORY_COLORS.get(series["name"], "#b7bed7")
        scatter.add_yaxis(
            series["name"],
            series["data"],
            symbol_size=8.5,
            itemstyle_opts=opts.ItemStyleOpts(color=color, opacity=0.88, border_color="#0b161f"),
            label_opts=opts.LabelOpts(is_show=False),
        )

    global_opts = base_global_opts("", datazoom=datazoom_slider(0, 100))
    global_opts["xaxis_opts"] = axis_opts(payload["x_name"] + "（¥）", type_="value")
    global_opts["yaxis_opts"] = axis_opts("好评率（%）", type_="value", min_=0, max_=100)
    scatter.set_global_opts(**global_opts)
    apply_grid(scatter, "6%", "5%", "16%", "14%")
    return scatter
