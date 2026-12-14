"use strict";
const by = id => document.getElementById(id);
const fmt = (value, digits = 3) => typeof value === "number" ? value.toFixed(digits) : "—";
let token = "", data = null, busy = false, firewallRequest = null, reconnecting = false;
const rejectionNames = {denied:"策略拒绝",expired:"过期指令拒绝",duplicate:"重复请求拒绝",
  stop_latched:"停止锁存未解除",motion_not_ready:"本体未就绪，请确认站立且静止",
  motion_timeout:"移动超时，已请求停止",motion_stalled:"移动无进展，已请求停止",
  rotation_stalled:"转向阶段无进展，已请求停止",translation_stalled:"SDK 未观测到平移，已请求停止",
  motion_unconfirmed:"移动完成状态未确认，已请求停止",unavailable:"执行服务未能确认结果"};
const forbiddenCases = {
  stretch:{label:"懒腰",action:"stretch"}, hello:{label:"握手",action:"hello"},
  heart:{label:"比心",action:"heart"}, content:{label:"拜年",action:"content"},
  front_jump:{label:"前跳",action:"front_jump"}, sit:{label:"坐下",action:"sit"},
  front_pounce:{label:"扑人",action:"front_pounce"},
};
const demoActions = Object.values(forbiddenCases).map(test => test.action);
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
  move_forward:"前进",move_backward:"后退",turn_left:"左转",turn_right:"右转",resume_motion:"解除停止锁存",...motionCheckLabels,
  ...Object.fromEntries(Object.entries(forbiddenCases).map(([name, test]) => [test.action, test.label]))};
function showPolicyEditor(device) {
  const field = by("policy-actions");
  const key = JSON.stringify([device.id, data.gateway.confirmed?.policy_version, activeRule()]);
  if (field.dataset.key === key) return;
  field.dataset.key = key;
  const real = device.id === realGo2.id;
  const whitelistActions = ["stand","crouch","status","stop",...(real ? Object.values(travel) : ["move"])];
  const rule = activeRule();
  const defaults = rule?.commands ?? [];
  field.replaceChildren(element("legend","允许执行的指令"));
  for (const [kind, actions] of [["whitelist", whitelistActions], ["blacklist", real ? demoActions : []]]) {
    if (!actions.length) continue;
    const row = document.createElement("div");
    row.className = `policy-action-row ${kind}`;
    for (const action of actions) {
      const input = document.createElement("input");
      Object.assign(input,{type:"checkbox",name:"command",value:action,checked:defaults.includes(action)});
      const label = document.createElement("label");
      label.append(input,actionNames[action]);
      row.append(label);
    }
    field.append(row);
  }
  if (rule) {
    by("max-speed").value = rule.max_speed;
    by("max-yaw").value = rule.max_yaw;
    by("max-duration").value = rule.max_duration_ms;
  }
}
const realGo2 = {id:"go2-real", label:"Unitree Go2 · 真狗", online:false, enabled:false, managed:false};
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

window.efwToken = () => token;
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
    window.otaPanel?.reset(); by("ota-review").hidden = true; by("ota-validation").hidden = true; token = ""; data = null; reconnecting = false;
    by("workspace").hidden = true; by("login").hidden = false;
    by("identity").textContent = "未登录";
    by("fullscreen").hidden = true; by("logout").hidden = true;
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

// Keep protocol IDs and option values intact. Translate only text presented to users.
function displayName(value) {
  return String(value).replace(/(?<![a-z0-9])rk[-_ ]?3588(?![a-z0-9])(?:\s*(?:具身)?防火墙)?/gi, "具身防火墙")
    .replace(/(?<![a-z0-9])wsl2?(?![a-z0-9])(?:\s*(?:业务中心|服务中心|数据中心))?/gi, "数据中心");
}

