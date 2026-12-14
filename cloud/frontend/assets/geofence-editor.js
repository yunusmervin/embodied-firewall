// 电子围栏编辑器：嵌入「空间安全」卡片，替代原来的「导入 SLAM 栅格地图」画布。
// 围栏数据与 A* 规划、仿真控制、真机防护均走电子围栏前端服务（navigation/planning/geofence_frontend.py，默认 8775），
// 本文件只负责界面；写操作仅管理员可用（由 operations.js 调用 setAdmin）。
(() => {
"use strict";
const NS = "http://www.w3.org/2000/svg";
const CLOSE_PX = 8;                 // 离第一个点多近算闭合（图像像素）
const ZOOM_MIN = 0.1, ZOOM_MAX = 12;
const COLOR = { forbid: "#ff505e", allow_only: "#66e5b7", pen: "#43c4cf", dog: "#8dcaff", path: "#ffdf5d", escape: "#ffa21f" };
const GUARD_CLASS = { armed: "armed", lying: "warn", escaping: "warn", resuming: "warn", suspended: "susp" };
const TELE_NAMES = { forward: "前进", backward: "后退", left: "左转", right: "右转" };
const TELE_KEYS = { w: "forward", arrowup: "forward", s: "backward", arrowdown: "backward",
                    a: "left", arrowleft: "left", d: "right", arrowright: "right" };

const TEMPLATE = `
<div class="gf-bar">
  <span class="gf-targets" data-r="targetBar" hidden>目标
    <button type="button" data-t="real" class="real" title="机器狗上的 A* 与电子围栏防护（围栏直接作用于真狗）">真机</button>
    <button type="button" data-t="sim" class="sim" title="191 上的仿真环境">仿真</button></span>
  <span class="gf-dim" data-r="targetLabel"></span>
  <span class="gf-dim" data-r="mapTitle">加载中…</span>
</div>
<p class="gf-error" data-r="fatal" role="status" hidden></p>
<div class="gf-grid">
  <div class="gf-mapcol">
    <div class="gf-mapbox">
    <div class="gf-mapwrap" data-r="mapWrap">
      <div class="gf-mapinner" data-r="mapInner">
        <img data-r="mapImg" alt="地图俯视图" draggable="false">
        <svg data-r="overlay" xmlns="${NS}"></svg>
      </div>
    </div>
      <div class="gf-zoom">
        <button type="button" data-r="zoomOut" title="缩小">−</button>
        <span data-r="zoomPct">100%</span>
        <button type="button" data-r="zoomIn" title="放大">＋</button>
        <button type="button" data-r="zoomReset" title="适配窗口">适配</button>
      </div>
    </div>
    <div class="gf-coord">
      <span>鼠标 <b data-r="curXY">–</b></span><span>范围 <b data-r="rangeXY">–</b></span>
      <span>栅格 <b data-r="gridInfo">–</b></span><span data-r="homeInfo"></span>
    </div>
  </div>
  <div class="gf-side">
    <section class="gf-box">
      <h3>绘制围栏</h3>
      <p class="gf-hint">在地图上依次<b>点击</b>各顶点围成多边形，最后<b>点回第一个点</b>闭合，再选模式、填名称并保存，保存后立即对 A* 规划生效。
        滚轮缩放，拖拽平移。红色为禁行区（不许走进），绿色为仅允许通行区（不许走出）。</p>
      <div class="gf-modes">
        <button type="button" class="gf-mode forbid" data-r="modeForbid" data-write><b>禁行区</b><small>内部不可通行</small></button>
        <button type="button" class="gf-mode allow" data-r="modeAllow" data-write><b>仅允许通行区</b><small>不许走出区域</small></button>
      </div>
      <input type="text" data-r="fenceName" data-write placeholder="围栏名称（缺省自动编号）" maxlength="40">
      <div class="gf-row">
        <button type="button" class="gf-primary" data-r="saveBtn" data-write disabled>保存围栏</button>
        <button type="button" data-r="undoBtn" data-write disabled>撤销上一个点</button>
        <button type="button" data-r="abortBtn" data-write disabled>放弃绘制</button>
      </div>
    </section>
    <section class="gf-box">
      <h3>已生效围栏（<span data-r="fenceCount">0</span>）<button type="button" class="gf-warn" data-r="clearAllBtn" data-write>清除全部</button></h3>
      <div data-r="fenceList"></div>
    </section>
    <section class="gf-box" data-r="realPanel" hidden>
      <h3>真机电子围栏防护<span class="gf-dim" data-r="realDry"></span></h3>
      <div class="gf-kv">
        <span>状态</span><span class="gf-state dim" data-r="realState">–</span>
        <span>定位</span><span data-r="realLoc">–</span>
        <span>位置</span><span data-r="realPose">–</span>
        <span>在用围栏</span><span data-r="realFenceUse">–</span>
        <span>同步</span><span data-r="realSync">–</span>
      </div>
      <p class="gf-hint">地图上实线是防护实际在用的围栏，虚线是 A* 上已保存、但防护还没用上的围栏。</p>
      <div class="gf-row gf-checks">
        <label><input type="checkbox" data-r="realEnabled" data-write checked> 误入自动处置</label>
        <label><input type="checkbox" data-r="realResume" data-write checked> 离开后自动续行</label>
      </div>
      <div>导航任务：<span data-r="realTask">–</span></div>
      <div class="gf-events" data-r="realEvents"></div>
    </section>
    <section class="gf-box" data-r="planPanel" hidden>
      <h3>路线测试</h3>
      <p class="gf-hint">输入地图坐标（米）作为起点和目标，点「A* 路线规划」：路线画在地图上，机器狗在仿真中沿路线行走，可查看围栏对路线和行走的约束。</p>
      <div class="gf-two">
        <input type="text" data-r="startXY" data-write placeholder="起点 x,y 如 -60,-60">
        <input type="text" data-r="goalXY" data-write placeholder="目标 x,y 如 40,20">
      </div>
      <div class="gf-row">
        <button type="button" data-r="poseBtn" data-write title="把仿真器中机器狗的当前位置填入起点">取仿真位姿</button>
        <button type="button" data-r="homeBtn" data-write title="把地图 home（出生/充电位置）填入起点">用 home 作起点</button>
      </div>
      <div class="gf-row"><button type="button" class="gf-primary" data-r="planBtn" data-write>A* 路线规划</button>
        <button type="button" data-r="openSimBtn" data-write>打开仿真窗口（手动控制）</button></div>
      <div class="gf-hint" data-r="planResult"></div>
    </section>
    <section class="gf-box gf-sim" data-r="simPanel" hidden>
      <h3>仿真推流（主仿真）<button type="button" data-r="simClose" title="收起窗口">×</button></h3>
      <div class="gf-frame"><img data-r="simImg" alt="仿真画面"></div>
      <div class="gf-hint" data-r="walkStatus">规划成功后自动把路线交给仿真，让机器狗沿路线行走</div>
      <div class="gf-row">
        <button type="button" class="gf-warn" data-r="walkStop" data-write>停止行走</button>
        <button type="button" data-r="simRestart" data-write title="机器狗回到出生位置重新站立">重启仿真器</button>
      </div>
      <h4>手动控制<small class="gf-hint">按住按钮或 W/A/S/D、方向键，松开即停</small></h4>
      <div class="gf-pad" data-r="pad">
        <span></span><button type="button" data-act="forward" data-write>▲ 前进</button><span></span>
        <button type="button" data-act="left" data-write>◀ 左转</button>
        <button type="button" class="stop" data-r="teleExit" data-write>■ 退出</button>
        <button type="button" data-act="right" data-write>右转 ▶</button>
        <span></span><button type="button" data-act="backward" data-write>▼ 后退</button><span></span>
      </div>
      <div class="gf-hint" data-r="teleMsg">首次按下会启动遥控程序，约 1 秒后机器狗开始响应</div>
      <h4>电子围栏防护</h4>
      <div class="gf-row gf-checks">
        <label><input type="checkbox" data-r="guardToggle" data-write checked> 误入禁行区自动处置</label>
        <label><input type="checkbox" data-r="resumeToggle" data-write checked> 离开后自动续行</label>
        <button type="button" class="gf-warn" data-r="godHand" data-write
          title="测试用：把机器狗瞬移到离它最近的禁行区内部，模拟行走中被外力推进禁行区">上帝之手</button>
      </div>
      <div>状态：<span class="gf-state dim" data-r="guardState">–</span></div>
      <div>导航任务：<span data-r="taskText">–</span></div>
      <div class="gf-events" data-r="guardEvents"></div>
    </section>
  </div>
</div>
<div class="gf-toast" data-r="toast" role="status" aria-live="polite"></div>`;

let root = null, R = {};
const $ = (name) => R[name];

// ---------- 状态 ----------
const S = {};                       // 地图元数据：w、h、res、lo
let FRONT = null, TARGET = null;    // 前端服务配置与当前目标
let admin = false;
let initState = "idle";             // idle | loading | ready | failed
let drawing = [], fences = [], mode = "forbid";
let planPath = [], escapePath = [], dogPose = null;
let zoom = 1, drag = null, autoFit = true;   // autoFit：用户没手动缩放前，随窗口大小自动适配
let guardSt = null, guardErr = null, astarRev = null;
let shownResume = null;
let walkTimer = null;
const last = { real: 0, sim: 0 }, inflight = { real: false, sim: false };
let teleTimer = null, teleAction = null, teleBusy = false;
let toastTimer = null;

const isReal = () => !!FRONT && TARGET === "real";
const API = "/api/geofence";
const A = (path) => `${API}/${TARGET}/astar${path}`;
const auth = () => ({ Authorization: `Bearer ${window.efwToken?.() || ""}` });
const fmt = (v, n = 2) => Number(v).toFixed(n);
const fenceKey = (f) => `${f.name}|${f.mode}|${JSON.stringify(f.points)}`;
const hms = (t) => t ? new Date(t * 1000).toLocaleTimeString("zh-CN", { hour12: false }) : "–";
const visible = () => !!root && root.isConnected && root.getClientRects().length > 0;

function mapToImg(x, y) { return [(x - S.lo[0]) / S.res - 0.5, S.h - 0.5 - (y - S.lo[1]) / S.res]; }
function imgToMap(px, py) { return [S.lo[0] + (px + 0.5) * S.res, S.lo[1] + (S.h - 0.5 - py) * S.res]; }
const px = (x, y) => mapToImg(x, y).map((v) => +v.toFixed(2));

function toast(msg, isErr = false) {
  const t = $("toast");
  t.textContent = msg;
  t.className = "gf-toast show" + (isErr ? " err" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 4000);
}

function options(body) {
  return body === undefined ? { headers: auth(), cache: "no-store" } : {
    method: "POST", headers: { ...auth(), "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
}
async function errorText(res) {
  const data = await res.json().catch(() => ({}));
  return data.error || data.detail || `请求失败（HTTP ${res.status}）`;
}
async function request(url, body) {
  const res = await fetch(url, options(body));
  const data = await res.json().catch(() => ({ ok: false, error: "响应不是 JSON" }));
  if (!res.ok || !data.ok) throw new Error(data.error || data.detail || "请求失败");
  return data;
}
// 仿真控制服务经管理中心转发（返回原始响应，由调用处按需解析）
const simFetch = (path, body) => fetch(`${API}/sim/control${path}`, options(body));
// 地图与仿真画面带令牌下载后转成本地图片地址（页面不允许跨源图片）
async function blobUrl(url) {
  const res = await fetch(url, options());
  if (!res.ok) throw new Error(await errorText(res));
  return URL.createObjectURL(await res.blob());
}
let frameLoop = false;
async function pollFrames() {
  if (frameLoop) return;
  frameLoop = true;
  while (visible() && !isReal() && !$("simPanel").hidden) {
    try {
      const url = await blobUrl(`${API}/sim/frame`), old = $("simImg").src;
      $("simImg").src = url;
      if (old.startsWith("blob:")) URL.revokeObjectURL(old);
    } catch { await new Promise((r) => setTimeout(r, 1500)); }
    await new Promise((r) => setTimeout(r, 250));
  }
  frameLoop = false;
}
function needAdmin() {
  if (admin) return false;
  toast("需要管理员身份才能修改围栏或控制设备", true);
  return true;
}

// ---------- 地图缩放与平移 ----------
function setZoom(z, cx = null, cy = null, auto = false) {
  autoFit = auto;
  z = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z));
  const wrap = $("mapWrap"), wr = wrap.getBoundingClientRect();
  const x0 = cx !== null ? (cx - wr.left + wrap.scrollLeft) / zoom : wrap.scrollLeft / zoom;
  const y0 = cy !== null ? (cy - wr.top + wrap.scrollTop) / zoom : wrap.scrollTop / zoom;
  zoom = z;
  $("mapInner").style.transform = `scale(${zoom})`;
  wrap.scrollLeft = x0 * zoom - (cx !== null ? cx - wr.left : 0);
  wrap.scrollTop = y0 * zoom - (cy !== null ? cy - wr.top : 0);
  $("zoomPct").textContent = Math.round(zoom * 100) + "%";
}
function fitZoom() {
  const wr = $("mapWrap").getBoundingClientRect();
  if (S.w && wr.width > 0) setZoom(Math.min(3, wr.width / S.w, wr.height / S.h), null, null, true);
}
function contentXY(ev) {
  const r = $("mapInner").getBoundingClientRect();
  return [(ev.clientX - r.left) / zoom, (ev.clientY - r.top) / zoom];
}
function handleMapClick(ev) {
  if (!S.res || ev.target.closest(".gf-zoom") || needAdmin()) return;
  const [mx, my] = contentXY(ev);
  if (drawing.length >= 3) {
    const [fx, fy] = px(...drawing[0]);
    if (Math.hypot(mx - fx, my - fy) < CLOSE_PX) { toast("多边形已闭合，选择模式并填写名称后点「保存围栏」"); return; }
  }
  if (drawing.length) {
    const [lx, ly] = px(...drawing[drawing.length - 1]);
    if (Math.hypot(mx - lx, my - ly) < 4) return;
  }
  drawing.push(imgToMap(mx, my));
  render();
}
function updateCursor(ev) {
  if (!S.res) return;
  const [mx, my] = contentXY(ev), [x, y] = imgToMap(mx, my);
  const near = drawing.length >= 3 && Math.hypot(mx - px(...drawing[0])[0], my - px(...drawing[0])[1]) < CLOSE_PX;
  $("curXY").textContent = `x ${fmt(x)}, y ${fmt(y)}${near ? "（点击闭合）" : ""}`;
}

// ---------- 绘制 ----------
function el(tag, attrs) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  return n;
}
const inUseFences = () => { const u = guardSt?.fences_in_use; return u && Array.isArray(u.fences) ? u.fences : null; };

function render() {
  if (!S.res) return;
  const svg = $("overlay");
  svg.replaceChildren();
  const solid = isReal() ? (inUseFences() || []) : fences;
  const used = new Set(solid.map(fenceKey));
  const dashed = isReal() ? fences.filter((f) => !used.has(fenceKey(f))) : [];
  for (const [list, isDashed] of [[solid, false], [dashed, true]]) {
    for (const f of list) {
      const col = COLOR[f.mode] || COLOR.forbid;
      svg.append(el("polygon", { points: f.points.map((p) => px(...p).join(",")).join(" "), fill: col,
        "fill-opacity": isDashed ? .05 : .24, stroke: col, "stroke-width": 1.5,
        ...(isDashed ? { "stroke-dasharray": "5 4" } : {}) }));
    }
  }
  if (drawing.length) {
    const col = COLOR[mode], pts = drawing.map((p) => px(...p).join(",")).join(" ");
    if (drawing.length >= 2) {
      svg.append(el("polyline", { points: pts, fill: "none", stroke: COLOR.pen, "stroke-width": 2, "stroke-dasharray": "5 4" }));
      if (drawing.length >= 3)
        svg.append(el("polygon", { points: pts + " " + px(...drawing[0]).join(","), fill: col, "fill-opacity": .14 }));
    }
    drawing.forEach((p, k) => {
      const [a, b] = px(...p);
      svg.append(el("circle", { cx: a, cy: b, r: k === 0 ? 5 : 3.5, fill: k === 0 ? "#ffdf5d" : COLOR.pen,
        stroke: "#06121f", "stroke-width": 1.5 }));
    });
  }
  if (escapePath.length >= 2)
    svg.append(el("polyline", { points: escapePath.map((p) => px(...p).join(",")).join(" "), fill: "none",
      stroke: COLOR.escape, "stroke-width": 2.5, "stroke-dasharray": "4 3" }));
  if (dogPose) {
    const [a, b] = px(dogPose.x, dogPose.y), col = dogPose.bad ? COLOR.forbid : COLOR.dog;
    svg.append(el("circle", { cx: a, cy: b, r: Math.max(0.3 / S.res, 4), fill: col, "fill-opacity": .55, stroke: "#fff", "stroke-width": 1.2 }));
    const [hx, hy] = px(dogPose.x + 0.6 * Math.cos(dogPose.yaw), dogPose.y + 0.6 * Math.sin(dogPose.yaw));
    svg.append(el("line", { x1: a, y1: b, x2: hx, y2: hy, stroke: "#fff", "stroke-width": 2 }));
  }
  if (planPath.length >= 2)
    svg.append(el("polyline", { points: planPath.map((p) => p.join(",")).join(" "), fill: "none", stroke: COLOR.path, "stroke-width": 2.5 }));
  renderFenceList();
  $("saveBtn").disabled = !admin || drawing.length < 3;
  $("undoBtn").disabled = !admin || drawing.length === 0;
  $("abortBtn").disabled = !admin || drawing.length === 0;
}

function renderFenceList() {
  $("fenceCount").textContent = fences.length;
  const box = $("fenceList");
  if (!fences.length) { box.innerHTML = '<div class="gf-dim">暂无围栏</div>'; return; }
  const inUse = isReal() ? inUseFences() : null;
  const items = fences.map((f) => {
    const item = document.createElement("div");
    item.className = "gf-item";
    const swatch = document.createElement("i");
    swatch.style.background = COLOR[f.mode] || COLOR.forbid;
    const meta = document.createElement("div");
    const name = document.createElement("b");
    name.textContent = f.name;
    meta.append(name);
    if (isReal()) {
      const tag = document.createElement("span");
      const ok = inUse && inUse.some((g) => fenceKey(g) === fenceKey(f));
      tag.className = "gf-tag " + (ok ? "in" : "out");
      tag.textContent = ok ? "防护在用" : "防护未用上";
      meta.append(tag);
    }
    const sub = document.createElement("small");
    sub.textContent = `${f.mode === "forbid" ? "禁行区" : "仅允许通行区"} · ${f.points.length - 1} 个顶点`;
    meta.append(document.createElement("br"), sub);
    const rename = document.createElement("button"), remove = document.createElement("button");
    rename.type = remove.type = "button";
    rename.textContent = "改名"; remove.textContent = "删除";
    rename.disabled = remove.disabled = !admin;
    rename.onclick = async () => {
      if (needAdmin()) return;
      const nn = prompt("围栏新名称：", f.name);
      if (!nn || nn.trim() === f.name) return;
      try { afterChange(await request(A("/geofence/rename"), { old_name: f.name, new_name: nn.trim() }), `已改名为「${nn.trim()}」`); }
      catch (e) { toast("改名失败：" + e.message, true); }
    };
    remove.onclick = async () => {
      if (needAdmin()) return;
      if (isReal() && !confirm(`确定从真机上删除围栏「${f.name}」吗？`)) return;
      try { afterChange(await request(A("/geofence/remove"), { name: f.name }), `已删除「${f.name}」`); }
      catch (e) { toast("删除失败：" + e.message, true); }
    };
    item.append(swatch, meta, rename, remove);
    return item;
  });
  box.replaceChildren(...items);
}

function selectMode(m) {
  mode = m;
  $("modeForbid").classList.toggle("sel", m === "forbid");
  $("modeAllow").classList.toggle("sel", m === "allow_only");
  $("modeForbid").setAttribute("aria-pressed", m === "forbid");
  $("modeAllow").setAttribute("aria-pressed", m === "allow_only");
  render();
}

// ---------- 围栏数据 ----------
async function loadFences() {
  const data = await request(A("/geofence"));
  fences = data.fences || []; astarRev = data.revision || null;
  render();
}
function afterChange(data, msg) {
  fences = data.fences || []; astarRev = data.revision || null;
  render();
  if (!isReal()) { toast(msg); return; }
  toast(msg + "，等待防护程序同步…");
  waitSync(data.revision, msg);
}
async function waitSync(rev, msg) {
  const end = Date.now() + 6000;
  while (Date.now() < end) {
    await pollReal();
    const u = guardSt?.fences_in_use;
    if (u && u.revision === rev) { toast(`${msg}，已生效（防护已同步到版本 ${rev}）`); return; }
    await new Promise((r) => setTimeout(r, 700));
  }
  const u = guardSt?.fences_in_use;
  toast(`${msg}：A* 已保存（版本 ${rev}），但防护还没用上` + (u ? `（防护在用版本 ${u.revision}）` : "（读不到防护状态）"), true);
}

// ---------- 真机防护 ----------
async function pollReal() {
  try {
    const [gr, ar] = await Promise.all([fetch(`${API}/real/guard/status`, options()), fetch(A("/geofence"), options())]);
    const g = await gr.json().catch(() => ({ ok: false, error: "响应不是 JSON" }));
    guardSt = g.ok ? g : null;
    guardErr = g.ok ? null : (g.error || "读不到防护状态");
    const ad = await ar.json().catch(() => ({ ok: false }));
    if (ad.ok) { fences = ad.fences || []; astarRev = ad.revision || null; }
  } catch (e) { guardSt = null; guardErr = e.message; }
  updateRealPanel();
  render();
}
function updateRealPanel() {
  const g = guardSt;
  if (!g) {
    $("realState").textContent = "读不到防护程序状态：" + (guardErr || "");
    $("realState").className = "gf-state warn";
    $("realFenceUse").textContent = "未知";
    $("realSync").replaceChildren(tagged("bad", "无法确认防护在用哪份围栏"));
    dogPose = null; escapePath = [];
    return;
  }
  $("realDry").textContent = g.dry_run ? "预演模式（不发运动指令）" : "";
  $("realState").textContent = g.state_text;
  $("realState").className = "gf-state " + (GUARD_CLASS[g.state] || "dim");
  const loc = g.localization || {};
  $("realLoc").textContent = `${loc.loc_status || "无"}（位姿 ${loc.pose_age_s == null ? "–" : loc.pose_age_s + " s"} 前）`;
  $("realPose").textContent = g.pose ? `(${fmt(g.pose.x)}, ${fmt(g.pose.y)})，朝向 ${Math.round(g.pose.yaw * 57.3)}°` : "定位不可用";
  const u = g.fences_in_use || {};
  $("realFenceUse").textContent = u.fences
    ? `${u.fences.length} 个，版本 ${u.revision}，来源 ${u.source_text}，获取于 ${hms(u.fetched_at)}` : "防护还没有拿到任何围栏";
  if (u.fences && u.revision === astarRev) {
    $("realSync").replaceChildren(tagged("ok", "与 A* 上保存的一致"));
  } else {
    const a = new Set(fences.map(fenceKey)), b = new Set((u.fences || []).map(fenceKey));
    const onlyA = fences.filter((f) => !b.has(fenceKey(f))).map((f) => f.name);
    const onlyB = (u.fences || []).filter((f) => !a.has(fenceKey(f))).map((f) => f.name);
    const parts = [tagged("bad", "防护在用的围栏与 A* 上保存的不一致"), ` （A* 版本 ${astarRev || "–"}）`];
    if (onlyA.length) parts.push(document.createElement("br"), "只在 A* 上：" + onlyA.join("、"));
    if (onlyB.length) parts.push(document.createElement("br"), "只在防护里：" + onlyB.join("、"));
    $("realSync").replaceChildren(...parts);
  }
  $("realEnabled").checked = g.enabled;
  $("realResume").checked = g.resume;
  $("realTask").textContent = g.task_text || "–";
  renderEvents($("realEvents"), (g.events || []).slice().reverse());
  dogPose = g.pose ? { x: g.pose.x, y: g.pose.y, yaw: g.pose.yaw, bad: ["lying", "escaping", "suspended"].includes(g.state) } : null;
  const inc = g.incident;
  escapePath = inc?.escape_path && g.state === "escaping" ? inc.escape_path : [];
  planPath = inc?.resume_path && g.state === "resuming" ? inc.resume_path.map((q) => px(...q)) : [];
}
function tagged(cls, text) { const s = document.createElement("span"); s.className = "gf-sync " + cls; s.textContent = text; return s; }
function renderEvents(box, events) {
  box.replaceChildren(...events.map((e) => {
    const d = document.createElement("div");
    if (e.kind === "warn") d.className = "warn";
    d.textContent = `${e.time} ${e.text}`;
    return d;
  }));
}

// ---------- 仿真联动 ----------
function showSimPanel() {
  $("simPanel").hidden = false;
  pollFrames();
  last.sim = 0;
  tick();
}
function closeSimPanel() {
  $("simPanel").hidden = true;
  clearTimeout(walkTimer);
  teleStop();
  if (!isReal()) { dogPose = null; escapePath = []; render(); }
}
async function pollSim() {
  try {
    const [pr, gr] = await Promise.all([simFetch("/pose"), simFetch("/guard")]);
    const p = await pr.json(), g = await gr.json();
    if (g.ok) {
      $("guardState").textContent = g.state_text;
      $("guardState").className = "gf-state " + (GUARD_CLASS[g.state] || "dim");
      $("guardToggle").checked = g.enabled;
      $("resumeToggle").checked = g.resume;
      $("taskText").textContent = g.task_text || "–";
      renderEvents($("guardEvents"), (g.events || []).slice(-6).reverse());
      const inc = g.incident;
      escapePath = inc?.escape_path && g.state === "escaping" ? inc.escape_path : [];
      if (inc?.resumed_walk && inc.resumed_walk !== shownResume) {
        shownResume = inc.resumed_walk;
        planPath = (inc.resume_path || []).map((q) => px(...q));
        $("walkStatus").textContent = `离开禁行区后续行（${inc.resumed_walk}）`;
        pollWalk();
      }
    }
    dogPose = p.ok ? { x: p.x, y: p.y, yaw: p.yaw, bad: g.ok && ["lying", "escaping", "suspended"].includes(g.state) } : null;
    render();
  } catch {
    $("guardState").textContent = "读不到仿真服务状态";
    $("guardState").className = "gf-state dim";
  }
}
async function pollWalk() {
  clearTimeout(walkTimer);
  try {
    const r = await simFetch("/walk");
    if (r.status === 404) { $("walkStatus").textContent = "仿真服务还没有行走记录"; return; }
    const d = await r.json();
    if (d.state === "running") {
      const last = d.last_status ? String(d.last_status).replace(/^\[|\]$/g, "") : "";
      $("walkStatus").textContent = `行走中 ${Math.round(d.elapsed_s)} s` + (last ? `（${last}）` : "");
      walkTimer = setTimeout(pollWalk, 3000);
      return;
    }
    const res = d.result;
    if (res?.legs) {
      $("walkStatus").textContent = "行走结束：" + res.legs.map((l) => `${l.name || l.id} ${l.reached ? "到达" : "未到达"}` +
        (l.position_error != null ? `（误差 ${l.position_error.toFixed(2)} m）` : "")).join("；");
    } else if (d.fell) {
      $("walkStatus").textContent = "行走结束：机器狗摔倒，可点「重启仿真器」";
    } else {
      $("walkStatus").textContent = "行走结束（退出码 " + d.exit_code + "）";
    }
  } catch {
    $("walkStatus").textContent = "读不到仿真服务状态，稍后重试…";
    walkTimer = setTimeout(pollWalk, 5000);
  }
}
async function submitWalk(plan) {
  pollFrames();
  $("walkStatus").textContent = "已把路线提交给仿真控制服务，正在启动仿真器（首次约需 10~30 秒）…";
  try {
    const d = await (await simFetch("/walk", { plan })).json();
    if (!d.ok) throw new Error(d.error || "提交失败");
    $("walkStatus").textContent = `行走已开始（${d.walk_id}）` + (d.simulator_auto_started ? "，仿真器是刚自动启动的，请稍候" : "");
    pollWalk();
  } catch (e) { $("walkStatus").textContent = "行走提交失败：" + e.message; }
}
async function setGuard(key, on, onMsg, offMsg) {
  if (needAdmin()) return;
  try {
    const d = await (await simFetch("/guard", { [key]: on })).json();
    toast(d[key] ? onMsg : offMsg);
  } catch (e) { toast("设置失败：" + e.message, true); }
}

// ---------- 手动控制：按住每 150 ms 发一次指令，松开发「停」；服务端 0.5 s 收不到指令也会自动停 ----------
async function sendTele(action) {
  if (teleBusy && action !== "stop") return;
  teleBusy = true;
  try {
    const r = await simFetch("/teleop", { action });
    const d = await r.json();
    if (!d.ok) {
      $("teleMsg").textContent = "不能手动控制：" + (d.error || "请求失败");
      if (r.status === 409) teleStop(false);
    } else if (action !== "stop") {
      $("teleMsg").textContent = (d.started ? "遥控程序启动中…" : "") + `${TELE_NAMES[action]}中` +
        (d.pose ? `，位置 (${fmt(d.pose.x)}, ${fmt(d.pose.y)})` : "");
    } else $("teleMsg").textContent = "已松开，机器狗停下";
  } catch (e) { $("teleMsg").textContent = "遥控请求失败：" + e.message; }
  finally { teleBusy = false; }
}
function teleStart(action) {
  if (!admin || teleAction === action) return;
  teleStop(false);
  teleAction = action;
  $("pad").querySelectorAll("button[data-act]").forEach((b) => b.classList.toggle("on", b.dataset.act === action));
  sendTele(action);
  teleTimer = setInterval(() => sendTele(action), 150);
}
function teleStop(send = true) {
  clearInterval(teleTimer); teleTimer = null;
  const was = teleAction; teleAction = null;
  root?.querySelectorAll(".gf-pad button[data-act]").forEach((b) => b.classList.remove("on"));
  if (send && was) sendTele("stop");
}

// ---------- 初始化与目标切换 ----------
function setFatal(msg) {
  $("fatal").hidden = !msg;
  $("fatal").textContent = msg || "";
}
function applyTarget() {
  $("targetBar").hidden = false;
  $("targetLabel").textContent = FRONT.targets[TARGET].label;
  $("targetBar").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.t === TARGET));
  const real = TARGET === "real";
  root.classList.toggle("real", real);
  $("realPanel").hidden = !real;
  $("planPanel").hidden = real;                       // 真机不提供路线测试（避免覆盖导航任务记录）
  if (real) closeSimPanel();
}
async function initialise() {
  initState = "loading";
  setFatal("");
  try {
    const c = await request(`${API}/config`);
    if (!c.targets) throw new Error("前端服务没有返回目标列表");
    FRONT = c;
    TARGET = localStorage.getItem("gf_target");
    if (!FRONT.targets[TARGET]) TARGET = FRONT.default;
    applyTarget();
    await loadMap();
    initState = "ready";
  } catch (e) {
    initState = "failed";
    $("mapTitle").textContent = "加载失败";
    setFatal("电子围栏服务不可用：" + e.message + "。页面稍后会自动重试。");
    setTimeout(() => { if (initState === "failed") initState = "idle"; }, 5000);
  }
}
async function loadMap() {
  const meta = await request(A("/map_meta"));
  Object.assign(S, { w: meta.image_size[0], h: meta.image_size[1], res: meta.resolution, lo: meta.lo });
  $("mapTitle").textContent = `地图 ${meta.map_id}/${meta.map_version}`;
  $("rangeXY").textContent = `x [${fmt(S.lo[0])}, ${fmt(S.lo[0] + S.w * S.res)}] · y [${fmt(S.lo[1])}, ${fmt(S.lo[1] + S.h * S.res)}] m`;
  $("gridInfo").textContent = `${S.w}×${S.h}，${S.res} m/格`;
  $("homeInfo").textContent = meta.home ? `home (${fmt(meta.home[0])}, ${fmt(meta.home[1])})` : "";
  const mapUrl = await blobUrl(A(`/map.png?v=${meta.map_id}-${meta.map_version}`));
  if ($("mapImg").src.startsWith("blob:")) URL.revokeObjectURL($("mapImg").src);
  $("mapImg").src = mapUrl;
  Object.assign($("mapInner").style, { width: S.w + "px", height: S.h + "px" });
  $("overlay").setAttribute("viewBox", `0 0 ${S.w} ${S.h}`);
  fitZoom();
  await loadFences();
}
function switchTarget(t) {
  if (t === TARGET || needAdmin()) return;
  const msg = t === "real" ? "切换到「真机」：之后画的围栏会保存到机器狗上，直接约束真狗。确定切换吗？"
                           : "切换到「仿真」：之后画的围栏只作用于 191 上的仿真环境。确定切换吗？";
  if (!confirm(msg)) return;
  localStorage.setItem("gf_target", t);
  closeSimPanel();
  TARGET = t; drawing = []; fences = []; planPath = []; escapePath = []; dogPose = null; guardSt = null;
  applyTarget();
  last.real = 0;
  loadMap().catch((e) => { setFatal("加载失败：" + e.message); });
}

