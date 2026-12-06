"use strict";
const $ = (id) => document.getElementById(id);
let api = null;
let logNext = 0, logLines = [], logLevel = "ALL";
let frameKnown = "";
let settings = null;          // 後端回傳的完整設定
let weights = [];             // [[keyword, weight], ...]，順序＝順位
let weightMode = "weighted";
let closing = false;
let tickTimer = null;
window.addEventListener("beforeunload", () => { closing = true; if (tickTimer) clearInterval(tickTimer); });

const call = async (name, ...args) => {
  if (closing || !api || !api[name]) return { ok: false, error: "後端未連線" };
  try { return await api[name](...args); } catch (e) { return closing ? { ok: false, error: "closing" } : { ok: false, error: String(e) }; }
};

// ---------- 數字欄位 ----------
// 中文輸入法（注音）開著時按數字鍵會變成注音符號（2→ㄉ）。欄位設 readonly 讓輸入法不介入，
// 按鍵自己處理：用 e.code（實體鍵位）判斷，不受輸入法與鍵盤配置影響
function keyChar(e, decimal) {
  const m = /^(?:Digit|Numpad)(\d)$/.exec(e.code) || /^(\d)$/.exec(e.key);
  if (m) return m[1];
  return decimal && (e.code === "Period" || e.code === "NumpadDecimal" || e.key === ".") ? "." : null;
}
function stepNumber(inp, delta) {
  const min = inp.dataset.min !== undefined ? Number(inp.dataset.min) : -Infinity;
  const max = inp.dataset.max !== undefined ? Number(inp.dataset.max) : Infinity;
  const cur = parseInt(inp.value, 10);
  inp.value = String(Math.min(max, Math.max(min, (Number.isNaN(cur) ? min : cur) + delta)));
}
document.querySelectorAll("input.num").forEach((inp) => {
  const decimal = inp.dataset.decimal !== undefined;
  inp.addEventListener("focus", () => inp.select());
  inp.addEventListener("keydown", (e) => {
    if (inp.disabled || e.ctrlKey || e.altKey || e.metaKey) return;
    const all = inp.value && inp.selectionStart === 0 && inp.selectionEnd === inp.value.length;
    const ch = keyChar(e, decimal);
    if (ch !== null) {
      const base = all ? "" : inp.value;
      if (!(ch === "." && base.includes(".")) && base.length < 6) inp.value = base + ch;
    } else if (e.key === "Backspace") {
      inp.value = all ? "" : inp.value.slice(0, -1);
    } else if (e.key === "Delete") {
      inp.value = "";
    } else if (!decimal && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      stepNumber(inp, e.key === "ArrowUp" ? 1 : -1);
    } else {
      return;
    }
    e.preventDefault();
  });
});
document.querySelectorAll("button.step").forEach((b) => b.addEventListener("click", () => stepNumber($(b.dataset.for), Number(b.dataset.step))));

// ---------- 導覽 ----------
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((x) => x.removeAttribute("aria-current"));
  b.setAttribute("aria-current", "page");
  document.querySelectorAll(".page").forEach((p) => { p.hidden = p.id !== b.dataset.page; });
}));

// ---------- 儀表板 ----------
const BADGE = { idle: ["stopped", "閒置"], running: ["running", "執行中"], paused: ["paused", "已暫停（按繼續）"] };
let lastState = "idle";

