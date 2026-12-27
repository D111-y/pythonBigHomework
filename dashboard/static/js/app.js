(() => {
  const $ = id => document.getElementById(id);
  const { fmt, pct, escape: esc } = Charts;
  const pages = {
    category: ["哪类游戏更受认可，哪类更热？", "比较六大品类的玩家口碑、在线热度与头部集中度", ["category"]],
    price: ["价格越高，评价就越好吗？", "对比各品类的价格分布和不同价格档的平均好评率", ["price_review", "price_box"]],
    time: ["发行年份与评论时间，能说明长期趋势吗？", "对照不同发行组的热度差异与最近 18 个月的评论结构", ["year_heatmap", "trend"]],
    wordcloud: ["玩家在好评与差评里，都在谈什么？", "切换全部、好评与差评，查看不同评论群体的高频词", ["wordcloud"]],
    online: ["Steam 全球在线水位如何波动？", "本地模拟流 · WebSocket 逐秒回放 2026 年 12 月 3–6 日全站快照，非当前实时数据", ["online"]],
    summary: ["项目总结", "基于完整样本，回答什么游戏、什么价格、什么类型更适合大众", []]
  };
  const sections = {
    category: ["baseline-note"],
    price: ["price-axis", "price-n", "bands",
      "same-title", "same-note", "same-games", "same-counts", "price-empty"],
    time: ["year-note"],
    wordcloud: [],
    summary: ["report-lead", "report-findings", "report-support", "report-actions", "report-caveat"],
    online: ["stream-kpis", "stream-note"]
  };
  const tabs = [...document.querySelectorAll("[data-tab]")];
  const defaults = { metric: "avg_online", basis: "current", mode: "median", sentiment: "all" };
  let config = { ...defaults }, active, meta, controller, debounce, slow, ready = false;
  let selected = [], methodHtml = "", summaryData = null;
  const art = ["gamepad", "comments", "health", "bolt"];
  const indexOf = name => meta.categories.findIndex(c => c.name === name);
  const color = name => meta.categories[indexOf(name)]?.color || "#b094ff";
  const signed = v => Math.abs(v) < 4 && Math.abs(v) >= 3.995
    ? (v > 0 ? "略低于 +4" : "略高于 -4") : (v > 0 ? "+" : "") + fmt(v);
  const day = b => b.start.slice(5, 16).replace("-", "/") + "–" + b.end.slice(11, 16);
  const batch = () => meta.batches.find(b => b.value === $("batch").value);
  const track = (v, c) => '<span class="track"><i style="width:' + (v ?? 0) + '%;background:' + c + '"></i></span>';
  function table(id, headers, rows) {
    $(id).innerHTML = rows.length ?
      '<div class="table-scroll"><table><thead><tr>' + headers.map(h => "<th>" + esc(h) + "</th>").join("") +
      "</tr></thead><tbody>" + rows.map(cells => '<tr' + (cells.selected ? ' class="selected"' : "") + '>' +
        cells.map(x => "<td>" + x + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>" :
      '<div class="empty">暂无匹配样本</div>';
  }

  function metrics(id, cards) {
    $(id).innerHTML = cards.map(([label, value, note], i) => {
      const pixel = id === "kpis" ? '<svg class="pixel" aria-hidden="true">' +
        '<use href="/static/art/icons.svg#' + art[i] + '"></use></svg>' : "";
      return '<div class="metric"><div class="label">' + esc(label) + '</div><strong>' + esc(value) +
        '</strong><small title="' + esc(note) + '">' + esc(note) + "</small>" + pixel + "</div>";
    }).join("");
  }

  function setAnalysis(id, value) {
    const box = $("analysis-" + id);
    if (!box) return;
    box.querySelectorAll("[data-analysis-part]").forEach(node => {
      node.textContent = value?.[node.dataset.analysisPart] || "";
    });
    box.hidden = !value || !["data", "conclusion", "judgment", "direction"].some(part => value[part]);
  }

  function clearAnalysis() {
    document.querySelectorAll("#panel-" + active + " .analysis-block").forEach(box => {
      box.hidden = true;
      box.querySelectorAll("[data-analysis-part]").forEach(node => { node.textContent = ""; });
    });
  }

  function renderKpis(k) {
    metrics("kpis", [
      ["样本游戏", fmt(k?.games_count), k ? fmt(k.valid_price_games) + " 款有价格信息" : ""],
      ["样本评论", fmt(k?.reviews_count), k ? "每款最近 100 条" : ""],
      ["综合好评率", pct(k?.positive_rate_pct), k ? fmt(k.positive_count) + " 条好评" : ""],
      ["单款最高在线", fmt(k?.peak_online), k ? k.peak_online_game || "暂无在线观测" : ""]
    ]);
  }

  function overview(d) {
    $("baseline-note").textContent = selected.length
      ? "高亮所选品类，保留六类作对照"
      : "六品类基准 · " + batch().label;
    setAnalysis("category", d.empty ? null : d.analysis);
    Charts.render("category", d);
  }

  function priceLayout(mode) {
    $("price-empty").hidden = mode !== "empty";
    document.querySelectorAll("[data-same-price]").forEach(node => { node.hidden = mode !== "same"; });
    document.querySelectorAll("[data-varied-price]").forEach(node => { node.hidden = mode !== "varied"; });
  }

  function samePrice(d) {
    $("same-title").textContent = d.uniform_price === 0 ? "免费游戏口碑" : "同价游戏口碑";
    $("same-note").textContent = d.insight;
    const games = d.option.series.flatMap(s => s.data).sort((a, b) => b[1] - a[1]);
    table("same-games", ["游戏名称", "全部标签", "样本评论", "好评率"], games.map(v =>
      [esc(v[3]), esc(v[5].join(" / ")), fmt(v[2]), pct(v[1])]));
    const max = Math.max(1, ...d.correlations.map(r => r.count));
    $("same-counts").innerHTML = d.correlations.map(r =>
      '<div><div class="band-label"><span>' + esc(r.category) + '　<small>' + r.count + " 款</small></span><b>" +
      pct(r.rate) + "</b></div>" + track(100 * r.count / max, color(r.category)) + "</div>").join("");
  }

  function prices(d, box) {
    const mode = d.empty ? "empty" : d.uniform_price != null ? "same" : "varied";
    priceLayout(mode);
    if (mode === "empty") {
      $("price-empty").textContent = d.insight + ($("paid").checked ? "可取消“仅分析付费游戏”或调整筛选。" : "");
      return;
    }
    if (mode === "same") return samePrice(d);
    $("price-axis").textContent = "横轴为" + d.x_name + "（元），纵轴为好评率。每个点代表一款游戏。";
    $("price-n").textContent = d.count + " 款有效样本";
    setAnalysis("price_review", d.analysis);
    setAnalysis("bands", d.bands_analysis);
    setAnalysis("price_box", box.empty ? null : box.analysis);
    Charts.render("price_review", d);
    Charts.render("price_box", box);
    $("bands").innerHTML = d.bands.map(b =>
      '<div class="price-band"><span>' + esc(b.label) + "</span><small>" + b.count + " 款</small>" +
      track(b.rate, "var(--purple)") + "<b>" + pct(b.rate) + "</b></div>").join("");
  }

  function timeline(heat, trend) {
    $("year-note").textContent = heat.mode === "median" ? batch().label + " · 每格为该组游戏的在线人数中位数" : "每格为该发行组的样本游戏数";
    setAnalysis("year_heatmap", heat.empty ? null : heat.analysis);
    setAnalysis("trend", trend.empty ? null : trend.analysis);
    Charts.render("year_heatmap", heat);
    Charts.render("trend", trend);
  }

  function words(d) {
    Charts.render("wordcloud", d);
    setAnalysis("wordcloud", d.empty ? null : d.analysis);
  }

  let history, frames = [], playing = false;
  function fullSnapshot() {
    replay.reset();
    frames = [];
    $("stream-kpis").removeAttribute("data-alert");
    const v = history.values, timestamps = history.labels;
    if (!v.length) {
      $("start").disabled = $("rewind").disabled = true;
      $("stream-kpis").textContent = "";
      $("stream-note").textContent = history.insight;
      Charts.clear("online", history.insight);
      return;
    }
    const peak = Math.max(...v), low = Math.min(...v);
    metrics("stream-kpis", [
      ["观测点", v.length, "间隔 30 分钟"], ["最高在线", fmt(peak), timestamps[v.indexOf(peak)]],
      ["最低在线", fmt(low), timestamps[v.indexOf(low)]], ["末次在线", fmt(v.at(-1)), timestamps.at(-1)]
    ]);
    setAnalysis("online", history.analysis);
    $("stream-note").textContent = "历史快照全图 · " + timestamps[0] + " 至 " + timestamps.at(-1) + " · 北京时间";
    $("start").disabled = false;
    $("rewind").disabled = false;
    Charts.render("online", history);
  }

  const replay = SteamReplay.create({
    onState(state) {
      playing = ["playing", "connecting", "reconnecting"].includes(state);
      $("start").textContent = playing ? "暂停回放" :
        ({ paused: "继续回放", ended: "重新播放", error: "重试连接" }[state] || "开始回放");
      $("stream-state").textContent = {
        idle: "完整快照", connecting: "连接中", playing: "回放中", paused: "已暂停",
        reconnecting: "连接中断，自动重连中", ended: "回放结束", error: "连接失败"
      }[state];
    },
    onPoint(p) {
      if (p.seq === 1) frames = [];
      frames.push(p);
      if (frames.length > 32) frames.shift();
      Charts.stream(frames);
      $("stream-kpis").toggleAttribute("data-alert", p.alert);
      metrics("stream-kpis", [
        ["回放进度", p.seq + " / " + p.total, "每秒 1 个观测点"],
        ["同时在线", fmt(p.online_users), p.captured_at],
        ["滚动均值", fmt(p.rolling_mean), "最近 " + Math.min(6, p.seq) + " 个观测点"],
        ["相邻点变化", p.change_pct == null ? "—" : signed(p.change_pct) + "%", p.alert ? "触发波动提醒" : "阈值 ±" + p.alert_threshold_pct + "%"]
      ]);
      $("stream-note").textContent = "本地模拟流 · 当前展示最近 " + frames.length + " 个观测点 · 北京时间";
      const movement = p.change_pct == null ? "暂无相邻变化" :
        "相邻变化 " + signed(p.change_pct) + "%" + (p.alert ?
          "，触发 ±" + p.alert_threshold_pct + "% 波动提醒" :
          "，未触发 ±" + p.alert_threshold_pct + "% 提醒");
      const base = history?.analysis || {};
      const meanRelation = p.online_users > p.rolling_mean ? "高于" :
        p.online_users < p.rolling_mean ? "低于" : "等于";
      setAnalysis("online", {
        ...base,
        data: "回放到 " + p.captured_at + "：同时在线 " + fmt(p.online_users) +
          " 人，最近 " + Math.min(6, p.seq) + " 个观测的滚动均值 " + fmt(p.rolling_mean) +
          " 人；" + movement + "。",
        conclusion: p.change_pct == null
          ? "这是回放的第一个点，只能确认当前同时在线水平，尚不能判断变化方向。"
          : p.alert
            ? "相邻变化 " + signed(p.change_pct) + "% 已达到或超过 ±" + p.alert_threshold_pct +
              "% 阈值，短线波动值得留意；但单点跳动不足以判断持续趋势。"
            : "相邻变化 " + signed(p.change_pct) + "% 未触发 ±" + p.alert_threshold_pct +
              "% 提醒；当前在线" + meanRelation + "近 6 点滚动均值。",
        judgment: "当前只展示最近 " + frames.length + " 个观测点，窗口很短；这是 Steam 全站总在线，" +
          "不是单款游戏，不能由一段回放推断长期趋势或某款产品表现。"
      });
    }
  });
  $("start").onclick = () => playing ? replay.pause() : replay.start();
  $("rewind").onclick = () => { if (history) fullSnapshot(); };

  function projectSummary(d) {
    const answers = d.answers || [];
    $("report-lead").textContent = d.lead || "";
    $("report-findings").innerHTML = answers.length ? answers.map(item =>
      '<article class="report-finding"><p class="report-kicker">' + esc(item.label) + '</p>' +
      '<h4 class="report-question">' + esc(item.question) + '</h4>' +
      '<p class="report-answer">' + esc(item.headline) + '</p>' +
      '<p class="report-evidence">' + esc(item.summary) + '</p>' +
      '<button type="button" class="report-link" data-jump="' + esc(item.jump) + '">' +
      esc(item.link_label || "查看完整分析 →") + '</button></article>').join("") :
      '<div class="empty">当前样本不足以生成项目总结</div>';
    $("report-support").innerHTML = (d.support || []).map(item =>
      '<div class="report-support-item"><b>' + esc(item.label) + '</b><p>' + esc(item.text) + '</p></div>'
    ).join("");
    $("report-actions").innerHTML = (d.recommendations || []).map(item => '<li>' + esc(item) + '</li>').join("");
    $("report-caveat").innerHTML = '<p>' + esc(d.caveat || "") + '</p>' + methodHtml;
    if (d.scope) {
      $("summary-scope").textContent = "完整分析样本 · " + fmt(d.scope.games) + " 款游戏 · " +
        fmt(d.scope.reviews) + " 条评论 · " + fmt(d.scope.valid_price_games) +
        " 款有现价";
    }
  }

  function feedback(message = "", error = false) {
    $("feedback").hidden = !message;
    $("feedback").classList.toggle("error", error);
    $("status").textContent = message;
    $("retry").hidden = !error;
  }

  function fullscreenFailed() {
    const note = "浏览器未允许全屏，可使用 F11。";
    if (!$("feedback").hidden && $("feedback").classList.contains("error")) {
      if (!$("status").textContent.includes(note)) $("status").textContent += " " + note;
    } else feedback(note);
  }

  function parameters() {
    return {
      category_ids: selected.join(","), release_year_from: $("year-from").value,
      release_year_to: $("year-to").value, price_band: $("price-band").value, batch_range: batch().value
    };
  }

  function invalidate() {
    controller?.abort();
    clearTimeout(debounce);
    clearTimeout(slow);
    feedback();
  }

  function resetView(message) {
    if (active === "price") priceLayout("varied");
    for (const id of pages[active][2]) Charts.clear(id, message);
    for (const id of sections[active]) $(id).textContent = "";
    clearAnalysis();
    if (active === "online") {
      $("start").disabled = $("rewind").disabled = true;
      $("stream-state").textContent = "完整快照";
    }
    if (!$("samples").hidden) renderKpis(null);
  }

  function refresh(delay = 0) {
    invalidate();
    const params = active === "summary" || active === "online" ? {} : parameters();
    if (params.release_year_from && params.release_year_to && params.release_year_from > params.release_year_to) {
      resetView("请调整发行年份");
      feedback("起始年份不能晚于结束年份");
      return;
    }
    if (active === "online" && history) {
      Charts.resize();
      return;
    }
    // 项目总结固定使用全量样本，已渲染结果在标签切换间直接保留，避免清空闪烁与重复请求。
    if (active === "summary" && summaryData) return;
    resetView("正在载入数据…");
    debounce = setTimeout(() => load(params), delay);
  }

  async function load(params) {
    controller = new AbortController();
    const { signal } = controller;
    const get = (path, extra = {}) => API.get("/api/v1/" + path, { ...params, ...extra }, signal).then(r => r.data);
    const analysis = (path, extra) => get("analysis/" + path, extra);
    const price = { basis: config.basis, paid_only: $("paid").checked ? 1 : 0 };
    const jobs = {
      category: () => [overview, analysis("category", { metric: config.metric })],
      price: () => [prices, analysis("price-review", price), analysis("price-distribution", price)],
      time: () => [timeline, analysis("year-heatmap", { mode: config.mode }), analysis("time-trend")],
      wordcloud: () => [words, analysis("word-frequency", { sentiment: config.sentiment })],
      online: () => [d => { history = d; fullSnapshot(); }, get("snapshots/online")],
      summary: () => [d => { summaryData = d; projectSummary(d); }, get("analysis/project-summary")]
    };
    slow = setTimeout(() => feedback(active === "wordcloud" ? "首次分词需要几秒，正在处理简体中文评论…" : "数据加载时间较长，请稍候…"), 1000);
    const timeout = setTimeout(() => { if (!signal.aborted) controller.abort("timeout"); }, 20000);
    try {
      const [render, ...requests] = jobs[active]();
      const [kpi, ...result] = await Promise.all([$("samples").hidden ? null : get("dashboard/summary"), ...requests]);
      if (signal.aborted) return;
      feedback();
      if (kpi) renderKpis(kpi);
      render(...result);
      requestAnimationFrame(Charts.resize);
    } catch (e) {
      if (signal.aborted && signal.reason !== "timeout") return;
      if (active === "online") history = null;
      resetView("暂无可用结果，请重试");
      feedback(signal.aborted ? "请求超时" : "加载失败 · " + e.message, true);
    } finally {
      clearTimeout(timeout);
      if (controller.signal === signal) clearTimeout(slow);
    }
  }

  function selectTab(name) {
    const next = Object.hasOwn(pages, name) ? name : "category";
    if (active === next) return;
    if (active === "online") replay.pause();
    active = next;
    tabs.forEach(tab => {
      const chosen = tab.dataset.tab === next;
      tab.setAttribute("aria-selected", String(chosen));
      tab.tabIndex = chosen ? 0 : -1;
      $("panel-" + tab.dataset.tab).hidden = !chosen;
    });
    $("heading").textContent = pages[next][0];
    $("subtitle").textContent = pages[next][1];
    document.title = pages[next][0] + " · GameScope";
    $("samples").hidden = ["summary", "online"].includes(next);
    if (ready) refresh();
  }

  function navigate(next) {
    if (location.hash !== "#" + next) window.history.pushState({}, "", "#" + next);
    selectTab(next);
    window.scrollTo(0, 0);
  }
  tabs.forEach(tab => tab.addEventListener("click", () => navigate(tab.dataset.tab)));
  document.querySelector(".brand").addEventListener("click", e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    navigate("category");
  });
  $("report-findings").addEventListener("click", e => {
    const id = e.target.closest("[data-jump]")?.dataset.jump;
    if (!id) return;
    resetFilters();
    navigate(id);
    tabs.find(tab => tab.dataset.tab === id)?.focus({ preventScroll: true });
  });
  document.querySelector("nav").addEventListener("keydown", e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const i = tabs.indexOf(e.target);
    const indices = { ArrowLeft: i - 1, ArrowRight: i + 1, ArrowUp: i - 1, ArrowDown: i + 1, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(indices, e.key)) return;
    e.preventDefault();
    const next = tabs[(indices[e.key] + tabs.length) % tabs.length];
    navigate(next.dataset.tab);
    next.focus();
  });
  function fromHistory() {
    if (location.hash !== "#stage") selectTab(location.hash.slice(1));
  }
  window.addEventListener("hashchange", fromHistory);
  window.addEventListener("popstate", fromHistory);

  function syncControls() {
    document.querySelectorAll("[data-category]").forEach(btn => {
      const name = btn.dataset.category;
      btn.setAttribute("aria-pressed", String(name ? selected.includes(name) : !selected.length));
    });
    document.querySelectorAll("[data-toggle] button").forEach(btn => {
      btn.setAttribute("aria-pressed", String(config[btn.parentElement.dataset.toggle] === btn.dataset.value));
    });
    const from = $("year-from"), to = $("year-to");
    for (const opt of from.options) opt.disabled = Boolean(to.value && opt.value > to.value);
    for (const opt of to.options) opt.disabled = Boolean(from.value && opt.value && opt.value < from.value);
    const price = $("price-band");
    for (const select of [from, to, price, $("batch")]) {
      select.classList.toggle("active", select.selectedIndex > 0);
    }
    const range = from.value || to.value ? (from.value || "不限") + " 至 " + (to.value || "不限") : "";
    $("filter-summary").textContent = [
      selected.length > 1 ? selected.length + " 个品类" : selected[0] || "全部品类",
      range, price.selectedOptions[0].text, batch().label.split(" · ")[0]
    ].filter(Boolean).join(" · ");
  }

  function resetFilters() {
    selected = [];
    config = { ...defaults };
    for (const id of ["year-from", "year-to", "price-band", "batch"]) $(id).selectedIndex = 0;
    $("paid").checked = false;
    syncControls();
  }

  function setup() {
    $("category-chips").innerHTML = ["", ...meta.categories.map(c => c.name)].map(c =>
      '<button type="button" data-category="' + esc(c) + '" aria-label="' + esc(c || "全部品类") + '">' +
      esc(c || "全部品类") + '</button>').join("");
    const { from, to } = meta.year_range;
    for (const id of ["year-from", "year-to"]) {
      const select = $(id);
      select.replaceChildren(new Option(id === "year-from" ? "起始年" : "结束年", ""));
      select.disabled = from == null || to == null;
      for (let y = to; !select.disabled && y >= from; y--) select.add(new Option(y + " 年", y));
    }
    for (const [id, options] of [["price-band", meta.price_bands], ["batch", meta.batches]]) {
      $(id).replaceChildren(...options.map(o => new Option(o.label, o.value)));
    }
    $("batch").disabled = meta.batches.length < 2;
    $("category-chips").onclick = e => {
      const btn = e.target.closest("[data-category]");
      if (!btn) return;
      const c = btn.dataset.category;
      selected = !c ? [] : selected.includes(c) ? selected.filter(n => n !== c) : [...selected, c];
      syncControls();
      refresh(165);
    };
    $("reset").onclick = () => { resetFilters(); refresh(); };
    for (const id of ["year-from", "year-to", "price-band", "batch", "paid"]) {
      $(id).onchange = () => { syncControls(); refresh(130); };
    }
    document.querySelectorAll("[data-toggle]").forEach(group => {
      group.onclick = e => {
        const value = e.target.closest("button")?.dataset.value;
        if (!value || config[group.dataset.toggle] === value) return;
        config[group.dataset.toggle] = value;
        syncControls();
        refresh();
      };
    });
    resetFilters();
  }

  let mobileUrl = "", mobileRequest = 0;
  function mobileStatus(message, state = "") {
    $("mobile-status").textContent = message;
    if (state) $("mobile-status").dataset.state = state;
    else delete $("mobile-status").dataset.state;
  }

  function renderMobileQr(data) {
    const qrBox = $("mobile-qr");
    const ready = Boolean(data?.available && data.url);
    qrBox.innerHTML = "";
    qrBox.hidden = !ready;
    $("mobile-address").hidden = !ready;
    $("mobile-copy").hidden = !ready;
    mobileUrl = ready ? data.url : "";
    if (!ready) {
      $("mobile-url").textContent = "";
      mobileStatus(data?.message || "当前无法生成二维码。", "error");
      return;
    }
    if (typeof qrcode !== "function") {
      qrBox.hidden = true;
      mobileStatus("二维码组件加载失败，请刷新页面重试。", "error");
      return;
    }
    const code = qrcode(0, "M");
    code.addData(data.url);
    code.make();
    qrBox.innerHTML = code.createSvgTag({ cellSize: 8, margin: 32, scalable: true });
    $("mobile-url").textContent = data.url;
    mobileStatus(data.message || "请用手机相机扫描二维码打开大屏。");
  }

  async function openMobileShare() {
    const dialog = $("mobile-dialog");
    const request = ++mobileRequest;
    mobileUrl = "";
    $("mobile-qr").innerHTML = "";
    $("mobile-qr").hidden = false;
    $("mobile-address").hidden = true;
    $("mobile-copy").hidden = true;
    $("mobile-copy").textContent = "复制链接";
    mobileStatus("正在获取局域网地址…");
    if (!dialog.open) dialog.showModal();
    try {
      const { data } = await API.get("/api/v1/share/mobile");
      if (request !== mobileRequest || !dialog.open) return;
      renderMobileQr(data);
    } catch (e) {
      if (request !== mobileRequest || !dialog.open) return;
      $("mobile-qr").hidden = true;
      mobileStatus("生成二维码失败 · " + e.message, "error");
    }
  }

  $("mobile-share").onclick = openMobileShare;
  $("mobile-dialog").addEventListener("close", () => {
    mobileRequest++;
    mobileUrl = "";
  });
  $("mobile-copy").onclick = async () => {
    if (!mobileUrl) return;
    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(mobileUrl);
        copied = true;
      }
    } catch { copied = false; }
    if (!copied) {
      const area = document.createElement("textarea");
      area.value = mobileUrl;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      try { copied = document.execCommand("copy"); } catch { copied = false; }
      area.remove();
    }
    if (!copied) {
      mobileStatus("复制失败，请手动选择上方地址。", "error");
      return;
    }
    $("mobile-copy").textContent = "已复制";
    setTimeout(() => { $("mobile-copy").textContent = "复制链接"; }, 1600);
  };

  $("about").onclick = () => $("method").showModal();
  $("filter-toggle").onclick = e => {
    const button = e.currentTarget;
    button.setAttribute("aria-expanded", String(button.getAttribute("aria-expanded") !== "true"));
  };
  $("skip-link").onclick = () => $("stage").focus();
  $("fullscreen").onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { fullscreenFailed(); }
  };
  document.addEventListener("fullscreenchange", () => {
    const label = document.fullscreenElement ? "退出全屏" : "全屏";
    $("fullscreen").title = label;
    $("fullscreen").setAttribute("aria-label", label);
    $("fullscreen").querySelector("use").setAttribute("href",
      "/static/art/icons.svg#" + (document.fullscreenElement ? "collapse" : "expand"));
  });
  $("retry").onclick = () => ready ? refresh() : start();
  async function start() {
    selectTab(location.hash.slice(1));
    try {
      if (!window.echarts) throw new Error("本地图表组件加载失败，请刷新页面");
      const response = await API.get("/api/v1/meta/categories");
      meta = response.data;
      setup();
      const t = meta.totals;
      const method = "<p>原始样本有 " + fmt(t.games) + " 款游戏、" + fmt(t.reviews) +
        " 条评论。排除未发售的 Fable、订阅服务 EA Play 和 4 款评论不足 100 条的游戏，保留 " +
        fmt(t.analysis_games) + " 款和 " + fmt(t.analysis_reviews) + " 条评论。</p><p>多选品类取并集，全局按游戏 ID 去重。分品类时同一游戏可以计入多个品类。缺少详情的 " +
        t.games_missing_detail + " 款不进入价格或发行年份统计。只有价格为 0 才算免费。</p>";
      methodHtml = method;
      $("method-copy").innerHTML = method +
        "<p>2026 年 12 月 3 日采集近期评论，12 月 5 日采集价格。单款在线人数使用 Steam 官方接口，按北京时间记录。</p><p>" +
        meta.batches.map(b => esc(day(b)) + "　" + b.count + " 款").join("<br>") +
        "</p><p>在线轮次只影响单款在线指标。实时监控页采用本地模拟流，按秒回放已保存的全站历史快照，不代表 Steam 当前实时数据。清洗规则 " + esc(response.meta.rule_version) + "。</p>";
      $("source").textContent = "Steam 公开数据　·　2026 年 12 月　·　" + response.meta.rule_version;
      ready = true;
      refresh();
    } catch (e) { feedback("初始化失败 · " + e.message, true); }
  }
  start();
})();
