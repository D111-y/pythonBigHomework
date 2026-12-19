"""离散品类的在线人数用柱，好评率以独立圆点标示。"""
from pyecharts import options as opts
from pyecharts.charts import Bar, Scatter

from dashboard import config
from dashboard.services.options import apply_grid, axis_opts, base_global_opts, init_opts


def build(payload):
    rows, key = payload["rows"], payload["metric"]
    names = [r["category"] for r in rows]
    label = "平均在线人数" if key == "avg_online" else "在线人数中位数"
    bar = Bar(init_opts=init_opts()).add_xaxis(names)
    bar.add_yaxis(label, [r[key] for r in rows], bar_width="43%",
                  itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT_2),
                  label_opts=opts.LabelOpts(is_show=False))
    bar.extend_axis(yaxis=axis_opts("好评率", min_=0, max_=100))
    bar.set_global_opts(xaxis_opts=opts.AxisOpts(type_="category"),
                        yaxis_opts=axis_opts(label, min_=0), **base_global_opts(""))
    scatter = Scatter().add_xaxis(names)
    scatter.add_yaxis("好评率", [r["positive_rate_pct"] for r in rows],
                      yaxis_index=1, symbol_size=10,
                      itemstyle_opts=opts.ItemStyleOpts(color=config.ACCENT),
                      label_opts=opts.LabelOpts(is_show=True, color=config.ACCENT,
                                                formatter="{@[1]}%", position="top"))
    chart = bar.overlap(scatter)
    chart.options["series"][-1]["z"] = 5
    apply_grid(chart, "1%", "1%", 60, 12)
    return chart