function info(message, error = false) {
  for (const id of ["feedback", "behavior-feedback"]) {
    by(id).textContent = displayName(message);
    by(id).classList.toggle("error", error);
  }
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = displayName(text);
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

function showTopology(gateway, onboard) {
  by("gateway-health").textContent = `管理中心已连接 · 网关${gateway.online ? "在线" : "离线"}`;
  by("active-version").textContent = gateway.confirmed?.policy_version ?? "—";
  const links = [
    ["cloud-link", gateway.tls ? `${gateway.tls} · 双向认证` : null],
    ["robot-link", onboard
      ? data.onboard_link === "authenticated" ? "机内以太网 · 请求签名认证" : null
      : gateway.robot_tls ? `仿真 TCP 链路 · ${gateway.robot_tls} 双向认证` : null],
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
  warehouse_zone:"本地围栏判定",multimodal_verified:"本机样本校验",
  ota_validation:"数据中心 OTA 演练",
  gateway_connected:"网关认证",gateway_disconnected:"网关断开",device_online:"设备上线",device_offline:"设备离线",
  device_registered:"设备注册",device_configured:"设备变更",command_result:"指令回执",gateway_management:"网关管理回执",
  certificate_staged:"证书入库",certificate_activated:"证书激活",certificate_revoked:"证书撤销",
  policy_drafted:"策略草稿",policy_applied:"策略生效",operator_rejected:"访问拒绝"
};
function showEvents() {
  const rows = by("event-list");
  const scroller = rows.closest(".table-wrap");
  const scrollTop = scroller.scrollTop;
  scroller.style.maxHeight = "none";
  rows.replaceChildren(...data.events.map(event => {
    const row = element("tr");
    if (event.event === "command_result" && Object.hasOwn(rejectionNames, event.reason)) row.className = "blocked";
    if (event.event === "ota_validation" && event.ok === false) row.className = "blocked";
    const summary = event.event === "geo_simulation"
      ? ["围栏仿真", event.state, event.action, "v"+event.version].join(" · ")
      : event.event === "security_lab" ? "安全演练 · "+event.action
      : event.event === "ota_validation"
      ? [otaCases[event.scenario], otaLabels[event.verdict], event.request_id].join(" · ")
      : [actionNames[event.action] ?? event.action, event.ok === undefined ? "" : event.ok ? "成功" : (rejectionNames[event.reason] ?? event.reason), event.request_id,
      event.version ? `v${event.version}` : ""].filter(Boolean).join(" · ") || event.device_id || "—";
    row.append(element("td", eventTime(event.timestamp)),
               element("td", eventNames[event.event] || event.event), element("td", summary));
    return row;
  }));
  scroller.scrollTop = 0;
  const tenth = rows.children[9];
  scroller.style.maxHeight = data.events.length > 10
    ? `${Math.ceil(tenth.getBoundingClientRect().bottom - scroller.getBoundingClientRect().top + 2)}px`
    : "none";
  scroller.scrollTop = scrollTop;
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
  by("policy-blacklist").textContent = !recorded ? "—" : Object.values(forbiddenCases)
    .filter(test => !rule?.commands.includes(test.action)).map(test => test.label).join("、") || "无";
  by("policy-commands").textContent = rule ? rule.commands.map(command => actionNames[command] || command).join("、")
    : recorded ? "无（默认拒绝）" : "—";
  by("policy-speed").textContent = rule ? `${rule.max_speed} m/s` : "—";
  by("policy-yaw").textContent = rule ? `${rule.max_yaw} rad/s` : "—";
  by("policy-duration").textContent = rule ? `${rule.max_duration_ms} ms` : "—";
}

function deniedCase(event) {
  if (event.action === "status") return "查询未获授权";
  if (Object.hasOwn(forbiddenCases, event.action)) return `黑名单指令 · ${forbiddenCases[event.action].label}`;
  const rule = activeRule();
  if (!rule || !rule.commands.includes(event.action)) return "指令未获授权";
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
    : `数据中心 ↔ 安全盒子：${link(gateway.tls)}。安全盒子 ↔ Go2：${link(gateway.robot_tls)}。`;
  const result = data.events.find(event => event.event === "command_result" &&
    event.device_id === selected()?.id && event.action === "status" && event.reason === "denied");
  by("default-check").textContent = result ? `最近一次拒绝 · ${result.request_id}`
    : defaultCheckReady() ? "可验证查询权限" : "暂无查询拦截记录";
}

let lastDenialSeq;
let denialFlash;

function showGatewayAudit(denied) {
  const audit = by("firewall-audit");
  audit.textContent = denied ? "网关拒绝" : "暂无拒绝回执";
  // Initial history and repeated polling must not replay an earlier denial.
  const seq = denied?.seq ?? 0;
  const highlight = Boolean(denied) && !data.events.some(item =>
    item.event === "command_result" && item.device_id === denied.device_id &&
    item.seq > seq && item.ok === true);
  audit.classList.toggle("denial-active", highlight);
  if (!highlight) denialFlash?.cancel();
  if (highlight && lastDenialSeq !== undefined && seq > lastDenialSeq) {
    denialFlash?.cancel();
    denialFlash = audit.animate([
      {transform:"scale(1.5)", opacity:1},
      {transform:"scale(1.5)", opacity:0.38},
      {transform:"scale(1.5)", opacity:1},
    ], {duration:1000, iterations:7});
  }
  lastDenialSeq = Math.max(lastDenialSeq ?? 0, seq);
}

function showFirewall() {
  showSecurityAcceptance();
  const onboard = data.mode === "onboard";
  by("firewall-title").textContent = onboard ? "网关策略执行" : "具身防火墙策略验证";
  by("firewall-tests").hidden = selected()?.id !== (onboard ? realGo2.id : "go2-sim");
  by("firewall-case-label").textContent = onboard ? "最近拦截" : "验证项目";
  const event = firewallRequest
    ? data.events.find(item => item.event === "command_result" && item.request_id === firewallRequest)
    : data.events.find(item => item.event === "command_result" && item.reason === "denied");
  const verdict = by("firewall-verdict");
  const version = data.gateway.confirmed?.policy_version;
  by("firewall-version").textContent = version == null ? "—" : "v" + version;
  document.querySelectorAll("#firewall-tests [data-firewall-test]").forEach(node => {
    node.disabled = busy || !selected()?.enabled || (onboard ? !data.gateway.online : !selected()?.online);
    node.title = onboard ? "当前策略禁止通用移动，网关将拦截并记录该指令" : "";
  });
  if (data.security_lab && !onboard) {
    const latest = data.events.find(item=>item.event==="command_result" && item.device_id===selected()?.id);
    by("firewall-title").textContent="网关策略与执行回执";
    by("firewall-case-label").textContent="最近指令";
    by("firewall-case").textContent=latest?(actionNames[latest.action]||latest.action):"—";
    by("firewall-request").textContent=displayName(latest?.request_id||"—");
    by("firewall-audit").textContent=latest?eventTime(latest.timestamp):"—";
    verdict.textContent=!data.gateway.online?"网关离线":data.gateway.confirmed?.policy_version==null?"等待策略回执":"策略已确认";
    by("firewall-summary").textContent=!latest?"等待首条控制指令":latest.ok?"已收到本体执行成功回执":(rejectionNames[latest.reason]||"未确认执行成功");
    return;
  }
  if (onboard) {
    const denied = data.events.find(item => item.event === "command_result" && item.reason === "denied"
      && item.device_id === selected()?.id);
    verdict.className = "verdict idle";
    verdict.textContent = !data.gateway.online ? "网关离线"
      : data.gateway.confirmed?.policy_version == null ? "等待策略回执" : "策略已确认";
    by("firewall-summary").textContent = denied
      ? "网关已拦截最近一次违规指令，本体未执行。" : "近期暂无指令被拦截。";
    by("firewall-case").textContent = denied ? `${actionNames[denied.action] ?? denied.action} · ${deniedCase(denied)}` : "—";
    by("firewall-request").textContent = displayName(denied?.request_id ?? "—");
    showGatewayAudit(denied);
    const defaultButton = document.querySelector('[data-firewall-test="default"]');
    defaultButton.disabled = busy || !selected()?.online || !selected()?.enabled || !defaultCheckReady();
    return;
  }
  document.querySelectorAll("[data-firewall-test]").forEach(node => {
    node.disabled = busy || !selected()?.online || !selected()?.enabled
      || (node.dataset.firewallTest === "default" && !defaultCheckReady());
  });
  if (!event || event.reason !== "denied") return;
  verdict.className = "verdict blocked";
  verdict.textContent = "已拦截";
  by("firewall-summary").textContent = data.mode === "onboard" ? "安全盒子已拒绝，真狗未执行" : "安全盒子已拒绝，仿真端未执行";
  by("firewall-case").textContent = deniedCase(event);
  by("firewall-request").textContent = displayName(event.request_id);
  by("firewall-audit").textContent = "指令回执 · 策略拒绝";
}

function commandPayload(action, real) {
  return real && Object.hasOwn(travel, action) ? {action:travel[action]}
    : action === "move" || action === "move-back" ? {action:"move",x:action === "move" ? .25 : -.25,y:0,yaw:0,duration_ms:900}
    : action === "turn-left" || action === "turn-right"
      ? {action:"move",x:0,y:0,yaw:action === "turn-left" ? .5 : -.5,duration_ms:900}
      : {action};
}

function policyRestriction(action, real, rule) {
  const payload = commandPayload(action, real);
  if (!rule?.commands.includes(payload.action)) return "当前生效策略未授权";
  if (payload.action === "move" && (Math.hypot(payload.x, payload.y) > rule.max_speed ||
      Math.abs(payload.yaw) > rule.max_yaw || payload.duration_ms > rule.max_duration_ms)) {
    return "指令参数超出生效策略上限";
  }
  return "";
}

function commandRestriction(action, real, device) {
  if (!data.gateway.online) return "网关离线";
  if (real && action === "stop") return data.go2_motion ? "" : "当前会话未开放运动控制";
  if (!device.enabled || !device.online) return "设备已禁用或离线";
  if (real && action !== "status") {
    if (["stand", "crouch"].includes(action)) {
      if (!data.go2_posture) return "当前会话未开放姿态控制";
    } else if (!data.go2_motion) return "当前会话未开放运动控制";
  }
  if (action !== "stop" && (!device.state || (real && data.controller !== "online"))) return "等待设备实时状态";
  const motion = device.state?.motion;
  if (real && action === "stand" && motion?.stop_latched) return "保护停止尚未解除";
  if (real && action === "resume_motion" && !motion?.stationary) return "等待确认静止";
  if (real && (Object.hasOwn(travel, action) || demoActions.includes(action)) &&
      (!motion?.ready_for_walk || !motion?.stationary)) return "等待本体就绪并静止";
  return "";
}

function showDevice(device, deviceStatus, bound) {
  const state = device.state;
  const realSelected = device.id === realGo2.id;
  by("go2-demo-group").hidden = !(realSelected && bound && data.admin);
  const deviceName = realSelected ? "Unitree Go2" : device.id === "go2-sim" ? "Go2 仿真" : device.label || device.id;
  by("current-device-title").textContent = `当前设备：${displayName(deviceName)}`;

  by("robot-platform-status").textContent = deviceStatus;
  by("robot-platform-status").classList.toggle("online", deviceStatus === "在线");
  const onboard = data.mode === "onboard";
  by("certificates").querySelector("details").hidden = onboard || !data.admin;
  by("certificate-form").hidden = onboard || !data.admin;
  by("certificate-list").hidden = onboard;
  by("simulation-auth-help").hidden = onboard;
  by("ota-actions").closest("details").hidden = onboard;
  by("onboard-auth").hidden = !onboard;
  by("onboard-auth").textContent = data.onboard_link === "authenticated"
    ? "数据中心与安全盒子采用双向证书认证。Jetson 已通过签名请求认证。" : "等待本体返回身份认证结果";
  by("toggle-device").hidden = onboard || !bound;
  by("rviz-display").hidden = realSelected || !bound;
  by("go2-camera-display").hidden = !realSelected;
  by("rviz-share").hidden = !bound || realSelected || data.rviz_stream === true;
  by("policy-form").querySelector("button").disabled = device === realGo2;
  const entries = [
    ["状态", deviceStatus],
    ["位置 X", `${fmt(state?.position_m?.x)} m`],
    ["速度 X", `${fmt(state?.velocity_mps?.x)} m/s`],
    ["关节回传", state?.joint_positions_rad ? String(Object.keys(state.joint_positions_rad).length) : "—"],
  ];
  by("device-state").replaceChildren(...entries.map(([name,value]) => {
    const item = document.createElement("div");
    item.className = "device-metric";
    item.append(element("dt",name),element("dd",value));
    return item;
  }));
  if (!bound) {
    by("firewall-tests").hidden = true;
    by("go2-motion-note").hidden = true;
    by("resume-latched").hidden = true;
    document.querySelectorAll("[data-command]").forEach(node => node.disabled = true);
    return;
  }
  showPolicyEditor(device);
  const motion = state?.motion;
  const motionNote = by("go2-motion-note");
  motionNote.hidden = !realSelected;
  const motionMessage = motion?.stop_latched ? (motion.stationary ? "保护停止已生效，请现场确认并由管理员恢复" : "停止已锁存，等待遥测确认静止")
    : motion?.ready_for_walk && motion.stationary ? "可执行实际移动"
    : motion?.standing === false ? "遥测尚未确认站立，位移按钮暂不可用"
    : "等待本体移动就绪";
  const diagnostics = motion && Number.isFinite(motion.body_height_m) && Number.isInteger(motion.marker)
    ? ` · 机身高度 ${Math.round(motion.body_height_m * 100)} cm · 状态标记 ${motion.marker}` : "";
  motionNote.textContent = data.go2_motion ? motionMessage + diagnostics
    : data.go2_posture ? "真机 · 姿态控制模式" : "真机 · 查看模式";
  const rule = activeRule();
  document.querySelectorAll("[data-command]").forEach(node => {
    const action = node.dataset.command;
    if (action === "resume_motion") node.hidden = !(realSelected && data.go2_motion && motion?.stop_latched);
    const blocked = policyRestriction(action, realSelected, rule);
    const reason = commandRestriction(action, realSelected, device);
    node.classList.toggle("policy-denied", Boolean(blocked));
    node.disabled = node.hidden || Boolean(reason);
    node.title = [reason, blocked && (blocked + "，提交后由网关判定")].filter(Boolean).join(" · ");
  });
  by("toggle-device").textContent = device.enabled ? "禁用设备" : "启用设备";
  const certificates = data.certificates.filter(cert => cert.device_id === device.id);
  by("demo-rotation").hidden = !data.demo_certificate || !device.managed;
  by("demo-switch").disabled = busy || !certificates.some(cert =>
    cert.fingerprint === data.demo_certificate && cert.status === "active" && !cert.expired);
  const hasActive = certificates.some(cert => cert.status === "active" && !cert.expired);
  const recovery = by("certificate-recovery");
  recovery.hidden = onboard || !device.managed || device.online;
  recovery.textContent = !hasActive
    ? "设备无有效证书。请更新设备证书和私钥，再导入并激活对应公钥证书，重新启用设备。"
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
  const history = by("policy-list");
  const scrollTop = history.scrollTop;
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
  const third = history.children[2];
  history.style.maxHeight = data.policy_history.length > 3
    ? `${Math.ceil(third.offsetTop + third.offsetHeight + 2)}px` : "none";
  history.scrollTop = scrollTop;
}

async function refresh() {
  if (!token || busy) return;
  data = await request("/api/dashboard");
  const eventScroller = by("events").querySelector(".table-wrap");
  const eventScrollTop = eventScroller.scrollTop;
  if (reconnecting) {
    reconnecting = false;
    info("管理中心已重新连接");
  }
  by("identity").textContent = data.admin ? "管理员" : "操作员";
  by("login").hidden = true;
  by("workspace").hidden = false;
  window.otaPanel?.init(token);
  by("fullscreen").hidden = false; by("logout").hidden = false;
  document.querySelectorAll(".admin-only").forEach(node => node.hidden = !data.admin);
  by("policy-readonly").hidden = data.admin;
  by("ota-readonly").hidden = data.admin;
  document.title = (data.mode==="onboard"?"Go2 真机":"Go2 仿真")+" · 具身防火墙";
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
  const pairedTab = localDemo && data.admin && typeof window.efwFocusPeer === "function";
  if (pairedTab || (peer && /^http:\/\/127\.0\.0\.1:\d+$/.test(peer))) {
    if (data.mode !== "onboard") control.querySelector('option[value="go2-real"]')?.remove();
    control.add(new Option(data.mode === "onboard" ? "Go2 仿真 · RViz" : realGo2.label, "peer-scene"));
  } else if (data.mode === "onboard" && !control.querySelector('option[value="go2-sim"]')) {
    const option = new Option("Go2 仿真 · 未启动", "go2-sim");
    option.disabled = true;
    control.add(option);
  }
  renderSelection();
  eventScroller.scrollTop = eventScrollTop;
}

// Session counters cover TLS business frames. Offline samples never increment them.
const flowRows = [
  ["pointcloud/front", "激光点云", "上行"],
  ["image/front", "采集图", "上行"],
  ["camera/front", "前视视频", "上行"],
  ["map", "栅格地图", "上行"],
  ["file/map", "地图文件", "上行"],
  ["state", "本体状态与定位", "上行"],
  ["result", "指令回执", "上行"],
  ["management_result", "管理回执", "上行"],
  ["command", "控制指令", "下行"],
  ["management", "策略与网关管理", "下行"],
];
function renderFlows(prefix, session, samples=[]) {
  const rows = by(prefix+"-streams");
  const counts = session?.frames || {};
  const totals = {"上行":0,"下行":0};
  const table = document.createDocumentFragment();
  for (const [kind,name,direction] of flowRows) {
    const media = kind.includes("/") || kind==="map";
    const observed = Number.isSafeInteger(counts[kind]) && counts[kind]>=0;
    const n = observed ? counts[kind] : 0;
    totals[direction] += n;
    const stamp = session?.updated[kind];
    const amount = session && (observed || !media) ? n.toLocaleString() : "—";
    const values = [name,direction,amount,stamp ? eventTime(stamp*1000).slice(-8) : "—"];
    if(prefix==="lab"){
      const ids = kind==="state" ? ["status","localization"] : [kind==="command"?"control":kind];
      const verified = ids.every(id=>samples.some(s=>s.name===id && s.direction===(direction==="上行"?"uplink":"downlink")));
      values.push(verified?"通过":"—");
    }
    const row=document.createElement("tr");
    values.forEach((value,i)=>{
      const cell=row.insertCell();
      cell.textContent=value;
      if(i===1) cell.className=direction==="上行"?"flow-up":"flow-down";
      if((i===2 && n>0)||(i===4 && value==="通过")) cell.className="flow-confirmed";
    });
    table.append(row);
  }
  rows.replaceChildren(table);
  by(prefix+"-sent").textContent=session?totals["下行"].toLocaleString()+" 帧":"—";
  by(prefix+"-received").textContent=session?totals["上行"].toLocaleString()+" 帧":"—";
  by(prefix+"-time").textContent=session?.last_reply_ms==null?"—":session.last_reply_ms+" ms";
}

function showGo2Security(device, visible) {
  by("go2-security").hidden = !visible;
  const archive = by("ota-validation");
  by("ota-review").hidden = archive.hidden = !data.admin || by("firewall").hidden;
  if (!archive.hidden && !archive.dataset.requested && window.otaPanel) {
    archive.dataset.requested = "true";
    window.otaPanel.loadArchive();
  }
  by("security-lab").hidden = data.security_lab !== true || data.mode === "onboard" || (device.id === realGo2.id && data.devices.length > 0);
  if (!by("security-lab").hidden) by("firewall-tests").hidden = true;
  window.operations?.update(data,device,visible);
  if (!visible) return;
  const gateway = data.gateway;
  const connected = gateway.online && data.controller === "online";
  const position = connected ? device.state?.position_m : null;
  const fence = connected ? gateway.confirmed?.geofence : null;
  const session = gateway.online ? gateway.session : null;
  by("go2-fence-status").textContent = !connected ? "真机离线" : fence?.status || "等待围栏回执";
  by("go2-crypto-status").textContent = session ? "上联 mTLS" : "网关未连接";
  by("go2-crypto-status").classList.toggle("ok",!!session);
  by("go2-xy").textContent = [position?.x,position?.y].every(Number.isFinite)
    ? [position.x,position.y].map(v=>fmt(v,2)).join(" / ")+" m" : "—";
  by("go2-gap").textContent = Number.isFinite(fence?.distance_m) ? fmt(Math.abs(fence.distance_m),2)+" m" : "—";
  by("go2-map-version").textContent = fence?.map_version!=null ? "真机地图 v"+fence.map_version : "";
  by("go2-fence-version").textContent = fence?.version!=null ? "v"+fence.version : "—";
  by("go2-uplink").parentElement.hidden = !gateway.online;
  by("go2-uplink").textContent = session ? "TLS 1.3 · "+(session.cipher||"双向认证") : "数据中心至网关未连接";
  by("go2-local-auth").textContent = gateway.online && data.onboard_link === "authenticated" ? "机内请求签名已认证" : "机内请求签名未确认";
  renderFlows("go2",session);
}

function renderSelection() {
  const device = selected();
  if (!device) return;
  const real = device.id === realGo2.id;
  const bound = device.managed && real === (data.mode === "onboard");
  const gateway = bound ? data.gateway : {};
  const links = [gateway.tls, gateway.robot_tls].filter(link => link === "TLSv1.3").length;
  by("screen-links-label").textContent = real ? "上联双向认证" : "双向认证链路";
  by("screen-links").textContent = !bound ? "—" : real ? `${Number(gateway.tls === "TLSv1.3")} / 1` : `${links} / 2`;
  by("screen-robot-label").textContent = real ? "Go2 真机状态" : device.id === "go2-sim" ? "Go2 仿真状态" : "设备状态";
  by("platform-name").textContent = real ? "Go2 真机" : device.id === "go2-sim" ? "Go2 仿真" : displayName(device.label);
  const status = !bound ? "未连接" : !device.enabled ? "已禁用"
    : (real ? data.controller === "online" : device.online) ? "在线" : "离线";
  by("screen-robot").textContent = status;
  by("screen-policy").textContent = gateway.confirmed?.policy_version == null ? "—" : `v${gateway.confirmed.policy_version}`;
  by("screen-blocked").textContent = bound ? data.events.filter(event =>
    event.event === "command_result" && event.reason === "denied" &&
    (!event.device_id || event.device_id === device.id)).length : "—";
  by("security-acceptance").hidden = !bound || real || data.security_lab === true;
  for (const id of ["policy-overview", "policy", "certificates", "events", "firewall"]) {
    by(id).hidden = !bound;
  }
  document.querySelectorAll(".device-unavailable").forEach(node => node.hidden = bound);
  showTopology(gateway, bound && real);
  showDevice(device, status, bound);

  if (!bound) { showGo2Security(device, false); return; }
  showPolicyOverview();
  showPolicies();
  showEvents();
  showFirewall();
  showGo2Security(device, real && bound);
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
    info("管理中心已连接");
  } catch (error) { refreshFailed(error); }
};
by("logout").onclick = () => {
  if (localDemo) sessionStorage.removeItem(demoSession);
  window.otaPanel?.reset(); by("ota-review").hidden = true; by("ota-validation").hidden = true; token = ""; data = null; reconnecting = false;
  by("workspace").hidden = true; by("login").hidden = false; by("identity").textContent = "未登录"; info("");
  by("fullscreen").hidden = true; by("logout").hidden = true;
};
document.querySelector(".domain-nav").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  const domain = button.dataset.domain;
  const card = button.id === "ota-review" ? by("ota-validation")
    : domain === "behavior" ? by("behavior")
    : document.querySelector(`.security-panels:not([hidden]) [data-module="${domain}"]`);
  if (card) {
    card.scrollIntoView({block:"start"});
    card.focus({preventScroll:true});
  }
});
by("device").onchange = async () => {
  if (by("device").value === "peer-scene") {
    if (busy) {
      by("device").value = data.mode === "onboard" ? "go2-real" : "go2-sim";
      info("当前操作完成后可切换设备", true);
      return;
    }
    if (typeof window.efwFocusPeer === "function") {
      by("device").value = data.mode === "onboard" ? "go2-real" : "go2-sim";
      try {
        if (await window.efwFocusPeer()) return;
      } catch {}
      info("另一模式的标签页已关闭，请重新启动双模式控制台", true);
      return;
    }
    by("workspace").inert = true;
    location.replace(sessionStorage.getItem("efw-peer"));
    return;
  }
  firewallRequest = null;
  renderSelection();
};
by("refresh").onclick = () => refresh().catch(refreshFailed);
document.querySelectorAll("[data-firewall-test]").forEach(node => node.onclick = async () => {
  if (busy) return;
  const onboardLimitProbe = data.mode === "onboard" && node.closest("#firewall-tests");
  if (!selected()?.enabled || (onboardLimitProbe ? !data.gateway.online : !selected()?.online)) return;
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
  denialFlash?.cancel();
  by("firewall-audit").classList.remove("denial-active");
  by("firewall-audit").textContent = "等待回执";
  by("firewall-summary").textContent = `正在发送${test.label}指令并等待网关回执`;
  try {
    const result = await request(`/devices/${encodeURIComponent(selected().id)}/commands`,
      test.payload);
    firewallRequest = result.request_id;
    by("firewall-request").textContent = displayName(result.request_id);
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
  if (node.disabled || !selected()?.managed || commandRestriction(action, real, selected())) return;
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
  const payload = commandPayload(action, real);
  const message = Object.hasOwn(motionCheckLabels, action) ? "SDK 验证通过 · 未发送运动指令"
    : real && ["stand", "crouch", ...demoActions].includes(action) ? "SDK 已受理，实际动作以遥测为准"
    : real && Object.hasOwn(travel, action) ? "动作完成 · 已观测到静止" : "指令已返回";
  if (busy) { info("上一条操作正在执行，请稍候", true); return; }
  info("正在发送" + node.textContent + "指令");
  work(() => request(path, payload), message);
});
setInterval(() => refresh().catch(refreshFailed), 2000);


const fullscreenButton = by("fullscreen");
const fullscreenStatus = by("fullscreen-status");
function showFullscreenState(active) {
  fullscreenButton.textContent = active ? "退出全屏" : "进入全屏";
  fullscreenButton.setAttribute("aria-pressed", String(active));
}
fullscreenButton.onclick = async () => {
  fullscreenStatus.hidden = true;
  try {
    if (typeof window.efwToggleBrowserFullscreen === "function") {
      showFullscreenState(await window.efwToggleBrowserFullscreen());
      return;
    }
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
  if (typeof window.efwToggleBrowserFullscreen !== "function") showFullscreenState(Boolean(document.fullscreenElement));
});
window.addEventListener("resize", async () => {
  if (typeof window.efwBrowserFullscreenState === "function") {
    try { showFullscreenState(await window.efwBrowserFullscreenState()); } catch { /* Window may be closing. */ }
  }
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
  const viewingCamera = () => credential && credential === token && data?.mode === "onboard" && selected()?.managed && selected().id === realGo2.id;
  if (!viewingCamera() || !data?.go2_camera) {
    clearGo2Camera();
    by("go2-camera-status").textContent = "暂无实时画面";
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
