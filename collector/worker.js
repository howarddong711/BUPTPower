import { pickField, readFields } from "./read.mjs";
const school = "https://app.bupt.edu.cn";
const labels = {
  building: "楼栋名称",
  number: "房间号",
  remaining: "剩余电量（度）",
  time: "更新时间",
  query: "电量查询按钮",
};
const store = chrome.storage.local;
store.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" });
function valid(url) {
  const u = new URL(url);
  return u.origin === school && u.pathname.startsWith("/buptdf/");
}
async function request(conf, path, payload = {}) {
  const headers = { "Content-Type": "application/json" };
  if (conf.device) headers.Authorization = "Bearer " + conf.device;
  const r = await fetch(conf.origin + "/api/agent/" + path, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    signal: AbortSignal.timeout(15000),
  });
  if (r.status === 401) {
    await store.set({ enabled: false, status: "revoked" });
    await chrome.alarms.clear("read");
  }
  if (!r.ok) throw Error("服务响应 " + r.status + "，请核对配对状态或站点设置");
  return r.json();
}
async function page(id, func, args) {
  const tab = await chrome.tabs.get(id);
  if (!valid(tab.url))
    throw Error("请先打开本人已查询的北邮宿舍用电结果页面。");
  const out = await chrome.scripting.executeScript({
    target: { tabId: id },
    func,
    args,
  });
  return out[0]?.result;
}
async function read(conf, update) {
  const { tabId } = await chrome.storage.session.get("tabId");
  if (!tabId) throw Error("请重新关联查电标签页");
  return page(tabId, readFields, [
    { room: conf.room, fields: conf.fields, update },
  ]);
}
let running = false;
async function tick(first = false) {
  if (running) return;
  running = true;
  try {
    const conf = await store.get(null);
    if (!conf.enabled || !conf.device) return;
    const { tabId } = await chrome.storage.session.get("tabId");
    if (!tabId || !(await chrome.tabs.get(tabId).catch(() => null))) {
      await store.set({ enabled: false, status: "lost" });
      await chrome.alarms.clear("read");
      return;
    }
    const task = await request(conf, "claim");
    if (task.status !== "collect") {
      await store.set({ status: task.status, next: task.next || 0 });
      return;
    }
    let reading;
    try {
      // Reuse the user's just-completed query when starting a new collector.
      if (first && conf.fields.official) {
        reading = await read(conf, false);
        if (
          reading?.status === "ok" &&
          reading.observed * 1000 < Date.now() - 600000
        )
          reading = null;
      }
      if (!reading) reading = await read(conf, true);
      if (!reading) reading = { status: "unavailable" };
    } catch {
      reading = { status: "reauth" };
    }
    const live = await store.get(["device", "enabled"]);
    if (
      live.device !== conf.device ||
      (!live.enabled && reading.status !== "limited")
    )
      return;
    const result = await request(conf, "report", {
      ...reading,
      lease: task.lease,
    });
    const status = result.outcome;
    await store.set({ status, last: Date.now(), next: task.next });
    if (["reauth", "room_mismatch", "limited"].includes(status)) {
      await store.set({ enabled: false });
      await chrome.alarms.clear("read");
    }
  } catch {
    if ((await store.get("enabled")).enabled)
      await store.set({ status: "network" });
  } finally {
    running = false;
  }
}
async function stop() {
  await store.set({ enabled: false, status: "pausedDevice" });
  await chrome.alarms.clear("read");
}
async function handle(m) {
  const conf = await store.get(null);
  if (m.type === "pair") {
    if (conf.device) throw Error("请先解绑");
    const u = new URL(m.origin);
    if (
      u.origin !== m.origin ||
      !(
        u.protocol === "https:" ||
        (u.protocol === "http:" &&
          ["localhost", "127.0.0.1"].includes(u.hostname))
      )
    )
      throw Error("请检查站点地址");
    const res = await request({ origin: u.origin }, "pair", { code: m.code });
    await store.set({
      origin: u.origin,
      device: res.device,
      room: res.room,
      fields: {},
      enabled: false,
      status: "ready",
    });
  } else if (m.type === "attach") {
    const tab = await chrome.tabs.get(m.tab);
    if (!valid(tab.url)) throw Error("请在北邮「宿舍用电」页面操作");
    await stop();
    const official = new URL(tab.url).pathname === "/buptdf/wap/default/chong";
    await store.set({
      fields: official ? { official: true } : {},
      preview: null,
    });
    await chrome.storage.session.set({ tabId: m.tab });
    return { official };
  } else if (m.type === "pick" && Object.hasOwn(labels, m.key)) {
    if (conf.fields?.official) throw Error("当前页由扩展自动识别。");
    await stop();
    const { tabId } = await chrome.storage.session.get("tabId");
    if (tabId !== m.tab) throw Error("请先关联当前标签页");
    const field = await page(tabId, pickField, [labels[m.key]]);
    if (field)
      await store.set({
        fields: { ...conf.fields, [m.key]: field },
        preview: null,
      });
  } else if (m.type === "reset") {
    await stop();
    await store.set({ fields: {}, preview: null });
  } else if (m.type === "preview") {
    const result = await read(conf, false);
    if (result.status !== "ok")
      throw Error(
        result.status === "room_mismatch"
          ? "校区、楼栋、楼层或房号不符，请核对本人宿舍。"
          : result.status === "limited"
            ? "学校页面提示查询受限，请按提示等待。"
            : result.status === "reauth"
              ? "请在学校页面重新登录。"
              : "请先完成查询，确认页面显示剩余电量和更新时间。",
      );
    return result;
  } else if (m.type === "enable") {
    if (!conf.fields.official && !conf.fields.time && !conf.fields.query)
      throw Error("至少选取明确的更新时间或查询按钮，防止旧读数反复上报。");
    if ((await read(conf, false)).status !== "ok")
      throw Error("请先正确选择楼栋、房间与电量");
    await store.set({ enabled: true, status: "waiting" });
    await chrome.alarms.create("read", { periodInMinutes: 5 });
    await tick(true);
  } else if (m.type === "stop") await stop();
  else if (m.type === "disconnect") {
    await stop();
    try {
      await request(conf, "disconnect");
    } catch {
      if ((await store.get("status")).status !== "revoked")
        throw Error("服务不可达，请在网站撤销设备后重试");
    }
    await store.clear();
    await chrome.storage.session.clear();
  }
  return {};
}
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "read") void tick();
});
chrome.runtime.onMessage.addListener((m, s, reply) => {
  if (
    s.id !== chrome.runtime.id ||
    s.url !== chrome.runtime.getURL("popup.html")
  )
    return false;
  handle(m)
    .then((result) => reply({ result }))
    .catch((err) => reply({ error: err.message }));
  return true;
});
chrome.runtime.onStartup.addListener(async () => {
  if ((await store.get("enabled")).enabled) {
    await stop();
    await store.set({ status: "lost" });
  }
});
