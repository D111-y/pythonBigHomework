# -*- coding: utf-8 -*-
"""Flask 只读查询服务：按 README 第六节的接口契约输出图表 option。

约定：
- 响应统一为 {code, message, data, meta}；
- data.option 直接是 ECharts 可用的 option 对象（由 pyecharts dump 而来）；
- 任何非法筛选参数返回 code=400，而不是静默忽略。
"""
import logging
import traceback
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request

from dashboard import config
from dashboard.charts import category, online, price_box, price_review, trend, wordcloud, year_heatmap
from dashboard.services import options
from dashboard.services.data_store import get_store

log = logging.getLogger("dashboard")


class ApiError(Exception):
    """可预期的参数错误，返回 400。"""


def _int_arg(name):
    raw = request.args.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return int(float(str(raw).strip()))
    except ValueError:
        raise ApiError("%s 必须是整数" % name)


def parse_filters():
    raw = request.args.get("category_ids", "") or ""
    cats = [c.strip() for c in raw.split(",") if c.strip()]
    unknown = [c for c in cats if c not in config.CATEGORIES]
    if unknown:
        raise ApiError("未知品类：%s" % "、".join(unknown))

    year_from = _int_arg("release_year_from")
    year_to = _int_arg("release_year_to")
    if year_from is not None and year_to is not None and year_from > year_to:
        raise ApiError("release_year_from 不能大于 release_year_to")

    band = (request.args.get("price_band") or "all").strip()
    if band not in config.PRICE_BANDS:
        raise ApiError("price_band 仅支持：%s" % "、".join(config.PRICE_BANDS))

    batch = (request.args.get("batch_range") or config.BATCH_ID).strip()
    if batch not in ("all", config.BATCH_ID):
        raise ApiError("batch_range 仅支持：all、%s" % config.BATCH_ID)

    return {
        "category_ids": cats or None,
        "year_from": year_from,
        "year_to": year_to,
        "price_band": band,
    }


def ok(data, insight=None, empty=False, chart=None):
    meta = {
        "batch_id": config.BATCH_ID,
        "rule_version": config.RULE_VERSION,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    body = {"code": 0, "message": "success", "data": data, "meta": meta}
    if insight is not None:
        body["data"]["insight"] = insight
    if chart:
        body["data"]["chart"] = chart
    if empty:
        body["data"]["empty"] = True
    return jsonify(body)


def _chart_response(builder, payload, chart_id, insight=None, story=None):
    empty = payload is None
    option = None if empty else options.serialize(builder(payload))
    message = insight or (payload["insight"] if payload and "insight" in payload else None)
    data = {"option": option, "chart": chart_id}
    story = story or (payload.get("story") if payload else None)
    if story:
        data["story"] = story
    return ok(
        data,
        insight=message,
        empty=empty or option is None,
        chart=chart_id,
    )


def create_app():
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.json.ensure_ascii = False
    store = get_store()

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/v1/health")
    def health():
        return ok({"status": "ok", "games": len(store.games), "reviews": int(store.reviews["评测ID"].nunique())})

    @app.get("/api/v1/meta/categories")
    def meta_categories():
        return ok(store.meta(), chart="meta")

    @app.get("/api/v1/dashboard/summary")
    def dashboard_summary():
        scope = store.filter_scope(**parse_filters())
        return ok(store.kpi(scope), chart="summary")

    @app.get("/api/v1/analysis/category")
    def analysis_category():
        # 品类格局图始终对比六品类：品类筛选不影响本图，只影响年份/价格
        filters = parse_filters()
        filters["category_ids"] = None
        scope = store.filter_scope(**filters)
        payload = store.category_profile(scope)
        if not payload["rows"]:
            return _chart_response(
                category.build,
                None,
                "category",
                insight=payload["insight"],
                story=payload.get("story"),
            )
        return _chart_response(category.build, payload, "category")

    @app.get("/api/v1/analysis/price-review")
    def analysis_price_review():
        scope = store.filter_scope(**parse_filters())
        payload = store.price_review(scope)
        if not payload["series"]:
            return _chart_response(
                price_review.build,
                None,
                "price_review",
                insight=payload["insight"],
                story=payload.get("story"),
            )
        return _chart_response(price_review.build, payload, "price_review")

    @app.get("/api/v1/analysis/price-distribution")
    def analysis_price_distribution():
        scope = store.filter_scope(**parse_filters())
        payload = store.price_box(scope)
        if not payload["boxes"]:
            return _chart_response(
                price_box.build,
                None,
                "price_box",
                insight=payload["insight"],
                story=payload.get("story"),
            )
        return _chart_response(price_box.build, payload, "price_box")

    @app.get("/api/v1/analysis/time-trend")
    def analysis_time_trend():
        scope = store.filter_scope(**parse_filters())
        payload = store.monthly_trend(scope)
        if not payload["months"]:
            return _chart_response(
                trend.build,
                None,
                "trend",
                insight=payload["insight"],
                story=payload.get("story"),
            )
        return _chart_response(trend.build, payload, "trend")

    @app.get("/api/v1/analysis/year-heatmap")
    def analysis_year_heatmap():
        scope = store.filter_scope(**parse_filters())
        payload = store.year_heatmap(scope)
        if not payload["data"]:
            return _chart_response(
                year_heatmap.build,
                None,
                "year_heatmap",
                insight=payload["insight"],
                story=payload.get("story"),
            )
        return _chart_response(year_heatmap.build, payload, "year_heatmap")

    @app.get("/api/v1/analysis/word-frequency")
    def analysis_word_frequency():
        scope = store.filter_scope(**parse_filters())
        payload = store.word_freq(scope)
        if not payload["words"]:
            resp = _chart_response(
                wordcloud.build,
                None,
                "wordcloud",
                insight=payload["insight"],
                story=payload.get("story"),
            )
            resp_data = resp.get_json()
            resp_data["data"]["sample_reviews"] = 0
            resp_data["data"]["words"] = []
            return jsonify(resp_data)
        resp = _chart_response(wordcloud.build, payload, "wordcloud")
        resp_data = resp.get_json()
        resp_data["data"]["sample_reviews"] = payload["sample_reviews"]
        resp_data["data"]["words"] = payload["words"][:30]
        return jsonify(resp_data)

    @app.get("/api/v1/snapshots/online")
    def snapshots_online():
        payload = store.online_snapshot()
        return _chart_response(online.build, payload, "online_snapshot")

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return jsonify({"code": 400, "message": str(err), "data": None, "meta": {}}), 400

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        log.error("unhandled: %s\n%s", err, traceback.format_exc())
        return jsonify({"code": 500, "message": "服务端异常：%s" % err, "data": None, "meta": {}}), 500

    return app
