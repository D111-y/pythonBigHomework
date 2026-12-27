/* 全站历史回放。只记已画出的游标，断线重连与暂停恢复不会跳过未画的点。 */
window.SteamReplay = (() => {
  const FRAME_MS = 1000;
  const MAX_BACKOFF_MS = 8000;
  const STALE_MS = 10000;

  function create({ onPoint, onState }) {
    let socket = null;
    let state = "idle";
    let cursor = 0;
    let lastDraw = -Infinity;
    let backoff = FRAME_MS;
    let retryTimer, drawTimer, staleTimer;
    let destroyed = false;
    const pending = [];

    function changeState(next) {
      if (next === state) return;
      state = next;
      onState(next);
    }

    function disconnect() {
      clearTimeout(retryTimer);
      clearTimeout(drawTimer);
      clearTimeout(staleTimer);
      drawTimer = null;
      pending.length = 0;
      const old = socket;
      socket = null;
      if (old) old.close();
    }

    function scheduleDraw() {
      if (drawTimer != null || !pending.length) return;
      // 网络阻塞恢复后也限制每秒一次绘制，保留排队中的真实观测。
      const delay = Math.max(0, FRAME_MS - (performance.now() - lastDraw));
      drawTimer = setTimeout(() => {
        drawTimer = null;
        const point = pending.shift();
        lastDraw = performance.now();
        cursor = point.seq;
        onPoint(point);
        if (cursor === point.total) {
          disconnect();
          changeState("ended");
        } else {
          scheduleDraw();
        }
      }, delay);
    }

    function retry() {
      disconnect();
      changeState("reconnecting");
      retryTimer = setTimeout(connect, backoff);
      backoff = Math.min(backoff * 2, MAX_BACKOFF_MS);
    }

    function connect() {
      const url = new URL("/ws/online", window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      url.searchParams.set("after", cursor);
      let connection;
      try {
        connection = new WebSocket(url.href);
      } catch {
        changeState("error");
        return;
      }
      socket = connection;
      staleTimer = setTimeout(retry, STALE_MS);
      connection.onmessage = (event) => {
        if (connection !== socket) return;
        let point;
        try {
          point = JSON.parse(event.data);
          if (point.seq !== cursor + pending.length + 1 ||
              !Number.isInteger(point.total) || point.seq > point.total ||
              !Number.isFinite(point.online_users) || !Number.isFinite(point.rolling_mean)) {
            throw new Error("无效的在线人数观测");
          }
        } catch {
          disconnect();
          changeState("error");
          return;
        }
        clearTimeout(staleTimer);
        if (point.seq < point.total) staleTimer = setTimeout(retry, STALE_MS);
        backoff = FRAME_MS;
        pending.push(point);
        changeState("playing");
        scheduleDraw();
      };
      connection.onclose = (event) => {
        if (connection !== socket) return;
        const last = pending[pending.length - 1];
        if (last && last.seq === last.total) return; // 最后一帧仍在节流队列中。
        if (event.code === 1000 && !last) {
          disconnect();
          changeState("ended");
        } else if (event.code === 1008) {
          disconnect();
          changeState("error");
        } else {
          retry();
        }
      };
    }

    function start() {
      if (destroyed || !["idle", "paused", "ended", "error"].includes(state)) return;
      if (state === "ended") cursor = 0;
      backoff = FRAME_MS;
      changeState("connecting");
      connect();
    }

    function pause() {
      if (!["connecting", "playing", "reconnecting"].includes(state)) return;
      disconnect();
      changeState("paused");
    }

    function reset() {
      disconnect();
      cursor = 0;
      lastDraw = -Infinity;
      changeState("idle");
    }

    function onVisibilityChange() {
      if (document.hidden) pause();
    }

    function destroy() {
      destroyed = true;
      disconnect();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pagehide", pause);
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("pagehide", pause);
    return { start, pause, reset, destroy };
  }

  return { create };
})();
