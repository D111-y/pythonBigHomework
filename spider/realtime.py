# -*- coding: utf-8 -*-
"""
A 组实时字段采集（wave2 起每轮打点）
=====================================
上一轮已抓：当前在线人数(players_long)、价格/折扣/静态属性(detail)
本轮补抓 A 组剩余字段：
  1. 全球 Steam 在线总人数 + 官方半小时级历史序列   <- store.steampowered.com/stats/
  2. 热销榜 Top N 排名（实时，按收入）           <- store.steampowered.com/search/results?filter=topsellers
  3. 官方首页榜单：热销/新品/特惠/即将发售        <- store.steampowered.com/api/featuredcategories
  4. Twitch 同时观看                             <- gql.twitch.tv（无凭证走公开 Client-ID）

注意：api.steampowered.com 当前网络不可达（IPv6/线路问题），
      全部改走 store.steampowered.com（实测 IPv4 直连 200）。
输出：spider/realtime/*.csv
"""
import csv
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))

import requests
from lxml import etree

# ---- 网络：强制 IPv4 ----
import urllib3.util.connection as urllib3_cn
_orig_allowed_gai_family = urllib3_cn.allowed_gai_family
urllib3_cn.allowed_gai_family = lambda: 2  # AF_INET

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "realtime")
os.makedirs(OUT, exist_ok=True)

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

S = requests.Session()
S.trust_env = True
S.headers.update(HEADERS)

NOW = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
TS = int(time.time())


def get(url, retries=3, **kw):
    last = None
    for i in range(retries):
        try:
            r = S.get(url, timeout=25, **kw)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(1.5 * (i + 1))
    print(f"  [FAIL] {url} -> {last}")
    return None