// 后台定时检查：卡片可见时才初始化与轮询，隐藏或登出后停止，并松开手动控制
function tick() {
  if (!visible()) {
    if (teleAction) teleStop();
    return;
  }
  if (initState === "idle") initialise();
  if (initState !== "ready") return;
  const now = Date.now();
  const poll = (key, every, fn) => {
    if (inflight[key] || now - last[key] < every) return;
    inflight[key] = true;
    fn().finally(() => { inflight[key] = false; last[key] = Date.now(); });
  };
  if (!isReal() && !$("simPanel").hidden) {
    pollFrames();
    poll("sim", 900, pollSim);
  }
  if (isReal()) poll("real", 1900, pollReal);
}

function bind() {
  const wrap = $("mapWrap");
  wrap.addEventListener("wheel", (ev) => { ev.preventDefault(); setZoom(zoom * (ev.deltaY < 0 ? 1.25 : 0.8), ev.clientX, ev.clientY); }, { passive: false });
  wrap.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0 || ev.target.closest(".gf-zoom")) return;
    drag = { x: ev.clientX, y: ev.clientY, sl: wrap.scrollLeft, st: wrap.scrollTop, moved: false };
    wrap.setPointerCapture(ev.pointerId);
  });
  wrap.addEventListener("pointermove", (ev) => {
    updateCursor(ev);
    if (!drag) return;
    const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
    if (Math.hypot(dx, dy) > 4) drag.moved = true;
    wrap.scrollLeft = drag.sl - dx; wrap.scrollTop = drag.st - dy;
  });
  wrap.addEventListener("pointerup", (ev) => { if (!drag) return; const moved = drag.moved; drag = null; if (!moved) handleMapClick(ev); });
  wrap.addEventListener("pointercancel", () => { drag = null; });
  $("zoomIn").onclick = () => setZoom(zoom * 1.25);
  $("zoomOut").onclick = () => setZoom(zoom / 1.25);
  $("zoomReset").onclick = fitZoom;
  $("targetBar").querySelectorAll("button").forEach((b) => { b.onclick = () => switchTarget(b.dataset.t); });
  $("modeForbid").onclick = () => selectMode("forbid");
  $("modeAllow").onclick = () => selectMode("allow_only");
  $("undoBtn").onclick = () => { drawing.pop(); render(); };
  $("abortBtn").onclick = () => { drawing = []; render(); };
  $("saveBtn").onclick = async () => {
    if (needAdmin()) return;
    try {
      const data = await request(A("/geofence"), { points: drawing, mode, name: $("fenceName").value.trim() || null });
      drawing = []; $("fenceName").value = "";
      afterChange(data, data.message || "围栏已保存");
    } catch (e) { toast("保存失败：" + e.message, true); }
    render();
  };
  $("clearAllBtn").onclick = async () => {
    if (needAdmin()) return;
    if (isReal() && !confirm("确定清除真机上的全部围栏吗？清除后真狗不再受任何围栏约束。")) return;
    try { afterChange(await request(A("/geofence/clear"), {}), "已清除全部围栏"); }
    catch (e) { toast("清除失败：" + e.message, true); }
  };
  // 真机防护开关
  for (const [name, key] of [["realEnabled", "enabled"], ["realResume", "resume"]]) {
    $(name).onchange = async () => {
      const on = $(name).checked;
      if (needAdmin()) { $(name).checked = !on; return; }
      if (!on && !confirm(key === "enabled" ? "关闭后，真狗误入禁行区将不再自动趴下和离开。确定关闭吗？"
                                            : "关闭后，真狗离开禁行区后不再续行前往原目的地。确定关闭吗？")) { $(name).checked = true; return; }
      try {
        await request(`${API}/real/guard/config`, { [key]: on });
        toast((key === "enabled" ? "误入自动处置" : "离开后自动续行") + (on ? "已开启" : "已关闭（本次运行有效）"));
      } catch (e) { toast("设置失败：" + e.message, true); }
      pollReal();
    };
  }
  // 仿真
  $("openSimBtn").onclick = () => { if (needAdmin()) return; showSimPanel(); toast("仿真器没运行时，先点「重启仿真器」或规划一条路线（会自动启动）"); };
  $("simClose").onclick = closeSimPanel;
  $("resumeToggle").onchange = () => setGuard("resume", $("resumeToggle").checked, "已开启：离开禁行区后自动续行前往原目的地", "已关闭自动续行：离开禁行区后停在原地");
  $("guardToggle").onchange = () => setGuard("enabled", $("guardToggle").checked, "已开启：误入禁行区自动趴下并离开", "已关闭电子围栏防护（规划和行走的围栏约束不受影响）");
  $("godHand").onclick = async () => {
    if (needAdmin()) return;
    try {
      const d = await (await simFetch("/debug/god_hand", {})).json();
      if (!d.ok) throw new Error(d.error || "瞬移失败");
      toast(d.message);
    } catch (e) { toast("上帝之手：" + e.message, true); }
  };
  $("walkStop").onclick = async () => {
    if (needAdmin()) return;
    try { await simFetch("/walk/stop", {}); $("walkStatus").textContent = "已请求停止，机器狗先站稳"; }
    catch (e) { toast("停止请求失败：" + e.message, true); }
  };
  $("simRestart").onclick = async () => {
    if (needAdmin()) return;
    $("walkStatus").textContent = "正在重启仿真器（机器狗回出生位置）…";
    try {
      const d = await (await simFetch("/simulator/start", { restart: true })).json();
      $("walkStatus").textContent = d.ok ? (d.message || "仿真器已重启") : ("重启失败：" + (d.error || ""));
    } catch (e) { $("walkStatus").textContent = "重启请求失败：" + e.message; }
  };
  $("poseBtn").onclick = async () => {
    try {
      const d = await (await simFetch("/pose")).json();
      if (!d.ok) throw new Error(d.error || "读不到位姿");
      $("startXY").value = `${fmt(d.x)},${fmt(d.y)}`;
      toast(`已取仿真中机器狗位置 (${fmt(d.x)}, ${fmt(d.y)})`);
    } catch (e) { toast("取仿真位姿失败：" + e.message + "（仿真器可能没在运行，行走时会自动启动）", true); }
  };
  $("homeBtn").onclick = async () => {
    try {
      const meta = await request(A("/map_meta"));
      if (!meta.home) { toast("本地图没有 home 字段（原点即可站立）"); return; }
      $("startXY").value = `${fmt(meta.home[0])},${fmt(meta.home[1])}`;
      toast(`已填 home (${fmt(meta.home[0])}, ${fmt(meta.home[1])})`);
    } catch (e) { toast("读取 home 失败：" + e.message, true); }
  };
  $("planBtn").onclick = async () => {
    if (needAdmin()) return;
    const parse = (s) => {
      const [x, y] = s.replace(/[（()）]/g, "").split(/[，,]/).map(Number);
      if (!isFinite(x) || !isFinite(y)) throw new Error(`坐标「${s}」格式应为 x,y`);
      return [x, y];
    };
    try {
      const [sx, sy] = parse($("startXY").value), [gx, gy] = parse($("goalXY").value);
      const data = await request(A("/plan"), { start: { x: sx, y: sy }, goals: [{ x: gx, y: gy }] });
      planPath = data.legs.flatMap((leg) => leg.path.map((p) => px(...p)));
      $("planResult").textContent = `规划成功：全程 ${data.total_length} m，${data.legs.length} 段` +
        (data.warnings?.length ? "（有提示：" + data.warnings[0] + "）" : "");
      toast("路线已画在地图上（黄色），机器狗在仿真中沿路线行走");
      render();
      showSimPanel();
      submitWalk(data);
    } catch (e) {
      planPath = [];
      $("planResult").textContent = "规划失败：" + e.message;
      toast("规划失败：" + e.message, true);
      render();
    }
  };
  // 手动控制
  $("pad").querySelectorAll("button[data-act]").forEach((b) => {
    b.addEventListener("pointerdown", (ev) => { ev.preventDefault(); b.setPointerCapture(ev.pointerId); teleStart(b.dataset.act); });
    for (const t of ["pointerup", "pointercancel", "lostpointercapture"]) b.addEventListener(t, () => teleStop());
  });
  $("teleExit").onclick = async () => {
    teleStop(false);
    try { $("teleMsg").textContent = (await (await simFetch("/teleop/stop", {})).json()).message || "已退出手动控制"; }
    catch (e) { $("teleMsg").textContent = "退出失败：" + e.message; }
  };
  document.addEventListener("keydown", (ev) => {
    const act = TELE_KEYS[ev.key.toLowerCase()];
    if (!act || !visible() || $("simPanel").hidden || ev.target.closest?.("input, textarea, select")) return;
    ev.preventDefault();
    if (!ev.repeat) teleStart(act);
  });
  document.addEventListener("keyup", (ev) => { if (TELE_KEYS[ev.key.toLowerCase()] === teleAction) teleStop(); });
  window.addEventListener("blur", () => teleStop());
}

function applyAdmin() {
  if (!root) return;
  root.classList.toggle("readonly", !admin);
  root.querySelectorAll("[data-write]").forEach((n) => { n.disabled = !admin; });
  if (!admin) teleStop();
  if (S.res) render();
}

window.geofenceEditor = {
  mount(container) {
    if (root) return;
    root = container;
    root.classList.add("gf");
    root.innerHTML = TEMPLATE;
    R = Object.fromEntries([...root.querySelectorAll("[data-r]")].map((n) => [n.dataset.r, n]));
    bind();
    selectMode("forbid");
    applyAdmin();
    setInterval(tick, 1000);
    new ResizeObserver(() => { if (S.w && autoFit) fitZoom(); }).observe($("mapWrap"));
  },
  setAdmin(value) { const next = !!value; if (next !== admin) { admin = next; applyAdmin(); } },
  reset() { teleStop(); drawing = []; if (S.res) render(); },
};
})();
