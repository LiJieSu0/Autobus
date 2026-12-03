"use strict";
const $ = (id) => document.getElementById(id);
let api = null;
let logNext = 0, logLines = [], logLevel = "ALL";
let frameKnown = "";
let settings = null;          // 後端回傳的完整設定
let weights = [];             // [[keyword, weight], ...]，順序＝順位
let weightMode = "weighted";

const call = async (name, ...args) => {
  if (!api || !api[name]) return { ok: false, error: "後端未連線" };
  try { return await api[name](...args); } catch (e) { return { ok: false, error: String(e) }; }
};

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
  $("dryRun").disabled = s.state !== "idle";
  $("operationTitle").textContent = s.state === "idle" ? (s.last_result ? "已結束" : "尚未開始")
    : s.state === "paused" ? "已暫停" : `正在探索 · 第 ${s.run_index} 輪`;
  $("operationDetail").textContent = s.state === "paused" ? `原因：${s.pause_reason || "使用者接管"}；處理完按「繼續」，會重新觀察畫面`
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
  if (r.unchanged) return;
  frameKnown = r.name;
  $("frameImg").src = r.data_url;
  $("frameImg").hidden = false;
  $("frameEmpty").hidden = true;
}

async function refreshDecisions() {
  const list = await call("recent_decisions", 6);
  if (!Array.isArray(list) || !list.length) return;
  $("decisionCount").textContent = `最近 ${list.length} 筆`;
  $("decisionList").replaceChildren(...list.reverse().map((e) => {
    const row = document.createElement("div");
    row.className = "decision-row";
    const head = Object.assign(document.createElement("div"), { className: "eyebrow", textContent: `${e.kind.toUpperCase()} #${e.seq}` });
    const body = document.createElement("div");
    body.textContent = Object.entries(e).filter(([k]) => !["t", "seq", "kind"].includes(k))
      .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ");
    row.append(head, body);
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

function renderWeights() {
  $("weightList").replaceChildren(...weights.map((kv, i) => {
    const row = document.createElement("div");
    row.className = "weight-row";
    const name = Object.assign(document.createElement("span"), { textContent: kv[0] });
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
  renderPreview();
}

$("keywordForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const k = $("newKeyword").value.trim();
  if (k && !weights.some((kv) => kv[0] === k)) { weights.push([k, 0]); renderWeights(); }
  $("newKeyword").value = "";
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
  setMode(s.weight_mode);
  renderWeights();
}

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
  };
  if (Number.isNaN(patch.team_slot) || Number.isNaN(patch.runs) || patch.act_delay.some(Number.isNaN)) {
    return showSaveMsg(false, "請填入有效數字");
  }
  const r = await call("save_settings", patch);
  if (r.ok) { fillSettings(r.settings); showSaveMsg(true, "已儲存"); } else showSaveMsg(false, r.error);
});

// ---------- 啟動與輪詢 ----------
let started = false;
async function init() {
  if (started) return;
  started = true;
  api = window.pywebview && window.pywebview.api;
  $("connMsg").textContent = api ? "已連線" : "後端未連線（用瀏覽器直接開啟時為預期行為）";
  const r = await call("get_settings");
  if (r.ok) fillSettings(r.settings); else showSaveMsg(false, r.error || "讀取設定失敗");
  const tick = async () => {
    await Promise.all([refreshStatus(), refreshLog()]);
    if (lastState !== "idle" || !frameKnown) { await refreshFrame(); await refreshDecisions(); }
  };
  tick();
  setInterval(tick, 1000);
}
window.addEventListener("pywebviewready", init);
if (!window.pywebview) setTimeout(() => { if (!api) init(); }, 1500);
