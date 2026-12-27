#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Steam 评测抓取脚本 —— 使用 Steamworks 官方 IUserReviewsService 接口

四个命令：
    python spider.py probe                  30 秒验证网络与接口是否可用
    python spider.py check                  核对 appid，生成 meta.csv 元数据表
    python spider.py crawl --target 130     抓取，每款 130 条，中断后重跑自动续抓
    python spider.py crawl --since 1795000000 --tag wave2
                                            只补抓该时间戳之后的评论

接口事实（2026-11 按 Steamworks 官方文档核对）：
    - 旧接口 store.steampowered.com/appreviews/<appid>?json=1 已弃用
    - 新接口 https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/
    - 参数全部放在 input_json 里，appid 是单数 uint32
    - 匿名请求不需要 key，但共享较低速率配额，超限返回 HTTP 429
    - 匿名响应可能被缓存最多 10 分钟
    - filter 必须用 Recent(1) 才能翻到空页；Helpful(0) 是滑动窗口，永远有结果
    - 响应没有 success 字段，看 HTTP 状态码
    - author.num_games_owned 已不再返回

设计要点：
    - 纯标准库，不需要 pip install
    - 每款独立文件 + 独立断点，中断重跑不重复
    - 429 单独处理，退避 60s 起，按倍数增长
    - 原始字段原样保存，换算留到 clean 阶段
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
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
GAMES_CSV = os.path.join(HERE, "game_list.csv")
META_CSV = os.path.join(HERE, "meta.csv")
RAW_DIR = os.path.join(HERE, "raw")
STATE_DIR = os.path.join(HERE, "state")
LOG_PATH = os.path.join(HERE, "spider.log")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

REVIEW_API = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
APP_URL = "https://store.steampowered.com/api/appdetails?appids={appid}&cc=cn&l=schinese"

FILTER_HELPFUL, FILTER_RECENT, FILTER_UPDATED = 0, 1, 2
RT_ALL = 0
PT_ALL = 1

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def setup_log():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)],
    )


def build_review_url(appid, cursor="*", npp=100, since=0, languages=("all",)):
    payload = {
        "appid": int(appid),
        "filter": FILTER_RECENT,
        "review_type": RT_ALL,
        "purchase_type": PT_ALL,
        "languages": list(languages),
        "num_per_page": min(int(npp), 100),
        "cursor": cursor,
        "filter_offtopic_activity": True,
    }
    if since:
        payload["date_range_start"] = int(since)
        payload["date_range_end"] = int(time.time())
    return REVIEW_API + "?input_json=" + urllib.parse.quote(json.dumps(payload))


def fetch_app_name(appid, timeout=15):
    """从商店接口取游戏真名（优先中文名），取不到返回 None。"""
    url = ("https://store.steampowered.com/api/appdetails?appids=%s&l=schinese&filters=basic"
           % appid)
    try:
        status, data = api_get(url, tries=2, timeout=timeout)
    except Exception:
        return None
    if status != 200 or not isinstance(data, dict):
        return None
    node = data.get(str(appid)) or {}
    if not node.get("success"):
        return None
    return ((node.get("data") or {}).get("name") or "").strip() or None


def api_get(url, tries=5, timeout=25):
    """返回 (http_status, data)。429 单独长退避，不做无意义重试。"""
    for i in range(tries):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                return resp.status, (json.loads(body) if body.strip() else None)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                wait = 60 * (i + 1)
                logging.warning("被限流 429，%d 秒后重试（%d/%d）", wait, i + 1, tries)
                time.sleep(wait)
                continue
            if 400 <= e.code < 500:
                logging.error("请求被拒 HTTP %d：%s", e.code, url[:180])
                return e.code, None
            wait = (2 ** i) + random.random()
            logging.warning("服务端错误 %d，%.1fs 后重试（%d/%d）", e.code, wait, i + 1, tries)
            time.sleep(wait)
        except Exception as e:
            wait = (2 ** i) + random.random()
            logging.warning("请求失败(%s/%s)：%s，%.1fs 后重试", i + 1, tries, e, wait)
            if i == tries - 1:
                logging.error("放弃：%s", url[:180])
                return None, None
            time.sleep(wait)
    return None, None


def unwrap(data):
    """新式 Service 接口把结果包在 {"response": {...}} 里，legacy 接口不包。
    统一在这里拆，上层只认里面的字段。"""
    if isinstance(data, dict) and isinstance(data.get("response"), dict):
        return data["response"]
    return data or {}