async function refreshStatus() {
  const s = await call("get_status");
  if (s.ok === false) return;
  const [cls, text] = BADGE[s.state] || BADGE.idle;
  const badge = $("statusBadge");
  badge.className = "badge " + cls;
  badge.replaceChildren(Object.assign(document.createElement("span"), { className: "dot" }), text);
  $("startBtn").disabled = s.state !== "idle";
  $("pauseBtn").disabled = s.state !== "paused";
  $("stopBtn").disabled = s.state === "idle";
  $("runsInput").disabled = s.state !== "idle";
  document.querySelectorAll('button.step[data-for="runsInput"]').forEach((b) => { b.disabled = s.state !== "idle"; });
  $("dryRun").disabled = s.state !== "idle";
  $("operationTitle").textContent = s.state === "idle" ? (s.last_result ? "已結束" : "尚未開始")
    : s.state === "paused" ? "已暫停" : `正在探索 · 第 ${s.run_index} 輪`;
  $("operationDetail").textContent = s.state === "paused" ? `原因：${s.pause_reason || "使用者接管"}；停止操作幾秒後會自動繼續，也可按「繼續」`
    : s.dry_run && s.state === "running" ? "模擬模式：只截圖與記錄，不送輸入" : "";
  $("sumRound").replaceChildren(`${s.run_index} `, Object.assign(document.createElement("small"), { textContent: `/ ${s.run_total}` }));
  $("sumResult").textContent = s.last_result || "—";
  $("runProgress").style.width = s.run_total ? `${Math.round(((s.state === "idle" ? s.run_index : s.run_index - 1) / s.run_total) * 100)}%` : "0";
  lastState = s.state;
}

function renderLog() {
  const box = $("logStream");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 30;
  const shown = logLines.filter((l) => logLevel === "ALL" || l.level === logLevel);
  box.replaceChildren(...shown.slice(-400).map((l) => {
    const row = document.createElement("div");
    row.className = "log-line";
    const t = Object.assign(document.createElement("span"), { className: "log-time", textContent: l.t });
    const lv = Object.assign(document.createElement("span"), {
      className: "log-level " + (l.level === "WARN" ? "warn" : l.level === "ERROR" ? "error" : ""), textContent: l.level });
    row.append(t, lv, Object.assign(document.createElement("span"), { textContent: l.text }));
    return row;
  }));
  $("logCount").textContent = `${logLines.length} 筆`;
  if (atBottom) box.scrollTop = box.scrollHeight;
}

async function refreshLog() {
  const r = await call("get_log", logNext);
  if (!r.lines) return;
  logNext = r.next;
  if (r.lines.length) { logLines = logLines.concat(r.lines).slice(-2000); renderLog(); }
}

async function refreshFrame() {
  const r = await call("latest_keyframe", frameKnown);
  if (!r.ok) return;
  $("frameName").textContent = r.name;
  $("frameLabel").textContent = r.label || "";
  frameHits = Array.isArray(r.hits) ? r.hits : [];
  frameBase = Array.isArray(r.base_size) && r.base_size[0] > 0 ? r.base_size : [1920, 1080];
  if (r.unchanged) { renderBoxes(); return; }
  frameKnown = r.name;
  $("frameImg").src = r.data_url;
  $("frameImg").hidden = false;
  $("frameEmpty").hidden = true;
  renderBoxes();
}

// ---------- 辨識框疊圖 ----------
let frameHits = [];
let frameBase = [1920, 1080];
let showBoxes = true;
try { showBoxes = localStorage.getItem("showBoxes") !== "0"; } catch (e) { /* 無儲存空間就用預設 */ }

function renderBoxes() {
  const layer = $("frameBoxes");
  if (!layer) return;
  layer.replaceChildren();
  const img = $("frameImg");
  if (!showBoxes || img.hidden || !frameHits.length) return;
  const cw = layer.clientWidth, ch = layer.clientHeight;
  const k = Math.min(cw / frameBase[0], ch / frameBase[1]);  // img 為 object-fit: contain
  if (!(k > 0)) return;
  const ox = (cw - frameBase[0] * k) / 2, oy = (ch - frameBase[1] * k) / 2;
  for (const h of frameHits) {
    if (!Array.isArray(h.box) || h.box.length !== 4) continue;
    const [x, y, w, hh] = h.box;
    const el = document.createElement("div");
    el.className = "frame-box";
    el.style.left = `${ox + x * k}px`;
    el.style.top = `${oy + y * k}px`;
    el.style.width = `${w * k}px`;
    el.style.height = `${hh * k}px`;
    const tag = document.createElement("span");
    tag.className = "frame-box-label";
    tag.textContent = `${h.anchor ?? "?"} ${typeof h.score === "number" ? h.score.toFixed(2) : ""}`.trim();
    el.append(tag);
    layer.append(el);
  }
}
$("showBoxes").checked = showBoxes;
$("showBoxes").addEventListener("change", () => {
  showBoxes = $("showBoxes").checked;
  try { localStorage.setItem("showBoxes", showBoxes ? "1" : "0"); } catch (e) { /* ignore */ }
  renderBoxes();
});
window.addEventListener("resize", renderBoxes);
$("frameImg").addEventListener("load", renderBoxes);

