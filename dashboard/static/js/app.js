/* 大屏主逻辑：筛选状态 → 统一请求 → 卡片状态 → 图表渲染 */
(() => {
  const CHART_ENDPOINTS = [
    { id: "category", path: "/api/v1/analysis/category" },
    { id: "price_review", path: "/api/v1/analysis/price-review" },
    { id: "price_box", path: "/api/v1/analysis/price-distribution" },
    { id: "year_heatmap", path: "/api/v1/analysis/year-heatmap" },
    { id: "trend", path: "/api/v1/analysis/time-trend" },
    { id: "wordcloud", path: "/api/v1/analysis/word-frequency" },
  ];
  const ONLINE_ENDPOINT = { id: "online", path: "/api/v1/snapshots/online" };

  const state = {
    category_ids: [],
    year_from: "",
    year_to: "",
    price_band: "all",
    batch: "wave1",
    ready: false,
    seq: 0,
    controller: null,
  };

  const el = (id) => document.getElementById(id);

  function setStatus(text, kind) {
    const node = el("status");
    if (!node) return;
    node.textContent = text || "";
    node.className = "status" + (kind ? " " + kind : "");
  }

  function nowText() {
    return new Date().toLocaleTimeString("zh-CN", { hour12: false });
  }

  function setCardState(id, kind) {
    const card = document.querySelector('[data-chart="' + id + '"]') || (id === "online" ? document.querySelector(".realtime") : null);
    if (!card) return;
    card.classList.remove("is-loading", "is-empty", "is-error");
    if (kind === "loading") card.classList.add("is-loading");
    if (kind === "empty") card.classList.add("is-empty");
    if (kind === "error") card.classList.add("is-error");
  }

  function setInsight(id, text) {
    const node = el("insight-" + id);
    if (node) node.textContent = text || "";
  }

  function currentParams() {
    const params = {};
    if (state.category_ids.length) params.category_ids = state.category_ids.join(",");
    if (state.year_from !== "") params.release_year_from = state.year_from;
    if (state.year_to !== "") params.release_year_to = state.year_to;
    if (state.price_band !== "all") params.price_band = state.price_band;
    params.batch_range = state.batch || "wave1";
    return params;
  }

  /* --------------------------------------------------------------- 元信息 */
  async function loadMeta() {
    const body = await API.get("/api/v1/meta/categories");
    const meta = body.data || {};
    renderCategoryChips(meta.categories || []);
    renderYearSelects(meta.year_range || {});
    renderPriceBands(meta.price_bands || []);
    renderBatches(meta.batches || []);
    if (el("meta-rule")) el("meta-rule").textContent = "规则 " + (body.meta.rule_version || "-");
    if (el("meta-batch")) el("meta-batch").textContent = "批次 " + (body.meta.batch_id || "-");
    state.ready = true;
  }

  function renderCategoryChips(categories) {
    const box = el("category-chips");
    if (!box) return;
    box.innerHTML = "";
    categories.forEach((item) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.textContent = item.name + "（" + item.game_count + "）";
      chip.dataset.category = item.category_id;
      chip.setAttribute("aria-pressed", "false");
      chip.addEventListener("click", () => {
        const value = chip.dataset.category;
        const exists = state.category_ids.includes(value);
        if (exists) {
          state.category_ids = state.category_ids.filter((c) => c !== value);
          chip.setAttribute("aria-pressed", "false");
        } else {
          state.category_ids = state.category_ids.concat(value);
          chip.setAttribute("aria-pressed", "true");
        }
        scheduleRefresh();
      });
      box.appendChild(chip);
    });
  }

  function renderYearSelects(range) {
    const from = el("year-from");
    const to = el("year-to");
    if (!from || !to) return;
    const years = [];
    if (range.from && range.to) {
      for (let y = range.from; y <= range.to; y += 1) years.push(y);
    }
    years.reverse();
    [from, to].forEach((select) => {
      select.innerHTML = "";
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
    from.addEventListener("change", () => {
      state.year_from = from.value;
      scheduleRefresh();
    });
    to.addEventListener("change", () => {
      state.year_to = to.value;
      scheduleRefresh();
    });
  }

  function renderPriceBands(bands) {
    const select = el("price-band");
    if (!select) return;
    select.innerHTML = "";
    bands.forEach((band) => {
      const option = document.createElement("option");
      option.value = band.value;
      option.textContent = band.label;
      select.appendChild(option);
    });
    select.value = state.price_band;
    select.addEventListener("change", () => {
      state.price_band = select.value;
      scheduleRefresh();
    });
  }

  function renderBatches(batches) {
    const select = el("batch");
    if (!select) return;
    select.innerHTML = "";
    batches.forEach((batch) => {
      const option = document.createElement("option");
      option.value = batch.value;
      option.textContent = batch.label;
      select.appendChild(option);
    });
    select.value = state.batch;
    select.addEventListener("change", () => {
      state.batch = select.value;
      scheduleRefresh();
    });
  }

  /* ------------------------------------------------------------------ KPI */
  function renderKpis(kpi) {
    const box = el("kpis");
    if (!box) return;
    const items = [
      {
        label: "收录游戏",
        value: Charts.formatNumber(kpi.games_count),
        unit: "款",
        sub: kpi.valid_price_games != null ? "其中 " + kpi.valid_price_games + " 款价格可分析" : "",
      },
      {
        label: "有效评论（去重）",
        value: Charts.formatNumber(kpi.reviews_count),
        unit: "条",
        sub: "清洗层 fact_reviews",
      },
      {
        label: "综合好评率",
        value: kpi.positive_rate_pct == null ? "-" : kpi.positive_rate_pct + "%",
        unit: "",
        sub: "按评论数加权",
      },
      {
        label: "游戏在线人数峰值",
        value: Charts.formatCompact(kpi.peak_online),
        unit: "",
        sub: kpi.peak_online_game || "",
      },
    ];
    box.innerHTML = "";
    items.forEach((item) => {
      const card = document.createElement("article");
      card.className = "kpi";
      const label = document.createElement("div");
      label.className = "kpi-label";
      label.textContent = item.label;
      const value = document.createElement("div");
      value.className = "kpi-value";
      value.textContent = item.value;
      if (item.unit) {
        const unit = document.createElement("small");
        unit.textContent = item.unit;
        value.appendChild(unit);
      }
      const sub = document.createElement("div");
      sub.className = "kpi-sub";
      sub.textContent = item.sub || "";
      card.appendChild(label);
      card.appendChild(value);
      card.appendChild(sub);
      box.appendChild(card);
    });
  }

  async function loadSummary(signal) {
    const body = await API.get("/api/v1/dashboard/summary", currentParams(), signal);
    renderKpis(body.data || {});
    if (el("meta-time")) {
      el("meta-time").textContent = "更新 " + nowText();
    }
  }

  /* --------------------------------------------------------------- 图表 */
  async function loadChart(config, signal) {
    setCardState(config.id, "loading");
    try {
      const body = await API.get(config.path, currentParams(), signal);
      const data = body.data || {};
      if (data.empty || !data.option) {
        setCardState(config.id, "empty");
        setInsight(config.id, data.insight || "当前筛选条件下没有数据，试试放宽条件。");
        return true;
      }
      Charts.render("chart-" + config.id, data.option);
      setCardState(config.id, "none");
      setInsight(config.id, data.insight || "");
      return true;
    } catch (err) {
      if (signal && signal.aborted) return false;
      setCardState(config.id, "error");
      setInsight(config.id, err.message || "加载失败");
      return false;
    }
  }

  async function loadOnline() {
    setCardState("online", "loading");
    try {
      const body = await API.get(ONLINE_ENDPOINT.path);
      const data = body.data || {};
      Charts.render("chart-online", data.option);
      setCardState("online", "none");
      setInsight("online", data.insight || "");
    } catch (err) {
      setCardState("online", "error");
      setInsight("online", err.message || "加载失败");
    }
  }

  /* --------------------------------------------------------------- 刷新 */
  async function refresh() {
    if (!state.ready) return;
    const seq = state.seq + 1;
    state.seq = seq;
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    const signal = state.controller.signal;

    setStatus("加载中…", "is-busy");
    const jobs = [loadSummary(signal)].concat(CHART_ENDPOINTS.map((c) => loadChart(c, signal)));
    const results = await Promise.allSettled(jobs);
    if (seq !== state.seq) return;
    const failed = results.filter((r) => r.status === "rejected");
    if (failed.length) {
      setStatus("部分请求失败（" + failed.length + "）", "is-error");
    } else {
      setStatus("已更新 " + nowText(), "is-ok");
    }
  }

  let refreshTimer = null;
  function scheduleRefresh() {
    if (refreshTimer) clearTimeout(refreshTimer);
    refreshTimer = setTimeout(refresh, 260);
  }

  function bindReset() {
    const button = el("reset");
    if (!button) return;
    button.addEventListener("click", () => {
      state.category_ids = [];
      state.year_from = "";
      state.year_to = "";
      state.price_band = "all";
      document.querySelectorAll(".chip[data-category]").forEach((chip) => chip.setAttribute("aria-pressed", "false"));
      ["year-from", "year-to", "price-band", "batch"].forEach((id) => {
        const node = el(id);
        if (node) node.value = id === "price-band" ? "all" : (id === "batch" ? "wave1" : "");
      });
      state.batch = "wave1";
      scheduleRefresh();
    });
  }

  async function bootstrap() {
    if (!window.echarts) {
      setStatus("ECharts 未加载，检查 static/vendor 目录", "is-error");
      return;
    }
    try {
      await loadMeta();
    } catch (err) {
      setStatus("元信息加载失败：" + err.message, "is-error");
      return;
    }
    bindReset();
    refresh();
    loadOnline();
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
