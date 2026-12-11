"use strict";
const by = id => document.getElementById(id);
const fmt = (value, digits = 3) => typeof value === "number" ? value.toFixed(digits) : "—";
let token = "", data = null, busy = false, firewallRequest = null, reconnecting = false;
const rejectionNames = {denied:"策略拒绝",expired:"过期指令拒绝",duplicate:"重复请求拒绝",
  stop_latched:"停止锁存未解除",motion_not_ready:"本体未就绪，请确认站立且静止",
  motion_timeout:"移动超时，已请求停止",motion_stalled:"移动无进展，已请求停止",
  rotation_stalled:"转向阶段无进展，已请求停止",translation_stalled:"SDK 未观测到平移，已请求停止",
  motion_unconfirmed:"移动完成状态未确认，已请求停止",unavailable:"执行服务未能确认结果"};
const firewallCases = {
  default:{label:"默认拒绝",payload:{action:"status"}},
  speed:{label:"平移超限", payload:{action:"move",x:.40,y:0,yaw:0,duration_ms:900}},
  yaw:{label:"转向超限", payload:{action:"move",x:0,y:0,yaw:.80,duration_ms:900}},
  duration:{label:"时长超限", payload:{action:"move",x:.20,y:0,yaw:0,duration_ms:1500}},
};
const localDemo = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
const demoSession = "efw-demo-admin";
const motionCheckLabels = {verify_forward:"前进验证",verify_backward:"后退验证",verify_turn_left:"左转验证",verify_turn_right:"右转验证"};
const travel = {move:"move_forward", "move-back":"move_backward", "turn-left":"turn_left", "turn-right":"turn_right"};
const actionNames = {stand:"站立",crouch:"趴下",status:"查询",stop:"停止",move:"移动与转向",
  move_forward:"前进",move_backward:"后退",turn_left:"左转",turn_right:"右转",resume_motion:"解除停止锁存",...motionCheckLabels};
