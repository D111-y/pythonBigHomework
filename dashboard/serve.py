# -*- coding: utf-8 -*-
"""一键启动：python dashboard/serve.py [--port 8765]"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dashboard.app import create_app  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Steam 品类偏好可视化大屏")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    app = create_app()
    print("大屏地址： http://%s:%d" % (args.host, args.port))
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)


if __name__ == "__main__":
    main()
