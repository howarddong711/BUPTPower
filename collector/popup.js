const $ = (id) => document.getElementById(id);
const statuses = {
  lost: "查电页已关闭，请重新关联",
  waiting: "等待下个周期",
  paused: "没有有效订阅",
  network: "连接失败，请检查站点",
  ready: "已配对",
  standby: "备用设备",
  pausedDevice: "已暂停",
  reauth: "请重新登录学校页面，再在网站恢复设备",
  room_mismatch: "房间不符，请核对并在网站恢复设备",
  limited: "已限流，到期后请在网站恢复设备",
  revoked: "授权已撤销",
  unavailable: "没有读到新结果，请检查字段",
  new: "已上传",
  duplicate: "重复读数，未新增",
  older: "早于上次读数，已忽略",
};
const send = async (m) => {
  const r = await chrome.runtime.sendMessage(m);
  if (r.error) throw Error(r.error);
  return r.result;
};
async function render() {
  const c = await chrome.storage.local.get([
    "room",
    "origin",
    "enabled",
    "fields",
    "status",
    "last",
    "next",
  ]);
  $("setup").hidden = !!c.room;
  $("settings").hidden = !c.room;
  if (!c.room) return;
  const linked = !!(await chrome.storage.session.get("tabId")).tabId;
  $("manual").hidden = !linked || !!c.fields?.official;
  $("auto").hidden = !linked || !c.fields?.official;
  $("preview").disabled = !linked;
  $("room").textContent =
    c.room.campus +
    " · " +
    c.room.building +
    " " +
    c.room.number +
    " · " +
    c.origin;
  $("health").textContent =
    (c.enabled ? "运行中" : "未启动") +
    " · " +
    (statuses[c.status] || "检查中") +
    (c.last ? " · 上次提交 " + new Date(c.last).toLocaleString() : "");
  for (const b of document.querySelectorAll("[data-field]"))
    b.classList.toggle("chosen", !!c.fields?.[b.dataset.field]);
  $("enable").hidden = !!c.enabled;
  $("stop").hidden = !c.enabled;
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  $("msg").textContent = "";
  try {
    if (b.id === "pair") {
      const u = new URL($("origin").value.trim());
      if (
        !["https:", "http:"].includes(u.protocol) ||
        (u.protocol === "http:" &&
          !["127.0.0.1", "localhost"].includes(u.hostname)) ||
        u.username ||
        u.password ||
        u.pathname !== "/" ||
        u.search ||
        u.hash
      )
        throw Error("仅支持 HTTPS 或本机站点根地址");
      const origins = [
        u.protocol + "//" + u.hostname + "/*",
        "https://app.bupt.edu.cn/*",
      ];
      if (!(await chrome.permissions.request({ origins })))
        throw Error("未授权访问站点");
      await send({
        type: "pair",
        origin: u.origin,
        code: $("code").value.trim(),
      });
      $("code").value = "";
    } else if (b.dataset.field || b.id === "attach") {
      const [tab] = await chrome.tabs.query({
        active: true,
        currentWindow: true,
      });
      if (!tab?.url?.startsWith("https://app.bupt.edu.cn/buptdf/"))
        throw Error("请在当前打开的北邮宿舍用电页面点击扩展");
      if (b.id === "attach") {
        const info = await send({ type: "attach", tab: tab.id });
        $("msg").textContent = info.official
          ? ""
          : "已关联当前页，请选取字段并预览。";
        $("enable").disabled = true;
        $("reading").textContent = "";
      } else {
        if ((await chrome.storage.session.get("tabId")).tabId !== tab.id)
          throw Error("请先关联查电页");
        chrome.runtime.sendMessage({
          type: "pick",
          key: b.dataset.field,
          tab: tab.id,
        });
        window.close();
        return;
      }
    } else if (b.id === "preview") {
      const r = await send({ type: "preview" });
      $("reading").textContent =
        r.remaining +
        " 度 · " +
        (r.observed
          ? "更新于 " +
            new Date(r.observed * 1000).toLocaleString("zh-CN", {
              timeZone: "Asia/Shanghai",
              hour12: false,
            }) +
            "（北京时间）"
          : "更新时间未知");
      $("enable").disabled = false;
    } else {
      await send({ type: b.id });
      $("enable").disabled = true;
      $("reading").textContent = "";
    }
    await render();
  } catch (err) {
    $("msg").textContent = err.message;
  }
});
render();
