#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Steam 游戏详情抓取 —— 商店 appdetails 接口

用途：给 Q2（价格与评价）、Q3（发行年份与时间变化）提供游戏维表。

    python detail.py probe              验证接口与代理，抓 1 款看字段
    python detail.py fetch              抓 game_list.csv 全部游戏（断点续抓）
    python detail.py fetch --limit 5    只抓前 5 款，先看效果
    python detail.py fetch --force      忽略已有文件，全部重抓

接口事实（2026-12 实测）：
    - 地址 https://store.steampowered.com/api/appdetails
    - 必须带 cc=cn 才有人民币价格；l=schinese 才有中文名与中文发行日期
    - **不能带 filters 参数**，带了就只有 basic 字段，没有 price_overview
    - 可以一次传多个 appids，但批量时偶发只返回其中几款，本脚本逐款抓以保证完整
    - 免费游戏 is_free=true 且没有 price_overview 字段 → 价格记 0，不是缺失
    - store.steampowered.com 国内常被阻断，api.steampowered.com 却能直连
      所以本脚本先试直连、失败自动切本机 Clash 的 127.0.0.1:7897

输出：
    raw_detail/<appid>.json   原始响应（不加工，原始层证据）
    detail.csv                规整表，英文列名，给代码/入库用
    detail_invalid.csv        抓不到的 appid 和原因（未发售、区域限制、已下架）
