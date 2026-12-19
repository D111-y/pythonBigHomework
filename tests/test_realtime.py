"""在临时的本机端口上验证实际 WebSocket 握手和续播，无需外网。"""
import asyncio
import json
import socket
import unittest
import urllib.request

import uvicorn
from websockets.asyncio.client import connect

from dashboard.realtime import replay_points
from dashboard.serve import create_server
from dashboard.services.data_store import get_store


class WindowTests(unittest.TestCase):
    def test_window_alert_and_resume(self):
        points = list(enumerate([100, 104, 100, 100, 100, 100, 160, 0, 100]))
        events = list(replay_points(points))
        self.assertIsNone(events[0]["change_pct"])
        self.assertEqual(events[1]["rolling_mean"], 102)
        self.assertEqual(events[1]["change_pct"], 4)
        self.assertTrue(events[1]["alert"])
        self.assertFalse(events[2]["alert"])
        self.assertEqual(events[6]["rolling_mean"], 111)
        self.assertTrue(events[7]["alert"])
        self.assertIsNone(events[8]["change_pct"])
        for cursor in range(len(points) + 1):
            self.assertEqual(list(replay_points(points, cursor)), events[cursor:])


class ServerTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        # Windows 的 asyncio 用本机 TCP 建自唤醒管道。禁用回环的环境会卡在
        # 创建事件循环之前，仅在明确缺少该权限时跳过真实握手测试。
        with socket.socket() as listener, socket.socket() as client:
            try:
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                client.settimeout(1)
                client.connect(listener.getsockname())
            except PermissionError as exc:
                raise unittest.SkipTest(f"本机回环访问受限: {exc}") from exc
        cls.app = create_server()

    async def asyncSetUp(self):
        # 让系统分配可用端口，避免与演示服务冲突。
        sock = socket.socket()
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        self.address = f"127.0.0.1:{sock.getsockname()[1]}"
        self.url = f"ws://{self.address}/ws/online"
        server = uvicorn.Server(uvicorn.Config(
            self.app, ws="websockets-sansio", log_level="error",
        ))
        task = asyncio.create_task(server.serve(sockets=[sock]))

        async def stop():
            server.should_exit = True
            await asyncio.wait_for(task, 5)

        self.addAsyncCleanup(stop)
        for _ in range(100):
            if server.started:
                return
            if task.done():
                task.result()
            await asyncio.sleep(0.02)
        self.fail("本地回放服务未能启动")

    async def test_shared_port_and_replay(self):
        def health():
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"http://{self.address}/api/v1/health", timeout=3) as response:
                return json.load(response)["data"]["status"]

        history = get_store().global_history
        points = list(zip(history.stat_time.tolist(), history.online_users.tolist()))
        expected = list(replay_points(points))
        async with connect(self.url, proxy=None) as ws:
            self.assertEqual(json.loads(await asyncio.wait_for(ws.recv(), 3)), expected[0])
            self.assertEqual(await asyncio.to_thread(health), "ok")
            self.assertEqual(json.loads(await asyncio.wait_for(ws.recv(), 3)), expected[1])
        for cursor in [2, len(expected) - 1]:
            async with connect(f"{self.url}?after={cursor}", proxy=None) as ws:
                self.assertEqual(json.loads(await asyncio.wait_for(ws.recv(), 3)), expected[cursor])
                if cursor == len(expected) - 1:
                    await asyncio.wait_for(ws.wait_closed(), 3)
                    self.assertEqual(ws.close_code, 1000)
        async with connect(f"{self.url}?after=-1", proxy=None) as ws:
            await asyncio.wait_for(ws.wait_closed(), 3)
            self.assertEqual(ws.close_code, 1008)