async function refreshDecisions() {
  const list = await call("recent_decisions", 6);
  if (!Array.isArray(list) || !list.length) return;
  $("decisionCount").textContent = `最近 ${list.length} 筆`;
  $("decisionList").replaceChildren(...list.reverse().map((e) => {
    const row = document.createElement("details");
    row.className = "decision-row";
    const fields = Object.entries(e).filter(([k]) => !["t", "seq", "kind"].includes(k));
    const fmt = (v) => (typeof v === "object" && v !== null ? JSON.stringify(v) : v);
    const summary = document.createElement("summary");
    summary.append(Object.assign(document.createElement("span"), { className: "eyebrow", textContent: `${e.kind.toUpperCase()} #${e.seq ?? ""} ` }),
      Object.assign(document.createElement("span"), { textContent: [e.scene, e.step, e.act_kind, e.reason].filter(Boolean).join(" · ") || "（展開看欄位）" }));
    // 理由欄位（reason／score 類）獨立列出，其餘欄位留在精簡 JSON
    const why = fields.filter(([k]) => /reason|score|why|expect/i.test(k)).map(([k, v]) => `${k}: ${fmt(v)}`);
    const raw = document.createElement("pre");
    raw.textContent = (why.length ? why.join("\n") + "\n--\n" : "") + JSON.stringify(Object.fromEntries(fields));
    row.append(summary, raw);
    return row;
  }));
}

$("startBtn").addEventListener("click", async () => {
  const r = await call("start", parseInt($("runsInput").value, 10) || 1, $("dryRun").checked);
  if (!r.ok) alert(r.error);
  refreshStatus();
});
$("pauseBtn").addEventListener("click", async () => { const r = await call("resume"); if (!r.ok) alert(r.error); refreshStatus(); });
$("stopBtn").addEventListener("click", async () => { await call("stop"); refreshStatus(); });
document.querySelectorAll(".log-filters button").forEach((b) => b.addEventListener("click", () => {
  logLevel = b.dataset.level;
  document.querySelectorAll(".log-filters button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  renderLog();
}));

// ---------- 策略設定 ----------
const MODE_HELP = {
  weighted: "加總所有命中關鍵字的權重，分高者優先；同分時依關鍵字順位決勝。",
  lexicographic: "嚴格依順位：先比第一順位關鍵字，再比第二順位……權重不相加。",
};
const csv = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);

function setMode(m) {
  weightMode = m;
  document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === m)));
  $("modeHelp").textContent = MODE_HELP[m];
  renderPreview();
}
document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));

// 權重表可用的鍵（與 config/schema.py WEIGHT_KEYS 一致）
const KEYWORD_LABELS = {
  charge: "充電", tremor: "震顫", bleed: "流血", burn: "燒傷", rupture: "破裂", sinking: "沉淪",
  poise: "呼吸", slash: "斬擊", pierce: "突刺", blunt: "打擊", keywordless: "無關鍵字", other: "其他（未列出）",
};
const kwLabel = (k) => (KEYWORD_LABELS[k] ? `${k}（${KEYWORD_LABELS[k]}）` : k);

