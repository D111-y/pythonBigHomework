"""发行组热力图。第 2 维为选中指标，其他维度用于悬停提示。"""
from pyecharts import options as opts
from pyecharts.charts import HeatMap

from dashboard import config
from dashboard.services.options import apply_grid, base_global_opts, init_opts


def build(payload):
    heat = HeatMap(init_opts=init_opts()).add_xaxis(payload["x"])
    heat.add_yaxis("游戏数" if payload["mode"] == "count" else "在线中位数",
                   payload["y"], payload["data"], label_opts=opts.LabelOpts(is_show=True))
    heat.set_global_opts(
        xaxis_opts=opts.AxisOpts(type_="category"),
        yaxis_opts=opts.AxisOpts(type_="category"),
        visualmap_opts=opts.VisualMapOpts(
            min_=0, max_=payload["max"], dimension=2, orient="horizontal", pos_left="center",
            pos_bottom="0%", item_width=9, item_height=128, is_calculable=True,
            range_color=["#2b2946", "#6552a6", "#9579ef", "#c1f574"],
            textstyle_opts=opts.TextStyleOpts(color=config.TEXT_COLOR)),
        **base_global_opts("", legend_show=False, toolbox=False)
    )
    apply_grid(heat, "1%", "3%", 12, 52)
    return heat
