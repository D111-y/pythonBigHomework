# -*- coding: utf-8 -*-
"""图表公共配置：统一配色、坐标轴样式与 option 序列化。"""
import json

from pyecharts import options as opts

from dashboard import config


def init_opts():
    return opts.InitOpts(width="100%", height="100%", bg_color="transparent")


def axis_opts(name="", **extra):
    """坐标轴通用样式；extra 透传给 AxisOpts（如 type_="value"、min_=0）。"""
    return opts.AxisOpts(
        name=name,
        name_textstyle_opts=opts.TextStyleOpts(color=config.TEXT_COLOR, font_size=12),
        axislabel_opts=opts.LabelOpts(color=config.TEXT_COLOR, font_size=11),
        axisline_opts=opts.AxisLineOpts(linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)),
        splitline_opts=opts.SplitLineOpts(
            is_show=True, linestyle_opts=opts.LineStyleOpts(color=config.GRID_LINE_COLOR)
        ),
        **extra,
    )


def tooltip(trigger="axis"):
    return opts.TooltipOpts(
        trigger=trigger,
        background_color=config.TOOLTIP_BG,
        border_color=config.TOOLTIP_BORDER,
        textstyle_opts=opts.TextStyleOpts(color=config.TITLE_COLOR, font_size=12),
    )


def apply_grid(chart, left="4%", right="4%", top="16%", bottom="12%"):
    """pyecharts 2.1 的 set_global_opts 不接受 grid_opts，直接写 grid 组件。"""
    chart.options["grid"] = {
        "left": left,
        "right": right,
        "top": top,
        "bottom": bottom,
        "containLabel": True,
    }
    return chart


def base_global_opts(title="", legend_show=True, datazoom=None, toolbox=True):
    """大屏通用的全局配置：标题、图例、工具箱、缩放。"""
    kwargs = {
        "title_opts": opts.TitleOpts(
            is_show=bool(title),
            title=title or "",
            title_textstyle_opts=opts.TextStyleOpts(color=config.TITLE_COLOR, font_size=13),
            pos_left="1%",
            pos_top="1%",
        ),
        "legend_opts": opts.LegendOpts(
            is_show=legend_show,
            textstyle_opts=opts.TextStyleOpts(color=config.TEXT_COLOR, font_size=11),
            pos_right="2%",
            pos_top="1%",
        ),
        "toolbox_opts": opts.ToolboxOpts(
            is_show=toolbox,
            pos_left=None,
            pos_right="2%",
            pos_top="12%",
            feature={
                "saveAsImage": {"title": "保存图片", "pixelRatio": 2},
                "dataView": {"title": "数据视图", "readOnly": True},
                "restore": {"title": "还原"},
            },
        ),
        "tooltip_opts": tooltip("axis"),
    }
    if datazoom is not None:
        kwargs["datazoom_opts"] = datazoom
    return kwargs


def datazoom_slider(start=0, end=100):
    return [
        opts.DataZoomOpts(type_="inside", range_start=start, range_end=end),
        opts.DataZoomOpts(type_="slider", range_start=start, range_end=end, pos_bottom="2%", height=14),
    ]


def serialize(chart):
    """pyecharts -> 可直接给前端 setOption 的 dict。"""
    if chart is None:
        return None
    return json.loads(chart.dump_options_with_quotes())
