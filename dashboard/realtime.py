"""任务书模块 5 的本地模拟流：按每秒 1 点回放 Steam 全站历史快照。

游标、滑动窗口均独立于其他连接，不改写快照。页面明确标注这是回放，
不代表 Steam 当前实时在线人数。
"""
import asyncio
from collections import deque

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

WINDOW_SIZE = 6
ALERT_THRESHOLD_PCT = 4
INTERVAL_SECONDS = 1


def replay_points(points, after=0):
    """after 为客户端上次已展示的序号。续播时用前 5 个历史点预热窗口。"""
    prior = points[max(0, after - WINDOW_SIZE + 1):after]
    window = deque((count for _, count in prior), maxlen=WINDOW_SIZE)
    for index in range(after, len(points)):
        captured_at, count = points[index]
        previous = window[-1] if window else None
        change = (count - previous) * 100 / previous if previous else None
        display = round(change, 2) if change is not None else None
        if change is not None and abs(change) < ALERT_THRESHOLD_PCT <= abs(display):
            display = change
        window.append(count)
        yield {
            "seq": index + 1,
            "total": len(points),
            "captured_at": captured_at,
            "online_users": count,
            "rolling_mean": round(sum(window) / len(window)),
            "change_pct": display,
            "alert_threshold_pct": ALERT_THRESHOLD_PCT,
            "alert": change is not None and abs(change) >= ALERT_THRESHOLD_PCT,
        }


def register_replay(server: FastAPI, points):
    @server.websocket("/ws/online")
    async def replay(socket: WebSocket):
        await socket.accept()
        cursor = socket.query_params.get("after", "0")
        if (not cursor.isascii() or not cursor.isdecimal()
                or len(cursor) > len(str(len(points))) or int(cursor) > len(points)):
            await socket.close(code=1008, reason="Invalid replay cursor")
            return

        try:
            for point in replay_points(points, int(cursor)):
                await socket.send_json(point)
                if point["seq"] == len(points):
                    break
                # 等下一次采样时同时监听断开，暂停/切页后立即结束协程。
                try:
                    message = await asyncio.wait_for(socket.receive(), INTERVAL_SECONDS)
                except asyncio.TimeoutError:
                    continue
                if message["type"] != "websocket.disconnect":
                    await socket.close(code=1008, reason="Read-only stream")
                return
            await socket.close()
        except (WebSocketDisconnect, OSError):
            # 客户端可能恰好在发包过程中离开页面。
            return
