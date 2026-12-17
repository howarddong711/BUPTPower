// Each exported function is serializable for execution in an isolated page world.
export function pickField(label) {
  return new Promise((resolve) => {
    const hint = document.createElement("div");
    hint.style.cssText =
      "position:fixed;z-index:2147483647;left:12px;top:10px;background:#164acc;color:white;border-radius:12px;padding:12px 18px;font:14px system-ui;pointer-events:none;box-shadow:0 4px 22px #12214333";
    hint.textContent = "BUPTPower · 单击选择「" + label + "」，按 Esc 取消";
    document.body.appendChild(hint);
    let last, previous;
    function restore() {
      if (last) last.style.outline = previous;
    }
    function move(e) {
      restore();
      last = e.target;
      previous = last.style.outline;
      last.style.outline = "2px solid #3473ff";
    }
    function end(value) {
      restore();
      hint.remove();
      window.removeEventListener("click", choose, true);
      window.removeEventListener("keydown", key, true);
      window.removeEventListener("mouseover", move, true);
      clearTimeout(timer);
      resolve(value);
    }
    function key(e) {
      if (e.key === "Escape") end(null);
    }
    function choose(e) {
      e.preventDefault();
      e.stopImmediatePropagation();
      let el = e.target;
      if (el.closest("input,textarea,[contenteditable=true]")) return end(null);
      if (label === "电量查询按钮")
        el = el.closest("button,[role=button],a") || el;
      if (
        !(el instanceof HTMLElement) ||
        el === document.body ||
        el === document.documentElement
      )
        return end(null);
      const parts = [];
      while (el && el !== document.body) {
        if (
          el.id &&
          document.querySelectorAll("#" + CSS.escape(el.id)).length === 1
        ) {
          parts.unshift("#" + CSS.escape(el.id));
          break;
        }
        const siblings = [...el.parentElement.children].filter(
          (s) => s.localName === el.localName,
        );
        parts.unshift(
          el.localName + ":nth-of-type(" + (siblings.indexOf(el) + 1) + ")",
        );
        el = el.parentElement;
      }
      end(parts.join(" > "));
    }
    const timer = setTimeout(() => end(null), 60000);
    window.addEventListener("mouseover", move, true);
    window.addEventListener("keydown", key, true);
    window.addEventListener("click", choose, true);
  });
}

