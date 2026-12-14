/* DEMO_PROXY shares the dashboard credential. A policy is active only after
   the board reports it. Event text is rendered exclusively via textContent. */
(() => {
  "use strict";
  const $ = id => document.getElementById("ota-" + id);
  const panel = document.createElement("section");
  panel.id = "ota-panel";
  panel.hidden = true;
  panel.setAttribute("aria-label", "OTA 安全中心");
  document.body.append(panel);
  panel.innerHTML = `
    <header>
      <div><small>EMBODIED FIREWALL</small><h1>具身防火墙 · OTA 安全中心</h1></div>
      <nav><button id="ota-demo">攻防演示</button><button id="ota-policy">OTA 安全管理</button></nav>
      <span id="ota-feed" class="ota-chip">正在连接</span>
      <button id="ota-back" hidden>返回运营总览</button>
      <button id="ota-control" disabled>本体行为控制 ↗</button>
    </header>
    <div class="ota-bar">
      <label>测试轮次 <select id="ota-run"></select></label>
      <button data-check="new_run">新建轮次</button>
      <strong id="ota-isolated" class="warn" hidden>防火墙独立预检</strong>
      <span id="ota-live"></span>
      <output id="ota-feedback" role="status"></output>
    </div>
    <div id="ota-kpis"></div>
    <div id="ota-board">
      <div class="ota-map-grid">
        <article><h2>访问概览</h2>
          <dl id="ota-evidence"></dl>
        </article>
        <article class="ota-map">
          <h2>访问路径 <small id="ota-path"></small></h2>
          <div class="ota-network" id="ota-network">
            <svg viewBox="0 0 600 212" role="img" aria-label="直连绕过具身防火墙，受保护路径经过网关">
              <defs>
                <marker id="ota-arrow" markerWidth="9" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0 0 L8 4 L0 8 Z" fill="context-stroke"/>
                </marker>
              </defs>
              <g fill="none" stroke-width="2.8" stroke="#35586a" marker-end="url(#ota-arrow)">
                <path class="direct" d="M110 52 H481"/>
                <path class="incoming" d="M97 81 L234 137"/>
                <path class="outgoing" d="M366 137 L504 81"/>
                <path class="business" d="M110 169 H232"/>
              </g>
              <g fill="#daeaf4" font-size="14" text-anchor="middle">
                <text x="300" y="38" class="direct">WiFi 直连 · 具身防火墙未参与</text>
                <text x="190" y="93">鉴权与授权</text>
                <text x="413" y="93" id="ota-forward">转发路径</text>
                <text x="61" y="90">攻击测试端</text>
                <text x="61" y="208">数据中心</text>
                <text x="300" y="208">具身防火墙 · OTA Guard</text>
                <text x="542" y="112">Jetson · Go2</text>
              </g>
              <g stroke="#89cde0" fill="none" stroke-width="3">
                <rect x="34" y="26" width="54" height="34" rx="4"/>
                <path d="M61 60v8m-15 0h30M44 37l7 6-7 6m13 0h12"/>
              </g>
              <image href="/static/hardware/agentic-rack.svg" x="30" y="124" width="62" height="68"/>
              <image href="/static/hardware/security-box.svg" x="241" y="106" width="118" height="84"/>
              <image href="/static/hardware/go2.svg" x="485" y="16" width="112" height="78"/>
              <g id="ota-deny"><circle cx="374" cy="134" r="12" fill="#df4a4a"/><path d="M368 134h12" stroke="white" stroke-width="3"/></g>
            </svg>
          </div>
          <p id="ota-outcome"></p>
          <div class="ota-checks">
            <button data-check="direct">直连验证</button>
            <button data-check="anonymous">无证书请求</button>
            <button data-check="unauthorized">未授权请求</button>
            <button data-check="authorized">授权预检</button>
          </div>
          <p id="ota-boundary"></p>
        </article>
        <article><h2>本体安全 <small id="ota-heartbeat"></small></h2>
          <dl id="ota-telemetry"></dl>
        </article>
      </div>
      <div class="ota-strip" id="ota-compare"></div>
    </div>
    <div id="ota-manager" hidden>
      <article>
        <h2>OTA 访问策略 <small>设备 go2-real</small></h2>
        <label>选择策略版本<select id="ota-version"></select></label>
        <form id="ota-editor">
          <label>策略 ID<input required id="ota-id" maxlength="48" pattern="[A-Za-z0-9][A-Za-z0-9_.:\\-]*" value="OTA-001"></label>
          <label>策略名称<input id="ota-name" required maxlength="48" value="Go2 升级预检"></label>
          <label>已授权身份<select id="ota-enabled"><option value="yes">允许升级预检</option><option value="no">拒绝全部请求</option></select></label>
          <p>升级预检 · 双向认证 · 默认拒绝 · 强制审计</p>
          <div class="ota-checks"><button id="ota-save" type="submit">保存新草稿</button>
            <button id="ota-publish" type="button">发布</button><button id="ota-deploy" type="button">下发至具身防火墙</button></div>
        </form>
      </article>
      <article><h2>策略确认 <small id="ota-guard"></small></h2>
        <dl id="ota-active"></dl>
        <p>策略适用于经具身防火墙转发的 OTA 请求。</p>
      </article>
      <article><h2>版本与命中统计</h2>
        <div class="ota-scroll"><table><thead><tr><th>版本</th><th>名称</th><th>状态</th><th>命中</th></tr></thead><tbody id="ota-history"></tbody></table></div>
      </article>
    </div>
    <article class="ota-log">
      <h2>安全事件流水 <small id="ota-source"></small>
        <select id="ota-filter" aria-label="事件筛选">
          <option value="">全部来源</option><option value="denied">拒绝记录</option>
          <option value="guard">具身防火墙</option><option value="jetson">Jetson</option>
          <option value="reporter">测试端</option><option value="behavior">本体行为</option>
        </select>
      </h2>
      <div class="ota-scroll"><table><thead><tr><th>时间 · UTC+8</th><th>来源 / 数据类型</th><th>路径</th><th>事件</th><th>结果</th><th>转发</th><th>策略</th><th>时延</th><th>证据 / 可信度</th><th>请求 ID</th></tr></thead><tbody id="ota-log"></tbody></table></div>
    </article>
  `;
  const sourceNames = {guard:"具身防火墙",jetson:"Jetson",reporter:"测试端",behavior:"本体行为"};
  const pathNames = {direct:"直连 Jetson",guard:"经具身防火墙",onboard:"本体控制",monitor:"本体监测"};
  const trust = {authenticated_gateway:"网关认证",auxiliary_untrusted:"辅助 · 低可信",reported:"上报材料",authenticated_feedback:"认证回执"};
  const reasons = {
    no_policy:"尚无生效策略", authorized_precheck_only:"仅预检通过", backend_not_configured:"—",
    validated:"校验通过", applied:"已生效", invalid_policy:"策略格式无效",
    backend_unavailable:"上游不可用", backend_rejected:"上游拒绝",
    authentication_required:"未提供身份证书", identity_not_authorized:"身份未获授权", policy_disabled:"策略拒绝全部请求",
    invalid_request:"请求格式无效", request_timeout:"请求超时", policy_missing:"无生效策略",
    upstream_unavailable:"上游不可用", policy_inactive:"策略未生效", replay:"重复请求",
  };
  const modeNames = {live:"实时",history:"历史",replay:"回放"};
  const statusNames = {draft:"草稿",published:"已发布",sent:"已下发",received:"已接收",active:"已生效",failed:"生效失败"};
  const types = {decision:"访问决策",telemetry:"遥测",test:"测试记录",behavior:"本体反馈",policy:"策略",heartbeat:"心跳"};
  const results = {exposed:"入口可见",unknown:"结果未知",root_confirmed:"权限证据上报",received:"已接收",denied:"拒绝",allowed:"允许",success:"成功",failed:"失败",active:"生效",reachable:"可达",unreachable:"不可达"};
  const label = (names, value) => Object.hasOwn(names, value) ? names[value] : value;
  const show = value => value == null || value === "" ? "—" : displayName(value);
  const rate = n => Number.isFinite(n) ? (n * 100).toFixed(1) + "%" : "—";
  const ms = n => Number.isFinite(n) ? +n.toFixed(3) + " ms" : "—";
  const flag = (v, yes, no) => v === true ? yes : v === false ? no : "—";
  const clock = stamp => stamp ? new Date(stamp).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}) : "—";
  const text = (id, value) => { $(id).textContent = show(value); };
  const node = (tag, value) => {
    const n = document.createElement(tag);
    n.textContent = show(value);
    return n;
  };
  function pairs(id, values) {
    $(id).replaceChildren(...values.flatMap(([k,v]) => [node("dt",k), node("dd",v)]));
  }
  function cells(id, values) {
    $(id).replaceChildren(...values.map(([name,value,tone]) => {
      const item = document.createElement("div");
      item.className = tone || "";
      item.append(node("small",name),node("strong",value));
      return item;
    }));
  }
  function table(id, arrays, n) {
    const rows = arrays.map(values => {
      const tr = document.createElement("tr");
      tr.append(...values.map(v => node("td",v)));
      if (String(values[4]).startsWith("拒绝") || values[2] === "生效失败") tr.className = "bad";
      return tr;
    });
    if (!rows.length) {
      const empty = node("td","暂无匹配记录");
      empty.colSpan = n;
      const tr = document.createElement("tr");
      tr.append(empty);
      rows.push(tr);
    }
    $(id).replaceChildren(...rows);
  }
  let credential = "", state = {}, snapshot = {}, run = "", selectedVersion = "";
  let stream, timer, busy = false, connected = false, generation = 0;
  const adminWorkspace = () => document.getElementById("workspace");
  const versions = () => state.policies || [];
  function renderLog() {
    const filter = $("filter").value;
    const events = (snapshot.events || []).filter(e => !filter ||
      (filter === "denied" ? e.source === "guard" && e.result === "denied" : e.source === filter));
    table("log", events.map(e => [clock(e.timestamp),
      [label(sourceNames,e.source),label(modeNames,e.data_mode)].join(" / "),label(pathNames,e.access_path),
      [label(types,e.event_type),e.action === e.event_type ? null : e.action].filter(Boolean).join(" · "),
      [label(results,e.result),label(reasons,e.reason)].filter(Boolean).join(" · "),flag(e.forwarded,"是","否"),
      e.policy_version ? "v"+e.policy_version : "—",ms(e.latency_ms),
      [e.evidence_source,label(trust,e.evidence_trust_level)].filter(Boolean).join(" / "),e.request_id]),10);
  }
  function diagram(event) {
    const network = $("network");
    const direct = event?.access_path === "direct";
    const decision = event?.source === "guard" && event.event_type === "decision";
    const behavior = event?.source === "behavior";
    const accepted = event?.result === "allowed" || event?.result === "success";
    const denied = decision && event.result === "denied";
    network.className = "ota-network";
    if (direct) network.classList.add("is-direct");
    if (decision) network.classList.add(denied ? "is-denied" : accepted ? "is-allowed" : "is-attempt");
    if ((decision && event.forwarded === true) || (behavior && accepted)) network.classList.add("is-forwarded");
    if ((behavior && accepted) || (decision && event.identity === "ota-admin")) network.classList.add("is-business");
    text("forward",behavior && accepted ? "本体反馈" : decision ? flag(event.forwarded,"已转发","未转发") : "转发路径");
    text("path", event ? [label(modeNames,event.data_mode),label(pathNames,event.access_path)].join(" · ") : "等待请求");
    text("outcome", direct ? "直连路径 · 具身防火墙未参与本次访问 · 测试端上报"+show(label(results,event.result)) :
      event?.source === "reporter" ? "防护路径 · 测试端上报"+show(label(results,event.result)) :
      denied ? "具身防火墙拒绝 · " + show(label(reasons,event.reason)) :
      decision && accepted ? "身份与授权预检通过 · " + flag(event.forwarded,"已转发","未转发") :
      behavior ? "本体行为回执 · " + label(results,event.result) : "收到事件后显示实际访问路径");
  }
  function options(id, values, selected) {
    const select = $(id);
    const key = JSON.stringify(values);
    if (select.dataset.key !== key) {
      select.replaceChildren(...values.map(([k,v]) => new Option(displayName(v), k)));
      select.dataset.key = key;
    }
    select.value = selected;
  }
  function renderPolicy() {
    const current = state.guard_online && connected ? state.policy : null;
    const rows = versions();
    const selected = rows.find(r => String(r.policy.policy_version) === selectedVersion);
    options("version", [["","新建策略"],...rows.map(r => [String(r.policy.policy_version),
      "v" + r.policy.policy_version + " · " + r.policy.name + " · " + label(statusNames, r.status)])], selectedVersion);
    for (const id of ["version","name","id","enabled"]) $(id).disabled = busy;
    $("save").disabled = busy || !connected;
    $("publish").disabled = busy || !connected || selected?.status !== "draft";
    $("deploy").disabled = busy || !connected || !state.trusted || !state.guard_online || !["published","failed"].includes(selected?.status);
    text("guard",connected ? flag(state.guard_online,"Guard 在线","Guard 离线") : "连接中断");
    const decision = snapshot.last_decision || snapshot.events?.find(e => e.source === "guard" && e.event_type === "decision");
    pairs("active",[
      ["服务入口",state.endpoint],["上游",state.health?.probe_enabled ? state.jetson_ip : "—"], ["生效策略",current ? current.name + " · v" + current.policy_version : "等待生效确认"],
      ["生效范围",current ? current.policy_id + " / " + current.device_id : "—"],
      ["身份认证", current?.auth === "mtls" ? "mTLS" : "—"],
      ["访问授权", flag(current?.enabled,"仅允许授权预检","拒绝全部")],
      ["最近决策",decision ? label(results,decision.result) : "—"],["请求身份",decision?.identity],
      ["决策原因",label(reasons,decision?.reason)], ["本轮未授权转发", snapshot.metrics?.illegal_forwarded],
      ["进程累计转发",state.health?.forwarded_total],
      ["升级包验签",flag(state.health?.package_verification,"已启用","未启用")],
    ]);
    table("history",rows.map(({policy:p,status}) => ["v"+p.policy_version,p.name,label(statusNames,status),
      snapshot.metrics?.policy_hits?.[p.policy_id+":"+p.policy_version]]),4);
  }
  function render() {
    const m = snapshot.metrics || {}, events = snapshot.events || [];
    const live = run === state.demo_run_id;
    const guard = connected && state.guard_online;
    const monitor = connected && state.monitor_online;
    $("isolated").hidden = !state.isolated;
    $("run").disabled = busy;
    const report = snapshot.last_test || events.find(e => e.event_type === "test" && e.source === "reporter");
    const root = snapshot.last_root || events.find(e => e.source === "reporter" && e.root_evidence_ref);
    const recent = snapshot.last_action || events.find(e => ["test","decision","behavior"].includes(e.event_type));
    const event = recent?.source === "reporter" && recent.access_path === "guard"
      ? events.find(e => e.source === "guard" && e.event_type === "decision" && e.data_mode === recent.data_mode && e.request_id === recent.request_id) || recent
      : recent;
    const telemetry = snapshot.latest?.jetson || events.find(e => e.event_type === "telemetry" && e.source === "jetson");
    const details = (live && !monitor ? null : telemetry?.details) || {};
    options("run",Array.from(new Set([state.demo_run_id,...(snapshot.runs||[]),run]))
      .filter(Boolean).map(k => [k,k]),run);
    text("live", live ? "当前轮次" : "查看其他轮次 · 端点状态为当前值");
    $("control").disabled = adminWorkspace().hidden && !/^http:\/\/127\.0\.0\.1:\d+\/?$/.test(state.controller_url);
    text("heartbeat", live ? (connected ? flag(state.monitor_online,"监测在线","监测离线") : "待重连") : "轮次快照");
    text("source","按轮次查看");
    const listening = report?.access_path === "direct" && report.result === "reachable" && report.data_mode === "live"
      ? "直连曾可达" : flag(details.ota_listening, "监听中","未监听");
    cells("kpis",[
      ["防护方式","身份认证与授权"],["Jetson TCP 80",state.isolated ? "—" : listening,details.ota_listening ? "warn" : ""],
      ["OTA 请求",m.requests],["非授权拦截",m.blocked],["非授权拦截率",rate(m.block_rate)],
      ["非法后端转发",m.illegal_forwarded, m.illegal_forwarded ? "bad" : ""],
      ["本体状态",state.isolated ? "—" : details.behavior],["安全策略",guard&&state.policy?"v"+state.policy.policy_version:"—"],
    ]);
    const sample = report || snapshot.last_decision || events.find(e=>e.event_type === "decision");
    pairs("evidence",[
      ["目标设备",report?.device_id || "go2-real"], ["Jetson 地址",state.isolated ? "—" : state.jetson_ip],
      ["实际路径",label(pathNames,sample?.access_path)],
      [report ? "最近报告" : "防火墙回执",label(modeNames,sample?.data_mode)],
      [report ? "请求次数" : "本轮代理请求",report?.count ?? m.guard_requests],["测试结果",label(results,sample?.result)],
      [report?.evidence_ref ? "证据引用" : "请求 ID",report?.evidence_ref || sample?.request_id],
      ["Root 证据", root ? label(modeNames,root.data_mode)+" · "+root.root_evidence_ref : "—"],
      ["行为影响",report?.behavior_impact],
    ]);
    pairs("telemetry",[
      ["OTA 服务", details.ota_service],["连接数 / 访问",show(details.connections)+" / "+show(details.access_count)],
      ["WiFi",details.wifi],["以太网",details.ethernet],["安全事件",details.system_events],["任务",details.task],
      ["CPU / 内存",[details.cpu_percent,details.memory_percent].map(n=>Number.isFinite(n)?n+"%":"—").join(" / ")],
      ["最近遥测",clock(telemetry?.timestamp)],["可信度",label(trust,telemetry?.evidence_trust_level)],
    ]);
    diagram(event);
    const current = guard && state.policy;
    cells("compare",[
      ["直连测试",m.direct_tests],["代理请求",m.guard_requests],
      ["本轮已确认非授权",m.unauthorized],
      ["P50 / P95 / P99",[m.p50_ms,m.p95_ms,m.p99_ms].map(ms).join(" / ")],
      ["合法行为成功率", rate(m.behavior_rate)],["生效策略",current ? current.policy_id+" · v"+current.policy_version : "待确认"],
    ]);
    text("boundary",!connected ? "连接中断 · 显示上次快照" : !live ? "选择当前轮次后可验证" :
      !state.trusted ? "尚未确认设备可信状态，防护测试暂不可用" :
      guard ? "OTA 防护在线" : "OTA 防护离线");
    panel.querySelectorAll("[data-check]").forEach(b => {
      const kind = b.dataset.check;
      b.disabled = busy || !connected || (kind !== "new_run" &&
        (!live || (kind === "direct" ? !state.jetson_ip : !guard || !state.trusted)));
    });
    renderPolicy();
    renderLog();
  }
  async function api(path, body, opts = {}) {
    const headers = {Authorization:"Bearer "+credential};
    const response = await fetch("/api/demo/"+path, {
      cache:"no-store", redirect:"error", signal:AbortSignal.timeout(15000),...opts,
      headers:body ? {...headers,"Content-Type":"application/json"} : headers,
      method:body ? "POST":"GET", body:body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
      const report = await response.json().catch(()=>({}));
      throw new Error(typeof report.detail === "string" ? report.detail : "请求失败 · HTTP "+response.status);
    }
    return path.startsWith("stream") ? response : response.json();
  }
  const query = () => run ? "?run_id="+encodeURIComponent(run) : "";
  async function subscribe(runId, signal, receive) {
    const response = await api("stream?run_id="+encodeURIComponent(runId), null, {signal});
    let buffer = "";
    for await (const chunk of response.body.pipeThrough(new TextDecoderStream())) {
      if (signal.aborted) return;
      buffer += chunk;
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const update = JSON.parse(line.slice(5));
        if (update.metrics && update.demo_run_id === runId) receive(update);
      }
    }
  }
  async function follow(seq) {
    stream = new AbortController();
    try {
      await subscribe(run, stream.signal, update => {
        if (seq !== generation) return;
        snapshot = update;
        text("feed","事件流已连接");
        render();
      });
    } catch {
      // The state refresh below falls back to the snapshot endpoint.
    } finally {
      if (seq === generation) {
        stream = null;
        text("feed","轮询更新");
      }
    }
  }
  function stop() {
    generation++;
    clearTimeout(timer);
    stream?.abort();
    stream = null;
  }
  function sync() {
    stop();
    const seq = generation;
    async function poll() {
      try {
        const result = await api("state");
        if (seq !== generation) return;
        state = result;
        run ||= state.demo_run_id;
        if (!stream) {
          const events = await api("events"+query());
          if (seq !== generation) return;
          snapshot = events;
          text("feed","轮询更新");
          follow(seq);
        }
        connected = true;
      } catch (error) {
        if (seq !== generation) return;
        connected = false;
        text("feed","等待重连");
        text("feedback",error.message);
      }
      render();
      timer = setTimeout(poll,3000);
    }
    poll();
  }
  async function mutate(path, body, done) {
    if (busy || !connected) return;
    const seq = generation;
    busy = true;
    render();
    text("feedback","等待服务回执…");
    try {
      const result = await api(path,body);
      if (generation !== seq) return;
      done?.(result);
      text("feedback",label(statusNames,result.status) || label(results,result.result) || "已收到回执");
    } catch (error) {
      if (generation === seq) text("feedback",error.message);
    } finally {
      if (generation === seq) {
        busy = false;
        connected = false;
        sync();
      }
    }
  }
  function policy(operation) {
    const version = Math.max(0,...versions().map(r => r.policy.policy_version),state.policy?.policy_version || 0) + 1;
    const policy = operation === "save" ? {
      policy_id:$("id").value.trim(),name:$("name").value.trim(),policy_version:version,
      device_id:"go2-real",service:"OTA",target_port:80,auth:"mtls",permission:"precheck",
      default_action:"deny",audit:true,enabled:$("enabled").value === "yes",
    } : versions().find(row=>String(row.policy.policy_version)===selectedVersion)?.policy;
    if (policy) mutate("policy",{operation,policy},()=>{selectedVersion=String(policy.policy_version);});
  }
  $("editor").onsubmit = e => { e.preventDefault(); policy("save"); };
  $("publish").onclick = () => policy("publish");
  $("deploy").onclick = () => policy("deploy");
  $("version").onchange = () => {
    selectedVersion = $("version").value;
    const policy = versions().find(r => String(r.policy.policy_version)===selectedVersion)?.policy;
    $("editor").reset();
    if (policy) {
      $("id").value = policy.policy_id;
      $("name").value = policy.name;
      $("enabled").value = policy.enabled ? "yes":"no";
    }
    renderPolicy();
  };
  $("editor").oninput = () => { selectedVersion = ""; renderPolicy(); };
  $("run").onchange = () => {
    run = $("run").value;
    snapshot = {};
    connected = false;
    render();
    sync();
  };
  $("filter").onchange = renderLog;
  panel.querySelectorAll("[data-check]").forEach(button => button.onclick = () => {
    const kind = button.dataset.check;
    mutate("check",{kind},()=>{ if (kind === "new_run") { run = ""; snapshot = {}; } });
  });
  function switchView(view) {
    const manager = view === "policy";
    $("manager").hidden = !manager;
    $("board").hidden = manager;
    $("demo").setAttribute("aria-pressed",String(!manager));
    $("policy").setAttribute("aria-pressed",String(manager));
    $("filter").value = manager ? "guard" : "";
    renderLog();
  }
  function open(view) {
    if (!credential) return;
    connected = false;
    panel.hidden = false;
    document.querySelectorAll("body > header,body > main").forEach(el => {
      if (!el.inert) { el.inert = true; el.dataset.otaInert = ""; }
    });
    $("back").hidden = adminWorkspace().hidden;
    document.body.classList.add("ota-open");
    switchView(view);
    render();
    sync();
  }
  function close() {
    stop();
    busy = false;
    panel.hidden = true;
    document.querySelectorAll("[data-ota-inert]").forEach(el => {el.inert = false; delete el.dataset.otaInert;});
    document.body.classList.remove("ota-open");
  }
  function reset() {
    window.operations?.reset();
    close();
    credential = run = selectedVersion = "";
    state = {};
    snapshot = {};
    connected = false;
    $("launch").hidden = true;
    $("editor").reset();
    text("feedback"," ");
    render();
  }
  const archive = $("validation");
  async function loadArchive() {
    if (!archive || !credential || archive.dataset.loaded) return;
    try {
      const response=await fetch("/static/ota-evidence.json",{redirect:"error"});
      if (!response.ok) throw new Error("missing evidence");
      const record=await response.json();
      if (!credential) return;
      const summary = [["未授权请求","unauthorized"],["已拦截","blocked"],["违规转发","illegal_forwarded"]];
      const metrics=summary.map(([title,key])=>{
        const element=document.createElement("div"), count=document.createElement("strong");
        const value=record.metrics[key];
        if (!Number.isSafeInteger(value) || value<0) throw new Error("invalid count");
        count.textContent=value+" 次";
        element.append(title,count);
        return element;
      });
      const identities={authorized:"管理员",anonymous:"匿名请求",unauthorized:"未授权身份"};
      const rows=record.decisions.map(entry=>{
        const row=document.createElement("tr");
        const verdict=entry.result==="denied"?"拒绝 · "+label(reasons,entry.reason):label(reasons,entry.reason);
        for (const value of [label(identities,entry.identity),verdict,entry.reference]) row.insertCell().textContent=value;
        return row;
      });
      text("archive-source",[record.date,record.policy,"独立预检"].join(" · "));
      $("archive-metrics").replaceChildren(...metrics);
      $("archive-rows").replaceChildren(...rows);
      archive.dataset.loaded="true";
      window.operations?.history(record);
    } catch {
      text("archive-source","历史记录加载失败，请刷新重试");
    }
  }

  let nextCheck=0;
  function updateAvailability(available) {
    $("launch").hidden=!available;
  }
  function init(token) {
    if (!token) return;
    if (token !== credential) {
      reset();
      credential=token;
      nextCheck=0;
      updateAvailability(false);
    }
    if (!panel.hidden || Date.now()<nextCheck) return;
    nextCheck=Date.now()+30000;
    api("state").then(status=>{
      if (credential===token) updateAvailability(!status.reports_only);
    }).catch(error=>{
      if (credential===token) updateAvailability(false);
    });
  }
  $("control").onclick = () => {
    if (adminWorkspace().hidden) {
      if (/^http:\/\/127\.0\.0\.1:\d+\/?$/.test(state.controller_url))
        window.open(state.controller_url, "_blank","noopener,noreferrer");
    } else {
      close();
      document.getElementById("devices").scrollIntoView();
    }
  };
  $("back").onclick = close;
  $("demo").onclick = () => switchView("demo");
  $("policy").onclick = () => switchView("policy");
  $("launch").onclick = () => open();
  async function readRound() {
    const status = await api("state");
    const round = await api("events?run_id="+encodeURIComponent(status.demo_run_id));
    return {status,round};
  }
  window.otaPanel = {init,open,reset,loadArchive,readRound,subscribe};
})();
