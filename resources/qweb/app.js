"use strict";
(() => {
  const root = document.documentElement;
  const base = root.dataset.base, bookmarkKey = "qiqi:warning:" + root.dataset.profile;
  const $ = id => document.getElementById(id);
  const elem = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function button(label, fn) {
    const b = elem("button", label);
    b.type = "button";
    b.addEventListener("click", fn);
    return b;
  }
  function mirrorTheme() {
    try {
      if (parent !== window) {
        const host = parent.document.documentElement;
        const sync = () => {
          const css = parent.getComputedStyle(host);
          for (const key of ["app-bg","surface","surface-soft","ink","muted","brand","line","app-font"]) {
            const value = css.getPropertyValue("--" + key).trim();
            if (value) root.style.setProperty("--" + key, value);
            else root.style.removeProperty("--" + key);
          }
          root.style.colorScheme = css.colorScheme;
        };
        sync();
        new MutationObserver(sync).observe(host, {attributes:true});
      } else {
        const themes = {night:["#111b21","#1a2931","#23353e","#edf4f7","#acc0c9","#69d5ca","#3a5158"],
          aqua:["#071d20","#102b2e","#19383c","#ecf9f5","#b2c7c5","#65d7c6","#385557"],
          light:["#edf2f4","#ffffff","#e6edf0","#202a31","#50646f","#3269a8","#c6d1d8"],
          sakura:["#f3e9ef","#fffafc","#faeef4","#332b35","#756875","#b63968","#ddc8d2"]};
        const sync = () => {
          let t = {};
          try { t = JSON.parse(localStorage.getItem("qi-web:theme:v2")) || {}; } catch {}
          const palette = themes[t.preset];
          ["app-bg","surface","surface-soft","ink","muted","brand","line"].forEach((key,i) => {
            if (palette) root.style.setProperty("--"+key, palette[i]);
            else root.style.removeProperty("--"+key);
          });
          if (/^#[0-9a-f]{6}$/i.test(t.accent)) root.style.setProperty("--brand", t.accent);
          root.style.colorScheme = palette ? (["night","aqua"].includes(t.preset) ? "dark" : "light") : "";
        };
        sync();
        window.addEventListener("storage", e => { if (e.key === "qi-web:theme:v2") sync(); });
      }
    } catch {}
  }
  mirrorTheme();
  window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });

  async function api(path, options = {}) {
    const r = await fetch(base + "/api/" + path, {credentials:"same-origin", cache:"no-store", ...options});
    if (!r.ok) {
      let d;
      try { d = (await r.json()).detail; } catch {}
      const error = new Error(typeof d === "string" ? d : r.status === 401 || r.status === 403 ?
        "请使用有权限且已绑定 QQ 的七七账号登录。" : "请求失败（" + r.status + "）");
      error.status = r.status;
      throw error;
    }
    return r.json();
  }
  const message = text => { $("notice").textContent = text; };
  const dateText = raw => {
    if (!raw) return "";
    const d = new Date(raw);
    return Number.isNaN(d.valueOf()) ? String(raw) : d.toLocaleString("zh-CN", {hour12:false});
  };
  let catalog = [], pendingCatalog, saved = [], pinned = null, current = null, selectionPending = null;
  try {
    const stored = JSON.parse(localStorage.getItem(bookmarkKey));
    if (Array.isArray(stored)) saved = stored.slice(0,30).filter(x => x && typeof x.key === "string" && typeof x.params === "object" && x.params && !Array.isArray(x.params));
  } catch {}
  let tab = "", routeVersion = 0;
  let liveVersion = 0;
  async function live() {
    const v = ++liveVersion;
    $("refresh-live").disabled = true;
    api("eew").then(bulletin => {
      if (v === liveVersion) $("bulletin").textContent = bulletin.text;
    }).catch(() => { if (v === liveVersion) $("bulletin").textContent = "预警状态摘要暂时无法刷新。"; });
    try {
      const data = await api("live");
      if (v !== liveVersion) return;
      const labels = {active:"生效中", inactive:"已过有效期", no_data:"暂无数据", unavailable:"来源未启用"};
      const institutions = [...data.institutions].sort((a,b) => Number(b.status === "active") - Number(a.status === "active"));
      const active = institutions.filter(row => row.status === "active");
      $("watch").classList.toggle("has-alert", active.length > 0);
      $("watch-head").textContent = active.length ? active.length + " 家机构有生效预警"
        : institutions.some(row => row.status === "inactive") ? "已监测机构暂无生效预警" : "暂无可用预警数据";
      const first = active[0];
      $("watch-event").hidden = !first;
      $("watch-event").textContent = first ? [first.place,
        first.magnitude != null && first.magnitude !== "" ? "M" + first.magnitude : "", first.display_name].filter(Boolean).join(" · ") : "";
      const nodes = institutions.map(row => {
        const card = elem("article", null, "feed" + (row.status === "active" ? " active" : ""));
        card.append(elem("span", labels[row.status] || "状态未知", "status"), elem("strong",row.display_name));
        if (row.status === "active") {
          card.append(elem("p", [row.place, row.magnitude != null && row.magnitude !== "" ? "M" + row.magnitude : ""].filter(Boolean).join(" · ")));
          if (row.issued_at) card.append(elem("small","发布 " + dateText(row.issued_at)));
          if (row.expires_at) card.append(elem("small","有效至 " + dateText(row.expires_at)));
        }
        return card;
      });
      $("feeds").replaceChildren(...(nodes.length ? nodes : [elem("p","暂无机构状态","empty")]));
      $("live-time").textContent = "更新于 " + dateText(data.time) + " · 每分钟刷新";
    } catch (e) {
      if (v === liveVersion) {
        $("watch-head").textContent = "实时状态暂不可用";
        $("watch").classList.remove("has-alert");
        $("watch-event").hidden = true;
        $("live-time").textContent = e.message;
        $("feeds").replaceChildren(elem("p","实时状态不可用","empty"));
      }
    } finally { if (v === liveVersion) $("refresh-live").disabled = false; }
  }
  $("refresh-live").onclick = live;
  setInterval(() => { if (tab === "live" && !document.hidden) live(); }, 60000);
  async function loadCatalog() {
    if (!catalog.length) {
      pendingCatalog ||= api("catalog").then(d => { catalog = d.items; }).finally(() => { pendingCatalog = null; });
      await pendingCatalog;
    }
  }
  const find = key => catalog.find(a => a.key === key);
  function filterQueries() {
    const q = $("find-query").value.trim().toLocaleLowerCase();
    const results = $("find-results");
    if (!q) { results.replaceChildren(); return; }
    const matches = catalog.filter(item => (item.group + item.title + item.key).toLocaleLowerCase().includes(q));
    results.replaceChildren(...matches.map(item => {
      const link = elem("a", item.title);
      link.href = "#query/" + item.key;
      link.onclick = event => {
        if ($("action").value === item.key) {
          event.preventDefault();
          history.replaceState(null, "", link.hash);
          ($("arguments").querySelector("input, select, textarea") || $("run")).focus();
        }
        $("find-query").value = "";
        results.replaceChildren();
      };
      return link;
    }));
    if (!matches.length) results.append(elem("p","没有找到匹配的查询","muted"));
  }
  $("find-query").oninput = filterQueries;
  const caption = (a,p) => [a?.title || "", ...Object.entries(p).filter(([k,v]) => k !== "quoted" && v).map(([,v]) => v)].filter(Boolean).join(" · ");
  function renderSaved() {
    for (const target of ["home-saves", "query-saves"]) {
      $(target).replaceChildren();
      if (!saved.length) $(target).append(elem("p","在查询台收藏常用条件，即可从这里直接查询。","muted"));
      saved.forEach((s,i) => {
        const a = find(s.key);
        if (!a) return;
        const item = elem("div",null,"saved");
        item.append(button(caption(a,s.params), () => {
          selectionPending = s;
          const dest = "#query/" + s.key;
          if (location.hash === dest) route(); else location.hash = dest;
        }));
        const remove = button("×", () => { saved.splice(i,1); persist(); });
        remove.setAttribute("aria-label","移除收藏 " + a.title);
        item.append(remove); $(target).append(item);
      });
    }
  }
  function persist() {
    try { localStorage.setItem(bookmarkKey, JSON.stringify(saved)); }
    catch { message("浏览器限制了本地存储，收藏仅在当前页面有效。"); }
    renderSaved();
  }
  function controls(a, params = {}) {
    const groups = [...new Set(catalog.map(x => x.group))];
    $("group").replaceChildren(...groups.map(x => new Option(x,x)));
    $("group").value = a.group;
    $("action").replaceChildren(...catalog.filter(x => x.group === a.group).map(x => new Option(x.title,x.key)));
    $("action").value = a.key;
    const fields = a.fields.map(f => {
      const label = elem("label",f.label);
      const inp = elem(f.choices ? "select" : f.kind === "textarea" ? "textarea" : "input");
      inp.name = f.key; inp.required = !f.optional;
      if (f.choices) {
        if (f.optional) inp.add(new Option("不限",""));
        const labels = {cenc:"中国地震台网", jma:"日本气象厅", text:"文字", card:"图卡", "24h":"24 小时", "6h":"6 小时"};
        for (const val of f.choices) inp.add(new Option(labels[val] || val,val));
      } else {
        if (f.kind !== "textarea") inp.type = f.kind === "integer" ? "number" : f.kind;
        inp.placeholder = f.hint || ""; inp.maxLength = f.kind === "textarea" ? 4000 : 64;
        if (f.bounds) { [inp.min,inp.max] = f.bounds; inp.step = f.kind === "integer" ? "1" : "any"; }
      }
      if (params[f.key] != null || f.default != null) inp.value = params[f.key] ?? f.default;
      label.append(inp);
      return label;
    });
    $("arguments").replaceChildren(...fields);
    if (a.key === "rain") {
      const form = $("query-form"), product = form.elements.product_keyword, hours = form.elements.hour_keyword;
      const update = () => {
        const allowed = product.value === "6h" ? ["最新","6","12","18","24"] : ["最新","24","48","72","96","120","144","168"];
        const old = hours.value;
        hours.replaceChildren(...allowed.map(h => new Option(h,h)));
        if (allowed.includes(old)) hours.value = old;
      };
      product.onchange = update; update();
    }
  }
  $("group").onchange = () => { location.hash = "query/" + catalog.find(x => x.group === $("group").value).key; };
  $("action").onchange = () => { location.hash = "query/" + $("action").value; };
  const queryParams = () => Object.fromEntries([...new FormData($("query-form"))].filter(([,v]) => v !== ""));
  $("save").onclick = () => {
    if (!$("query-form").reportValidity()) return;
    const s = {key:$("action").value,params:queryParams()};
    if (saved.some(x => JSON.stringify(x) === JSON.stringify(s))) return message("已收藏这组条件。");
    if (saved.length >= 30) return message("最多可收藏 30 组条件，请先移除一组。");
    saved.push(s); message("已收藏这组查询条件。"); persist();
  };
  $("image-close").onclick = () => $("lightbox").close();
  $("lightbox").onclose = () => $("image-full").removeAttribute("src");
  function drawResults() {
    const draw = (r, fixed) => {
      const el = elem("article",null,"result"), head = elem("div",null,"toolbar");
      head.append(elem("h3",fixed ? "对照 · " + r.title : r.title));
      head.append(button(fixed ? "取消对照" : "固定对照", () => {
        if (fixed) pinned = null; else { pinned = r; current = null; }
        drawResults();
      }));
      el.append(head,elem("small",[r.conditions,r.when].filter(Boolean).join(" / ")));
      for (const part of r.parts) {
        if (part.text != null) el.append(elem("pre",part.text));
        else if (/^data:image\/(png|gif|jpeg|webp);base64,/.test(part.image)) {
          const imageButton = button("", () => {
            $("image-title").textContent = r.title;
            $("image-full").src = part.image;
            $("image-full").alt = r.title;
            $("lightbox").showModal();
          });
          imageButton.className = "zoom-image";
          imageButton.setAttribute("aria-label", "查看原图：" + r.title);
          const img = elem("img"); img.src = part.image; img.alt = r.title;
          imageButton.append(img,elem("small","查看原图")); el.append(imageButton);
        }
      }
      return el;
    };
    const nodes = [];
    if (pinned) nodes.push(draw(pinned,true));
    if (current) nodes.push(draw(current,false));
    if (!current) nodes.push(elem("p",pinned ? "再运行一次查询，与固定结果对照。" : "选择项目并填写条件后，查询结果会显示在这里。","empty"));
    $("results").replaceChildren(...nodes);
  }
  let queryVersion = 0;
  async function run() {
    const key = $("action").value, item = find(key), params = queryParams();
    if (!item || !$("query-form").reportValidity()) return;
    const v = ++queryVersion;
    current = null; drawResults();
    $("run").disabled = true; $("result-status").textContent = "正在查询「" + item.title + "」…";
    try {
      const data = await api("query/" + key,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(params)});
      if (v !== queryVersion) return;
      current = {key,title:item.title,conditions:Object.entries(params).filter(([k]) => k !== "quoted").map(([,v]) => v).join(" · "),when:new Date().toLocaleTimeString("zh-CN"),
        parts:data.parts.length ? data.parts : [{text:"数据源暂无结果。"}]};
      $("result-status").textContent = ""; drawResults();
    } catch (e) { if (v === queryVersion) $("result-status").textContent = e.message; }
    finally { if (v === queryVersion) $("run").disabled = false; }
  }
  $("query-form").onsubmit = e => { e.preventDefault(); run(); };

  let historyPage = 1, historyVersion = 0, rows = [], applied = {};
  const names = Object.fromEntries([...$("history-form").elements.category.options].filter(o=>o.value).map(o=>[o.value,o.text]));
  async function archive(page) {
    const v = ++historyVersion;
    const qs = new URLSearchParams({...applied,page});
    rows = []; $("export").disabled = $("prev").disabled = $("next").disabled = true;
    $("history-items").replaceChildren(); $("page").textContent = ""; $("history-status").textContent = "正在读取记录…";
    try {
      const data = await api("history?" + qs);
      if (v !== historyVersion) return;
      rows = data.items; historyPage = data.page;
      $("history-items").replaceChildren(...rows.map(r => {
        const item = elem("article",null,"event"), meta = elem("div",null,"event-meta");
        meta.append(elem("strong",names[r.type] || r.type),elem("span",r.source || "来源未注明"),elem("time",r.time || "时间未注明"));
        if (r.is_training) meta.append(elem("span","演练","flag"));
        if (r.is_cancelled) meta.append(elem("span","已取消","flag"));
        item.append(meta,elem("p",r.description || "无描述")); return item;
      }));
      $("history-status").textContent = rows.length ? "本页 " + rows.length + " 条" : "没有符合条件的记录。";
      $("page").textContent = "第 " + historyPage + " 页";
      $("prev").disabled = historyPage === 1; $("next").disabled = !data.has_more; $("export").disabled = !rows.length;
    } catch (e) { if (v === historyVersion) $("history-status").textContent = e.message; }
  }
  function applyFilters() {
    applied = Object.fromEntries([...new FormData($("history-form"))].filter(([,v]) => v !== ""));
    archive(1);
  }
  document.querySelectorAll(".history-dates button").forEach(b => b.onclick = () => {
    const days = Number(b.dataset.days);
    const form = $("history-form");
    const beijingDate = new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"});
    const today = Date.now();
    form.elements.start.value = days ? beijingDate.format(today - (days-1)*86400000) : "";
    form.elements.end.value = days ? beijingDate.format(today) : "";
    applyFilters();
  });
  $("history-form").onsubmit = e => { e.preventDefault(); applyFilters(); };
  $("history-form").onreset = () => setTimeout(applyFilters,0);
  $("next").onclick = () => archive(historyPage + 1);
  $("prev").onclick = () => archive(historyPage - 1);
  $("export").onclick = () => {
    const cell = x => {
      const v = String(x ?? "");
      return '"' + (/^\s*[=+@＠＝＋\-－]/u.test(v) || /^[\t\r\n]/.test(v) ? "'" : "") + v.replaceAll('"','""') + '"';
    };
    const data = [["类型","描述","来源","时间","演练","取消"],...rows.map(r => [names[r.type] || r.type,r.description,r.source,r.time,r.is_training ? "是":"否",r.is_cancelled ? "是":"否"])];
    const url = URL.createObjectURL(new Blob(["\ufeff",data.map(r => r.map(cell).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}));
    const link = elem("a"); link.href = url; link.download = "灾害摘要-第" + historyPage + "页.csv"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  async function write(path, data) {
    const response = await fetch("/qweb/api/v1/auth/session",{credentials:"same-origin",cache:"no-store"});
    if (!response.ok) throw new Error("请重新登录七七。");
    const token = (await response.json()).csrf_token;
    if (!token) throw new Error("宿主会话缺少 CSRF 令牌。");
    return api("admin/" + path,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":token},
      body:data == null ? undefined : JSON.stringify(data)});
  }
  async function adminStatus() {
    $("subscriptions").replaceChildren();
    $("source-states").replaceChildren();
    try {
      const data = await api("admin/status");
      $("admin-status").textContent = (data.running ? "运行中" : "未运行") + " · " + data.uptime;
      $("source-states").replaceChildren(...data.connections.map(c =>
        elem("p",c.name + " · " + (c.enabled ? (c.connected ? "在线" : "离线") : "未启用"))));
      $("subscriptions").replaceChildren(...data.subscriptions.map(s => {
        const row = elem("article",null,"sub-row"), label = elem("div");
        label.append(elem("strong",s.name),elem("p",(s.name === s.target ? "" : s.target + " · ") + (s.enabled ? "推送已开启" : "推送已暂停"),"muted"));
        const toggle = button(s.enabled ? "暂停推送" : "开启推送", async () => {
          toggle.disabled = true;
          try { await write("subscription",{target:s.target,enabled:!s.enabled}); await adminStatus(); }
          catch (e) { message(e.message); toggle.disabled = false; }
        });
        row.append(label,toggle); return row;
      }));
      if (!data.subscriptions.length) $("subscriptions").append(elem("p","尚未配置投递会话。","empty"));
    } catch (e) { $("admin-status").textContent = e.message; }
  }
  $("admin-refresh").onclick = adminStatus;
  $("reconnect").onclick = async () => {
    $("reconnect").disabled = true;
    try {
      const data = await write("reconnect");
      $("connections").textContent = Object.entries(data.connections).map(([k,v]) => k + " · " + v).join("\n") || "没有需要重连的数据源。";
    } catch (e) { $("connections").textContent = e.message; }
    finally { $("reconnect").disabled = false; }
  };

  async function route() {
    const v = ++routeVersion;
    let [next, key] = location.hash.slice(1).split("/");
    if (!["live","query","history","admin"].includes(next)) next = "live";
    tab = next; message("");
    ++queryVersion; $("run").disabled = false;
    document.querySelectorAll(".panel").forEach(p => { p.hidden = p.id !== tab; });
    document.querySelectorAll("nav a").forEach(a => {
      if (a.hash === "#" + tab) a.setAttribute("aria-current","page"); else a.removeAttribute("aria-current");
    });
    if (tab === "live") {
      live();
      try { await loadCatalog(); renderSaved(); } catch (e) { $("home-saves").textContent = e.message; }
    } else if (tab === "query") {
      $("result-status").textContent = "";
      try {
        await loadCatalog(); if (v !== routeVersion) return;
        const preset = selectionPending; selectionPending = null;
        const item = find(key) || catalog[0];
        if (current && current.key !== item.key) current = null;
        controls(item, preset?.params); filterQueries(); drawResults(); renderSaved();
        if (preset) run();
      } catch (e) { message(e.message); }
    } else if (tab === "history") {
      if (key && names[key]) $("history-form").elements.category.value = key;
      applyFilters();
    } else { await adminStatus(); }
  }
  window.addEventListener("hashchange",route);
  api("qweb/manifest").then(() => { $("admin-link").hidden = false; }).catch(() => {});
  route();
})();