function renderKeywordOptions() {
  const free = Object.keys(KEYWORD_LABELS).filter((k) => !weights.some((kv) => kv[0] === k));
  const sel = $("newKeyword");
  sel.replaceChildren(...(free.length
    ? free.map((k) => Object.assign(document.createElement("option"), { value: k, textContent: kwLabel(k) }))
    : [Object.assign(document.createElement("option"), { value: "", textContent: "全部都已加入" })]));
  sel.disabled = !free.length;
}

function renderWeights() {
  $("weightList").replaceChildren(...weights.map((kv, i) => {
    const row = document.createElement("div");
    row.className = "weight-row";
    const name = Object.assign(document.createElement("span"), { textContent: kwLabel(kv[0]) });
    const num = Object.assign(document.createElement("input"), { type: "number", value: kv[1], step: 1 });
    num.setAttribute("aria-label", `${kv[0]} 權重`);
    num.addEventListener("input", () => { kv[1] = parseInt(num.value, 10); renderPreview(); });
    const mk = (txt, label, fn) => {
      const b = Object.assign(document.createElement("button"), { type: "button", textContent: txt });
      b.setAttribute("aria-label", label); b.addEventListener("click", fn); return b;
    };
    const swap = (j) => { if (j < 0 || j >= weights.length) return; [weights[i], weights[j]] = [weights[j], weights[i]]; renderWeights(); };
    row.append(name, num, mk("↑", "上移", () => swap(i - 1)), mk("↓", "下移", () => swap(i + 1)),
      mk("✕", "刪除", () => { weights.splice(i, 1); renderWeights(); }));
    return row;
  }));
  renderKeywordOptions();
  renderPreview();
}

$("keywordForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const k = $("newKeyword").value;
  if (k && !weights.some((kv) => kv[0] === k)) { weights.push([k, 0]); renderWeights(); }
});

function renderPreview() {
  const lines = $("previewInput").value.split("\n").map(csv).filter((l) => l.length);
  const w = Object.fromEntries(weights);
  const rows = lines.map((hits) => {
    const key = weightMode === "weighted"
      ? [hits.reduce((s, k) => s + (w[k] || 0), 0)]
      : weights.map(([k]) => (hits.includes(k) ? 1 : 0));
    return { hits, key };
  });
  const cmp = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return b[i] - a[i]; return 0; };
  const best = rows.slice().sort((a, b) => cmp(a.key, b.key))[0];
  $("scorePreview").replaceChildren(...rows.map((r) => {
    const row = document.createElement("div");
    row.className = "preview-row";
    row.append(Object.assign(document.createElement("span"), { textContent: r.hits.join(" + ") }),
      Object.assign(document.createElement("span"), {
        className: "mono" + (r === best ? " green" : ""),
        textContent: (weightMode === "weighted" ? `分數 ${r.key[0]}` : `順位 [${r.key.join("")}]`) + (r === best ? "  ← 選取" : "") }));
    return row;
  }));
}
$("previewInput").addEventListener("input", renderPreview);

function fillSettings(s) {
  settings = s;
  weights = Object.entries(s.keyword_weights);
  $("teamSlot").value = s.team_slot;
  $("runsSetting").value = s.runs;
  $("runsInput").value = s.runs;
  $("delayMin").value = s.act_delay[0];
  $("delayMax").value = s.act_delay[1];
  $("settlementConsume").checked = s.settlement_consume;
  $("blacklist").value = s.theme_blacklist.join(", ");
  $("whitelist").value = s.theme_whitelist.join(", ");
  $("shopHeal").checked = s.shop_heal;
  $("shopBuyOther").checked = s.shop_buy_other;
  $("shopRefreshMax").value = s.shop_refresh_max;
  $("themeRefreshMax").value = s.theme_refresh_max;
  $("shopKwRefreshCost").value = s.shop_keyword_refresh_min_cost;
  setStarlight(s.starlight_picks);
  overrides = Object.entries(s.event_overrides || {});
  renderOverrides();
  $("notifyToast").checked = s.notify_toast;
  $("notifySound").checked = s.notify_sound;
  setMode(s.weight_mode);
  renderWeights();
}

