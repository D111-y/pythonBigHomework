"""从原始 Steam 统计页和已留存的同源快照回补三个月，缺口不插值。"""
import calendar
import csv
from datetime import datetime, timedelta
from pathlib import Path

if __package__:
    from .realtime import BEIJING, OUT, fetch_global_online
else:
    from realtime import BEIJING, OUT, fetch_global_online

ARCHIVE = Path(OUT).parents[1] / "data" / "history"


def stamp(t):
    return datetime.fromtimestamp(t, BEIJING).strftime("%Y-%m-%d %H:%M")


def main():
    now = datetime.now(BEIJING)
    end = int(now.timestamp()) // 1800 * 1800
    year, month = divmod(now.year * 12 + now.month - 4, 12)
    start = int(datetime.fromtimestamp(end, BEIJING).replace(
        year=year, month=month + 1, day=min(now.day, calendar.monthrange(year, month + 1)[1])
    ).timestamp())
    _, series = fetch_global_online()
    if not series:
        raise RuntimeError("未取得 Steam 快照，保留历史文件")
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    raw = ARCHIVE / f"steam_{end}.csv"
    if not raw.exists():
        with raw.open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["stat_ts", "stat_time", "online_users"])
            writer.writerows((t, stamp(t), n) for t, n in series)
    data = {}
    original = Path(OUT) / "global_online_history.csv"
    for path in [original, *sorted(ARCHIVE.glob("steam_*.csv"))]:
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as src:
            for row in csv.DictReader(src):
                t, n = int(row["stat_ts"]), int(row["online_users"])
                if t % 1800 or n < 0 or stamp(t) != row["stat_time"]:
                    raise ValueError(f"快照格式错误 {path.name} {t}")
                if start <= t <= end:
                    if t in data and data[t][0] != n:
                        raise ValueError(f"同一时刻存在冲突 {stamp(t)}")
                    data[t] = n, path.name
    gaps = []
    missing = None
    for t in range(start, end + 1801, 1800):
        if t <= end and t not in data:
            if missing is None:
                missing = t
        elif missing is not None:
            gaps.append(f"- {stamp(missing)} 至 {stamp(t-1800)}，缺 {(t-missing)//1800} 点")
            missing = None
    with (ARCHIVE / "observations.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["stat_ts", "stat_time", "online_users", "source"])
        writer.writerows((t, stamp(t), *data[t]) for t in sorted(data))
    report = [
        "# Steam 全站在线历史回补", "",
        f"北京时间 {stamp(start)} 至 {stamp(end)}，含两端。每 30 分钟一个点，应有 {(end-start)//1800+1} 点，实际 {len(data)} 点。",
        f"本次访问 https://store.steampowered.com/stats/ 返回 {len(series)} 点，范围 {stamp(series[0][0])} 至 {stamp(series[-1][0])}。",
        "合并仓库原始全站快照与本目录 steam_*.csv，按 Unix 秒去重。observations.csv 只含真实观测，断档处不能计算相邻变化或连续滚动均值。原始两轮单款数据和演示回放保持独立。",
        "", "## 缺失区间", "", *(gaps or ["无"])]
    print("\n".join(report))
    (ARCHIVE / "README.md").write_text("\n".join(report)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