def read_games(role_filter=None):
    with open(GAMES_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if role_filter:
        rows = [r for r in rows if r["role"] == role_filter]
    return rows


def cmd_probe(args):
    """最小请求验证：网络通不通、接口活不活、字段对不对。"""
    appid = args.appid
    print(f"1) 接口连通性 …… （appid={appid}）")
    t0 = time.time()
    status, data = api_get(build_review_url(appid, npp=3), tries=2, timeout=20)
    cost = time.time() - t0

    if status is None:
        print("   [×] 连不上。若报 Tunnel/Proxy 502 或超时，是网络可达性问题，不是反爬。")
        print("       排查：能否浏览器打开 https://api.steampowered.com/ ；是否开了代理/加速器")
        return 1
    if status == 429:
        print("   [!] HTTP 429 —— 被限流了，等几分钟再试，或降低频率")
        return 1
    if status != 200:
        print(f"   [×] HTTP {status}")
        return 1

    print(f"   [✓] HTTP 200，耗时 {cost:.2f}s")
    data = unwrap(data)
    if not data:
        print("   [×] 返回为空")
        return 1

    reviews = data.get("reviews") or []
    qs = data.get("query_summary") or {}
    print(f"2) 返回结构 —— reviews {len(reviews)} 条，total_matching {data.get('total_matching')}")
    print(f"   好评率 {qs.get('total_positive', 0)}/{qs.get('total_reviews', 0)}，"
          f"评级 {qs.get('review_score_desc', '?')}")

    if reviews:
        r = reviews[0]
        author = r.get("author") or {}
        keys = sorted(r.keys())
        print(f"3) 单条字段（{len(keys)} 个）：{', '.join(keys)}")
        print(f"   author 字段：{', '.join(sorted(author.keys()))}")
        print(f"   样例：playtime_forever={author.get('playtime_forever')} 分钟，"
              f"voted_up={r.get('voted_up')}，language={r.get('language')}")
        print(f"   正文前 60 字：{(r.get('review') or '')[:60]!r}")
    print("\n环境可用，可以开始抓。")
    return 0


def get_meta(appid):
    """返回 (name, release_date, price, total, rate)。"""
    _, d = api_get(APP_URL.format(appid=appid), tries=3)
    name, date, price = "", "", ""
    if d and d.get(str(appid), {}).get("success"):
        info = d[str(appid)]["data"]
        name = info.get("name", "")
        date = (info.get("release_date") or {}).get("date", "")
        po = info.get("price_overview") or {}
        price = po.get("final_formatted") or ("免费" if info.get("is_free") else "不可售")

    status, s = api_get(build_review_url(appid, npp=1), tries=3)
    total, rate = 0, 0.0
    if status == 200 and s:
        s = unwrap(s)
        q = s.get("query_summary") or {}
        total = q.get("total_reviews") or s.get("total_matching") or 0
        if total:
            rate = round((q.get("total_positive") or 0) / total * 100, 1)
    return name, date, price, total, rate


def cmd_check(args):
    rows = read_games()
    out = []
    print("\n%-7s %-6s %-13s %-32s %-12s %-9s %9s %7s  %s" %
          ("appid", "品类", "名单名", "接口名", "发售日", "价格", "评论量", "好评", "状态"))
    print("-" * 128)
    for r in rows:
        name, date, price, total, rate = get_meta(r["appid"])
        ok = "OK"
        if not name:
            ok = "!! 取不到，appid 失效或锁区"
        else:
            probe = r["name_en"].split(":")[0].split()[0].lower()
            if probe not in name.lower() and r["name_cn"] not in name:
                ok = "?? 名字对不上，人工确认"
        print("%-7s %-6s %-13s %-32s %-12s %-9s %9s %6s%%  %s" %
              (r["appid"], r["category"], r["name_cn"], name[:30], date, price, total, rate, ok))
        out.append({
            "appid": r["appid"], "category": r["category"], "role": r["role"],
            "name_cn": r["name_cn"], "name_api": name, "release_date": date,
            "price": price, "total_reviews": total, "positive_rate": rate, "check": ok,
        })
        time.sleep(args.sleep + random.random() * 0.5)

    with open(META_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    bad = [o for o in out if o["check"] != "OK"]
    print("\n已写入 %s" % META_CSV)
    if bad:
        print("需要处理 %d 条：" % len(bad))
        for o in bad:
            print("  - %s %s → %s" % (o["appid"], o["name_cn"], o["check"]))
    else:
        print("全部通过。")
    return 0 if not bad else 1


def to_record(r, row, appid):
    author = r.get("author") or {}
    return {
        "appid": appid,
        "category": row["category"],
        "name_cn": row["name_cn"],
        "recommendationid": r.get("recommendationid"),
        "steamid": author.get("steamid"),
        "num_reviews": author.get("num_reviews"),
        "playtime_forever": author.get("playtime_forever"),
        "playtime_at_review": author.get("playtime_at_review"),
        "playtime_last_2w": author.get("playtime_last_two_weeks"),
        "last_played": author.get("last_played"),
        "language": r.get("language"),
        "review": r.get("review"),
        "timestamp_created": r.get("timestamp_created"),
        "timestamp_updated": r.get("timestamp_updated"),
        "voted_up": r.get("voted_up"),
        "votes_up": r.get("votes_up"),
        "votes_funny": r.get("votes_funny"),
        "weighted_vote_score": r.get("weighted_vote_score"),
        "comment_count": r.get("comment_count"),
        "steam_purchase": r.get("steam_purchase"),
        "received_for_free": r.get("received_for_free"),
        "written_during_early_access": r.get("written_during_early_access"),
        "refunded": r.get("refunded"),
        "primarily_steam_deck": r.get("primarily_steam_deck"),
    }


def crawl_one(row, target, since, tag, sleep, languages):
    appid = row["appid"]
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(STATE_DIR, exist_ok=True)
    out_path = os.path.join(RAW_DIR, "%s_%s.jsonl" % (appid, tag))
    state_path = os.path.join(STATE_DIR, "%s_%s.json" % (appid, tag))

    state = {"cursor": "*", "count": 0, "done": False}
    if os.path.exists(state_path):
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    seen = set()
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as src:
            for line in src:
                if line.strip():
                    seen.add(str(json.loads(line)["recommendationid"]))
    if len(seen) != state["count"] or not state.get("page_safe"):
        state = {"cursor": "*", "done": False}
    state["count"] = len(seen)

    def checkpoint():
        state["page_safe"] = True
        with open(state_path + ".tmp", "w", encoding="utf-8") as sf:
            json.dump(state, sf, ensure_ascii=False)
        os.replace(state_path + ".tmp", state_path)

    if state.get("done") and not since:
        logging.info("[%s] 已完成，跳过（%d 条）", row["name_cn"], state["count"])
        return state["count"]

    logging.info("[%s] 开始，目标 %d 条，已有 %d 条", row["name_cn"], target, state["count"])
    count, cursor = state["count"], state["cursor"]

    with open(out_path, "a", encoding="utf-8") as f:
        while count < target:
            status, data = api_get(build_review_url(appid, cursor, 100, since, languages))
            if status != 200 or not data:
                logging.warning("[%s] 接口无有效响应（HTTP %s），停止本款", row["name_cn"], status)
                break
            data = unwrap(data)
            reviews = data.get("reviews") or []
            if not reviews:
                state["done"] = True
                checkpoint()
                break

            for position, r in enumerate(reviews, 1):
                key = r.get("recommendationid")
                if key is None or str(key) in seen:
                    continue
                seen.add(str(key))
                f.write(json.dumps(to_record(r, row, appid), ensure_ascii=False) + "\n")
                count += 1
                if count >= target:
                    break
            f.flush()

            new_cursor = data.get("cursor")
            partial = position < len(reviews)
            state.update(cursor=cursor if partial else new_cursor or "*", count=count,
                         done=not partial and (not new_cursor or new_cursor == cursor))
            checkpoint()
            if partial or state["done"]:
                break
            cursor = new_cursor
            time.sleep(sleep + random.random() * 0.6)

    logging.info("[%s] 结束，累计 %d 条 → %s", row["name_cn"], count, out_path)
    return count


def cmd_crawl(args):
    if args.appid:
        rows = [{
            "appid": args.appid,
            "category": "单款测试",
            "name_cn": args.name or args.appid,
            "name_en": "",
            "role": "主力",
            "expected_tag": "",
            "note": "",
        }]
        logging.info("单款模式：%s (appid=%s)，不读 game_list.csv",
                     args.name or "未命名", args.appid)
    else:
        rows = read_games(role_filter=None if args.all else "主力")
    langs = ("all",) if args.lang == "all" else tuple(args.lang.split(","))
    total = 0
    for row in rows:
        try:
            total += crawl_one(row, args.target, args.since, args.tag, args.sleep, langs)
        except KeyboardInterrupt:
            logging.warning("手动中断，断点已保存，重跑可继续")
            break
        time.sleep(args.sleep)
    logging.info("全部结束，累计 %d 条", total)


def dwidth(s):
    """显示宽度：中日韩字符算 2 格，用来对齐表格。"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, width):
    s = str(s)
    w = dwidth(s)
    if w > width:                      # 超宽就按显示宽度截断
        out, acc = "", 0
        for c in s:
            cw = 2 if dwidth(c) == 2 else 1
            if acc + cw > width - 1:
                out += "…"
                break
            out += c
            acc += cw
        s, w = out, dwidth(out)
    return s + " " * max(0, width - w)


def pick_file(name):
    if name:
        return name
    os.makedirs(RAW_DIR, exist_ok=True)
    files = [os.path.join(RAW_DIR, f) for f in os.listdir(RAW_DIR) if f.endswith(".jsonl")]
    if not files:
        logging.error("raw/ 下没有 .jsonl，先跑 crawl")
        sys.exit(1)
    return max(files, key=os.path.getmtime)


def load_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


# 中文表头：(原始字段, 中文列名, 转换方式)
#   转换方式：none 原值 / hours 分钟→小时 / date Unix 秒→UTC 日期时间 / yn 布尔→是/否
CN_COLS = [
    ("recommendationid", "评测ID", "none"),
    ("appid", "游戏ID", "none"),
    ("name_cn", "游戏名", "none"),
    ("category", "品类", "none"),
    ("timestamp_created", "评测时间(UTC)", "date"),
    ("voted_up", "是否好评", "vote"),
    ("language", "语言", "lang"),
    ("playtime_forever", "总时长(小时)", "hours"),
    ("playtime_at_review", "评测时时长(小时)", "hours"),
    ("playtime_last_2w", "近2周时长(小时)", "hours"),
    ("last_played", "最后启动(UTC)", "date"),
    ("review", "正文", "none"),
    ("votes_up", "有用票", "none"),
    ("votes_funny", "搞笑票", "none"),
    ("comment_count", "回复数", "none"),
    ("num_reviews", "该用户评测数", "none"),
    ("weighted_vote_score", "权重票分", "none"),
    ("refunded", "已退款", "yn"),
    ("steam_purchase", "Steam购买", "yn"),
    ("received_for_free", "免费获得", "yn"),
    ("written_during_early_access", "抢先体验期撰写", "yn"),
    ("primarily_steam_deck", "SteamDeck", "yn"),
]


LANG_CN = {
    "schinese": "简体中文", "tchinese": "繁体中文", "english": "英语",
    "japanese": "日语", "koreana": "韩语", "russian": "俄语",
    "french": "法语", "german": "德语", "spanish": "西班牙语",
    "latam": "拉美西语", "portuguese": "葡萄牙语", "brazilian": "巴西葡语",
    "italian": "意大利语", "polish": "波兰语", "turkish": "土耳其语",
    "thai": "泰语", "vietnamese": "越南语", "ukrainian": "乌克兰语",
    "czech": "捷克语", "dutch": "荷兰语", "hungarian": "匈牙利语",
    "romanian": "罗马尼亚语", "swedish": "瑞典语", "danish": "丹麦语",
    "finnish": "芬兰语", "norwegian": "挪威语", "greek": "希腊语",
    "arabic": "阿拉伯语", "indonesian": "印尼语", "bulgarian": "保加利亚语",
}


def lang_cn(code):
    return LANG_CN.get(code, code or "")


def to_friendly(rows):
    """把原始 jsonl 转成人类可读的行：中文列名、小时、日期、是/否。"""
    out = []
    for r in rows:
        line = {}
        for key, cn, mode in CN_COLS:
            v = r.get(key)
            if mode == "hours":
                line[cn] = "" if v is None else round(v / 60.0, 1)
            elif mode == "date":
                line[cn] = (time.strftime("%Y-%m-%d %H:%M", time.gmtime(v)) if v else "")
            elif mode == "vote":
                line[cn] = "" if v is None else ("好评" if v else "差评")
            elif mode == "lang":
                line[cn] = lang_cn(v)
            elif mode == "yn":
                line[cn] = "" if v is None else ("是" if v else "否")
            else:
                line[cn] = "" if v is None else v
        out.append(line)
    return out


def cmd_view(args):
    path = pick_file(args.file)
    rows = load_jsonl(path)
    if not rows:
        logging.error("%s 是空的", path)
        return 1

    if args.csv:
        if args.raw:
            cols = [c[0] for c in CN_COLS]
            with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
            print("已导出 %d 条 → %s（英文列名 + 原始值，给代码用）" % (len(rows), args.csv))
        else:
            cols = [c[1] for c in CN_COLS]
            with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(to_friendly(rows))
            print("已导出 %d 条 → %s（中文表头，时长已换算成小时，Excel 直接看）"
                  % (len(rows), args.csv))
        return 0

    # 汇总
    print("文件：%s" % path)
    print("条数：%d  |  字段：%d  |  覆盖率：%s ~ %s" % (
        len(rows), len(rows[0]),
        time.strftime("%Y-%m-%d", time.gmtime(min(r.get("timestamp_created", 0) for r in rows))),
        time.strftime("%Y-%m-%d", time.gmtime(max(r.get("timestamp_created", 0) for r in rows)))
                       if max(r.get("timestamp_created", 0) for r in rows) else "-",
    ))
    up = sum(1 for r in rows if r.get("voted_up"))
    print("好评率：%.1f%%（%d/%d）" % (up * 100.0 / len(rows), up, len(rows)))
    langs = {}
    for r in rows:
        langs[r.get("language")] = langs.get(r.get("language"), 0) + 1
    top = sorted(langs.items(), key=lambda x: -x[1])[:5]
    print("语言：" + "、".join("%s %d" % (lang_cn(k), v) for k, v in top))
    empty = sum(1 for r in rows if not (r.get("review") or "").strip())
    print("空正文：%d 条（占 %.1f%%）" % (empty, empty * 100.0 / len(rows)))
    print()

    # 表格
    head = (pad("#", 4) + pad("日期", 12) + pad("评价", 6) + pad("语言", 12)
            + pad("总时长h", 9) + pad("近2周h", 8) + "正文")
    print(head)
    print("-" * 96)
    for i, r in enumerate(rows[:args.limit], 1):
        txt = (r.get("review") or "").replace("\n", " ").replace("\r", " ").strip()
        if not args.full and args.width and dwidth(txt) > args.width:
            cut, acc = "", 0
            for c in txt:
                cw = 2 if dwidth(c) == 2 else 1
                if acc + cw > args.width - 1:
                    break
                cut += c
                acc += cw
            txt = cut + "…"
        print(pad(i, 4)
              + pad(time.strftime("%Y-%m-%d", time.gmtime(r.get("timestamp_created") or 0)), 12)
              + pad("好评" if r.get("voted_up") else "差评", 6)
              + pad(lang_cn(r.get("language")), 12)
              + pad("%.1f" % ((r.get("playtime_forever") or 0) / 60.0), 9)
              + pad("%.1f" % ((r.get("playtime_last_2w") or 0) / 60.0), 8)
              + txt)
    if len(rows) > args.limit:
        print("…… 还有 %d 条，用 --limit 调整" % (len(rows) - args.limit))
    print()
    print("看全量正文：--full   |   导出 Excel：--csv out.csv")
    return 0


def main():
    p = argparse.ArgumentParser(description="Steam 评测抓取（IUserReviewsService）")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("probe", help="验证网络与接口")
    a.add_argument("--appid", default="271590", help="探测用的 appid，默认 GTA5")
    a.set_defaults(func=cmd_probe)

    c = sub.add_parser("check", help="核对 appid 并生成 meta.csv")
    c.add_argument("--sleep", type=float, default=1.2)
    c.set_defaults(func=cmd_check)

    g = sub.add_parser("crawl", help="抓取评测")
    g.add_argument("--target", type=int, default=100)
    g.add_argument("--since", type=int, default=0, help="只抓该 unix 时间戳之后")
    g.add_argument("--tag", default="wave1")
    g.add_argument("--sleep", type=float, default=1.2)
    g.add_argument("--lang", default="all", help="all 或逗号分隔，如 schinese,english")
    g.add_argument("--all", action="store_true", help="连替补一起抓")
    g.add_argument("--appid", default=None, help="只抓指定 appid，忽略 game_list.csv")
    g.add_argument("--name", default=None, help="配合 --appid 使用，给输出文件起名")
    g.set_defaults(func=cmd_crawl)

    v = sub.add_parser("view", help="查看已抓数据（预览 / 导出 CSV）")
    v.add_argument("--file", default=None, help="指定 jsonl，默认取 raw/ 下最新的")
    v.add_argument("--limit", type=int, default=10, help="表格显示条数")
    v.add_argument("--width", type=int, default=42, help="正文截断宽度")
    v.add_argument("--full", action="store_true", help="正文不截断")
    v.add_argument("--csv", default=None, help="导出 CSV 路径，Excel 可直接打开")
    v.add_argument("--raw", action="store_true", help="配合 --csv：英文列名 + 原始值，给代码用")
    v.set_defaults(func=cmd_view)

    args = p.parse_args()
    setup_log()
    sys.exit(args.func(args) or 0)


if __name__ == "__main__":
    main()