// 星光選卡：核取方塊與文字欄互相同步，順序以文字欄為準
function parseStarlight(text) {
  const parts = csv(text);
  const nums = parts.map((x) => (/^\d+$/.test(x) ? parseInt(x, 10) : NaN));
  const bad = parts.find((x, i) => !(nums[i] >= 1 && nums[i] <= 10));
  return bad !== undefined ? { error: `星光卡號必須是 1–10 的整數（「${bad}」不合法）` } : { picks: nums };
}
function setStarlight(list) {
  $("starlightText").value = list.join(", ");
  syncChips();
}
function syncChips() {
  const r = parseStarlight($("starlightText").value);
  const on = new Set(r.picks || []);
  $("starlightChips").replaceChildren(...Array.from({ length: 10 }, (_, i) => {
    const n = i + 1;
    const cb = Object.assign(document.createElement("input"), { type: "checkbox", checked: on.has(n) });
    cb.addEventListener("change", () => {
      const cur = (parseStarlight($("starlightText").value).picks || []).filter((x) => x !== n);
      if (cb.checked) cur.push(n);
      $("starlightText").value = cur.join(", ");
    });
    return el("label", {}, cb, String(n));
  }));
}
$("starlightText").addEventListener("input", syncChips);

// 事件手動指定
let overrides = [];
let catEvents = [];
function renderOverrides() {
  const evName = (k) => { const e = catEvents.find((x) => x.id === k || x.name === k); return e ? `${e.name}（${e.id}）` : k; };
  $("overrideList").replaceChildren(...(overrides.length ? overrides.map(([k, v], i) => el("div", { className: "ov-row" },
    el("span", { textContent: evName(k) }), el("span", { className: "mono", textContent: v }),
    Object.assign(el("button", { type: "button", textContent: "✕" }), { onclick: () => { overrides.splice(i, 1); renderOverrides(); } })))
    : [el("span", { className: "muted small", textContent: "尚無手動指定" })]));
}
async function loadCatEvents() {
  const r = await call("catalog_events");
  if (!r.ok) return;
  catEvents = r.events;
  $("ovEventList").replaceChildren(...catEvents.map((e) => Object.assign(document.createElement("option"), { value: e.name, label: e.id })));
  renderOverrides();
}
function evByInput(v) { return catEvents.find((e) => e.name === v || e.id === v); }
$("ovEvent").addEventListener("input", () => {
  const e = evByInput($("ovEvent").value.trim());
  $("ovOptionList").replaceChildren(...(e ? e.options.map((t) => Object.assign(document.createElement("option"), { value: t.slice(0, 60) })) : []));
});
$("overrideForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const name = $("ovEvent").value.trim(), opt = $("ovOption").value.trim();
  if (!name || !opt) return showSaveMsg(false, "事件與選項都要填");
  const e = evByInput(name);
  if (catEvents.length && !e) return showSaveMsg(false, `catalog 找不到事件「${name}」`);
  const key = e ? e.id : name;
  overrides = overrides.filter(([k]) => k !== key).concat([[key, opt]]);
  $("ovOption").value = "";
  renderOverrides();
});

function showSaveMsg(ok, text) {
  const el = $("saveMsg");
  el.textContent = text;
  el.className = "msg " + (ok ? "green" : "red");
}

