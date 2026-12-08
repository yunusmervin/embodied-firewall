"use strict";
const by = id => document.getElementById(id);
const fmt = (value, digits = 3) => typeof value === "number" ? value.toFixed(digits) : "—";
let token = "", data = null, busy = false, firewallRequest = null;
const rejectionNames = {denied:"策略拒绝",expired:"过期指令拒绝",duplicate:"重复请求拒绝"};
const firewallCases = {
  default:{label:"默认拒绝",payload:{action:"status"}},
  speed:{label:"平移超限", payload:{action:"move",x:.40,y:0,yaw:0,duration_ms:900}},
  yaw:{label:"转向超限", payload:{action:"move",x:0,y:0,yaw:.80,duration_ms:900}},
  duration:{label:"时长超限", payload:{action:"move",x:.20,y:0,yaw:0,duration_ms:1500}},
};
const selected = () => data?.devices.find(device => device.id === by("device").value);
const devicePath = () => `/api/devices/${encodeURIComponent(selected().id)}`;
const eventClock = new Intl.DateTimeFormat("zh-CN", {
  timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit",
  hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"
});
function eventTime(stamp) {
  const date = new Date(stamp);
  if (!Number.isFinite(date.getTime())) return "—";
  const parts = Object.fromEntries(eventClock.formatToParts(date).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}

async function request(path, payload) {
  const options = {headers:{Authorization:`Bearer ${token}`}};
  if (payload !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const output = await response.json();
  if (!response.ok) throw new Error(output.detail || `HTTP ${response.status}`);
  return output;
}

function info(message, error = false) {
  by("feedback").textContent = message;
  by("feedback").classList.toggle("error", error);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, action) {
  const node = element("button", label, "secondary");
  node.type = "button";
  node.onclick = action;
  return node;
}

function list(id, items, render, empty) {
  by(id).replaceChildren(...(items.length ? items.map(render) : [element("p", empty, "empty")]));
}

function showTopology() {
  const gateway = data.gateway;
  by("gateway-name").textContent = gateway.id;
  by("gateway-health").textContent = `业务中心 API 已响应 · 网关${gateway.online ? "在线" : "离线"}`;
  by("robot-name").textContent = data.devices.find(item => item.managed)?.id || "—";
  by("active-version").textContent = gateway.confirmed?.policy_version ?? "—";
  for (const [id, name] of [["cloud-link", gateway.tls], ["robot-link", gateway.robot_tls]]) {
    by(id).textContent = name ? `${name} · 双向认证` : "未建立";
    by(id).classList.toggle("online", Boolean(name));
  }
}

const eventNames = {
  gateway_connected:"网关认证",gateway_disconnected:"网关断开",device_online:"设备上线",device_offline:"设备离线",
  device_registered:"设备注册",device_configured:"设备变更",command_result:"指令回执",gateway_management:"网关管理回执",
  certificate_staged:"证书入库",certificate_activated:"证书激活",certificate_revoked:"证书撤销",
  policy_drafted:"策略草稿",policy_applied:"策略生效",operator_rejected:"访问拒绝"
};
function showEvents() {
  by("event-list").replaceChildren(...data.events.map(event => {
    const row = element("tr");
    if (event.event === "command_result" && Object.hasOwn(rejectionNames, event.reason)) row.className = "blocked";
    const summary = [event.action, event.ok === undefined ? "" : event.ok ? "成功" : (rejectionNames[event.reason] ?? event.reason), event.request_id,
      event.version ? `v${event.version}` : ""].filter(Boolean).join(" · ") || event.device_id || "—";
    row.append(element("td", eventTime(event.timestamp)),
               element("td", eventNames[event.event] || event.event), element("td", summary));
    return row;
  }));
}

function activeRule() {
  const version = data.gateway.confirmed?.policy_version;
  const policy = data.policy_history.find(item => item.version === version && item.acknowledged);
  return policy?.rules.find(rule => rule.role === "cloud" && rule.subject === "cloud" && rule.target === selected()?.id);
}

function showPolicyOverview() {
  const version = data.gateway.confirmed?.policy_version;
  const recorded = data.policy_history.some(item => item.version === version && item.acknowledged);
  const rule = activeRule();
  by("policy-source").textContent = rule ? `网关已确认 v${version} · 参数来自已下发策略`
    : version == null ? "等待网关回执" : recorded ? `网关已确认 v${version} · 当前设备无授权规则`
      : `网关已确认 v${version} · 参数未回读`;
  by("policy-scope").textContent = rule ? `${rule.subject} → ${rule.target}` : "—";
  const names = {stand:"站立",crouch:"趴下",status:"查询",stop:"停止",move:"移动及转向"};
  by("policy-commands").textContent = rule ? rule.commands.map(command => names[command] || command).join("、")
    : recorded ? "无（默认拒绝）" : "—";
  by("policy-speed").textContent = rule ? `${rule.max_speed} m/s` : "—";
  by("policy-yaw").textContent = rule ? `${rule.max_yaw} rad/s` : "—";
  by("policy-duration").textContent = rule ? `${rule.max_duration_ms} ms` : "—";
}

function deniedCase(event) {
  if (event.action === "status") return "查询未获授权";
  const rule = activeRule();
  if (!rule) return "策略拒绝";
  if (event.speed_mps > rule.max_speed) return "平移超限";
  if (Math.abs(event.yaw_radps) > rule.max_yaw) return "转向超限";
  if (event.duration_ms > rule.max_duration_ms) return "时长超限";
  return "指令白名单或身份规则拒绝";
}

function defaultCheckReady() {
  const version = data.gateway.confirmed?.policy_version;
  const known = data.policy_history.some(policy => policy.version === version && policy.acknowledged);
  return known && !activeRule()?.commands.includes("status");
}

function showSecurityAcceptance() {
  const gateway = data.gateway;
  const link = value => value === "TLSv1.3" ? "TLS 1.3 双向认证已建立" : "未建立";
  by("mtls-evidence").textContent = `业务中心 ↔ RK3588：${link(gateway.tls)}。RK3588 ↔ Go2：${link(gateway.robot_tls)}。`;
  for (const reason of ["expired", "duplicate"]) {
    const result = data.events.find(event => event.event === "command_result" && event.reason === reason);
    by(`${reason}-evidence`).textContent = result
      ? `${eventTime(result.timestamp)} · ${rejectionNames[reason]} · ${result.request_id}`
      : "当前会话暂无此类回执";
  }
  const result = data.events.find(event => event.event === "command_result" &&
    event.device_id === selected()?.id && event.action === "status" && event.reason === "denied");
  by("default-check").textContent = result ? `最近一次拒绝 · ${result.request_id}`
    : defaultCheckReady() ? "可发起查询验收" : "请先下发不允许查询的策略";
}

function showFirewall() {
  showSecurityAcceptance();
  const event = firewallRequest
    ? data.events.find(item => item.event === "command_result" && item.request_id === firewallRequest)
    : data.events.find(item => item.event === "command_result" && item.reason === "denied");
  const verdict = by("firewall-verdict");
  by("firewall-version").textContent = `v${data.gateway.confirmed?.policy_version ?? "—"}`;
  document.querySelectorAll("[data-firewall-test]").forEach(node => {
    node.disabled = busy || !selected()?.online || !selected()?.enabled
      || (node.dataset.firewallTest === "default" && !defaultCheckReady());
  });
  if (!event || event.reason !== "denied") return;
  verdict.className = "verdict blocked";
  verdict.textContent = "已拦截";
  by("firewall-summary").textContent = "RK3588 策略拒绝；仿真端未执行";
  by("firewall-case").textContent = deniedCase(event);
  by("firewall-request").textContent = event.request_id;
  by("firewall-audit").textContent = "指令回执 · 策略拒绝";
}

function showDevice() {
  const device = selected();
  if (!device) return;
  const state = device.state;
  const entries = [
    ["状态", device.enabled ? device.online ? "在线" : "离线" : "已禁用"],
    ["位置 X", `${fmt(state?.position_m?.x)} m`],
    ["速度 X", `${fmt(state?.velocity_mps?.x)} m/s`],
    ["关节回传", state ? String(Object.keys(state.joint_positions_rad).length) : "—"],
  ];
  by("device-state").replaceChildren(...entries.flatMap(([name,value]) => [element("dt",name),element("dd",value)]));
  document.querySelectorAll("[data-command]").forEach(node => node.disabled = !device.online || !device.enabled || (!state && node.dataset.command !== "stop"));
  by("toggle-device").textContent = device.enabled ? "禁用设备" : "启用设备";
  const certificates = data.certificates.filter(cert => cert.device_id === device.id);
  by("demo-rotation").hidden = !data.demo_certificate || !device.managed;
  by("demo-switch").disabled = busy || !certificates.some(cert =>
    cert.fingerprint === data.demo_certificate && cert.status === "active" && !cert.expired);
  const hasActive = certificates.some(cert => cert.status === "active" && !cert.expired);
  const recovery = by("certificate-recovery");
  recovery.hidden = !device.managed || device.online;
  recovery.textContent = !hasActive
    ? "设备没有有效证书。恢复当前会话需为机器人配置新证书及对应私钥，再在此导入并激活新公钥证书，最后启用设备。临时演示也可重新启动整套验收会话。"
    : !device.enabled ? "设备已禁用。请确认机器人已配置当前生效证书，再启用设备。"
      : "设备尚未连接。请检查机器人是否使用当前生效证书。";
  by("toggle-device").disabled = !device.managed || (!device.enabled && !hasActive);
  by("certificate-form").querySelector("button").disabled = !device.managed;
  list("certificate-list", certificates, cert => {
    const row = element("div");
    const states = {active:"生效",staged:"待激活",superseded:"已替换",revoked:"已撤销"};
    row.append(element("strong", cert.expired ? "已过期" : states[cert.status]),
      element("small", `有效期至 ${cert.not_after.replace("T"," ").slice(0,19)} UTC`),
      element("small", cert.fingerprint));
    if (data.admin && device.managed && !cert.expired && ["staged","active"].includes(cert.status)) {
      const mode = cert.status === "staged" ? "activate" : "revoke";
      row.append(button(mode === "activate" ? "激活证书" : "撤销证书",
        () => work(() => request(`${devicePath()}/certificates/${cert.fingerprint}/${mode}`, {}))));
    }
    return row;
  }, "暂无证书");
}

function showPolicies() {
  list("policy-list", data.policy_history, policy => {
    const item = element("div");
    const rule = policy.rules[0];
    const current = data.gateway.confirmed?.policy_version === policy.version;
    const source = policy.rolled_from == null ? "" : ` · 恢复自 v${policy.rolled_from}`;
    item.append(element("strong", `v${policy.version} · ${current ? "当前生效" : policy.acknowledged ? "历史版本" : "草稿"}${source}`));
    if (rule) item.append(element("small", `${rule.target} · ${rule.max_speed} m/s · ${rule.commands.join(", ")}`));
    if (data.admin) {
      if (!policy.acknowledged) item.append(button(`下发 v${policy.version}`,
        () => work(() => request(`/api/policies/${policy.version}/apply`, {}))));
      else if (!current) item.append(button(`回滚至 v${policy.version} 内容`,
        () => work(() => request(`/api/policies/${policy.version}/rollback`, {}), `已恢复 v${policy.version} 的规则`)));
    }
    return item;
  }, "暂无本地策略版本");
}

async function refresh() {
  if (!token || busy) return;
  data = await request("/api/dashboard");
  by("identity").textContent = data.admin ? "管理员" : "操作员";
  by("login").hidden = true;
  by("workspace").hidden = false;
  document.querySelectorAll(".admin-only").forEach(node => node.hidden = !data.admin);
  by("policy-readonly").hidden = data.admin;
  const control = by("device");
  const previous = control.value;
  const target = data.devices.some(item => item.id === previous) ? previous : data.devices.find(item => item.managed)?.id;
  control.replaceChildren(...data.devices.map(device => {
    const option = element("option", `${device.label} · ${device.id}`);
    option.value = device.id;
    option.selected = device.id === target;
    return option;
  }));
  const gateway = data.gateway;
  const authenticated = [gateway.tls, gateway.robot_tls].filter(link => link === "TLSv1.3").length;
  by("screen-links").textContent = `${authenticated} / 2`;
  by("screen-policy").textContent = gateway.confirmed?.policy_version == null
    ? "—" : `v${gateway.confirmed.policy_version}`;
  const robot = data.devices.find(device => device.managed);
  by("screen-robot").textContent = !robot ? "—" : !robot.enabled ? "已禁用" : robot.online ? "在线" : "离线";
  by("screen-blocked").textContent = data.events.filter(event =>
    event.event === "command_result" && event.reason === "denied").length;
  by("rviz-share").hidden = data.rviz_stream === true;
  showTopology();
  showDevice();
  showPolicyOverview();
  showPolicies();
  showEvents();
  showFirewall();
}

async function work(action, message = "操作完成") {
  if (busy) return;
  busy = true;
  let outcome;
  try {
    outcome = await action();
    if (outcome?.ok === false) throw new Error(`网关拒绝：${outcome.error}`);
    info(outcome?.request_id ? `${message} · ${outcome.request_id}` : message);
  } catch (error) { info(error.message, true); }
  finally {
    busy = false;
    try { await refresh(); } catch (error) { info(error.message, true); }
  }
}

by("login").onsubmit = async event => {
  event.preventDefault();
  token = by("token").value.trim();
  by("token").value = "";
  try { await refresh(); info("已连接"); } catch (error) { token = ""; info(error.message, true); }
};
by("logout").onclick = () => {
  token = ""; data = null;
  by("workspace").hidden = true; by("login").hidden = false; by("identity").textContent = "未登录"; info("");
};
by("device").onchange = () => { showDevice(); showPolicyOverview(); showFirewall(); };
by("refresh").onclick = () => refresh().catch(error => info(error.message, true));
document.querySelectorAll("[data-firewall-test]").forEach(node => node.onclick = async () => {
  if (busy || !selected()?.online || !selected()?.enabled) return;
  if (node.dataset.firewallTest === "default" && !defaultCheckReady()) return;
  const test = firewallCases[node.dataset.firewallTest];
  busy = true;
  firewallRequest = "pending";
  document.querySelectorAll("[data-firewall-test]").forEach(button => button.disabled = true);
  const verdict = by("firewall-verdict");
  verdict.className = "verdict idle";
  verdict.textContent = "验证中";
  by("firewall-case").textContent = test.label;
  by("firewall-request").textContent = "—";
  by("firewall-audit").textContent = "等待回执";
  by("firewall-summary").textContent = `正在发送${test.label}指令并等待网关回执`;
  try {
    const result = await request(`/devices/${encodeURIComponent(selected().id)}/commands`,
      test.payload);
    firewallRequest = result.request_id;
    by("firewall-request").textContent = result.request_id;
    if (result.ok === false && result.error === "denied") {
      verdict.className = "verdict blocked";
      verdict.textContent = "已拦截";
      by("firewall-summary").textContent = "RK3588 策略拒绝；仿真端未执行";
      by("firewall-audit").textContent = "指令回执 · 策略拒绝";
    } else {
      verdict.className = "verdict warning";
      verdict.textContent = "未拦截";
      by("firewall-summary").textContent = result.ok ? "当前策略允许该指令" : `网关返回：${result.error}`;
      by("firewall-audit").textContent = result.ok ? "指令已执行" : result.error;
    }
  } catch (error) {
    verdict.className = "verdict warning";
    verdict.textContent = "验证失败";
    by("firewall-summary").textContent = error.message;
  } finally {
    busy = false;
    try { await refresh(); } catch (error) { info(error.message, true); }
  }
});
by("register").onsubmit = event => {
  event.preventDefault();
  work(async () => {
    const result = await request("/api/devices", {id:by("device-id").value,label:by("device-label").value});
    by("register").reset(); return result;
  }, "设备已注册");
};
by("toggle-device").onclick = () => work(() => request(`${devicePath()}/enabled`, {enabled:!selected().enabled}));
by("demo-switch").onclick = async () => {
  if (busy) return;
  const output = by("demo-switch-result");
  by("demo-switch").disabled = true;
  output.textContent = "等待 Go2 使用新证书重新认证并回传状态…";
  await work(async () => {
    try {
      const result = await request("/api/demo/robot-certificate/switch", {});
      output.textContent = result.ok
        ? `双向认证已恢复，查询成功 · ${result.request_id}`
        : `已重新认证，查询未通过：${result.error} · ${result.request_id}`;
      return result;
    } catch (error) {
      output.textContent = error.message;
      throw error;
    }
  }, "仿真证书切换完成");
};
by("certificate-form").onsubmit = event => {
  event.preventDefault();
  work(async () => {
    const result = await request(`${devicePath()}/certificates`, {pem:by("certificate-pem").value});
    by("certificate-pem").value = ""; return result;
  });
};
by("policy-form").onsubmit = event => {
  event.preventDefault();
  const rules = [{
    role:"cloud",subject:"cloud",target:selected().id,
    commands:new FormData(by("policy-form")).getAll("command"),
    max_speed:by("max-speed").valueAsNumber,max_yaw:by("max-yaw").valueAsNumber,
    max_duration_ms:by("max-duration").valueAsNumber,
  }];
  work(() => request("/api/policies", {rules}), "策略草稿已保存");
};
document.querySelectorAll("[data-command]").forEach(node => node.onclick = () => {
  const action = node.dataset.command;
  const payload = action === "move" ? {action,x:.25,y:0,yaw:0,duration_ms:900}
    : action === "turn-left" || action === "turn-right"
      ? {action:"move",x:0,y:0,yaw:action === "turn-left" ? .5 : -.5,duration_ms:900}
      : {action};
  work(() => request(`/devices/${encodeURIComponent(selected().id)}/commands`, payload), "指令已返回");
});
setInterval(() => refresh().catch(error => info(error.message, true)), 2000);


const fullscreenButton = by("fullscreen");
const fullscreenStatus = by("fullscreen-status");
fullscreenButton.onclick = async () => {
  fullscreenStatus.hidden = true;
  try {
    if (document.fullscreenElement) {
      await document.exitFullscreen();
    } else {
      await document.documentElement.requestFullscreen();
    }
  } catch {
    fullscreenStatus.textContent = "浏览器未切换，请按 F11";
    fullscreenStatus.hidden = false;
  }
};
document.addEventListener("fullscreenchange", () => {
  const active = Boolean(document.fullscreenElement);
  fullscreenButton.textContent = active ? "退出全屏" : "进入全屏";
  fullscreenButton.setAttribute("aria-pressed", String(active));
});


let rvizStream = null;
const shareButton = by("rviz-share");
const rvizVideo = by("rviz-video");
function stopRvizShare() {
  rvizStream?.getTracks().forEach(track => track.stop());
  rvizStream = null;
  rvizVideo.srcObject = null;
  by("rviz-frame").hidden = true;
  shareButton.textContent = "嵌入 RViz";
  by("rviz-status").textContent = "打开 RViz 后，点击「嵌入 RViz」并选择其窗口。";
}

shareButton.onclick = async () => {
  if (rvizStream) {
    stopRvizShare();
    return;
  }
  shareButton.disabled = true;
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: {displaySurface: "window", frameRate: {ideal: 20}}, audio: false,
      monitorTypeSurfaces: "exclude", selfBrowserSurface: "exclude"
    });
    const [track] = stream.getVideoTracks();
    if (track.getSettings().displaySurface !== "window" || !token) {
      stream.getTracks().forEach(item => item.stop());
      by("rviz-status").textContent = "请选择 RViz 应用窗口。";
      return;
    }
    rvizStream = stream;
    track.addEventListener("ended", stopRvizShare, {once:true});
    rvizVideo.srcObject = stream;
    by("rviz-frame").hidden = false;
    shareButton.textContent = "停止嵌入";
    by("rviz-status").textContent = "正在显示共享的仿真窗口";
  } catch (error) {
    by("rviz-status").textContent = error.name === "NotAllowedError"
      ? "未选择窗口。可再次点击并选择 RViz。"
      : "当前浏览器无法共享窗口，请使用 Windows Edge 打开 Dashboard。";
  } finally {
    shareButton.disabled = false;
  }
};
by("logout").addEventListener("click", stopRvizShare);
window.addEventListener("pagehide", stopRvizShare);