"""

import argparse
import csv
import json
import logging
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
GAMES_CSV = os.path.join(HERE, "game_list.csv")
RAW_DIR = os.path.join(HERE, "raw_detail")
OUT_CSV = os.path.join(HERE, "detail.csv")
BAD_CSV = os.path.join(HERE, "detail_invalid.csv")
LOG_PATH = os.path.join(HERE, "detail.log")

HOST = "https://store.steampowered.com/api/appdetails"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

DELAY = 1.0
TIMEOUT = 25

COLUMNS = [
    "appid", "name", "type", "is_free",
    "price_cny", "price_initial_cny", "discount_pct", "currency",
    "release_date_raw", "release_year", "coming_soon",
    "developers", "publishers", "genres", "categories",
    "platform_windows", "platform_mac", "platform_linux",
    "metacritic_score", "recommendations_total",
]

log = logging.getLogger("detail")


def setup_log():
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(message)s"))
    log.handlers = [fh, sh]


def proxy_candidates(cli_proxy):
    """按优先级返回 (说明, 代理地址或 None)。None 表示直连。"""
    out = []
    if cli_proxy:
        out.append(("命令行 --proxy", cli_proxy))
    env = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or os.environ.get("HTTP_PROXY")
    if env:
        out.append(("环境变量代理", env))
    out.append(("本机 Clash 7897", "http://127.0.0.1:7897"))
    out.append(("直连", None))
    return out


def build_opener(proxy):
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})
    opener = urllib.request.build_opener(handler)
    opener.addheaders = [("User-Agent", UA), ("Accept-Language", "zh-CN,zh;q=0.9")]
    return opener


def http_get(opener, url, tries=3):
    """带退避的 GET，返回 (status, body_bytes)。"""
    wait = 30
    for i in range(1, tries + 1):
        try:
            with opener.open(url, timeout=TIMEOUT) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries:
                log.warning("  HTTP %s，%s 秒后重试（第 %d 次）", e.code, wait, i)
                time.sleep(wait)
                wait *= 2
                continue
            return e.code, b""
        except Exception as e:
            if i < tries:
                log.warning("  %s，%s 秒后重试（第 %d 次）", type(e).__name__, wait, i)
                time.sleep(wait)
                wait *= 2
                continue
            return 0, str(e).encode()
    return 0, b""


def fetch_one(opener, appid, tries=3):
    """抓一款，返回 (ok, data或错误原因, 原始json文本)。"""
    url = "%s?appids=%s&cc=cn&l=schinese" % (HOST, appid)
    status, body = http_get(opener, url, tries=tries)
    if status != 200 or not body:
        return False, "HTTP %s" % status, None
    try:
        obj = json.loads(body.decode("utf-8", "replace"))
    except Exception as e:
        return False, "JSON 解析失败: %s" % e, None
    node = obj.get(str(appid)) or {}
    if not node.get("success") or not node.get("data"):
        return False, "success=false（未发售/区域限制/已下架）", body.decode("utf-8", "replace")
    return True, node["data"], body.decode("utf-8", "replace")


def parse_year(text):
    if not text:
        return ""
    m = re.search(r"(19|20)\d{2}", str(text))
    return m.group(0) if m else ""


def flatten(appid, d):
    def yuan(cents):
        # 商店可能只返回部分价格字段。缺价不得变成免费。
        return cents / 100.0 if type(cents) is int and cents >= 0 else ""

    is_free = bool(d.get("is_free"))
    po = d.get("price_overview") or {}
    if is_free:
        price, initial, disc, cur = 0.0, 0.0, 0, "CNY"
    elif po:
        cur = po.get("currency", "")
        price = yuan(po.get("final")) if cur == "CNY" else ""
        initial = yuan(po.get("initial")) if cur == "CNY" else ""
        disc = po.get("discount_percent", "")
    else:
        price = initial = ""
        disc = cur = ""
    rd = (d.get("release_date") or {})
    plat = d.get("platforms") or {}
    meta = (d.get("metacritic") or {}).get("score", "")

    def join(items, key):
        return "|".join(str(i.get(key, "")) for i in (items or []))

    return {
        "appid": appid,
        "name": d.get("name", ""),
        "type": d.get("type", ""),
        "is_free": int(is_free),
        "price_cny": price,
        "price_initial_cny": initial,
        "discount_pct": disc,
        "currency": cur,
        "release_date_raw": rd.get("date", ""),
        "release_year": parse_year(rd.get("date", "")),
        "coming_soon": int(bool(rd.get("coming_soon"))),
        "developers": "|".join(d.get("developers") or []),
        "publishers": "|".join(d.get("publishers") or []),
        "genres": join(d.get("genres"), "description"),
        "categories": join(d.get("categories"), "description"),
        "platform_windows": int(bool(plat.get("windows"))),
        "platform_mac": int(bool(plat.get("mac"))),
        "platform_linux": int(bool(plat.get("linux"))),
        "metacritic_score": meta,
        "recommendations_total": (d.get("recommendations") or {}).get("total", ""),
    }


def load_games():
    with open(GAMES_CSV, encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if r.get("appid", "").strip().isdigit()]


def write_csv(path, rows, columns):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def cmd_probe(args):
    print("逐个尝试通道，找到能通 store.steampowered.com 的那条（每条只试 1 次，不重试）：", flush=True)
    appid = args.appid
    for label, proxy in proxy_candidates(args.proxy):
        opener = build_opener(proxy)
        t0 = time.time()
        ok, data, _ = fetch_one(opener, appid, tries=1)
        dt = time.time() - t0
        if ok:
            print("  [√] %-16s %.1fs  ← 用这条" % (label, dt), flush=True)
            print("\n字段抽查（appid=%s）：" % appid)
            row = flatten(appid, data)
            for k in ("name", "type", "is_free", "price_cny", "price_initial_cny",
                      "discount_pct", "release_date_raw", "release_year", "genres"):
                print("  %-20s %s" % (k, row[k]))
            print("\n可以开抓：python detail.py fetch", flush=True)
            return 0
        print("  [×] %-16s %.1fs  %s" % (label, dt, data), flush=True)
    print("\n四条通道都不通。检查：加速器是否开启、Clash 端口是否还是 7897。")
    return 1


def pick_opener(args):
    """用一款固定游戏（CS2, 730）测通通道，探测时每条只试 1 次。"""
    for label, proxy in proxy_candidates(args.proxy):
        ok, data, _ = fetch_one(build_opener(proxy), "730", tries=1)
        if ok:
            log.info("通道：%s", label)
            return build_opener(proxy)
    log.error("所有通道都不通，先用 probe 查网络")
    return None


def cmd_fetch(args):
    os.makedirs(RAW_DIR, exist_ok=True)
    games = load_games()
    if args.limit:
        games = games[:args.limit]
    opener = pick_opener(args)
    if opener is None:
        return 1

    total = len(games)
    done = skipped = 0
    rows, bad = [], []
    t_start = time.time()

    for i, g in enumerate(games, 1):
        appid, name = g["appid"].strip(), (g.get("name_cn") or "").strip()
        raw_path = os.path.join(RAW_DIR, "%s.json" % appid)
        if os.path.exists(raw_path) and not args.force:
            try:
                with open(raw_path, encoding="utf-8") as f:
                    cached = json.load(f)
                rows.append(flatten(appid, cached))
                skipped += 1
                if i % 25 == 0 or i == total:
                    log.info("[%d/%d] 已完成（含跳过 %d）", i, total, skipped)
                continue
            except Exception:
                pass

        log.info("[%d/%d] %s (%s)", i, total, name or "?", appid)
        ok, data, raw = fetch_one(opener, appid)
        if ok:
            with open(raw_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            rows.append(flatten(appid, data))
            done += 1
        else:
            log.warning("    抓不到：%s", data)
            bad.append({"appid": appid, "name": name, "reason": data})
        time.sleep(DELAY + random.uniform(0, 0.4))

    cols = COLUMNS
    if rows:
        target = os.path.join(HERE, "detail_preview.csv") if args.limit else OUT_CSV
        if not args.limit and os.path.exists(target):
            with open(target, encoding="utf-8-sig") as existing:
                previous = {r["appid"] for r in csv.DictReader(existing)}
            if previous - {r["appid"] for r in rows}:
                log.error("新结果缺少已有游戏，保留原详情表")
                return 1
        write_csv(target, rows, cols)
        log.info("写出 %s：%d 行", os.path.basename(target), len(rows))
    if bad and not args.limit:
        write_csv(BAD_CSV, bad, ["appid", "name", "reason"])
        log.info("写出 %s：%d 行", os.path.basename(BAD_CSV), len(bad))
    log.info("结束。新抓 %d，复用 %d，失败 %d，用时 %.1f 分钟",
             done, skipped, len(bad), (time.time() - t_start) / 60)
    return 0


def main():
    ap = argparse.ArgumentParser(description="Steam 游戏详情抓取（价格/发行年份/开发商）")
    ap.add_argument("--proxy", default=None, help="手动指定代理，如 http://127.0.0.1:7897")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("probe", help="验证通道并抽查一款字段")
    p.add_argument("--appid", default="1086940")
    p.set_defaults(func=cmd_probe)

    f = sub.add_parser("fetch", help="批量抓取 game_list.csv 里的游戏")
    f.add_argument("--limit", type=int, default=0, help="只抓前 N 款，测试用")
    f.add_argument("--force", action="store_true", help="忽略已有 raw_detail 文件重新抓")
    f.set_defaults(func=cmd_fetch)

    args = ap.parse_args()
    setup_log()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
