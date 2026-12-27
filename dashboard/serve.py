# -*- coding: utf-8 -*-
"""一键启动：python dashboard/serve.py [--port 8765]"""
import argparse
import os
import sys
import threading

import uvicorn
from a2wsgi import WSGIMiddleware
from fastapi import FastAPI

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dashboard.app import create_app  # noqa: E402
from dashboard.realtime import register_replay  # noqa: E402
from dashboard.services.data_store import get_store  # noqa: E402


def create_server(share_host="127.0.0.1", share_port=8765):
    """FastAPI 接收 WebSocket，原有的只读 HTTP 接口仍由 Flask 提供。"""
    server = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    flask = create_app(share_host=share_host, share_port=share_port)
    history = get_store().global_history
    points = tuple(zip(history["stat_time"].tolist(), history["online_users"].tolist()))
    register_replay(server, points)
    server.mount("/", WSGIMiddleware(flask))
    return server


def main():
    parser = argparse.ArgumentParser(description="Steam 品类偏好可视化大屏")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    app = create_server(share_host=args.host, share_port=args.port)

    def warm_project_summary():
        """后台预计算全量项目总结并预热分词，避免首次点击承担冷启动耗时。"""
        try:
            get_store().project_summary()
        except Exception:
            # 预热失败不阻断启动，后续接口请求仍可按原逻辑计算并处理异常。
            pass

    threading.Thread(target=warm_project_summary, name="warm-project-summary", daemon=True).start()
    print("大屏地址： http://%s:%d" % (args.host, args.port))
    uvicorn.run(
        app, host=args.host, port=args.port, ws="websockets-sansio",
        log_level="debug" if args.debug else "info",
    )


if __name__ == "__main__":
    main()