$("saveStrategy").addEventListener("click", async () => {
  const bad = weights.find(([, v]) => !Number.isInteger(v));
  if (bad) return showSaveMsg(false, `「${bad[0]}」的權重必須是整數`);
  const patch = {
    team_slot: parseInt($("teamSlot").value, 10),
    runs: parseInt($("runsSetting").value, 10),
    weight_mode: weightMode,
    keyword_weights: Object.fromEntries(weights),
    theme_blacklist: csv($("blacklist").value),
    theme_whitelist: csv($("whitelist").value),
    act_delay: [parseFloat($("delayMin").value), parseFloat($("delayMax").value)],
    settlement_consume: $("settlementConsume").checked,
    shop_heal: $("shopHeal").checked,
    shop_buy_other: $("shopBuyOther").checked,
    shop_refresh_max: parseInt($("shopRefreshMax").value, 10),
    theme_refresh_max: parseInt($("themeRefreshMax").value, 10),
    shop_keyword_refresh_min_cost: parseInt($("shopKwRefreshCost").value, 10),
    event_overrides: Object.fromEntries(overrides),
  };
  const sl = parseStarlight($("starlightText").value);
  if (sl.error) return showSaveMsg(false, sl.error);
  patch.starlight_picks = sl.picks;
  if ([patch.shop_refresh_max, patch.shop_keyword_refresh_min_cost, patch.theme_refresh_max].some((n) => Number.isNaN(n) || n < 0)) {
    return showSaveMsg(false, "商店的次數與 Cost 必須是 0 以上的整數");
  }
  if (Number.isNaN(patch.team_slot) || Number.isNaN(patch.runs) || patch.act_delay.some(Number.isNaN)) {
    return showSaveMsg(false, "請填入有效數字");
  }
  const r = await call("save_settings", patch);
  if (r.ok) { fillSettings(r.settings); showSaveMsg(true, "已儲存"); } else showSaveMsg(false, r.error);
});

// ---------- 紀錄與證據 ----------
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const ISSUE = { minimized: "視窗已最小化", too_narrow: "寬度小於 1280 px", not_16_9: "長寬比不是 16:9", no_window: "找不到遊戲視窗" };
let runSel = "";

async function loadRuns() {
  const runs = await call("list_runs", 30);
  const body = $("runList");
  if (!Array.isArray(runs) || !runs.length) { body.replaceChildren(el("tr", {}, el("td", { colSpan: 4, className: "muted", textContent: "尚無紀錄" }))); return; }
  body.replaceChildren(...runs.map((r) => {
    const tr = el("tr", { className: r.id === runSel ? "selected" : "" },
      el("td", { className: "mono", textContent: r.start || r.id }),
      el("td", {}, el("span", { className: "badge " + (!r.finished ? "paused" : r.reason === "completed" ? "running" : "stopped"), textContent: r.reason })),
      el("td", { textContent: r.detail }), el("td", { className: "mono", textContent: String(r.keyframes) }));
    tr.addEventListener("click", () => { runSel = r.id; loadRuns(); openRun(r.id); });
    return tr;
  }));
}

async function openRun(id) {
  const d = await call("run_detail", id);
  $("runDetail").hidden = false;
  if (!d.ok) { $("runTitle").textContent = d.error; return; }
  $("runTitle").textContent = id;
  $("runFrameCount").textContent = `關鍵幀 ${d.keyframes.length} / ${d.total_keyframes}（最新在右）`;
  $("runDecisions").replaceChildren(...(d.decisions.length ? d.decisions.map((x) =>
    el("div", { className: "decision-row mono", textContent: `${x.scene} · ${x.step} · ${x.reason}` }))
    : [el("span", { className: "muted", textContent: "無決策紀錄（執行可能尚未結束）" })]));
  const box = $("thumbs");
  const obs = "IntersectionObserver" in window ? new IntersectionObserver((ents) => ents.forEach(async (en) => {
    if (!en.isIntersecting) return;
    obs.unobserve(en.target);
    const r = await call("keyframe_image", id, en.target.dataset.name);
    if (r.ok) en.target.replaceChildren(el("img", { src: r.data_url, alt: r.name }));
  }), { root: box }) : null;
  box.replaceChildren(...d.keyframes.map((n) => {
    const t = el("div", { className: "th", title: n, textContent: n.split("_").slice(1).join("_").replace(".jpg", "").slice(0, 22) });
    t.dataset.name = n;
    t.addEventListener("click", async () => {
      const r = await call("keyframe_image", id, n);
      if (!r.ok) return;
      $("evidenceImg").src = r.data_url; $("evidenceName").textContent = n; $("evidence").hidden = false;
    });
    if (obs) obs.observe(t);
    return t;
  }));
  box.scrollLeft = box.scrollWidth;
}
$("refreshRuns").addEventListener("click", loadRuns);
$("closeEvidence").addEventListener("click", () => { $("evidence").hidden = true; });
$("evidence").addEventListener("click", (e) => { if (e.target === $("evidence")) $("evidence").hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("evidence").hidden = true; });
document.querySelector('nav button[data-page="history"]').addEventListener("click", loadRuns);

