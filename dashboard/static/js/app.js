(() => {
  const $ = id => document.getElementById(id);
  const { fmt, pct, escape: esc } = Charts;
  const pages = {
    category: ["Steam 游戏市场洞察", "对比六大品类的玩家口碑、在线热度与头部游戏表现", ["category"]],
    price: ["定价与玩家评价", "从价格分档与品类差异，看价格和好评率的关系", ["price_review", "price_box"]],
    time: ["发行年份与热度变化", "对照两轮真实在线观测，区分发行年份与评论日期", ["year_heatmap", "trend"]],
    wordcloud: ["玩家在讨论什么？", "对比推荐与不推荐的中文评论，找出两组玩家关注的主题", ["wordcloud"]],
    online: ["全球在线监控", "WebSocket 历史回放 · 2026 年 12 月 3–6 日全站观测，与品类筛选独立", ["online"]],
    summary: ["研究总结", "从口碑、定价与在线表现提炼选品建议", []]
  };
  const sections = {
    category: ["leaders", "breakdown", "category-foot", "insight-category", "baseline-note"],
    price: ["price-axis", "price-n", "bands", "correlations", "paid-stats", "insight-price_review", "insight-price_box",
      "same-title", "same-note", "same-games", "same-counts", "price-empty"],
    time: ["wave-window", "paired", "insight-paired", "insight-trend", "year-note", "insight-year_heatmap"],
    wordcloud: ["insight-wordcloud", "positive-words", "negative-words", "positive-n", "negative-n", "topics", "topics-note"],
    summary: ["findings"], online: ["stream-kpis", "stream-note", "insight-online"]
  };
  const tabs = [...document.querySelectorAll("[data-tab]")];
  const defaults = { metric: "avg_online", basis: "current", mode: "median", sentiment: "all" };
  let config = { ...defaults }, active, meta, controller, debounce, slow, ready = false;
  let selected = [];
  const svg = name => '<svg class="icon" aria-hidden="true"><use href="/static/art/icons.svg#' + name + '"></use></svg>';
  const art = [
    "M4 5h12v1h2v2h1v3h1v5h-1v1h-3v-1h-1v-1h-1v-1H6v1H5v1H4v1H1v-1H0v-5h1V8h1V6h2z M4 7v2H2v2h2v2h2v-2h2V9H6V7z M13 10v2h2v-2z M16 7v2h2V7z",
    "M3 3h14v1h2v10h-2v1h-6v1H9v1H7v1H5v-3H3v-1H1V4h2z M5 7v2h2V7z M9 7v2h2V7z M13 7v2h2V7z",
    "M3 3h5v1h1v1h2V4h1V3h5v1h2v2h1v4h-1v1h-1v1h-1v1h-1v1h-1v1h-1v1h-1v1h-2v1H9v-1H7v-1H6v-1H5v-1H4v-1H3v-1H2v-1H1v-1H0V6h1V4h2z M3 6v3h1V7h2V6z",
    "M9 1h7l-1 2h-1v2h-1v2h5v2h-1v1h-1v1h-1v1h-1v1h-1v1h-1v1h-1v1h-1v1H9v1H8v1H6v-2h1v-3h1v-2H3v-2h1V8h1V6h1V4h1V2h2z"
  ];
  const icons = ["cards", "cube", "ball", "sword", "gem", "world"];
  const indexOf = name => meta.categories.findIndex(c => c.name === name);
  const color = name => meta.categories[indexOf(name)]?.color || "#b094ff";
  const signed = v => (v > 0 ? "+" : "") + fmt(v);
  const coefficient = n => n == null ? "—" : n.toFixed(3);
  const day = b => b.start.slice(5, 16).replace("-", "/") + "–" + b.end.slice(11, 16);
  const batch = () => meta.batches.find(b => b.value === $("batch").value);
  const marker = name => '<i class="dot" style="--c:' + color(name) + '"></i>' + esc(name);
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
      const pixel = id === "kpis" ? '<svg class="pixel" viewBox="-3 -2 26 24" aria-hidden="true">' +
        '<path fill="currentColor" opacity=".35" transform="translate(0 1.3)" d="' + art[i] + '"/>' +
        '<path fill="currentColor" fill-rule="evenodd" d="' + art[i] + '"/>' +
        '<path d="M0 1h2v1H0zm19 16h2v2h-2zM18 1h1v2h-1zM-2 14h1v1h-1z" fill="currentColor" opacity=".7"/></svg>' : "";
      return '<div class="metric"><div class="label">' + esc(label) + '</div><strong>' + esc(value) +
        '</strong><small title="' + esc(note) + '">' + esc(note) + "</small>" + pixel + "</div>";
    }).join("");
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
    $("baseline-note").textContent = "六品类基准 · " + batch().label + (selected.length ? " · 仅高亮所选品类，保留其他品类作参照" : " · 柱形看在线人数，圆点看好评率");
    $("insight-category").textContent = d.empty ? "" : d.insight;
    Charts.render("category", d);
    const sorted = [...d.rows].sort((a, b) => (b.share_pct ?? -1) - (a.share_pct ?? -1));
    $("leaders").innerHTML = sorted.map(r => {
      const c = color(r.category);
      return '<div class="leader' + (selected.length && !r.selected ? " off" : "") +
        '"><span class="avatar" style="--c:' + c + '">' + svg(icons[indexOf(r.category)]) +
        '</span><div class="game"><b>' + esc(r.category) + '</b><small title="' + esc(r.leader) + '">' +
        esc(r.leader || "暂无观测") + '</small></div><div class="val">' + pct(r.share_pct) +
        track(r.share_pct, c) + '</div></div>';
    }).join("");
    table("breakdown", ["游戏品类", "游戏数", "评论数", "好评率", "有在线数据", "平均在线", "在线中位数", "单款最高", "头部占比"],
      d.rows.map(r => Object.assign([marker(r.category), r.games, fmt(r.reviews), pct(r.positive_rate_pct), r.online_count,
        fmt(r.avg_online), fmt(r.median_online), fmt(r.leader_online), pct(r.share_pct)], { selected: r.selected })));
    $("category-foot").textContent = d.story.caveat + " 本轮采样于 " + day(batch()) + "（北京时间）。";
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
    $("price-axis").textContent = "横轴为" + d.x_name + "（元），纵轴为好评率。每点一款游戏，悬停可查看全部品类。";
    $("price-n").textContent = d.count + " 款有效样本";
    $("insight-price_review").textContent = d.empty ? "" : d.insight;
    $("insight-price_box").textContent = box.empty ? "" : box.insight;
    Charts.render("price_review", d);
    Charts.render("price_box", box);
    $("bands").innerHTML = d.bands.map(b =>
      '<div><div class="band-label"><span>' + esc(b.label) + '　<small>' + b.count + " 款</small></span><b>" +
      pct(b.rate) + "</b></div>" + track(b.rate, "var(--purple)") + "</div>").join("");
    $("paid-stats").textContent = !d.count ? "没有符合条件的价格样本。" :
      "其中 " + d.discounted + " 款有折扣。" + (d.paid_r == null ? "付费样本不足或数值无变化。" :
        "仅看付费游戏，r = " + coefficient(d.paid_r) + "。");
    table("correlations", ["品类", "有效款数", "Pearson r"], d.correlations.map(r => [
      marker(r.category), r.count, coefficient(r.r)
    ]));
  }

  function timeline(compare, heat, trend) {
    $("wave-window").textContent = "北京时间　" + compare.waves.map((w, i) => "第 " + (i + 1) + " 轮　" + day(w)).join("　　 ");
    const rows = [...compare.rows];
    if (rows.length > 1) rows.push(compare.overall);
    table("paired", ["品类", "配对款数", "首轮在线中位数", "次轮在线中位数", "逐款差值中位数", "上升", "下降", "持平"],
      rows.map(r => [r.category ? marker(r.category) : "<b>合计（去重）</b>", r.count, fmt(r.first), fmt(r.second),
        '<b class="' + (r.delta > 0 ? "pos" : r.delta < 0 ? "neg" : "") + '">' + signed(r.delta) + "</b>",
        r.increased, r.decreased, r.unchanged]));
    $("insight-paired").textContent = compare.insight + (compare.paired ?
      " 先按游戏计算次轮减首轮，再取中位数。采集时段不同，无法推断长期趋势。" : "");
    $("year-note").textContent = heat.mode === "median" ? batch().label + " · 每格为该组游戏的在线人数中位数" : "每格为该发行组的样本游戏数";
    $("insight-year_heatmap").textContent = heat.empty ? "" : heat.insight;
    $("insight-trend").textContent = trend.empty ? "" : trend.insight;
    Charts.render("year_heatmap", heat);
    Charts.render("trend", trend);
  }

  function words(d) {
    Charts.render("wordcloud", d);
    $("insight-wordcloud").textContent = d.empty ? "" : d.insight;
    const max = Math.max(...d.topics.flatMap(t => [t.positive, t.negative]), 1);
    const ceiling = Math.ceil(max / 5) * 5;
    const bar = (rate, color) => track((rate || 0) * 100 / ceiling, color);
    const good = d.groups.positive.count, bad = d.groups.negative.count;
    $("topics").innerHTML = d.topics.length ?
      '<div class="topic-head"><span class="pos">好评 · ' + fmt(good) + ' 条</span><span class="neg">差评 · ' + fmt(bad) + ' 条</span></div>' +
      d.topics.map(t => '<div class="topic"><span>' + pct(t.positive) + '</span>' + bar(t.positive, "var(--lime)") +
        '<b>' + esc(t.term) + '</b>' + bar(t.negative, "var(--rose)") + '<span>' + pct(t.negative) + '</span></div>').join("") :
      '<div class="empty">当前筛选下没有有效简中评论</div>';
    $("topics-note").textContent = !d.topics.length ? "" :
      "两侧刻度均为 0–" + ceiling + "%。提及某个词不能说明玩家对它的态度。" +
      (Math.min(good, bad) < 20 ? "至少一组少于 20 条，请谨慎比较。" : "");
    for (const key of ["positive", "negative"]) {
      const g = d.groups[key];
      $(key + "-n").textContent = fmt(g.count) + " 条";
      table(key + "-words", ["关键词", "出现次数", "提及评论数", "覆盖率"],
        g.terms.map(t => [esc(t.term), fmt(t.mentions), fmt(t.reviews), pct(t.coverage_pct)]));
    }
  }

  let history, frames = [], playing = false, lastAlert;
  function fullSnapshot() {
    replay.reset();
    frames = [];
    lastAlert = "";
    const v = history.values, timestamps = history.labels;
    const peak = Math.max(...v), low = Math.min(...v);
    metrics("stream-kpis", [
      ["观测点", v.length, "间隔 30 分钟"], ["最高在线", fmt(peak), timestamps[v.indexOf(peak)]],
      ["最低在线", fmt(low), timestamps[v.indexOf(low)]], ["末次在线", fmt(v.at(-1)), timestamps.at(-1)]
    ]);
    $("insight-online").textContent = history.insight;
    $("stream-note").textContent = timestamps[0] + " 至 " + timestamps.at(-1) + " · 北京时间";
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
      if (p.seq === 1) {
        frames = [];
        lastAlert = "";
      }
      frames.push(p);
      if (frames.length > 32) frames.shift();
      Charts.stream(frames);
      metrics("stream-kpis", [
        ["回放进度", p.seq + " / " + p.total, "每秒 1 个观测点"],
        ["同时在线", fmt(p.online_users), p.captured_at],
        ["滚动均值", fmt(p.rolling_mean), "最近 " + Math.min(6, p.seq) + " 个观测点"],
        ["相邻点变化", p.change_pct == null ? "—" : signed(p.change_pct) + "%", p.alert ? "触发波动提醒" : "阈值 ±" + p.alert_threshold_pct + "%"]
      ]);
      if (p.alert) lastAlert = "最近提醒　" + p.captured_at + "　半小时变化 " + signed(p.change_pct) + "%";
      $("stream-note").textContent = "当前展示最近 " + frames.length + " 个观测点 · 北京时间";
      $("insight-online").textContent = lastAlert || "回放至今没有触发波动提醒。";
    }
  });
  $("start").onclick = () => playing ? replay.pause() : replay.start();
  $("rewind").onclick = () => { if (history) fullSnapshot(); };

  function findings(c, p, t) {
    const head = [...c.rows].sort((a, b) => b.share_pct - a.share_pct)[0];
    const average = [...c.rows].sort((a, b) => b.avg_online - a.avg_online)[0];
    const median = [...c.rows].sort((a, b) => b.median_online - a.median_online)[0];
    const best = [...p.bands].sort((a, b) => b.rate - a.rate)[0];
    const items = [
      ["category", "01　品类选择", average.category + "均值领先，" + median.category + "中位数更高",
        head.category + "中，" + head.leader + " 一款占在线总人数的 " + pct(head.share_pct) +
        "。选择竞品时，先比较体量相近的作品，避免被头部游戏拉高的均值误导。"],
      ["price", "02　价格策略", "价格和好评率的线性关联较弱",
        p.count + " 款游戏的相关系数为 " + coefficient(p.r) + "。样本中「" + best.label + "」组平均好评率最高，达到 " +
        pct(best.rate) + "。定价前还要比较同类产品的原价和折扣，无法从相关性推断调价效果。"],
      ["time", "03　时间变化", t.paired ? "逐款在线人数变化中位数 " + signed(t.overall.delta) + " 人" : "还需要第二轮观测",
        t.insight + (t.paired ? " 第二轮晚约三小时，无法判断长期趋势。" : "") +
        "建议固定每周同一天、同一时段，持续追踪同一批游戏。"]
    ];
    $("findings").innerHTML = items.map(([id, label, title, text]) =>
      '<div class="finding"><h3>' + esc(label) + "</h3><strong>" + esc(title) + "</strong><p>" + esc(text) +
      '</p><button data-jump="' + id + '">查看完整分析　→</button></div>').join("");
  }

  function feedback(message = "", error = false) {
    $("feedback").hidden = !message;
    $("feedback").classList.toggle("error", error);
    $("status").textContent = message;
    $("retry").hidden = !error;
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
      time: () => [timeline, analysis("comparison"), analysis("year-heatmap", { mode: config.mode }), analysis("time-trend")],
      wordcloud: () => [words, analysis("word-frequency", { sentiment: config.sentiment })],
      online: () => [d => { history = d; fullSnapshot(); }, get("snapshots/online")],
      summary: () => [findings, analysis("category"), analysis("price-review"), analysis("comparison")]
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
  }
  tabs.forEach(tab => tab.addEventListener("click", () => navigate(tab.dataset.tab)));
  $("findings").addEventListener("click", e => {
    const id = e.target.closest("[data-jump]")?.dataset.jump;
    if (!id) return;
    resetFilters();
    navigate(id);
    window.scrollTo(0, 0);
  });
  document.querySelector("nav").addEventListener("keydown", e => {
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
    $("price-band").classList.toggle("active", ["0-50", "50-100", "100+"].includes($("price-band").value));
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
      for (let y = to; y >= from; y--) select.add(new Option(y + " 年", y));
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

  $("about").onclick = () => $("method").showModal();
  $("fullscreen").onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { feedback("浏览器未允许全屏，可使用 F11。"); }
  };
  document.addEventListener("fullscreenchange", () => {
    const label = document.fullscreenElement ? "退出全屏" : "全屏";
    $("fullscreen").title = label;
    $("fullscreen").setAttribute("aria-label", label);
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
      $("sample-method").innerHTML = method;
      $("method-copy").innerHTML = method +
        "<p>2026 年 12 月 3 日采集近期评论，12 月 5 日采集价格。单款在线人数使用 Steam 官方接口，按北京时间记录。</p><p>" +
        meta.batches.map(b => esc(day(b)) + "　" + b.count + " 款").join("<br>") +
        "</p><p>在线轮次只影响单款在线指标，历史快照与回放独立于筛选。清洗规则 " + esc(response.meta.rule_version) + "。</p>";
      $("source").textContent = "Steam 公开数据　·　2026 年 12 月　·　" + response.meta.rule_version;
      ready = true;
      refresh();
    } catch (e) { feedback("初始化失败 · " + e.message, true); }
  }
  start();
})();
