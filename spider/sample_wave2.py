"""第二轮单游在线人数。只读 wave1 的原始名单，重跑只补临时失败或未采的游戏。"""
import argparse
import csv
import json
import hashlib
from statistics import median
import random
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

if __package__:
    from .players import API, UA
else:
    from players import API, UA


DATA = Path(__file__).resolve().parents[1] / "data"
WAVE2 = DATA / "wave2"
JOURNAL = WAVE2 / "采集记录.jsonl"
ONLINE = WAVE2 / "在线人数_wave2.csv"
FAILURES = WAVE2 / "未采到.csv"
FIELDS = ["品类", "采集时间", "采集时间戳(Unix)", "游戏ID", "游戏名称", "在线人数", "批次"]
FAILURE_FIELDS = ["游戏ID", "游戏名称", "HTTP", "原因"]
BEIJING = timezone(timedelta(hours=8))


def timestamp_text(ts):
    return datetime.fromtimestamp(ts, BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def write_csv(path, columns, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    tmp.replace(path)


def validate_response(row):
    value = row["response"].get("player_count")
    if row["status"] != 200 or row["response"].get("result") != 1 or type(value) is not int or value < 0:
        raise ValueError("响应缺少有效在线人数")
    if not row["date"] or abs(row["received_ts"] - parsedate_to_datetime(row["date"]).timestamp()) > 900:
        raise ValueError("HTTP Date 缺失或与接收时间相差超过 15 分钟")


def capture(session, appid):
    """保存原始接口数据与接收时间。响应时间偏差超过 15 分钟则拒绝计入。"""
    row = {"appid": appid}
    try:
        res = session.get(API % appid, timeout=(6, 10))
        row.update(status=res.status_code, date=res.headers.get("Date"),
                   cache=res.headers.get("Cache-Control"))
        res.raise_for_status()
        row["response"] = res.json()["response"]
        row["received_ts"] = int(time.time())
        validate_response(row)
    except requests.RequestException as exc:
        row["error"] = type(exc).__name__
    except (AttributeError, ValueError, TypeError, KeyError) as exc:
        row["error"] = str(exc)
    row.setdefault("received_ts", int(time.time()))
    return row


def verify_pairs(games, rows, online):
    # 固定交付批次的 ID、秒级时间戳和人数。与行序、BOM 和换行风格无关。
    expected = set(games) - {"2769570"}
    first = {row["游戏ID"]: row for row in rows}
    second = {row[3]: row for row in online}
    if len(first) != len(rows) or len(second) != len(online) or set(first) != expected or set(second) != expected:
        raise ValueError("两轮 ID 缺失、重复或多出名单外游戏")
    triples = [[], []]
    deltas = []
    excluded = {"1289670", "1879270", "3634710", "4679490", "4966990"}
    for key in expected:
        row = first[key]
        ts, count = int(row["采集时间戳(Unix)"]), int(row["在线人数"])
        if row["批次"] != "wave1" or row["采集时间"] != timestamp_text(ts) or count < 0:
            raise ValueError("第一轮时间、批次或人数异常")
        other = second[key]
        if other[2] <= ts:
            raise ValueError("两轮时间顺序异常")
        triples[0].append((key, str(ts), str(count)))
        triples[1].append((key, str(other[2]), str(other[5])))
        if key not in excluded:
            deltas.append(other[5] - count)
    if (len(deltas), sum(d > 0 for d in deltas), sum(d < 0 for d in deltas),
            deltas.count(0), median(deltas)) != (240, 186, 53, 1, 245.5):
        raise ValueError("正式样本配对统计与交付基线不符")
    baseline = [
        "7937fc5917b81dc10000d8a0c40a7224858ae5f1763a9d8db13d49e51fc4bcdc",
        "c68758768c680faa158ea07d61591342cee06ebe2af111adbc9d9485ca7a4780",
    ]
    for values, digest in zip(triples, baseline):
        if hashlib.sha256(repr(sorted(values)).encode()).hexdigest() != digest:
            raise ValueError("观测值与已核实的交付快照不符")
    print(f"核验通过，两轮按游戏 ID 配对 {len(first)} 款，正式样本 {len(deltas)} 款")


def export(games, attempts, verify=False):
    online, failures = [], []
    for appid, game in games.items():
        row = attempts.get(appid)
        if not row or "error" in row:
            failures.append([appid, game["游戏名称"], row.get("status") if row else "",
                             row["error"] if row else "未尝试"])
            continue
        validate_response(row)
        ts = row["received_ts"]
        online.append([game["品类"], timestamp_text(ts), ts, appid, game["游戏名称"],
                       row["response"]["player_count"], "wave2"])
    if verify:
        if not online or set(games) != set(attempts):
            raise ValueError("未完成整轮采集或存在未知 ID")
        for path, fields, rows in [(ONLINE, FIELDS, online), (FAILURES, FAILURE_FIELDS, failures)]:
            expected = [fields] + [["" if v is None else str(v) for v in r] for r in rows]
            with path.open(encoding="utf-8-sig", newline="") as f:
                if list(csv.reader(f)) != expected:
                    raise ValueError(f"{path.name} 与采集记录不符")
        with (DATA / "wave1" / "在线人数_wave1.csv").open(encoding="utf-8-sig", newline="") as f:
            verify_pairs(games, list(csv.DictReader(f)), online)
    else:
        if online:
            write_csv(ONLINE, FIELDS, online)
        write_csv(FAILURES, FAILURE_FIELDS, failures)
    print(f"成功 {len(online)}，未采到 {len(failures)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="离线对照原始响应和两轮样本，不写文件")
    args = parser.parse_args()
    with (DATA / "wave1" / "游戏清单_246款.csv").open(encoding="utf-8-sig", newline="") as f:
        source = list(csv.DictReader(f))
    games = {row["游戏ID"]: row for row in source}
    if len(games) != len(source) or len(games) != 246 or not all(i.isdecimal() for i in games):
        raise ValueError("wave1 名单与预期不符")
    attempts = {}
    if JOURNAL.exists():
        for line in JOURNAL.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            appid = row["appid"]
            if appid not in games or (appid in attempts and "error" not in attempts[appid]):
                raise ValueError(f"未知游戏或重复成功采集 {appid}")
            attempts[appid] = row
    if args.verify:
        return export(games, attempts, verify=True)
    if ONLINE.exists() and not attempts:
        raise ValueError("存在采样数据但缺少采集记录，停止以保护数据")
    missing = [i for i in games if i not in attempts
               or ("error" in attempts[i] and attempts[i].get("status") != 404)]
    if not missing:
        if ONLINE.exists() and FAILURES.exists():
            return export(games, attempts, verify=True)
        return export(games, attempts)
    successes = [r["received_ts"] for r in attempts.values() if "error" not in r]
    if successes and time.time() - min(successes) > 3600:
        raise ValueError("本批已超过一小时，请另起批次采集")

    WAVE2.mkdir(exist_ok=True)
    failed_in_a_row = 0
    with requests.Session() as session, JOURNAL.open("a", encoding="utf-8") as log:
        session.headers.update({"User-Agent": UA, "Accept": "application/json"})
        try:
            for i, appid in enumerate(missing, 1):
                for retry in range(3):
                    row = capture(session, appid)
                    attempts[appid] = row
                    log.write(json.dumps(row, ensure_ascii=False) + "\n")
                    log.flush()
                    if "error" not in row or row.get("status") == 404:
                        break
                    print(f"{appid} 失败 {row.get('status')} {row['error']}", flush=True)
                    if retry < 2:
                        time.sleep((60 if row.get("status") == 429 else 3) * 2 ** retry)
                if "error" in row:
                    failed_in_a_row += 1
                    if failed_in_a_row >= 3 or row.get("status") == 429:
                        print("连续失败或限速，停止并保留进度")
                        break
                else:
                    failed_in_a_row = 0
                if i == 1 or i % 20 == 0:
                    print(f"{i}/{len(missing)} {timestamp_text(row['received_ts'])}", flush=True)
                time.sleep(random.uniform(0.65, 0.95))
        finally:
            export(games, attempts)


if __name__ == "__main__":
    main()