// ---------- 系統 ----------
async function detectWindow() {
  const r = await call("detect_window");
  const badge = $("windowStatus"), box = $("windowInfo");
  const line = (k, v, cls = "") => el("div", { className: "info-line" }, el("span", { className: "muted", textContent: k }), el("span", { className: cls, textContent: v }));
  if (!r.ok) { badge.className = "badge stopped"; badge.textContent = "偵測失敗"; box.replaceChildren(line("錯誤", r.error || "")); return; }
  if (!r.found) { badge.className = "badge stopped"; badge.textContent = "● 找不到視窗"; box.replaceChildren(line("狀態", "請先開啟遊戲", "red")); return; }
  badge.className = "badge " + (r.supported ? "running" : "paused");
  badge.textContent = r.supported ? "● 已找到" : "● 已找到（不合規）";
  const rows = [line("客戶區尺寸", r.width ? `${r.width} × ${r.height} px` : "—", "mono"),
    line("辨識狀態", r.supported ? "✓ 可開始執行" : "✗ 不可執行", r.supported ? "green" : "red")];
  r.issues.forEach((i) => rows.push(line("問題", ISSUE[i] || i, "amber")));
  box.replaceChildren(...rows);
}
$("detectWindow").addEventListener("click", detectWindow);
document.querySelector('nav button[data-page="system"]').addEventListener("click", detectWindow);
$("saveNotify").addEventListener("click", async () => {
  const r = await call("save_settings", { notify_toast: $("notifyToast").checked, notify_sound: $("notifySound").checked });
  const m = $("notifyMsg");
  m.textContent = r.ok ? "已儲存" : (r.error || "失敗");
  m.className = "msg small " + (r.ok ? "green" : "red");
  if (r.ok) settings = r.settings;
});
$("testToast").addEventListener("click", async () => {
  const r = await call("test_toast");
  const m = $("toastMsg");
  m.textContent = r.ok ? "已送出" : (r.error || "失敗");
  m.className = "msg small " + (r.ok ? "green" : "red");
});

// ---------- 啟動與輪詢 ----------
let started = false;
async function init() {
  if (started) return;
  started = true;
  api = window.pywebview && window.pywebview.api;
  $("connMsg").textContent = api ? "已連線" : "後端未連線（用瀏覽器直接開啟時為預期行為）";
  const r = await call("get_settings");
  loadCatEvents();
  if (r.ok) fillSettings(r.settings); else showSaveMsg(false, r.error || "讀取設定失敗");
  const tick = async () => {
    if (closing) return;
    await Promise.all([refreshStatus(), refreshLog()]);
    if (closing) return;
    if (lastState !== "idle" || !frameKnown) { await refreshFrame(); await refreshDecisions(); }
  };
  tick();
  tickTimer = setInterval(tick, 1000);
}
window.addEventListener("pywebviewready", init);
if (!window.pywebview) setTimeout(() => { if (!api) init(); }, 1500);

