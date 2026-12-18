/* 图表渲染：统一主题补丁、tooltip 可读性、隐藏页安全 resize、实例销毁 */
const Charts = (() => {
  const FONT = '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif';
  const DISPLAY_FONT = '"Bahnschrift", "DIN Alternate", "Segoe UI", sans-serif';
  const PAPER = "#edf2ec";
  const PAPER_DIM = "#a5b6b7";
  const GRID = "rgba(181, 204, 203, 0.13)";
  const TOOLTIP_BG = "rgba(8, 17, 23, 0.96)";
  const TOOLTIP_BORDER = "rgba(233, 175, 89, 0.38)";
  const CATEGORY_COLORS = {
    "卡牌类": "#e1a45b",
    "沙盒类": "#63ad98",
    "体育类": "#68a9d2",
    "动作冒险类": "#c97a68",
    "Roguelike卡牌构建": "#9f8dc8",
    "开放世界": "#9cac76",
  };
  const WORD_COLORS = ["#e9af59", "#6eafd0", "#edf2ec", "#63ad98", "#9f8dc8", "#c98470"];
  const instances = new Map();

  function escapeHtml(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[ch]));
  }

  function formatNumber(value) {
    if (value === null || value === undefined) return "-";
    return Number(value).toLocaleString("zh-CN");
  }

  function formatCompact(value) {
    const num = Number(value);
    if (!isFinite(num)) return "-";
    if (Math.abs(num) >= 100000000) return (num / 100000000).toFixed(2) + " 亿";
    if (Math.abs(num) >= 10000) {
      const wan = num / 10000;
      return (Math.abs(wan) >= 100 ? Math.round(wan).toLocaleString("zh-CN") : wan.toFixed(1)) + " 万";
    }
    return formatNumber(num);
  }

  function init(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    let chart = instances.get(id);
    if (!chart || chart.isDisposed()) {
      chart = echarts.init(el, null, { renderer: "canvas" });
      instances.set(id, chart);
    }
    return chart;
  }

  function list(value, fallback) {
    return Array.isArray(value) ? value : fallback;
  }

  function enhance(id, option) {
    const opt = Object.assign({}, option);
    opt.backgroundColor = "transparent";
    opt.textStyle = Object.assign({ fontFamily: FONT, color: PAPER_DIM }, opt.textStyle || {});
    opt.tooltip = Object.assign(
      {
        confine: true,
        backgroundColor: TOOLTIP_BG,
        borderColor: TOOLTIP_BORDER,
        borderWidth: 1,
        padding: [9, 11],
        textStyle: { color: PAPER, fontSize: 12, fontFamily: FONT },
      },
      opt.tooltip || {}
    );
    opt.animationDuration = 460;
    opt.animationDurationUpdate = 360;
    opt.animationEasing = "cubicOut";
    opt.animationEasingUpdate = "cubicOut";

    const series = list(opt.series, []);
    series.forEach((item) => {
      if (item.type !== "wordCloud") {
        item.itemStyle = Object.assign({ borderColor: "#0b161f" }, item.itemStyle || {});
      }
    });

    // 图例靠左、工具箱靠右、共同占用图表顶部一行，避免碰撞双轴标题。
    list(opt.legend, []).forEach((item) => {
      item.top = "0%";
      item.left = "left";
      delete item.right;
      item.itemWidth = 12;
      item.itemHeight = 8;
      item.itemGap = 8;
      item.textStyle = Object.assign(
        { color: PAPER_DIM, fontFamily: FONT, fontSize: 10 },
        item.textStyle || {}
      );
    });
    const toolboxes = Array.isArray(opt.toolbox) ? opt.toolbox : (opt.toolbox ? [opt.toolbox] : []);
    toolboxes.forEach((item) => {
      item.top = "0%";
      item.right = "0%";
      delete item.left;
      item.itemSize = 13;
      item.itemGap = 9;
      item.iconStyle = Object.assign(
        { borderColor: PAPER_DIM, color: "transparent", borderWidth: 1 },
        item.iconStyle || {}
      );
      item.emphasis = Object.assign(
        { iconStyle: { borderColor: "#e9af59", color: "rgba(233,175,89,.12)" } },
        item.emphasis || {}
      );
    });

    // ECharts 默认的亮蓝 DataZoom 滑块太像通用 BI 模板，统一换成暗房配色。
    list(opt.dataZoom, []).forEach((item) => {
      if (item.type !== "slider") return;
      item.height = 12;
      item.bottom = "2%";
      item.borderColor = "rgba(181, 204, 203, 0.12)";
      item.backgroundColor = "rgba(11, 22, 31, 0.7)";
      item.fillerColor = "rgba(110, 175, 208, 0.2)";
      item.handleStyle = { color: "#e9af59", borderColor: "#e9af59" };
      item.moveHandleStyle = { color: "#f3c579", borderColor: "#f3c579" };
      item.textStyle = { color: "#768b92", fontFamily: FONT, fontSize: 9 };
      item.dataBackground = {
        lineStyle: { color: "rgba(181, 204, 203, 0.25)" },
        areaStyle: { color: "rgba(181, 204, 203, 0.1)" },
      };
      item.selectedDataBackground = {
        lineStyle: { color: "rgba(110, 175, 208, 0.55)" },
        areaStyle: { color: "rgba(110, 175, 208, 0.16)" },
      };
    });

    if (id === "chart-category") {
      opt.tooltip.trigger = "axis";
      opt.tooltip.axisPointer = { type: "shadow", shadowStyle: { color: "rgba(237, 242, 236, 0.04)" } };
      list(opt.yAxis, []).forEach((axis, index) => {
        axis.name = "";
        axis.axisLabel = Object.assign({}, axis.axisLabel || {}, {
          fontFamily: DISPLAY_FONT,
          formatter: index === 0 ? (value) => formatCompact(value) : (value) => value + "%",
        });
      });
    }

    if (id === "chart-price_review") {
      // 按主品类共享同一套颜色；图例也跟随 series 的实际颜色。
      series.forEach((item) => {
        const color = CATEGORY_COLORS[item.name];
        if (color) item.itemStyle = Object.assign({}, item.itemStyle || {}, { color });
      });
      // 六个品类图例在 1366 宽屏会占满一行，工具箱下移半行，避免和“开放世界”挤在一起。
      toolboxes.forEach((item) => { item.top = "22px"; });
      list(opt.xAxis, []).forEach((axis) => { axis.name = ""; });
      list(opt.yAxis, []).forEach((axis) => { axis.name = ""; });
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = (params) => {
        const value = params.data || [];
        const name = value[3] || params.name;
        return (
          "<b>" + escapeHtml(name) + "</b><br/>" +
          "现价：¥" + escapeHtml(value[0]) + "<br/>" +
          "好评率：" + escapeHtml(value[1]) + "%<br/>" +
          "样本评论：" + formatNumber(value[2]) + " 条"
        );
      };
    }

    if (id === "chart-price_box") {
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = (params) => {
        const raw = params.data;
        const value = Array.isArray(raw) ? raw : (raw && raw.value) || [];
        if (value.length < 5) return escapeHtml(params.name);
        return (
          "<b>" + escapeHtml(params.name) + "</b><br/>" +
          "最低：¥" + escapeHtml(value[0]) + "<br/>" +
          "Q1：¥" + escapeHtml(value[1]) + "<br/>" +
          "中位数：¥" + escapeHtml(value[2]) + "<br/>" +
          "Q3：¥" + escapeHtml(value[3]) + "<br/>" +
          "最高：¥" + escapeHtml(value[4])
        );
      };
      list(opt.xAxis, []).forEach((axis) => {
        axis.axisLabel = Object.assign({}, axis.axisLabel || {}, {
          color: PAPER_DIM,
          fontFamily: FONT,
          fontSize: 10,
        });
      });
    }

    if (id === "chart-year_heatmap") {
      const years = ((opt.xAxis && opt.xAxis[0] && opt.xAxis[0].data) || []).slice();
      const categories = ((opt.yAxis && opt.yAxis[0] && opt.yAxis[0].data) || []).slice();
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = (params) => {
        const value = params.value || [];
        const rate = value[3] == null ? "暂无评论样本" : "平均好评率 " + value[3] + "%";
        return (
          "<b>" + escapeHtml(years[value[0]]) + " 年 · " + escapeHtml(categories[value[1]]) + "</b><br/>" +
          "游戏数：" + formatNumber(value[2]) + " 款<br/>" + rate
        );
      };
      if (series[0]) {
        // 高样本量格子用浅琥珀/苔绿底，改用深色字，保证 10px 数字仍可读。
        series[0].data = list(series[0].data, []).map((raw) => {
          const value = Array.isArray(raw) ? raw : (raw && raw.value) || [];
          const strong = Number(value[2] || 0) >= 8;
          return {
            value,
            label: { color: strong ? "#0a161d" : PAPER },
          };
        });
        series[0].label = Object.assign({}, series[0].label || {}, {
          fontFamily: DISPLAY_FONT,
          fontSize: 10,
          fontWeight: 600,
          formatter: (params) => (params.value && params.value[2] ? params.value[2] : ""),
        });
      }
      list(opt.visualMap, []).forEach((item) => {
        item.textStyle = Object.assign({}, item.textStyle || {}, { color: PAPER_DIM, fontFamily: FONT });
      });
    }

    if (id === "chart-trend" || id === "chart-online") {
      opt.tooltip.trigger = "axis";
      opt.tooltip.valueFormatter = (value) => formatCompact(value);
      opt.tooltip.axisPointer = {
        type: "line",
        lineStyle: { color: "rgba(237, 242, 236, 0.36)" },
      };
      list(opt.xAxis, []).forEach((axis) => {
        axis.axisLabel = Object.assign({}, axis.axisLabel || {}, {
          color: PAPER_DIM,
          fontFamily: DISPLAY_FONT,
        });
      });
      list(opt.yAxis, []).forEach((axis) => {
        axis.name = "";
        axis.axisLabel = Object.assign({}, axis.axisLabel || {}, { fontFamily: DISPLAY_FONT });
      });
      if (id === "chart-trend") {
        const yAxes = list(opt.yAxis, []);
        if (yAxes[0]) yAxes[0].axisLabel.formatter = (value) => formatCompact(value);
        if (yAxes[1]) yAxes[1].axisLabel.formatter = (value) => value + "%";
      } else {
        list(opt.yAxis, []).forEach((axis) => {
          axis.axisLabel.formatter = (value) => formatCompact(value);
        });
      }
    }

    if (id === "chart-wordcloud") {
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = (params) => escapeHtml(params.name) + "：" + formatNumber(params.value) + " 次";
      if (series[0]) {
        // pyecharts 会给每个词写一个随机 textStyle.color，这里必须逐项覆盖，
        // 否则外层 color 调色板不会生效，词云会重新变成彩虹色。
        series[0].data = list(series[0].data, []).map((item, index) => {
          const word = Object.assign({}, item);
          word.textStyle = Object.assign({}, word.textStyle || {}, {
            color: WORD_COLORS[index % WORD_COLORS.length],
            fontFamily: FONT,
            fontWeight: index < 6 ? "600" : "400",
          });
          return word;
        });
        series[0].sizeRange = [14, 56];
        series[0].rotationRange = [-15, 15];
        series[0].rotationStep = 15;
        series[0].textStyle = Object.assign({ fontFamily: FONT }, series[0].textStyle || {});
      }
    }

    // 坐标轴文字和网格线统一由前端再做一层兜底，避免某个新图忘了套主题。
    function themeAxis(axis) {
      if (!axis) return;
      const entries = Array.isArray(axis) ? axis : [axis];
      entries.forEach((item) => {
        if (!item || typeof item !== "object") return;
        item.axisLabel = Object.assign({ fontFamily: FONT, color: PAPER_DIM }, item.axisLabel || {});
        item.axisLine = Object.assign({ lineStyle: { color: GRID } }, item.axisLine || {});
      });
    }
    themeAxis(opt.xAxis);
    themeAxis(opt.yAxis);

    return opt;
  }

  function render(id, option) {
    const chart = init(id);
    if (!chart || !option) return false;
    chart.setOption(enhance(id, option), true);
    return true;
  }

  function resizeByIds(ids) {
    ids.forEach((id) => {
      const chart = instances.get(id);
      if (chart && !chart.isDisposed()) chart.resize();
    });
  }

  function resizeAll() {
    instances.forEach((chart, id) => {
      const el = document.getElementById(id);
      if (chart && !chart.isDisposed() && el && el.clientWidth > 0) chart.resize();
    });
  }

  function disposeAll() {
    instances.forEach((chart) => {
      if (chart && !chart.isDisposed()) chart.dispose();
    });
    instances.clear();
  }

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(resizeAll, 180);
  });
  window.addEventListener("beforeunload", disposeAll);

  return {
    render,
    resizeByIds,
    resizeAll,
    disposeAll,
    formatNumber,
    formatCompact,
    escapeHtml,
  };
})();
