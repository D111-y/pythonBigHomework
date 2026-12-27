#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Steam 在线人数采样 —— ISteamUserStats 接口

在线人数是瞬时值，不采就永远没有历史。本脚本按轮次给每款游戏打点，
多轮之间留间隔，导出成长表（一行一次采样），方便画时间序列。

    python players.py probe                    验证接口，抓 1 款看返回
    python players.py sample                   全部游戏采 1 轮
    python players.py sample --rounds 3 --interval 600
                                               采 3 轮，每轮间隔 10 分钟
    python players.py sample --limit 5         只采前 5 款，测试用
    python players.py view                     看已采到的最新数据

接口事实（2026-12 实测）：
    - 地址 https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/
    - 匿名可用，不需要 key；返回 {"response":{"player_count":N,"result":1}}
    - 这个域名**可以直连**，不像 store.steampowered.com 需要代理
    - 只能拿到"此刻"的数字，没有任何历史查询能力，所以只能靠定时采样积累

输出：
    players_long.csv   长表：captured_at, captured_ts, appid, name_cn, player_count, batch
                       追加写入，多次运行不会覆盖之前的数据
"""

import argparse
import csv
import json
import logging
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
GAMES_CSV = os.path.join(HERE, "game_list.csv")
OUT_CSV = os.path.join(HERE, "players_long.csv")
LOG_PATH = os.path.join(HERE, "players.log")

API = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=%s"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

COLUMNS = ["captured_at", "captured_ts", "appid", "name_cn", "player_count", "batch"]

log = logging.getLogger("players")


def setup_log():
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(message)s"))
    log.handlers = [fh, sh]


def proxy_candidates(cli_proxy):
    """按优先级返回 (说明, 代理地址或 None)。

    api.steampowered.com 在国内通常可以直连，而且直连比走代理快得多
    （实测直连 0.2s，走环境变量代理约 5s，够 246 款跑 20 分钟）。
    所以这里**先试直连**，实在不通再退到代理。
    """
    out = []
    if cli_proxy:
        out.append(("命令行 --proxy", cli_proxy))
    out.append(("直连", None))
    env = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or os.environ.get("HTTP_PROXY")
    if env:
        out.append(("环境变量代理", env))
    out.append(("本机 Clash 7897", "http://127.0.0.1:7897"))
    return out


def build_opener(proxy):
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})
    opener = urllib.request.build_opener(handler)
    opener.addheaders = [("User-Agent", UA)]
    return opener


def get_players(opener, appid, tries=3):
    """返回 (player_count 或 None, 错误说明)。"""
    wait = 20
    for i in range(1, tries + 1):
        try:
            with opener.open(API % appid, timeout=20) as r:
                obj = json.loads(r.read().decode("utf-8", "replace"))
            resp = obj.get("response") or {}
            if resp.get("result") != 1:
                return None, "result=%s" % resp.get("result")
            count = resp.get("player_count")
            if type(count) is not int or count < 0:
                return None, "缺少有效的 player_count"
            return count, None
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries:
                log.warning("  HTTP %s，%s 秒后重试", e.code, wait)
                time.sleep(wait)
                wait *= 2
                continue
            return None, "HTTP %s" % e.code
        except Exception as e:
            if i < tries:
                time.sleep(wait)
                wait *= 2
                continue
            return None, "%s: %s" % (type(e).__name__, e)
    return None, "重试用尽"


def load_games():
    with open(GAMES_CSV, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if r.get("appid", "").strip().isdigit()]


def pick_opener(args):
    for label, proxy in proxy_candidates(args.proxy):
        opener = build_opener(proxy)
        n, err = get_players(opener, "730")
        if n is not None:
            log.info("通道：%s", label)
            return opener
        print("  [×] %-16s %s", label, err)
    return None


def cmd_probe(args):
    print("尝试通道：")
    for label, proxy in proxy_candidates(args.proxy):
        opener = build_opener(proxy)
        t0 = time.time()
        n, err = get_players(opener, args.appid)
        dt = time.time() - t0
        if n is not None:
            print("  [√] %-16s %.2fs  player_count=%s  ← 用这条" % (label, dt, n))
            return 0
        print("  [×] %-16s %.2fs  %s" % (label, dt, err))
    print("\n都不通。在线人数接口本来可以直连，先确认网络是否正常。")
    return 1


def cmd_sample(args):
    games = load_games()
    if args.limit:
        games = games[:args.limit]
    opener = pick_opener(args)
    if opener is None:
        log.error("没有可用通道，先跑 probe")
        return 1

    new_file = not os.path.exists(OUT_CSV)
    total = len(games)
    written = failed = 0
    t_start = time.time()

    with open(OUT_CSV, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        if new_file:
            w.writeheader()

        for rd in range(1, args.rounds + 1):
            if args.rounds > 1:
                log.info("第 %d/%d 轮", rd, args.rounds)
            for i, g in enumerate(games, 1):
                appid = g["appid"].strip()
                name = (g.get("name_cn") or "").strip()
                n, err = get_players(opener, appid)
                now = datetime.now(BEIJING)
                if n is None:
                    failed += 1
                    log.warning("  [%d/%d] %s 失败：%s", i, total, name, err)
                else:
                    w.writerow({
                        "captured_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                        "captured_ts": int(now.timestamp()),
                        "appid": appid,
                        "name_cn": name,
                        "player_count": n,
                        "batch": args.batch,
                    })
                    written += 1
                    if i % 20 == 0 or i == total:
                        log.info("  [%d/%d] %s  %s 人", i, total, name, n)
                f.flush()
                time.sleep(args.delay + random.uniform(0, 0.2))

            if rd < args.rounds:
                log.info("本轮完成，等待 %d 秒后继续", args.interval)
                time.sleep(args.interval)

    log.info("结束。写入 %d 条，失败 %d 条，用时 %.1f 分钟 → %s",
             written, failed, (time.time() - t_start) / 60, os.path.basename(OUT_CSV))
    return 0


def cmd_view(args):
    if not os.path.exists(OUT_CSV):
        print("还没有数据，先跑 sample")
        return 1
    with open(OUT_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        print("文件是空的")
        return 0
    batches = {}
    for r in rows:
        batches.setdefault(r["batch"], 0)
        batches[r["batch"]] += 1
    print("共 %d 条，按批次：" % len(rows))
    for k, v in batches.items():
        print("  %-8s %d 条" % (k, v))
    latest = rows[-args.limit:]
    print("\n最后 %d 条：" % len(latest))
    print("%-20s %-10s %-26s %s" % ("时间", "appid", "游戏", "在线人数"))
    for r in latest:
        print("%-20s %-10s %-26s %s" % (r["captured_at"], r["appid"],
                                        r["name_cn"][:12], r["player_count"]))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Steam 在线人数定时采样")
    ap.add_argument("--proxy", default=None, help="手动指定代理")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="验证接口")
    p.add_argument("--appid", default="730")
    p.set_defaults(func=cmd_probe)

    s = sub.add_parser("sample", help="采样")
    s.add_argument("--rounds", type=int, default=1, help="采样轮数，默认 1")
    s.add_argument("--interval", type=int, default=600, help="轮间隔秒数，默认 600")
    s.add_argument("--delay", type=float, default=0.6, help="单次请求间隔秒数，默认 0.6")
    s.add_argument("--limit", type=int, default=0, help="只采前 N 款")
    s.add_argument("--batch", default="wave1", help="批次标签，默认 wave1")
    s.set_defaults(func=cmd_sample)

    v = sub.add_parser("view", help="查看已采数据")
    v.add_argument("--limit", type=int, default=10)
    v.set_defaults(func=cmd_view)

    args = ap.parse_args()
    setup_log()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
