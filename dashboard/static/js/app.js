/* 大屏主逻辑：
   全局筛选 → 当前章节的图表请求 → 状态与叙事渲染。
   只有当前章节会加载/重绘，切页时复用同一筛选状态。 */
(() => {
  const CATEGORY_COLORS = {
    "卡牌类": "#e1a45b",
    "沙盒类": "#63ad98",
    "体育类": "#68a9d2",
    "动作冒险类": "#c97a68",
    "Roguelike卡牌构建": "#9f8dc8",
    "开放世界": "#9cac76",
  };

  const CHAPTERS = {
    category: {
      label: "品类",
      tabId: "tab-category",
      panelId: "panel-category",
      charts: [{ id: "category", path: "/api/v1/analysis/category", primary: true }],
    },
    price: {
      label: "价格",
      tabId: "tab-price",
      panelId: "panel-price",
      charts: [
        { id: "price_review", path: "/api/v1/analysis/price-review", primary: true },
        { id: "price_box", path: "/api/v1/analysis/price-distribution", primary: false },
      ],
    },
    time: {
      label: "时间",
      tabId: "tab-time",
      panelId: "panel-time",
      charts: [
        { id: "trend", path: "/api/v1/analysis/time-trend", primary: true },
        { id: "year_heatmap", path: "/api/v1/analysis/year-heatmap", primary: false },
      ],
    },
    wordcloud: {
      label: "口碑",
      tabId: "tab-wordcloud",
      panelId: "panel-wordcloud",
      charts: [{ id: "wordcloud", path: "/api/v1/analysis/word-frequency", primary: true }],
    },
    online: {
      label: "实时",
      tabId: "tab-online",
      panelId: "panel-online",
      charts: [{ id: "online", path: "/api/v1/snapshots/online", primary: true, unfiltered: true }],
    },
  };
  const TAB_IDS = Object.keys(CHAPTERS);

  const state = {
    filters: {
      categories: [],
      yearFrom: "",
      yearTo: "",
      priceBand: "all",
      batch: "",
    },
    ready: false,
    activeTab: "category",
    version: 0,
    viewSeq: 0,
    summaryController: null,
    viewController: null,
    chartVersions: new Map(),
  };

  const byId = (id) => document.getElementById(id);

  function setStatus(text, kind) {
    const node = byId("status");
    if (!node) return;
    node.textContent = text || "";
    node.className = "status" + (kind ? " " + kind : "");
  }

  function nowText() {
    return new Date().toLocaleTimeString("zh-CN", {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function timeFromMeta(value) {
    if (!value) return nowText();
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return nowText();
    return date.toLocaleTimeString("zh-CN", {
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function currentParams() {
    const params = {};
    if (state.filters.categories.length) params.category_ids = state.filters.categories.join(",");
    if (state.filters.yearFrom !== "") params.release_year_from = state.filters.yearFrom;
    if (state.filters.yearTo !== "") params.release_year_to = state.filters.yearTo;
    if (state.filters.priceBand !== "all") params.price_band = state.filters.priceBand;
    params.batch_range = state.filters.batch || "wave1";
    return params;
  }

  function tabFromHash() {
    const raw = (window.location.hash || "").replace(/^#/, "");
    return Object.prototype.hasOwnProperty.call(CHAPTERS, raw) ? raw : "";
  }

  function setHash(tabId, replace) {
    const hash = "#" + tabId;
    if (window.location.hash === hash) return;
    if (replace && window.history && window.history.replaceState) {
      window.history.replaceState({ tab: tabId }, "", hash);
    } else if (window.history && window.history.pushState) {
      window.history.pushState({ tab: tabId }, "", hash);
    }
  }

  /* --------------------------------------------------------------- 元信息 */
  async function loadMeta() {
    const body = await API.get("/api/v1/meta/categories");
    const meta = body.data || {};
    renderCategoryChips(meta.categories || []);
    renderYearSelects(meta.year_range || {});
    renderPriceBands(meta.price_bands || []);
    renderBatches(meta.batches || []);

    const batch = (meta.batches || []).find((item) => item.value === state.filters.batch);
    if (byId("meta-batch")) {
      byId("meta-batch").textContent = batch ? batch.label : (body.meta.batch_id || "—");
    }
    if (byId("meta-rule")) byId("meta-rule").textContent = body.meta.rule_version || "—";
    state.ready = true;
  }

  function renderCategoryChips(categories) {
    const box = byId("category-chips");
    if (!box) return;
    box.textContent = "";
    categories.forEach((item) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.dataset.category = item.category_id;
      chip.style.setProperty("--cat-color", CATEGORY_COLORS[item.category_id] || "#a5b6b7");
      chip.setAttribute("aria-pressed", "false");

      const dot = document.createElement("span");
      dot.className = "chip__dot";
      dot.setAttribute("aria-hidden", "true");
      const name = document.createElement("span");
      name.textContent = item.name;
      const count = document.createElement("span");
      count.className = "chip__count";
      count.textContent = item.game_count;
      count.title = item.game_count + " 款样本";

      chip.append(dot, name, count);
      chip.addEventListener("click", () => {
        const value = chip.dataset.category;
        const selected = state.filters.categories.includes(value);
        if (selected) {
          state.filters.categories = state.filters.categories.filter((c) => c !== value);
          chip.setAttribute("aria-pressed", "false");
        } else {
          state.filters.categories = state.filters.categories.concat(value);
          chip.setAttribute("aria-pressed", "true");
        }
        scheduleRefresh();
      });
      box.appendChild(chip);
    });
  }

  function renderYearSelects(range) {
    const from = byId("year-from");
    const to = byId("year-to");
    if (!from || !to) return;
    const years = [];
    if (range.from && range.to) {
      for (let y = range.from; y <= range.to; y += 1) years.push(y);
    }
    years.reverse();
    [from, to].forEach((select) => {
      select.textContent = "";
      const any = document.createElement("option");
      any.value = "";
      any.textContent = "不限";
      select.appendChild(any);
      years.forEach((y) => {
        const option = document.createElement("option");
        option.value = String(y);
        option.textContent = y + " 年";
        select.appendChild(option);
      });
    });
    from.value = state.filters.yearFrom;
    to.value = state.filters.yearTo;
    from.addEventListener("change", () => {
      state.filters.yearFrom = from.value;
      scheduleRefresh();
    });
    to.addEventListener("change", () => {
      state.filters.yearTo = to.value;
      scheduleRefresh();
    });
  }

  function renderPriceBands(bands) {
    const select = byId("price-band");
    if (!select) return;
    select.textContent = "";
    bands.forEach((band) => {
      const option = document.createElement("option");
      option.value = band.value;
      option.textContent = band.label;
      select.appendChild(option);
    });
    select.value = state.filters.priceBand;
    select.addEventListener("change", () => {
      state.filters.priceBand = select.value;
      scheduleRefresh();
    });
  }

  function renderBatches(batches) {
    const select = byId("batch");
    if (!select) return;
    select.textContent = "";
    batches.forEach((batch) => {
      const option = document.createElement("option");
      option.value = batch.value;
      option.textContent = batch.label;
      select.appendChild(option);
    });
    if (!state.filters.batch && batches.length) state.filters.batch = batches[0].value;
    select.value = state.filters.batch || (batches[0] && batches[0].value) || "";
    select.addEventListener("change", () => {
      state.filters.batch = select.value;
      scheduleRefresh();
    });
  }

  /* ------------------------------------------------------------------ KPI */
  function renderKpis(kpi) {
    const box = byId("kpis");
    if (!box) return;
    const items = [
      {
        label: "样本游戏",
        value: Charts.formatNumber(kpi.games_count),
        unit: "款",
        sub: kpi.valid_price_games != null ? "其中 " + kpi.valid_price_games + " 款有现价可分析" : "",
      },
      {
        label: "样本评论",
        value: Charts.formatNumber(kpi.reviews_count),
        unit: "条",
        sub: "去重后 · 当前筛选范围",
      },
      {
        label: "样本综合好评率",
        value: kpi.positive_rate_pct == null ? "—" : kpi.positive_rate_pct + "%",
        unit: "",
        sub: "按评论数加权",
      },
      {
        label: "样本游戏在线峰值",
        value: Charts.formatCompact(kpi.peak_online),
        unit: "",
        sub: kpi.peak_online_game ? kpi.peak_online_game + " · 单时点人数" : "当前范围暂无在线数据",
      },
    ];
    box.textContent = "";
    items.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = "kpi";

      const number = document.createElement("span");
      number.className = "kpi__index";
      number.setAttribute("aria-hidden", "true");
      number.textContent = String(index + 1).padStart(2, "0");

      const body = document.createElement("div");
      body.className = "kpi__body";

      const label = document.createElement("div");
      label.className = "kpi__label";
      label.textContent = item.label;

      const value = document.createElement("div");
      value.className = "kpi__value";
      value.textContent = item.value;
      if (item.unit) {
        const unit = document.createElement("small");
        unit.textContent = item.unit;
        value.appendChild(unit);
      }

      const sub = document.createElement("div");
      sub.className = "kpi__sub";
      sub.textContent = item.sub || "";

      body.append(label, value, sub);
      card.append(number, body);
      box.appendChild(card);
    });
  }

  async function loadSummary(signal) {
    const body = await API.get("/api/v1/dashboard/summary", currentParams(), signal);
    if (signal.aborted) return true;
    renderKpis(body.data || {});
    if (byId("meta-time")) {
      byId("meta-time").textContent = timeFromMeta(body.meta && body.meta.generated_at);
    }
    return true;
  }

  /* --------------------------------------------------------------- 图表状态 */
  function setCardState(id, kind) {
    const card = document.querySelector('[data-chart="' + id + '"]');
    if (!card) return;
    card.classList.remove("is-loading", "is-empty", "is-error");
    if (kind && kind !== "none") card.classList.add("is-" + kind);
    card.setAttribute("aria-busy", kind === "loading" ? "true" : "false");
  }

  function setStoryBusy(id, busy) {
    const panel = document.querySelector('[data-story="' + id + '"]');
    if (!panel) return;
    panel.classList.toggle("is-loading", Boolean(busy));
    panel.setAttribute("aria-busy", busy ? "true" : "false");
  }

  function isPrimary(id) {
    return TAB_IDS.some((tabId) =>
      CHAPTERS[tabId].charts.some((chart) => chart.id === id && chart.primary)
    );
  }

  function renderEvidence(listNode, evidence) {
    if (!listNode) return;
    listNode.textContent = "";
    (evidence || []).forEach((item) => {
      const wrapper = document.createElement("div");
      wrapper.className = "evidence-item";

      const dt = document.createElement("dt");
      dt.textContent = item.label || "";

      const dd = document.createElement("dd");
      const value = document.createElement("strong");
      value.className = "evidence-value";
      value.textContent = item.value == null || item.value === "" ? "—" : String(item.value);
      if (value.textContent.length >= 9) value.classList.add("is-long");
      dd.appendChild(value);

      if (item.note) {
        const note = document.createElement("span");
        note.className = "evidence-note";
        note.textContent = item.note;
        dd.appendChild(note);
      }

      wrapper.append(dt, dd);
      listNode.appendChild(wrapper);
    });
  }

  function renderWordLedger(words) {
    const listNode = byId("word-ledger");
    if (!listNode) return;
    const wrap = listNode.closest(".word-ledger-wrap");
    listNode.textContent = "";
    const top = (words || []).slice(0, 5);
    if (!top.length) {
      if (wrap) wrap.hidden = true;
      return;
    }
    if (wrap) wrap.hidden = false;
    const max = Math.max(...top.map((item) => Number(item[1]) || 0), 1);
    top.forEach((item, index) => {
      const row = document.createElement("li");
      row.className = "word-ledger__row";

      const rank = document.createElement("span");
      rank.className = "word-ledger__rank";
      rank.textContent = String(index + 1).padStart(2, "0");

      const term = document.createElement("span");
      term.className = "word-ledger__term";
      term.textContent = item[0];
      term.style.setProperty("--bar-width", Math.max(4, (Number(item[1]) / max) * 100).toFixed(1) + "%");

      const count = document.createElement("span");
      count.className = "word-ledger__count";
      count.textContent = Charts.formatNumber(item[1]);

      row.append(rank, term, count);
      listNode.appendChild(row);
    });
  }

  function renderChartCopy(id, data, options) {
    const isEmpty = Boolean(options && options.empty);
    const story = data.story || null;
    const headline = byId("headline-" + id);
    const summary = byId("insight-" + id);
    const evidenceNode = byId("evidence-" + id);
    const caveat = byId("caveat-" + id);

    if (headline) {
      headline.textContent = isEmpty
        ? (story && story.headline) || "当前筛选下样本不足"
        : (story && story.headline) || "当前筛选下的观察";
    }
    if (summary) {
      summary.textContent = data.insight || (isEmpty
        ? "当前筛选条件下没有足够的数据，试试放宽筛选。"
        : "暂无补充说明。");
    }
    if (evidenceNode) renderEvidence(evidenceNode, story && story.evidence);
    if (caveat) {
      caveat.textContent = (story && story.caveat) || (isEmpty
        ? "放宽筛选条件后再看。"
        : "口径说明暂缺；请以数据字典和报告为准。");
    }
    if (id === "wordcloud") renderWordLedger(data.words || []);

    const chartNode = byId("chart-" + id);
    if (chartNode) {
      const titleNode = byId("viz-title-" + id);
      const title = titleNode ? titleNode.textContent : "";
      chartNode.setAttribute(
        "aria-label",
        [
          title,
          story && story.headline,
          data.insight,
          "悬停图中数据点可查看具体数值。",
        ].filter(Boolean).join("。")
      );
    }
  }

  function renderChartError(id, error) {
    const message = error && error.message ? error.message : "请稍后重试。";
    const headline = byId("headline-" + id);
    const summary = byId("insight-" + id);
    if (!isPrimary(id)) {
      if (summary) summary.textContent = "加载失败：" + message + " 请调整筛选后重试。";
      if (id === "wordcloud") renderWordLedger([]);
      return;
    }
    if (headline) headline.textContent = "主证据暂时加载失败";
    if (summary) summary.textContent = "未能取得当前筛选下的结果：" + message;
    const evidenceNode = byId("evidence-" + id);
    if (evidenceNode) evidenceNode.textContent = "";
    const caveat = byId("caveat-" + id);
    if (caveat) caveat.textContent = "证据未就绪时不显示结论，避免把缺失数据误读成市场信号。";
    if (id === "wordcloud") renderWordLedger([]);
  }

  async function loadChart(config, version, signal) {
    const id = config.id;
    setCardState(id, "loading");
    setStoryBusy(id, true);
    if (!isPrimary(id)) {
      const caption = byId("insight-" + id);
      if (caption) caption.textContent = "加载中…";
    }

    try {
      const params = config.unfiltered ? {} : currentParams();
      const body = await API.get(config.path, params, signal);
      if (signal.aborted) return false;
      const data = body.data || {};

      if (data.empty || !data.option) {
        setCardState(id, "empty");
        renderChartCopy(id, data, { empty: true });
        state.chartVersions.set(id, version);
        return true;
      }

      const rendered = Charts.render("chart-" + id, data.option);
      if (!rendered) throw new Error("图表容器未初始化");
      setCardState(id, "none");
      renderChartCopy(id, data, { empty: false });
      state.chartVersions.set(id, version);
      return true;
    } catch (error) {
      if (signal.aborted || (error && error.name === "AbortError")) return false;
      setCardState(id, "error");
      renderChartError(id, error);
      return false;
    } finally {
      if (!signal.aborted) setStoryBusy(id, false);
    }
  }

  /* --------------------------------------------------------------- 章节切换 */
  function syncTabUi(tabId, animate) {
    TAB_IDS.forEach((id) => {
      const chapter = CHAPTERS[id];
      const selected = id === tabId;
      const tab = byId(chapter.tabId);
      const panel = byId(chapter.panelId);
      if (tab) {
        tab.setAttribute("aria-selected", selected ? "true" : "false");
        tab.tabIndex = selected ? 0 : -1;
      }
      if (panel) {
        panel.hidden = !selected;
        panel.classList.remove("is-entering");
        if (selected && animate) {
          void panel.offsetWidth;
          panel.classList.add("is-entering");
        }
      }
    });
    const chapter = CHAPTERS[tabId];
    document.title = chapter.label + " · Steam 六品类选品调研";
  }

  function switchTab(tabId, options) {
    const opts = options || {};
    const nextId = Object.prototype.hasOwnProperty.call(CHAPTERS, tabId) ? tabId : "category";
    const changed = nextId !== state.activeTab || Boolean(opts.initial);
    state.activeTab = nextId;
    syncTabUi(nextId, changed && !opts.noAnimation);

    if (!opts.fromHistory) setHash(nextId, Boolean(opts.initial));

    // 离开旧章节后取消旧请求，避免旧响应覆盖新章节。
    if (state.viewController) state.viewController.abort();
    const seq = ++state.viewSeq;
    const chapter = CHAPTERS[nextId];
    const ids = chapter.charts.map((chart) => chart.id);
    const stale = chapter.charts.filter((chart) => state.chartVersions.get(chart.id) !== state.version);

    if (!stale.length) {
      window.requestAnimationFrame(() => Charts.resizeByIds(ids));
      return;
    }

    const controller = new AbortController();
    state.viewController = controller;
    const version = state.version;
    setStatus("载入" + chapter.label + "页…", "is-busy");
    Promise.allSettled(
      stale.map((chart) => loadChart(chart, version, controller.signal))
    ).then((results) => {
      if (controller.signal.aborted || seq !== state.viewSeq) return;
      window.requestAnimationFrame(() => Charts.resizeByIds(ids));
      const failed = results.filter((result) =>
        result.status === "rejected" || result.value === false
      ).length;
      if (failed) setStatus("部分请求失败（" + failed + "）", "is-error");
      else setStatus("已更新 " + nowText(), "is-ok");
    });
  }

  /* --------------------------------------------------------------- 全局刷新 */
  async function refreshFilters() {
    if (!state.ready) return;

    if (state.summaryController) state.summaryController.abort();
    if (state.viewController) state.viewController.abort();
    state.version += 1;
    const version = state.version;
    const seq = ++state.viewSeq;

    const summaryController = new AbortController();
    const viewController = new AbortController();
    state.summaryController = summaryController;
    state.viewController = viewController;

    const chapter = CHAPTERS[state.activeTab];
    const ids = chapter.charts.map((chart) => chart.id);
    setStatus("正在按当前筛选重算…", "is-busy");

    const results = await Promise.allSettled([
      loadSummary(summaryController.signal),
      ...chapter.charts.map((chart) => loadChart(chart, version, viewController.signal)),
    ]);
    if (viewController.signal.aborted || seq !== state.viewSeq) return;

    window.requestAnimationFrame(() => Charts.resizeByIds(ids));
    const failed = results.filter((result) =>
      result.status === "rejected" || result.value === false
    ).length;
    if (failed) setStatus("部分请求失败（" + failed + "）", "is-error");
    else setStatus("已更新 " + nowText(), "is-ok");
  }

  let refreshTimer = null;
  function scheduleRefresh() {
    if (refreshTimer) clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => {
      refreshTimer = null;
      refreshFilters();
    }, 260);
  }

  function bindReset() {
    const button = byId("reset");
    if (!button) return;
    button.addEventListener("click", () => {
      state.filters.categories = [];
      state.filters.yearFrom = "";
      state.filters.yearTo = "";
      state.filters.priceBand = "all";
      document.querySelectorAll(".chip[data-category]").forEach((chip) =>
        chip.setAttribute("aria-pressed", "false")
      );
      ["year-from", "year-to", "price-band"].forEach((id) => {
        const node = byId(id);
        if (node) node.value = id === "price-band" ? "all" : "";
      });
      setStatus("已重置筛选", "is-busy");
      scheduleRefresh();
    });
  }

  function bindTabs() {
    TAB_IDS.forEach((tabId) => {
      const tab = byId(CHAPTERS[tabId].tabId);
      if (!tab) return;
      tab.addEventListener("click", () => {
        if (state.activeTab !== tabId) switchTab(tabId);
      });
    });

    const tablist = document.querySelector('[role="tablist"]');
    if (!tablist) return;
    tablist.addEventListener("keydown", (event) => {
      const current = event.target.closest('[role="tab"]');
      if (!current) return;
      const keys = ["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp", "Home", "End"];
      if (!keys.includes(event.key)) return;
      event.preventDefault();
      let index = TAB_IDS.indexOf(current.dataset.tab);
      if (event.key === "ArrowRight" || event.key === "ArrowDown") index = (index + 1) % TAB_IDS.length;
      if (event.key === "ArrowLeft" || event.key === "ArrowUp") index = (index - 1 + TAB_IDS.length) % TAB_IDS.length;
      if (event.key === "Home") index = 0;
      if (event.key === "End") index = TAB_IDS.length - 1;
      const nextId = TAB_IDS[index];
      switchTab(nextId);
      const nextTab = byId(CHAPTERS[nextId].tabId);
      if (nextTab) nextTab.focus();
    });

    const handleHistory = () => {
      const fromHash = tabFromHash();
      if (fromHash && fromHash !== state.activeTab) {
        switchTab(fromHash, { fromHistory: true });
      }
    };
    window.addEventListener("hashchange", handleHistory);
    window.addEventListener("popstate", handleHistory);
  }

  async function bootstrap() {
    if (!window.echarts) {
      setStatus("ECharts 未加载，请检查 static/vendor 目录", "is-error");
      return;
    }
    try {
      await loadMeta();
    } catch (error) {
      setStatus("元信息加载失败：" + (error.message || "请检查服务"), "is-error");
      return;
    }
    state.ready = true;
    bindReset();
    bindTabs();

    const initial = tabFromHash() || "category";
    state.activeTab = initial;
    syncTabUi(initial, false);
    setHash(initial, true);
    refreshFilters();
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
