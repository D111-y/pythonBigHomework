/* 图表渲染：统一容器、主题补丁、tooltip 可读性、resize 节流、实例销毁 */
const Charts = (() => {
  const FONT = '"Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif';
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
    if (Math.abs(num) >= 10000) return (num / 10000).toFixed(1) + " 万";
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

  function enhance(id, option) {
    const opt = Object.assign({}, option);
    opt.backgroundColor = "transparent";
    opt.textStyle = Object.assign({ fontFamily: FONT, color: "#cbd5e1" }, opt.textStyle || {});
    opt.tooltip = Object.assign(
      {
        confine: true,
        backgroundColor: "rgba(15, 23, 42, 0.94)",
        borderColor: "rgba(56, 189, 248, 0.35)",
        textStyle: { color: "#e2e8f0", fontSize: 12, fontFamily: FONT },
      },
      opt.tooltip || {}
    );
    opt.animationDuration = 500;
    opt.animationDurationUpdate = 400;

    const series = opt.series || [];
    series.forEach((item) => {
      if (item.type !== "wordCloud") {
        item.itemStyle = Object.assign({ borderColor: "#0b1220" }, item.itemStyle || {});
      }
    });

    if (id === "chart-price_review") {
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
      // 空白年份不显示 0，避免整屏数字噪声
      if (opt.series && opt.series[0] && opt.series[0].label) {
        opt.series[0].label.formatter = (params) => (params.value && params.value[2] ? params.value[2] : "");
      }
    }

    if (id === "chart-wordcloud") {
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = (params) => escapeHtml(params.name) + "：" + formatNumber(params.value) + " 次";
      // 词云按主题色循环着色，避免默认彩虹色与深色大屏冲突
      if (opt.series && opt.series[0]) {
        opt.series[0].color = ["#38bdf8", "#818cf8", "#f472b6", "#34d399", "#fbbf24", "#fb7185"];
        opt.series[0].textStyle = Object.assign(
          { fontFamily: FONT, fontWeight: "bold" },
          opt.series[0].textStyle || {}
        );
      }
    }

    if (id === "chart-trend" || id === "chart-online") {
      opt.tooltip.trigger = "axis";
      opt.tooltip.valueFormatter = (value) => formatCompact(value);
      opt.tooltip.axisPointer = { type: "line", lineStyle: { color: "rgba(148, 163, 184, 0.4)" } };
    }

    if (id === "chart-category") {
      opt.tooltip.trigger = "axis";
      opt.tooltip.axisPointer = { type: "shadow" };
    }

    return opt;
  }

  function render(id, option) {
    const chart = init(id);
    if (!chart || !option) return false;
    chart.setOption(enhance(id, option), true);
    return true;
  }

  function resizeAll() {
    instances.forEach((chart) => {
      if (chart && !chart.isDisposed()) chart.resize();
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
    resizeTimer = setTimeout(resizeAll, 200);
  });
  window.addEventListener("beforeunload", disposeAll);

  return { render, resizeAll, disposeAll, formatNumber, formatCompact, escapeHtml };
})();
