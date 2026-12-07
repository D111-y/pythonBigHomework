/* 接口访问封装：统一错误处理、请求取消 */
const API = (() => {
  function buildQuery(params) {
    const search = new URLSearchParams();
    Object.keys(params || {}).forEach((key) => {
      const value = params[key];
      if (value === null || value === undefined || value === "") return;
      search.set(key, value);
    });
    const text = search.toString();
    return text ? "?" + text : "";
  }

  async function get(path, params, signal) {
    const response = await fetch(path + buildQuery(params), {
      headers: { Accept: "application/json" },
      signal,
    });
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      throw new Error("接口返回非 JSON（HTTP " + response.status + "）");
    }
    if (!response.ok || !body || body.code !== 0) {
      const message = body && body.message ? body.message : "HTTP " + response.status;
      throw new Error(message);
    }
    return body;
  }

  return { get };
})();
