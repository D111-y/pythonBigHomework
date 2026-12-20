# -*- coding: utf-8 -*-
"""图6：中文评论高频词词云（jieba 分词）。"""
from pyecharts import options as opts
from pyecharts.charts import WordCloud

from dashboard import config
from dashboard.services.options import init_opts


def build(payload):
    cloud = WordCloud(init_opts=init_opts())
    cloud.add(
        "",
        payload["words"],
        word_size_range=[14, 62],
        shape="circle",
        rotate_step=45,
        word_gap=6,
        textstyle_opts=opts.TextStyleOpts(font_family="Microsoft YaHei"),
    )
    cloud.set_global_opts(
        title_opts=opts.TitleOpts(is_show=False),
        tooltip_opts=opts.TooltipOpts(
            is_show=True,
            background_color=config.TOOLTIP_BG,
            border_color=config.TOOLTIP_BORDER,
            textstyle_opts=opts.TextStyleOpts(color=config.TITLE_COLOR, font_size=12),
        ),
    )
    return cloud