function showPolicyEditor(device) {
  const field = by("policy-actions");
  const key = JSON.stringify([device.id, data.gateway.confirmed?.policy_version, activeRule()]);
  if (field.dataset.key === key) return;
  field.dataset.key = key;
  const real = device.id === realGo2.id;
  const actions = ["stand","crouch","status","stop",...(real ? Object.values(travel) : ["move"])];
  const rule = activeRule();
  const defaults = rule?.commands ?? (data.policy_history.some(item => item.acknowledged && item.version === data.gateway.confirmed?.policy_version) ? [] : actions);
  field.replaceChildren(element("legend","允许指令"));
  for (const action of actions) {
    const input = document.createElement("input");
    Object.assign(input,{type:"checkbox",name:"command",value:action,checked:defaults.includes(action)});
    const label = document.createElement("label");
    label.append(input,actionNames[action]);
    field.append(label);
  }
  if (rule) {
    by("max-speed").value = rule.max_speed;
    by("max-yaw").value = rule.max_yaw;
    by("max-duration").value = rule.max_duration_ms;
  }
}
const realGo2 = {id:"go2-real", label:"Unitree Go2四组机器狗", online:false, enabled:false, managed:false};
const devices = () => data.devices.some(device => device.id === realGo2.id) ? data.devices : [...data.devices, realGo2];
const selected = () => data && devices().find(device => device.id === by("device").value);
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
  if (!response.ok) {
    const error = new Error(output.detail || `HTTP ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return output;
}

function refreshFailed(error) {
  if ([401, 403].includes(error.status)) {
    if (localDemo) sessionStorage.removeItem(demoSession);
    token = ""; data = null; reconnecting = false;
    by("workspace").hidden = true; by("login").hidden = false;
    by("identity").textContent = "未登录";
    info("登录会话已失效，请重新登录", true);
    return;
  }
  if (token) {
    reconnecting = true;
    info("连接暂时中断，正在自动重试", true);
  } else {
    info(error.message, true);
  }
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
  by("gateway-health").textContent = `业务中心 API 已响应 · 网关${gateway.online ? "在线" : "离线"}`;
  by("active-version").textContent = gateway.confirmed?.policy_version ?? "—";
  const links = [
    ["cloud-link", gateway.tls ? `${gateway.tls} · 双向认证` : null],
    ["robot-link", data.mode === "onboard"
      ? data.onboard_link ? "专用以太网 · 请求已认证" : null
      : gateway.robot_tls ? `${gateway.robot_tls} · 双向认证` : null],
  ];
  for (const [id, name] of links) {
    by(id).textContent = name || "未建立";
    by(id).classList.toggle("online", Boolean(name));
  }
}

const otaLabels = {
  verified:"校验通过 · 未安装", digest_mismatch:"已拦截 · 完整性校验失败",
  untrusted_signature:"已拦截 · 签名不可信", version_not_newer:"已拦截 · 版本回退"
};
const otaCases = {valid:"合法更新",tampered:"内容篡改",untrusted:"不可信签名",rollback:"旧版本回退"};
const eventNames = {
  ota_validation:"业务中心 OTA 演练",
  gateway_connected:"网关认证",gateway_disconnected:"网关断开",device_online:"设备上线",device_offline:"设备离线",
  device_registered:"设备注册",device_configured:"设备变更",command_result:"指令回执",gateway_management:"网关管理回执",
  certificate_staged:"证书入库",certificate_activated:"证书激活",certificate_revoked:"证书撤销",
  policy_drafted:"策略草稿",policy_applied:"策略生效",operator_rejected:"访问拒绝"
};
function showEvents() {
  by("event-list").replaceChildren(...data.events.map(event => {
    const row = element("tr");
    if (event.event === "command_result" && Object.hasOwn(rejectionNames, event.reason)) row.className = "blocked";
    if (event.event === "ota_validation" && event.ok === false) row.className = "blocked";
    const summary = event.event === "ota_validation"
      ? [otaCases[event.scenario], otaLabels[event.verdict], event.request_id].join(" · ")
      : [motionCheckLabels[event.action] ?? event.action, event.ok === undefined ? "" : event.ok ? "成功" : (rejectionNames[event.reason] ?? event.reason), event.request_id,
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
  by("policy-commands").textContent = rule ? rule.commands.map(command => actionNames[command] || command).join("、")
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
  const onboardDiagnostics = {
    online:"控制器状态在线", jetson_unreachable:"Jetson 认证应答不可用",
    sdk_unavailable:"Jetson 已认证 · SDK 不可用", controller_unavailable:"Jetson 已认证 · 控制器遥测不可用",
  };
  by("mtls-evidence").textContent = data.mode === "onboard"
    ? `上联：${link(gateway.tls)}。机内：${onboardDiagnostics[data.onboard_diagnostic] ?? "等待网关连接"}。`
    : `业务中心 ↔ 安全盒子：${link(gateway.tls)}。安全盒子 ↔ Go2：${link(gateway.robot_tls)}。`;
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
    node.hidden = data.mode === "onboard" && node.dataset.firewallTest !== "default";
    node.disabled = busy || !selected()?.online || !selected()?.enabled
      || (node.dataset.firewallTest === "default" && !defaultCheckReady());
  });
  if (!event || event.reason !== "denied") return;
  verdict.className = "verdict blocked";
  verdict.textContent = "已拦截";
  by("firewall-summary").textContent = data.mode === "onboard" ? "安全盒子已拒绝，真狗未执行" : "安全盒子已拒绝，仿真端未执行";
  by("firewall-case").textContent = deniedCase(event);
  by("firewall-request").textContent = event.request_id;
  by("firewall-audit").textContent = "指令回执 · 策略拒绝";
}

function showDevice() {
  const device = selected();
  if (!device) return;
  const state = device.state;
  const realSelected = device.id === realGo2.id;
  const deviceStatus = device.online && device.enabled ? "在线" : "离线";
  by("robot-platform-status").textContent = deviceStatus;
  by("robot-platform-status").classList.toggle("online", deviceStatus === "在线");
  const onboard = data.mode === "onboard";
  by("certificates").querySelector("details").hidden = onboard || !data.admin;
  by("certificate-form").hidden = onboard || !data.admin;
  by("certificate-list").hidden = onboard;
  by("simulation-auth-help").hidden = onboard;
  by("onboard-auth").hidden = !onboard;
  by("onboard-auth").textContent = data.onboard_link === "authenticated"
    ? "业务中心与安全盒子采用双向证书认证。Jetson 已通过签名请求认证。" : "等待 Jetson 签名认证回执";
  by("toggle-device").hidden = onboard;
  by("rviz-display").hidden = realSelected;
  by("go2-camera-display").hidden = !realSelected;
  by("rviz-share").hidden = realSelected || data.rviz_stream === true;
  by("policy-form").querySelector("button").disabled = device === realGo2;
  const entries = [
    ["状态", device === realGo2 ? "离线 · 待接入" : device.enabled ? deviceStatus : "已禁用"],
    ["位置 X", `${fmt(state?.position_m?.x)} m`],
    ["速度 X", `${fmt(state?.velocity_mps?.x)} m/s`],
    ["关节回传", state?.joint_positions_rad ? String(Object.keys(state.joint_positions_rad).length) : "—"],
  ];
  by("device-state").replaceChildren(...entries.flatMap(([name,value]) => [element("dt",name),element("dd",value)]));
  showPolicyEditor(device);
  const motion = state?.motion;
  const motionNote = by("go2-motion-note");
  motionNote.hidden = !realSelected || !data.go2_motion;
  const motionMessage = motion?.stop_latched ? (motion.stationary ? "保护停止已生效，请现场确认并由管理员恢复" : "停止已锁存，等待遥测确认静止")
    : motion?.ready_for_walk && motion.stationary ? "可执行实际移动"
    : motion?.standing === false ? "遥测尚未确认站立，位移按钮暂不可用"
    : "等待本体移动就绪";
  const diagnostics = motion && Number.isFinite(motion.body_height_m) && Number.isInteger(motion.marker)
    ? ` · 机身高度 ${Math.round(motion.body_height_m * 100)} cm · 状态标记 ${motion.marker}` : "";
  motionNote.textContent = motionMessage + diagnostics;
  document.querySelectorAll("[data-command]").forEach(node => {
    const action = node.dataset.command;
    if (action === "resume_motion") {
      node.hidden = !(realSelected && data.go2_motion && motion?.stop_latched);
      node.disabled = node.hidden || !device.online || !device.enabled || motion.stationary !== true;
      return;
    }
    if (realSelected && action === "stop") {
      node.disabled = !(data.go2_motion && data.gateway.online);
      return;
    }
    const permitted = !realSelected || action === "status" || Object.hasOwn(motionCheckLabels, action)
      || (data.go2_posture && ["stand", "crouch"].includes(action))
      || (data.go2_motion && ["move", "move-back", "turn-left", "turn-right"].includes(action));
    const travel = ["move", "move-back", "turn-left", "turn-right"].includes(action);
    const needsReady = realSelected && travel && (!motion?.ready_for_walk || !motion?.stationary);
    const latchedStand = realSelected && action === "stand" && motion?.stop_latched;
    node.disabled = !device.online || !device.enabled || !permitted || needsReady || latchedStand
      || (!state && action !== "stop");
  });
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
    if (rule) item.append(element("small", `${rule.target} · ${rule.max_speed} m/s · ${rule.commands.map(action => actionNames[action] ?? action).join("、")}`));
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
  if (reconnecting) {
    reconnecting = false;
    info("已重新连接");
  }
  by("identity").textContent = data.admin ? "管理员" : "操作员";
  by("login").hidden = true;
  by("workspace").hidden = false;
  document.querySelectorAll(".admin-only").forEach(node => node.hidden = !data.admin);
  by("policy-readonly").hidden = data.admin;
  by("ota-readonly").hidden = data.admin;
  const control = by("device");
  const previous = control.value;
  const inventory = devices();
  const target = inventory.some(item => item.id === previous) ? previous : data.devices.find(item => item.managed)?.id;
  control.replaceChildren(...inventory.map(device => {
    const option = element("option", device.id === realGo2.id ? realGo2.label : `${device.label} · ${device.id}`);
    option.value = device.id;
    option.selected = device.id === target;
    return option;
  }));
  const peer = localDemo && data.admin && sessionStorage.getItem("efw-peer");
  if (peer && /^http:\/\/127\.0\.0\.1:\d+$/.test(peer)) {
    if (data.mode !== "onboard") control.querySelector('option[value="go2-real"]')?.remove();
    control.add(new Option(data.mode === "onboard" ? "Go2 仿真 · RViz" : realGo2.label, "peer-scene"));
  }
  const gateway = data.gateway;
  const authenticated = [gateway.tls, gateway.robot_tls].filter(link => link === "TLSv1.3").length;
  const onboard = data.mode === "onboard";
  by("screen-links").textContent = onboard ? `${Number(gateway.tls === "TLSv1.3")} / 1` : `${authenticated} / 2`;
  by("screen-robot-label").textContent = onboard ? "Go2 真机状态" : "Go2 仿真状态";
  by("screen-policy").textContent = gateway.confirmed?.policy_version == null
    ? "—" : `v${gateway.confirmed.policy_version}`;
  const robot = data.devices.find(device => device.managed);
  by("screen-robot").textContent = !robot ? "—" : !robot.enabled ? "已禁用"
    : (onboard ? data.controller === "online" : robot.online) ? "在线" : "离线";
  by("screen-blocked").textContent = data.events.filter(event =>
    event.event === "command_result" && event.reason === "denied").length;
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
    if (outcome?.ok === false) throw new Error(rejectionNames[outcome.error] ?? outcome.error);
    info(outcome?.request_id ? `${message} · ${outcome.request_id}` : message);
  } catch (error) { info(error.message, true); }
  finally {
    busy = false;
    try { await refresh(); } catch (error) { refreshFailed(error); }
  }
}

by("login").onsubmit = async event => {
  event.preventDefault();
  token = by("token").value.trim();
  by("token").value = "";
  try {
    await refresh();
    if (localDemo && data?.admin && (data.rviz_stream || data.mode === "onboard")) sessionStorage.setItem(demoSession, token);
    info("已连接");
  } catch (error) { refreshFailed(error); }
};
by("logout").onclick = () => {
  if (localDemo) sessionStorage.removeItem(demoSession);
  token = ""; data = null; reconnecting = false;
  by("workspace").hidden = true; by("login").hidden = false; by("identity").textContent = "未登录"; info("");
};
by("device").onchange = () => {
  if (by("device").value === "peer-scene") {
    if (busy) {
      by("device").value = data.mode === "onboard" ? "go2-real" : "go2-sim";
      info("当前操作完成后可切换设备", true);
      return;
    }
    by("workspace").inert = true;
    location.replace(sessionStorage.getItem("efw-peer"));
    return;
  }
  showDevice(); showPolicyOverview(); showFirewall();
};
by("refresh").onclick = () => refresh().catch(refreshFailed);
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
      by("firewall-summary").textContent = data.mode === "onboard" ? "安全盒子已拒绝，真狗未执行" : "安全盒子已拒绝，仿真端未执行";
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
    try { await refresh(); } catch (error) { refreshFailed(error); }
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
  if (selected() === realGo2) return;
  const current = data.policy_history.find(item => item.acknowledged && item.version === data.gateway.confirmed?.policy_version);
  const rules = [...(current?.rules ?? []).filter(rule => !(rule.role === "cloud" && rule.subject === "cloud" && rule.target === selected().id)), {
    role:"cloud",subject:"cloud",target:selected().id,
    commands:[...new FormData(by("policy-form")).getAll("command"),
      ...(activeRule()?.commands.filter(action => action === "resume_motion" || Object.hasOwn(motionCheckLabels, action)) ?? [])],
    max_speed:by("max-speed").valueAsNumber,max_yaw:by("max-yaw").valueAsNumber,
    max_duration_ms:by("max-duration").valueAsNumber,
  }];
  work(() => request("/api/policies", {rules}), "策略草稿已保存");
};
document.querySelectorAll("[data-command]").forEach(node => node.onclick = async () => {
  const action = node.dataset.command;
  const real = selected()?.id === realGo2.id;
  const path = `/devices/${encodeURIComponent(selected().id)}/commands`;
  if (real && action === "stop") {
    try {
      const result = await request(path, {action:"stop"});
      if (!result.ok) throw new Error(result.error);
      info(`SDK 已确认停止请求 · ${result.request_id}`);
    } catch (error) {
      info(`停止未确认 · ${error.message}`, true);
    }
    return;
  }
  const payload = real && Object.hasOwn(travel, action) ? {action:travel[action]}
    : action === "move" || action === "move-back" ? {action:"move",x:action === "move" ? .25 : -.25,y:0,yaw:0,duration_ms:900}
    : action === "turn-left" || action === "turn-right"
      ? {action:"move",x:0,y:0,yaw:action === "turn-left" ? .5 : -.5,duration_ms:900}
      : {action};
  const message = Object.hasOwn(motionCheckLabels, action) ? "SDK 验证通过 · 未发送运动指令"
    : real && ["stand", "crouch"].includes(action) ? "SDK 已受理，实际姿态以遥测为准"
    : real && Object.hasOwn(travel, action) ? "动作完成 · 已观测到静止" : "指令已返回";
  if (busy) { info("上一条操作正在执行，请稍候", true); return; }
  info("正在发送" + node.textContent + "指令");
  work(() => request(path, payload), message);
});
setInterval(() => refresh().catch(refreshFailed), 2000);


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
  if (!credential || !data?.rviz_stream || selected()?.id === realGo2.id) {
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
    if (credential !== token || selected()?.id === realGo2.id) return;
    const next = URL.createObjectURL(image);
    liveRviz.src = next;
    liveRviz.hidden = false;
    if (rvizFrameUrl) URL.revokeObjectURL(rvizFrameUrl);
    rvizFrameUrl = next;
    by("rviz-status").textContent = "RViz 实时画面";
  } catch {
    if (credential !== token || selected()?.id === realGo2.id) return;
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


document.querySelectorAll("[data-ota]").forEach(button => {
  button.onclick = async () => {
    if (busy || !data?.admin) return;
    const controls = document.querySelectorAll("[data-ota]");
    controls.forEach(control => control.disabled = true);
    const output = by("ota-result");
    output.textContent = "正在校验…";
    try {
      await work(async () => {
        try {
          const result = await request(`/api/demo/ota/${button.dataset.ota}`, {});
          output.textContent = `${otaLabels[result.verdict]}。当前 v${result.current_version} · 候选 v${result.candidate_version} · 演练后 v${result.installed_version} · 请求 ID ${result.request_id}`;
          return {request_id: result.request_id};
        } catch (error) {
          output.textContent = `校验请求失败：${error.message}`;
          throw error;
        }
      }, "OTA 样例已校验");
    } finally {
      controls.forEach(control => control.disabled = false);
    }
  };
});


if (localDemo) {
  token = sessionStorage.getItem(demoSession) || "";
  if (token) {
    by("identity").textContent = "正在恢复会话";
    refresh().catch(refreshFailed);
  }
}

const gatewayBoardView = by("gateway-board-view");
gatewayBoardView.onclick = () => {
  const image = gatewayBoardView.querySelector("img");
  const showBack = image.alt.endsWith("正面");
  const side = showBack ? "背面" : "正面";
  const nextSide = showBack ? "正面" : "背面";
  image.src = showBack ? "/static/hardware/security-box-back.svg?v=board-6" : "/static/hardware/security-box.svg?v=board-6";
  image.alt = `安全盒子电路板${side}`;
  gatewayBoardView.querySelector("span").textContent = `查看${nextSide}`;
  gatewayBoardView.setAttribute("aria-label", `查看安全盒子电路板${nextSide}`);
};

const go2CameraImage = by("go2-camera-image");
let go2CameraUrl;
function clearGo2Camera() {
  if (go2CameraUrl) URL.revokeObjectURL(go2CameraUrl);
  go2CameraUrl = undefined;
  go2CameraImage.hidden = true;
  go2CameraImage.removeAttribute("src");
}

async function updateGo2Camera() {
  const credential = token;
  const viewingCamera = () => credential && credential === token && selected()?.id === realGo2.id;
  if (!viewingCamera() || !data?.go2_camera) {
    clearGo2Camera();
    by("go2-camera-status").textContent = "真狗摄像头待接入";
  } else {
    try {
      const response = await fetch("/api/go2/camera-frame", {
        headers:{Authorization:`Bearer ${credential}`}, cache:"no-store",
        signal:AbortSignal.timeout(2000)
      });
      if (!response.ok) throw new Error("camera frame unavailable");
      const frame = await response.blob();
      if (viewingCamera()) {
        clearGo2Camera();
        go2CameraUrl = URL.createObjectURL(frame);
        go2CameraImage.src = go2CameraUrl;
        go2CameraImage.hidden = false;
        by("go2-camera-status").textContent = "Go2 前视摄像头 · 实时";
      }
    } catch {
      if (viewingCamera()) {
        clearGo2Camera();
        by("go2-camera-status").textContent = "摄像头连接中断，正在自动重试";
      }
    }
  }
  window.setTimeout(updateGo2Camera, 300);
}
updateGo2Camera();
by("logout").addEventListener("click", clearGo2Camera);
window.addEventListener("pagehide", clearGo2Camera);