// ---------- 資料（wiki） ----------
const CAT_STATE = { idle: "未更新", running: "更新中…", done: "完成", error: "失敗" };
let catTimer = null;
async function loadCatalog() {
  const c = await call("catalog_status");
  $("catFetched").textContent = c.fetched_at ? c.fetched_at.replace("T", " ").slice(0, 19) + " UTC" : "—";
  $("catCounts").textContent = Object.entries(c.counts || {}).map(([k, v]) => `${k} ${v}`).join(" · ") +
    (c.warnings ? `（警告 ${c.warnings}）` : "");
  $("catState").textContent = CAT_STATE[c.job.state] || c.job.state;
  $("updateData").disabled = c.job.state === "running";
  if (c.job.text) $("catDiff").textContent = c.job.text;
  clearTimeout(catTimer);
  if (c.job.state === "running") catTimer = setTimeout(loadCatalog, 2000);
}
$("updateData").addEventListener("click", async () => {
  const r = await call("update_catalog");
  if (!r.ok) alert(r.error);
  loadCatalog();
});
document.querySelector('nav button[data-page="data"]').addEventListener("click", loadCatalog);

// ---------- 資料瀏覽 ----------
const BROWSE_COLS = {
  gifts: [["名稱", (r) => r.name], ["關鍵字", (r) => r.keyword], ["等級", (r) => r.tier], ["罪孽", (r) => r.sin],
    ["Cost", (r) => (r.cost ?? "")], ["強化", (r) => (r.upgrade_level ?? "")], ["說明", (r) => r.desc]],
  events: [["名稱", (r) => r.name], ["地點", (r) => r.location],
    ["選項", (r) => { const ol = document.createElement("ol"); r.options.forEach((o) => ol.append(el("li", { textContent: o.text, title: o.desc }))); return ol; }]],
  themes: [["名稱", (r) => r.name], ["樓層", (r) => r.floors.join(", ")], ["Boss", (r) => r.bosses.join("、")],
    ["專屬飾品", (r) => r.gift_names.join("、") || "—"]],
};
const PAGE = 50;
let browse = { kind: "gifts", offset: 0, total: 0 }, browseTimer = null;
async function loadBrowse() {
  const r = await call("catalog_browse", browse.kind, $("browseQuery").value, browse.offset, PAGE);
  const cols = BROWSE_COLS[browse.kind];
  $("browseHead").replaceChildren(el("tr", {}, ...cols.map((c) => el("th", { textContent: c[0] }))));
  if (!r.ok) { $("browseBody").replaceChildren(el("tr", {}, el("td", { colSpan: cols.length, className: "muted", textContent: r.error }))); $("browseCount").textContent = ""; return; }
  browse.total = r.total;
  $("browseBody").replaceChildren(...(r.rows.length ? r.rows.map((row) => el("tr", {}, ...cols.map((c) => el("td", {}, c[1](row)))))
    : [el("tr", {}, el("td", { colSpan: cols.length, className: "muted", textContent: "沒有符合的資料" }))]));
  $("browseCount").textContent = `共 ${r.total} 筆`;
  $("browsePage").textContent = r.total ? `${r.offset + 1}–${Math.min(r.offset + PAGE, r.total)} / ${r.total}` : "0 / 0";
  $("browsePrev").disabled = r.offset <= 0;
  $("browseNext").disabled = r.offset + PAGE >= r.total;
}
document.querySelectorAll("#browseTabs button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#browseTabs button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  browse = { kind: b.dataset.kind, offset: 0, total: 0 };
  loadBrowse();
}));
$("browseQuery").addEventListener("input", () => { browse.offset = 0; clearTimeout(browseTimer); browseTimer = setTimeout(loadBrowse, 250); });
$("browsePrev").addEventListener("click", () => { browse.offset = Math.max(0, browse.offset - PAGE); loadBrowse(); });
$("browseNext").addEventListener("click", () => { browse.offset += PAGE; loadBrowse(); });
document.querySelector('nav button[data-page="data"]').addEventListener("click", loadBrowse);
