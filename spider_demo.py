import json
import os
import re
import time
import logging
import requests
import pandas as pd
from lxml import html as lhtml

APPID = 4115450                      # 影之刃零
LANG = "schinese"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMES, INTERVAL = 10, 30             # 在线人数：采样 10 次，间隔 30 秒


def get(url, **params):
    """通用请求：UA 伪装 + 1 秒延时 + 异常捕获"""
    time.sleep(1)
    r = requests.get(url, params=params, headers=UA, timeout=15)
    r.raise_for_status()
    return r


def fetch_detail():
    d = get("https://store.steampowered.com/api/appdetails", appids=APPID, l=LANG, cc="cn").json()[str(APPID)]["data"]
    prices = d.get("price_overview") or {}
    price = prices.get("final_formatted") or None
    cents = prices.get("final")
    if d.get("is_free") is True or (type(cents) is int and cents == 0):
        price = "免费"
    elif not price and prices.get("currency") == "CNY" and type(cents) is int and cents > 0:
        price = f"¥ {cents / 100:.2f}"
    detail = {
        "name": d["name"],
        "developer": ", ".join(d["developers"]),
        "publisher": ", ".join(d["publishers"]),
        "release_date": d["release_date"]["date"],
        "price": price,
        "genres": ", ".join(g["description"] for g in d["genres"]),
        "description": d["short_description"],
    }
    logging.info(f"游戏详情：{detail}")
    return detail


def parse_reviews(page):
    """用 lxml 解析评测卡片，返回记录列表 + 翻页表单参数"""
    doc = lhtml.fromstring(page)
    rows = []
    for c in doc.xpath('//div[contains(@class,"apphub_Card") and contains(@class,"modalContentLink")]'):
        content = c.xpath('.//div[contains(@class,"apphub_CardTextContent")]')[0]
        date = c.xpath('.//div[@class="date_posted"]/text()')
        date_text = date[0].strip() if date else ""
        hours = re.search(r"[\d.]+", "".join(c.xpath('.//div[@class="hours"]//text()')))
        rows.append({
            "url": c.get("data-modal-content-url"),
            "author": "".join(c.xpath('.//div[contains(@class,"apphub_CardContentAuthorName")]//text()')).strip(),
            "voted_up": "".join(c.xpath('.//div[contains(@class,"vote_header")]//div[@class="title"]//text()')).strip() == "推荐",
            "hours": float(hours.group()) if hours else None,
            "date_posted": date_text,
            "review": " ".join(content.text_content().replace(date_text, "", 1).split()),
        })
    form = {i.get("name"): i.get("value") for i in doc.xpath('//form//input[@type="hidden" and @name]') if i.get("value")}
    return rows, form


def fetch_reviews(n=20):
    """社区评测（最新）：翻页参数在页面隐藏表单里；Steam 翻页偶有重复，按评测链接去重"""
    url = f"https://steamcommunity.com/app/{APPID}/reviews/"
    params = dict(browsefilter="mostrecent", filterLanguage=LANG, l=LANG)
    rows = {}
    for _ in range(6):                       # 最多翻 6 页，凑够 n 条为止
        new, params = parse_reviews(get(url, **params).text)
        rows.update({r["url"]: r for r in new})
        logging.info(f"评论：本页 {len(new)} 条，去重后 {len(rows)} 条")
        if len(rows) >= n:
            break
        url = f"https://steamcommunity.com/app/{APPID}/homecontent/"
    return list(rows.values())[:n]


def fetch_players(times=TIMES, interval=INTERVAL):
    rows = []
    for i in range(times):
        try:
            url = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1"
            n = get(url, appid=APPID).json()["response"]["player_count"]
            rows.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "players": n})
            logging.info(f"在线人数：{n}")
        except Exception as e:
            logging.error(f"第 {i + 1} 次采样失败：{e}")
        if i < times - 1:
            time.sleep(interval - 1)
    return rows


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("spider.log", encoding="utf-8")])
    try:
        os.makedirs("data", exist_ok=True)
        json.dump(fetch_detail(), open("data/detail.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        pd.DataFrame(fetch_reviews()).to_csv("data/reviews.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame(fetch_players()).to_csv("data/players.csv", index=False, encoding="utf-8-sig")
        logging.info("完成，数据已保存到 data/ 目录")
    except Exception as e:
        logging.error(f"运行失败：{e}")