let rvizFrameUrl = null;
const liveRviz = by("rviz-live-image");

function clearRvizFrame() {
  if (rvizFrameUrl) URL.revokeObjectURL(rvizFrameUrl);
  rvizFrameUrl = null;
  liveRviz.hidden = true;
  liveRviz.removeAttribute("src");
}

async function pollRvizFrame() {
  const credential = token;
  if (!credential || !data?.rviz_stream) {
    clearRvizFrame();
    return;
  }
  try {
    const response = await fetch("/api/demo/rviz-frame", {
      headers:{Authorization:`Bearer ${credential}`}, cache:"no-store",
      signal:AbortSignal.timeout(2000)
    });
    if (!response.ok) throw new Error("RViz frame unavailable");
    const image = await response.blob();
    if (credential !== token) return;
    const next = URL.createObjectURL(image);
    liveRviz.src = next;
    liveRviz.hidden = false;
    if (rvizFrameUrl) URL.revokeObjectURL(rvizFrameUrl);
    rvizFrameUrl = next;
    by("rviz-status").textContent = "RViz 实时画面";
  } catch {
    if (credential !== token) return;
    clearRvizFrame();
    by("rviz-status").textContent = "等待 RViz 实时画面";
  }
}

async function updateRvizFrames() {
  await pollRvizFrame();
  window.setTimeout(updateRvizFrames, 240);
}
updateRvizFrames();
by("logout").addEventListener("click", clearRvizFrame);
window.addEventListener("pagehide", clearRvizFrame);