# ============ 1. 全球 Steam 在线 ============
def fetch_global_online():
    """从 stats 页内嵌 onlineUsers.rgHistory 取半小时级序列"""
    r = get("https://store.steampowered.com/stats/")
    if not r:
        return None, []
    h = r.text
    # 页面里 JSON 被多层转义，先反复反转义
    for _ in range(4):
        h = h.replace('\\\\"', '"').replace('\\"', '"')
    pairs = re.findall(r'"msDate":(\d{13}),"nUsers":(\d+)', h)
    series = [(int(ms) // 1000, int(n)) for ms, n in pairs]
    seen, uniq = set(), []
    for t, n in series:
        if t not in seen:
            seen.add(t)
            uniq.append((t, n))
    uniq.sort()
    latest = uniq[-1][1] if uniq else None
    print(f"  全球在线: {latest:,}  历史点数: {len(uniq)}" if latest else "  全球在线: 未取到")
    return latest, uniq


# ============ 2. 热销榜（实时排名） ============
def fetch_topsellers(pages=2, count=50):
    rows = []
    for p in range(pages):
        start = p * count
        url = ("https://store.steampowered.com/search/results/"
               f"?filter=topsellers&cc=cn&l=schinese&start={start}&count={count}")
        r = get(url)
        if not r:
            continue
        tree = etree.HTML(r.text)
        items = tree.xpath('//a[contains(@class,"search_result_row")]')
        for idx, el in enumerate(items, 1):
            appid = el.get("data-ds-appid") or ""
            if not appid or "," in appid:
                continue
            name = "".join(el.xpath('.//span[@class="title"]//text()')).strip()
            # 精确取子节点，避免父容器把折扣和价格文本拼在一起
            disc = "".join(el.xpath('.//div[contains(@class,"discount_pct")]//text()')).strip()
            orig = "".join(el.xpath('.//div[contains(@class,"discount_original_price")]//text()')).strip()
            price = "".join(el.xpath('.//div[contains(@class,"discount_final_price")]//text()')
                            or el.xpath('.//div[contains(@class,"search_price")]//text()')).strip()
            m = re.search(r"-?\s*(\d{1,3})\s*%", disc)
            rows.append({
                "appid": appid, "name": name,
                "pos": start + idx,                # 真实榜位（按原始行位置）
                "discount_pct": int(m.group(1)) if m else 0,
                "original_price": orig.replace("¥", "").strip(),
                "final_price": price.replace("¥", "").strip(),
            })
        time.sleep(0.8)
    # 去重：保留首次出现的榜位
    seen, out = set(), []
    for x in rows:
        if x["appid"] in seen:
            continue
        seen.add(x["appid"])
        x["rank"] = x.pop("pos")
        out.append(x)
    print(f"  热销榜: {len(out)} 条")
    return out


# ============ 3. 官方首页榜单 ============
def fetch_featured():
    r = get("https://store.steampowered.com/api/featuredcategories?cc=cn&l=schinese")
    if not r:
        return []
    d = r.json()
    out = []
    for key in ("top_sellers", "new_releases", "specials", "coming_soon"):
        items = (d.get(key) or {}).get("items") or []
        for i, it in enumerate(items, 1):
            cents = 0 if it.get("is_free") is True else it.get("final_price")
            out.append({
                "list": key, "rank": i,
                "appid": it.get("id"), "name": it.get("name"),
                "discount_pct": it.get("discount_percent", 0),
                "final_price": cents / 100 if type(cents) is int and cents >= 0 else "",
            })
    print(f"  官方榜单: {len(out)} 条 （热销/新品/特惠/即将发售）")
    return out


# ============ 4. Twitch 同时观看 ============
TWITCH_GQL = "https://gql.twitch.tv/gql"
TWITCH_CID = "kimne78kx3ncx6brgo4mv6wki5h1ko"   # 网页端公开 Client-ID


def twitch_viewers(names):
    """批量查 Twitch 某游戏目录的实时观看数，失败返回空 dict"""
    if not names:
        return {}
    queries = []
    for i, n in enumerate(names):
        queries.append({
            "operationName": "DirectoryGameSearch",
            "variables": {"name": n},
            "extensions": {"persistedQuery": {
                "version": 1,
                "sha256Hash": "a63959c0c1b2a4bd4b5d5b0d3a0f1b0b7b2e0b1c9d5f1f5a3c8e7d6a5b4c3d2e"}},
        })
    # persistedQuery 哈希易失效，改用轻量文本查询
    body = [{"query": 'query($n:String){game(name:$n){name viewersCount}}',
             "variables": {"n": n}} for n in names]
    try:
        r = S.post(TWITCH_GQL, json=body, timeout=25,
                   headers={"Client-ID": TWITCH_CID, "Content-Type": "application/json"})
        if r.status_code != 200:
            print(f"  Twitch: HTTP {r.status_code}")
            return {}
        data = r.json()
        out = {}
        for n, item in zip(names, data if isinstance(data, list) else [data]):
            g = (item or {}).get("data", {}).get("game")
            if g:
                out[n] = g.get("viewersCount")
        print(f"  Twitch: {len(out)}/{len(names)} 条")
        return out
    except Exception as e:
        print(f"  Twitch 失败: {type(e).__name__}: {e}")
        return {}


# ============ 写盘 ============
def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    print(f"  写出 {os.path.relpath(path, BASE)}  ({len(rows)} 行)")


def load_game_list():
    """246 款清单：appid -> 品类/排名/名称"""
    p = os.path.join(BASE, "game_list.csv")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            out[str(row["appid"]).strip()] = row
    return out


def main():
    print(f"\n=== A 组实时字段采集  {NOW} ===\n")
    games = load_game_list()
    print(f"清单载入: {len(games)} 款\n")

    print("[1/4] 全球 Steam 在线")
    online_now, series = fetch_global_online()

    print("\n[2/4] 热销榜 Top100")
    tops = fetch_topsellers()

    print("\n[3/4] 官方首页榜单")
    feat = fetch_featured()

    print("\n[4/4] Twitch 观看（取清单内在线人数前 20 款试接口）")
    tw_names = [g["name_en"] or g["name_cn"] for g in list(games.values())[:20]]
    tw_names = [n for n in tw_names if n]
    twitch = twitch_viewers(tw_names)

    # ---- 输出 1：全球在线（含历史） ----
    if online_now:
        write_csv(os.path.join(OUT, "global_online.csv"),
                  [{"captured_at": NOW, "captured_ts": TS,
                    "online_users": online_now, "source": "store/stats"}],
                  ["captured_at", "captured_ts", "online_users", "source"])
    if series:
        write_csv(os.path.join(OUT, "global_online_history.csv"),
                  [{"stat_ts": t,
                    "stat_time": datetime.fromtimestamp(t, BEIJING).strftime("%Y-%m-%d %H:%M"),
                    "online_users": n} for t, n in series],
                  ["stat_ts", "stat_time", "online_users"])

    # ---- 输出 2：热销榜原始快照 ----
    write_csv(os.path.join(OUT, "topsellers_snapshot.csv"),
              [{"captured_at": NOW, "rank": x["rank"], "appid": x["appid"],
                "name": x["name"], "discount_pct": x["discount_pct"],
                "original_price": x["original_price"],
                "final_price": x["final_price"]} for x in tops],
              ["captured_at", "rank", "appid", "name", "discount_pct",
               "original_price", "final_price"])

    # ---- 输出 3：官方榜单原始快照 ----
    write_csv(os.path.join(OUT, "featured_snapshot.csv"),
              [{"captured_at": NOW, "list": x["list"], "rank": x["rank"],
                "appid": x["appid"], "name": x["name"],
                "discount_pct": x["discount_pct"], "final_price": x["final_price"]} for x in feat],
              ["captured_at", "list", "rank", "appid", "name", "discount_pct", "final_price"])

    # ---- 输出 4：落到 246 款上的宽表 ----
    rank_map = {x["appid"]: x for x in tops}
    feat_map = {}
    for x in feat:
        feat_map.setdefault(str(x["appid"]), set()).add(x["list"])

    rows = []
    for appid, g in games.items():
        t = rank_map.get(appid)
        rows.append({
            "品类": g.get("category", ""),
            "角色": g.get("role", ""),
            "appid": appid,
            "游戏名称": g.get("name_cn", ""),
            "英文名": g.get("name_en", ""),
            "全球在线": online_now or "",
            "热销榜排名": t["rank"] if t else "",
            "是否上热销榜": 1 if t else 0,
            "实时折扣": t["discount_pct"] if t else "",
            "实时售价": t["final_price"] if t else "",
            "上榜类型": "|".join(sorted(feat_map.get(appid, []))),
            "Twitch观看": twitch.get(g.get("name_en") or g.get("name_cn"), ""),
            "采集时间": NOW,
        })
    write_csv(os.path.join(OUT, "a_join_wave1.csv"), rows,
              ["品类", "角色", "appid", "游戏名称", "英文名", "全球在线",
               "热销榜排名", "是否上热销榜", "实时折扣", "实时售价",
               "上榜类型", "Twitch观看", "采集时间"])

    # ---- 摘要 ----
    hit = [r for r in rows if r["是否上热销榜"]]
    print(f"\n=== 摘要 ===")
    print(f"全球在线: {online_now:,}" if online_now else "全球在线: 未取到")
    print(f"热销榜: {len(tops)} 条，其中清单内 {len(hit)} 款")
    for r in sorted(hit, key=lambda x: x["热销榜排名"])[:15]:
        print(f"  #{r['热销榜排名']:<3} {r['游戏名称'][:22]:<24} 折扣 {r['实时折扣']:>3}%  {r['实时售价']}")
    print(f"官方榜单覆盖清单内: {sum(1 for r in rows if r['上榜类型'])} 款")
    print(f"Twitch 取到: {len(twitch)} 条")


if __name__ == "__main__":
    main()