export async function readFields(config) {
  const { fields, room, update = false } = config;
  const official = !!fields.official;
  const onForm =
    location.origin === "https://app.bupt.edu.cn" &&
    location.pathname === "/buptdf/wap/default/chong";
  if (official !== onForm) return { status: "unavailable" };
  const normalize = (s) => s.normalize("NFKC").replace(/\s/g, "");
  const visible = (el) =>
    el &&
    el.getClientRects().length &&
    getComputedStyle(el).visibility === "visible";
  // Find each value by its visible sibling label. Never fall back to list order.
  const labels = {
    campus: "校区",
    building: "公寓",
    floor: "楼层",
    number: "宿舍",
    remaining: "剩余电量",
    time: "更新时间",
  };
  function officialField(key) {
    if (key === "query") {
      const buttons = [...document.querySelectorAll("a.search_btn")].filter(
        visible,
      );
      const button = buttons.length === 1 ? buttons[0] : null;
      return button &&
        normalize(button.innerText) === "查询" &&
        (button.getAttribute("href") ?? "").trim() === "javascript:void(0)"
        ? button
        : null;
    }
    const result = key === "remaining" || key === "time";
    const rows = [
      ...document.querySelectorAll(
        result ? ".info li" : ".search_top .search_list",
      ),
    ]
      .filter(visible)
      .filter((row) => {
        const label = row.querySelector(":scope > span");
        return (
          visible(label) &&
          normalize(label.innerText).replace(/:$/, "") === labels[key]
        );
      });
    if (rows.length !== 1) return null;
    const values = [
      ...rows[0].querySelectorAll(
        result ? ":scope > span" : ":scope > .search_select.col",
      ),
    ].filter(visible);
    return values.length === (result ? 2 : 1) ? values.at(-1) : null;
  }
  const get = (key) => {
    if (official) return officialField(key);
    if (!fields[key]) return null;
    const all = document.querySelectorAll(fields[key]);
    const el = all.length === 1 ? all[0] : null;
    if (
      !el ||
      el.closest("input,textarea,[contenteditable=true]") ||
      !el.getClientRects().length ||
      getComputedStyle(el).visibility === "hidden"
    )
      return null;
    return el;
  };
  const text = (key) => {
    const el = get(key);
    return (el?.selectedOptions?.[0]?.text ?? el?.innerText ?? "")
      .normalize("NFKC")
      .trim();
  };
  function interruption() {
    const words = document.body.innerText.slice(0, 2000);
    if (
      /操作频繁|查询频繁|过于频繁|次数.{0,8}(用完|上限|不足|超限)|访问受限|稍后再试/.test(
        words,
      )
    )
      return "limited";
    if (
      /请先登录|重新登录|登录已过期|统一身份认证|登录失效/.test(words) ||
      document.querySelector("input[type=password]")
    )
      return "reauth";
    return null;
  }
  function check() {
    const problem = interruption();
    if (problem) return problem;
    const b = normalize(text("building")),
      n = normalize(text("number"));
    if (!b || !n) return "unavailable";
    const building = normalize(room.building);
    if (official) {
      const campus = normalize(text("campus"));
      const floor = normalize(text("floor"));
      if (!campus || !floor || /点击选择/.test(b + n + floor))
        return "unavailable";
      if (campus !== room.campus || b !== building) return "room_mismatch";
      const expected = normalize(room.number);
      if (campus === "西土城" && b === "学五楼") {
        const digits = expected.replace(/^5-/, "");
        if (
          !/^\d{3,4}$/.test(digits) ||
          n !== "5-" + digits ||
          floor !== Number(digits.slice(0, -2)) + "楼"
        )
          return "room_mismatch";
      } else if (n !== expected) return "room_mismatch";
      return null;
    }
    const localBuilding = b
      .replace(/^(西土城|沙河)(校区)?[·：: -]?/, "")
      .replace(/^(宿舍楼|楼栋|公寓名称)[:：]?/, "");
    if (
      b.length > 80 ||
      n.length > 80 ||
      !(
        localBuilding === building ||
        b === building ||
        localBuilding === building + "-" + normalize(room.number)
      )
    )
      return "room_mismatch";
    const expected = normalize(room.number);
    const number = n
      .replace(building, "")
      .replace(/^(房间号|房间|宿舍号|宿舍)[:：]?/, "")
      .replace(/^-/, "")
      .replace(/室$/, "");
    if (number !== expected) return "room_mismatch";
    if (
      (b.includes("沙河") && room.campus !== "沙河") ||
      (b.includes("西土城") && room.campus !== "西土城")
    )
      return "room_mismatch";
    return null;
  }
  let status = check();
  if (status) return { status };
  if (official || fields.query) {
    const button = get("query");
    if (
      !button ||
      button.matches(":disabled") ||
      !["查询", "查询电量", "电量查询", "刷新电量"].includes(
        normalize(text("query")),
      )
    )
      return { status: "unavailable" };
    if (update && official) {
      // One click only. A transient limit banner takes precedence over a cached result.
      const before = text("time");
      if (
        !before ||
        !get("remaining") ||
        /正在加载/.test(document.body.innerText)
      )
        return { status: "unavailable" };
      let failure,
        previous,
        stable = false;
      const watcher = new MutationObserver(() => {
        const issue = check();
        if (
          issue === "limited" ||
          issue === "reauth" ||
          issue === "room_mismatch"
        )
          failure = failure === "limited" ? failure : issue;
      });
      watcher.observe(document.body, {
        childList: true,
        subtree: true,
        characterData: true,
      });
      try {
        button.click();
        for (let i = 0; i < 30; i++) {
          await new Promise((resolve) => setTimeout(resolve, 400));
          const problem = failure || check();
          if (problem) return { status: problem };
          const time = text("time"),
            amount = text("remaining");
          if (
            !time ||
            !amount ||
            time === before ||
            /正在加载/.test(document.body.innerText)
          ) {
            previous = null;
            continue;
          }
          const sample = time + "|" + amount;
          if (sample === previous) {
            stable = true;
            break;
          }
          previous = sample;
        }
        if (!stable) return { status: "unavailable" };
      } finally {
        watcher.disconnect();
      }
    } else if (update) {
      let changed = false;
      const watcher = new MutationObserver(() => {
        changed = true;
      });
      for (const key of ["remaining", "time"]) {
        const el = get(key);
        if (el)
          watcher.observe(el.parentElement || el, {
            childList: true,
            subtree: true,
            characterData: true,
          });
      }
      try {
        button.click();
        await new Promise((r) => setTimeout(r, 1400));
        for (let i = 0; i < 20 && !changed; i++)
          await new Promise((r) => setTimeout(r, 500));
      } finally {
        watcher.disconnect();
      }
      status = check();
      if (status) return { status };
      if (!changed && !fields.time) return { status: "unavailable" };
    }
  }
  const raw = normalize(text("remaining"));
  if (official && !/^\d+(?:\.\d+)?度$/.test(raw))
    return { status: "unavailable" };
  const match = raw.match(
    /^(?:(?:剩余电量|剩余度数|剩余|可用电量|电量余额|当前电量)[:：]?)?([0-9]{1,6}(?:\.[0-9]{1,5})?)(?:度|kwh|千瓦时)?$/i,
  );
  if (!match || Number(match[1]) > 100000) return { status: "unavailable" };
  let observed = null;
  if (official || fields.time) {
    const time = text("time").match(
      /(20\d\d)[年\/.-](\d{1,2})[月\/.-](\d{1,2})日?[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?/,
    );
    if (!time) return { status: "unavailable" };
    const [year, month, day, hour, minute, second = 0] = time
      .slice(1)
      .map((n) => Number(n || 0));
    const d = new Date(Date.UTC(year, month - 1, day, hour, minute, second));
    if (
      d.getUTCFullYear() !== year ||
      d.getUTCMonth() + 1 !== month ||
      d.getUTCDate() !== day ||
      hour > 23 ||
      minute > 59 ||
      second > 59
    )
      return { status: "unavailable" };
    observed = d.getTime() / 1000 - 28800;
    if (observed > Date.now() / 1000) return { status: "unavailable" };
  }
  return { status: "ok", remaining: Number(match[1]), observed };
}
