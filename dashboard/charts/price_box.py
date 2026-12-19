# -*- coding: utf-8 -*-
"""图3：各品类价格分布（箱线图，含免费游戏按 0 计）。"""
from pyecharts import options as opts
from pyecharts.charts import Boxplot

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, init_opts


def build(payload):
    box = Boxplot(init_opts=init_opts())
    box.add_xaxis(payload["categories"])
    items = [
        opts.BoxplotItem(
            name=cat,
            value=value,
            itemstyle_opts=opts.ItemStyleOpts(
                color=config.CATEGORY_COLORS.get(cat, config.ACCENT_2),
                border_color=config.CATEGORY_COLORS.get(cat, config.ACCENT_2),
                border_width=1.4,
                opacity=0.78,
            ),
        )
        for cat, value in zip(payload["categories"], payload["boxes"])
    ]
    box.add_yaxis(
        "价格分布",
        items,
        itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT_2),
        label_opts=opts.LabelOpts(is_show=False),
    )
    global_opts = base_global_opts("", legend_show=False)
    global_opts["xaxis_opts"] = opts.AxisOpts(
        axislabel_opts=opts.LabelOpts(
            color=config.TEXT_COLOR, font_size=10, interval=0, rotate=22
        ),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(is_show=False),
    )
    global_opts["yaxis_opts"] = axis_opts(payload["column"] + "（¥）", min_=0)
    global_opts["tooltip_opts"] = opts.TooltipOpts(
        trigger="item",
        background_color=config.TOOLTIP_BG,
        border_color=config.TOOLTIP_BORDER,
        textstyle_opts=opts.TextStyleOpts(color=config.TITLE_COLOR, font_size=12),
    )
    box.set_global_opts(**global_opts)
    apply_grid(box, "5%", "5%", "16%", "19%")
    return box
