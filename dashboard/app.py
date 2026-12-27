"""只读 Flask API，图表配置与配套统计使用同一个样本范围。"""
from datetime import datetime, timezone
import re

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from dashboard import config
from dashboard.charts import category, online, price_box, price_review, trend, wordcloud, year_heatmap
from dashboard.services import options, share
from dashboard.services.data_store import get_store


class ApiError(Exception):
    pass


def single(name):
    values = request.args.getlist(name)
    if len(values) > 1:
        raise ApiError(f"{name} 不能重复传入")
    return values[0].strip() if values else ""


def _choice(name, choices, default):
    value = single(name) or default
    if value not in choices:
        raise ApiError(f"{name} 仅支持 {'、'.join(choices)}")
    return value


def _year(name):
    raw = single(name)
    if not raw:
        return None
    if not re.fullmatch(r"[1-9][0-9]{3}", raw):
        raise ApiError("发行年份必须为四位整数")
    return int(raw)


def parse_filters():
    cats = list(dict.fromkeys(c.strip() for c in single("category_ids").split(",") if c.strip()))
    if any(c not in config.CATEGORIES for c in cats):
        raise ApiError("未知品类，请从六个品类中选择")
    start, end = _year("release_year_from"), _year("release_year_to")
    if start and end and start > end:
        raise ApiError("起始年份不能晚于结束年份")
    return dict(category_ids=cats, year_from=start, year_to=end,
                price_band=_choice("price_band", config.PRICE_BANDS, "all"),
                batch_range=_choice("batch_range", ["all", *get_store().waves], "wave1"))


def ok(data, chart=None):
    batch = "wave1"
    if chart in {"summary", "category", "year_heatmap"}:
        batch = single("batch_range") or "wave1"
    elif chart in {"comparison", "project_summary", "meta"}:
        batch = "+".join(get_store().waves)
    elif chart == "online_snapshot":
        batch = "global_history"
    if chart:
        data["chart"] = chart
    meta = {"batch_id": batch if batch != "all" else "wave1", "rule_version": config.RULE_VERSION,
            "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")}
    return jsonify(code=0, message="success", data=data, meta=meta)


def chart_response(builder, payload, name, field, extras=()):
    ready = bool(payload[field])
    if name == "category":
        ready = any(r["games"] for r in payload["rows"])
    data = {k: payload[k] for k in ("insight", "story", "analysis", *extras) if k in payload}
    if name == "wordcloud":
        data["words"] = payload["words"][:30]
    data["option"] = options.serialize(builder(payload)) if ready else None
    data["empty"] = not ready
    return ok(data, name)


def create_app(share_host="127.0.0.1", share_port=8765):
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.json.ensure_ascii = False
    store = get_store()

    def scope():
        return store.filter_scope(**parse_filters())

    def price_params():
        return _choice("basis", ["current", "original"], "current"), _choice("paid_only", ["0", "1"], "0") == "1"

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/v1/health")
    def health():
        return ok({"status": "ok", "games": len(store.games), "reviews": len(store.reviews)})

    @app.get("/api/v1/share/mobile")
    def share_mobile():
        return ok(share.mobile_share(request.host_url, share_host, share_port))

    @app.get("/api/v1/meta/categories")
    def meta_categories():
        return ok(store.meta(), "meta")

    @app.get("/api/v1/dashboard/summary")
    def dashboard_summary():
        return ok(store.kpi(scope()), "summary")

    @app.get("/api/v1/analysis/project-summary")
    def analysis_project_summary():
        # 给甲方的项目总结固定使用完整分析样本，不接收临时筛选。
        return ok(store.project_summary(), "project_summary")

    @app.get("/api/v1/analysis/category")
    def analysis_category():
        filters = parse_filters()
        selected = filters.pop("category_ids")
        metric = _choice("metric", ["avg_online", "median_online"], "avg_online")
        payload = store.category_profile(store.filter_scope(**filters), selected, metric)
        return chart_response(category.build, payload, "category", "rows", ("rows", "metric"))

    @app.get("/api/v1/analysis/price-review")
    def analysis_price_review():
        payload = store.price_review(scope(), *price_params())
        return chart_response(price_review.build, payload, "price_review", "series",
                              ("bands", "bands_insight", "bands_analysis", "correlations", "r", "paid_r",
                               "count", "discounted", "x_name", "uniform_price"))

    @app.get("/api/v1/analysis/price-distribution")
    def analysis_price_distribution():
        payload = store.price_box(scope(), *price_params())
        return chart_response(price_box.build, payload, "price_box", "boxes", ("counts",))

    @app.get("/api/v1/analysis/time-trend")
    def analysis_time_trend():
        return chart_response(trend.build, store.monthly_trend(scope()), "trend", "months")

    @app.get("/api/v1/analysis/year-heatmap")
    def analysis_year_heatmap():
        payload = store.year_heatmap(scope(), _choice("mode", ["median", "count"], "median"))
        return chart_response(year_heatmap.build, payload, "year_heatmap", "data", ("mode",))

    @app.get("/api/v1/analysis/comparison")
    def comparison():
        return ok(store.comparison(scope()), "comparison")

    @app.get("/api/v1/analysis/word-frequency")
    def analysis_word_frequency():
        payload = store.word_freq(scope(), _choice("sentiment", ["all", "positive", "negative"], "all"))
        return chart_response(wordcloud.build, payload, "wordcloud", "words", ("sample_reviews", "groups", "topics"))

    @app.get("/api/v1/snapshots/online")
    def snapshots_online():
        return chart_response(online.build, store.online_snapshot(), "online_snapshot", "values", ("labels", "values"))

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return jsonify(code=400, message=str(err), data=None, meta={}), 400

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        if isinstance(err, HTTPException):
            return jsonify(code=err.code, message=err.name, data=None, meta={}), err.code
        app.logger.exception("dashboard request failed")
        return jsonify(code=500, message="数据处理失败，请检查服务日志", data=None, meta={}), 500

    return app
