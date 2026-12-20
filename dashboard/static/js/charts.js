/* ECharts 共用外观与事件。每次只绘制当前章节的可见图表。 */
const Charts = (() => {
  const instances = new Map();
  const layouts = new Map();
  const lime = "#c1f574", lilac = "#ad95ff", muted = "#a8adc3";
  const fmt = v => v == null ? "—" : Number(v).toLocaleString("zh-CN");
  const pct = v => v == null ? "—" : fmt(v) + "%";
  const escape = str => String(str ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);
  const short = s => s.replace("Roguelike卡牌构建", "Roguelike\n卡牌构建");
  const compact = n => n >= 10000 ? +(n / 10000).toFixed(2) + "万" : fmt(n);
  const vertical = (top, bottom) => ({
    type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: top }, { offset: 1, color: bottom }]
  });

  function common(opt, narrow) {
    opt.backgroundColor = "transparent";
    opt.animation = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    opt.animationDuration = 420;
    opt.animationDurationUpdate = 380;
    opt.textStyle = { fontFamily: '"Segoe UI","Microsoft YaHei UI",sans-serif', color: muted };
    opt.tooltip = {
      ...opt.tooltip, confine: true, backgroundColor: "#1e1f2d", borderColor: "#404259",
      padding: [10, 14], textStyle: { color: "#f2f3fa", fontSize: narrow ? 14 : 15 },
      extraCssText: "max-width:95%;white-space:normal;overflow-wrap:anywhere;line-height:1.7",
      axisPointer: { type: "shadow", shadowStyle: { color: "#ffffff05" } }
    };
    (opt.legend || []).forEach(l => {
      // 滚动图例的翻页器也占宽度，明确限定容器，避免它盖住右侧工具栏。
      Object.assign(l, { top: 0, left: 0, type: "scroll", right: "auto",
        width: opt.toolbox?.show ? (narrow ? "63%" : "81%") : "98%",
        itemWidth: 12, itemHeight: 9, itemGap: narrow ? 10 : 17, textStyle: { fontSize: narrow ? 13 : 14, color: muted },
        pageIconSize: 13, pageIconColor: lilac, pageTextStyle: { color: muted } });
    });
    if (opt.toolbox) {
      const t = opt.toolbox;
      Object.assign(t, { left: "auto", top: 0, right: 0, itemSize: 14, itemGap: 13, iconStyle: { borderColor: muted } });
      // 数据视图仅供阅读。避免默认编辑器在类别数组中将空值改为零。
      if (t.feature?.dataView) Object.assign(t.feature.dataView, {
        readOnly: true, backgroundColor: "#191a25", textColor: "#eee", textareaColor: "#15161f",
        textareaBorderColor: "#343544", buttonColor: "#6253a7"
      });
    }
    for (const axis of [...(opt.xAxis || []), ...(opt.yAxis || [])]) {
      axis.name = "";
      axis.axisTick = { show: false };
      axis.axisLine = { show: false };
      axis.splitLine = { show: axis.type !== "category", lineStyle: { type: "dashed", color: "#31323f" } };
      axis.axisLabel = { color: muted, fontSize: narrow ? 13 : 14, margin: 12, hideOverlap: true };
    }
    (opt.dataZoom || []).forEach(z => {
      if (z.type === "slider") Object.assign(z, {
        height: 13, bottom: 2, borderColor: "transparent", backgroundColor: "#2a2c39",
        fillerColor: "#aa96ff35", handleStyle: { color: lilac, borderColor: lilac },
        showDataShadow: false, textStyle: { color: muted, fontSize: 13 }
      });
    });
    if (opt.grid) opt.grid = { containLabel: true, top: 58, bottom: opt.dataZoom?.length ? 40 : 10, left: 6, right: 12 };
  }

  function enhance(id, data, narrow) {
    // 保留服务器的原始配置，跨越窄屏断点、回到完整快照时都从相同数据重绘。
    const opt = structuredClone(data.option);
    common(opt, narrow);
    const [a, b] = opt.series;
    const x = opt.xAxis?.[0], y = opt.yAxis?.[0], y2 = opt.yAxis?.[1];
    if (y2) {
      y2.axisLabel.formatter = "{value}%";
      y2.splitLine.show = false;
      y2.splitNumber = 5;
    }
    if (id === "category") {
      opt.grid.top = 72;
      opt.grid.bottom = 3;
      y.axisLabel.formatter = compact;
      x.axisLabel = { ...x.axisLabel, formatter: short, interval: 0, rotate: narrow ? 35 : 0, lineHeight: 18, hideOverlap: false };
      const filter = data.rows.some(r => r.selected);
      a.barMaxWidth = 72;
      a.data = data.rows.map(r => ({
        value: r[data.metric], itemStyle: { borderRadius: [6, 6, 0, 0],
          color: vertical("#b29aff", "#7153df"), opacity: filter && !r.selected ? .35 : 1 }
      }));
      b.data = data.rows.map(r => ({
        value: [r.category, r.positive_rate_pct], itemStyle: { opacity: filter && !r.selected ? .55 : 1 }
      }));
      b.symbolSize = narrow ? 7 : 10;
      b.itemStyle = { color: lime, borderColor: "#1c2231", borderWidth: 2 };
      b.label = { show: true, position: "top", color: lime, fontSize: narrow ? 12 : 14, fontWeight: 650,
        formatter: p => p.value[1] == null ? "" : pct(p.value[1]),
        textBorderColor: "#161622", textBorderWidth: 3 };
      opt.tooltip.formatter = params => {
        if (!params.length) return "";
        const r = data.rows[params[0].dataIndex];
        return "<b>" + escape(r.category) + "</b>　" + r.games + " 款" + (r.games ?
          "<br>样本好评率　" + pct(r.positive_rate_pct) + "<br>平均在线　" + fmt(r.avg_online) +
          "<br>在线中位数　" + fmt(r.median_online) + "<br>在线观测　" + r.online_count + " 款" +
          "<br>头部占比　" + pct(r.share_pct) : "<br>无匹配样本");
      };
    }
    if (id === "price_review") {
      y.axisLabel.formatter = "{value}%";
      x.axisLabel.formatter = "¥{value}";
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = p => {
        const v = p.data;
        return "<b>" + escape(v[3]) + "</b><br>" + escape(v[5].join(" / ")) +
          "<br>现价 ¥" + fmt(v[6]) + "　原价 ¥" + fmt(v[7]) + "<br>好评率 " + pct(v[1]) + " · " + v[2] + " 条评论";
      };
    }
    if (id === "price_box") {
      x.axisLabel = { ...x.axisLabel, formatter: short, interval: 0, rotate: narrow ? 35 : 0 };
      y.axisLabel.formatter = "¥{value}";
      opt.tooltip.formatter = p => "<b>" + escape(p.name) + "</b>　" + data.counts[p.dataIndex] +
        " 款<br>" + ["最低", "Q1", "中位价", "Q3", "最高"].map((title, i) =>
          title + "　¥" + fmt(p.data.value[i])).join("<br>");
    }
    if (id === "year_heatmap") {
      opt.grid = { top: 8, bottom: 62, left: 0, right: 8, containLabel: true };
      y.axisLabel.formatter = short;
      y.axisLabel.interval = 0;
      x.axisLabel.interval = 0;
      a.itemStyle = { borderColor: "#171821", borderWidth: 3, borderRadius: 6 };
      a.label = { show: true, fontWeight: 620, fontSize: narrow ? 12 : 14,
        color: "#fefefe", textBorderWidth: 2, textBorderColor: "#2d284e",
        formatter: p => fmt(p.value[2]) + (p.value[data.mode === "count" ? 3 : 6] < 3 ? "*" : "") };
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = p => {
        const v = p.value;
        return escape(y.data[v[1]]) + " · " + x.data[v[0]] + "<br>游戏 " + v[3] + " 款　有在线观测 " +
          v[6] + " 款<br>在线中位数 " + fmt(v[4]) + "<br>平均好评率 " + pct(v[5]);
      };
    }
    if (id === "trend" || id === "online") {
      x.axisLabel.formatter = v => id === "trend" ? v.slice(2) : v.slice(5, 16);
      y.axisLabel.formatter = compact;
      opt.tooltip.formatter = params => escape(params[0]?.axisValue) + params.map(p => {
        const v = Array.isArray(p.value) ? p.value[1] : p.value;
        return "<br>" + p.marker + escape(p.seriesName) + "　" + (p.seriesName === "好评率" ? pct(v) : fmt(v));
      }).join("");
    }
    if (id === "online") {
      a.lineStyle = { width: 2.5, color: lilac };
      a.itemStyle = { color: lilac };
      a.areaStyle = { color: vertical("#9573ff66", "#9573ff02") };
      y.scale = true;
      opt.legend[0].show = true;
      opt.legend[0].data = [a.name];
    }
    if (id === "wordcloud") {
      const colors = [lime, lilac, "#72cdf9", "#ff96b0", "#ffc285", "#e4e5f3"];
      a.data.forEach((item, i) => { item.textStyle = { color: colors[i % colors.length] }; });
      Object.assign(a, { width: "98%", height: "96%", sizeRange: [15, narrow ? 42 : 58], rotationRange: [0, 0], gridSize: 7 });
      opt.tooltip.trigger = "item";
      opt.tooltip.formatter = p => escape(p.name) + "　" + fmt(p.value) + " 次";
    }
    return opt;
  }

  function clear(id, message) {
    const box = document.getElementById("box-" + id);
    layouts.delete(id);
    instances.get(id)?.clear();
    const node = box.querySelector(".message");
    node.textContent = message || "";
    node.hidden = !message;
    box.querySelector(".chart").setAttribute("aria-label", message || "");
  }

  function render(id, data) {
    if (!data.option) return clear(id, data.insight || "无匹配样本");
    const el = document.getElementById("chart-" + id);
    el.nextElementSibling.hidden = true;
    el.setAttribute("aria-label", data.insight);
    if (!instances.has(id)) instances.set(id, echarts.init(el));
    const chart = instances.get(id);
    chart.resize();
    const narrow = el.clientWidth < 510;
    layouts.set(id, { data, narrow });
    chart.setOption(enhance(id, data, narrow), true);
  }

  function stream(points) {
    const chart = instances.get("online");
    const last = points[points.length - 1];
    const start = points.length === 1;
    const patch = {
      xAxis: [{ data: points.map(p => p.captured_at) }],
      series: [
        { name: "全球在线人数", type: "line", data: points.map(p => p.online_users),
          showSymbol: points.length < 4, symbolSize: 7 },
        { name: "滚动均值", type: "line", showSymbol: false, data: points.map(p => p.rolling_mean),
          lineStyle: { color: lime, width: 2 }, itemStyle: { color: lime } }
      ]
    };
    if (start) {
      patch.legend = [{ show: true, width: "98%", data: ["全球在线人数", "滚动均值"] }];
      // 播放窗口持续移动，回到完整快照后再开放缩放和还原工具。
      patch.toolbox = { show: false };
      patch.dataZoom = [{ disabled: true, start: 0, end: 100 }, { show: false, start: 0, end: 100 }];
      patch.grid = { bottom: 10 };
    }
    chart.setOption(patch);
    chart.getDom().setAttribute("aria-label", last.captured_at + " 在线 " + fmt(last.online_users) + " 人");
  }

  function resize() {
    instances.forEach((chart, id) => {
      const width = chart.getDom().clientWidth;
      if (!width) return;
      const layout = layouts.get(id);
      // 在线图保留已经到达的帧和游标。
      if (layout && id !== "online" && layout.narrow !== (width < 510)) {
        render(id, layout.data);
      } else {
        chart.resize();
      }
    });
  }
  let timer;
  window.addEventListener("resize", () => {
    clearTimeout(timer);
    timer = setTimeout(resize, 120);
  });
  window.addEventListener("pagehide", e => {
    if (!e.persisted) instances.forEach(chart => chart.dispose());
  });
  return { render, clear, stream, resize, fmt, pct, escape };
})();
