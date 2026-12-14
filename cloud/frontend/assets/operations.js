// Presentation only. Operational writes stay in the existing policy and device panels.
(()=>{
"use strict";
const $=id=>document.getElementById(id), put=(id,v)=>$(id).textContent=v??"—";
const ota=$("ota-validation"), group=$("go2-security");
if(!ota||!group)return;
const [geo,cryptoCard]=group.children;
const dlg=document.createElement("dialog");
dlg.className="ops-modal";
document.body.append(dlg);
const slot=document.createComment("workbench");
function expand(card){
  card.before(slot);
  dlg.append(card);
  dlg.setAttribute("aria-labelledby",card.querySelector("h2").id);
  dlg.showModal();
  dlg.scrollTop=0;
}
function restoreCard(){
  if(dlg.open||!slot.parentNode)return;
  const card=dlg.firstElementChild;
  slot.replaceWith(card);
  card.querySelector('[id^="expand-"]')?.focus({preventScroll:true});
}
dlg.onclose=restoreCard;
function leave(){
  if(dlg.open){dlg.close();restoreCard()}
}
function addWorkbenchButton(card,id){
  const heading=card.querySelector("h2");
  heading.id ||= "workbench-title-"+id;
  const button=document.createElement("button");
  button.id="expand-"+id;
  button.className="secondary";
  button.innerHTML=`<span class="compact"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M2 6V2H6M10 2H14V6M14 10V14H10M6 14H2V10"/></svg>全屏工作台</span><span class="wide">←　返回总览</span>`;
  button.onclick=()=>dlg.open?leave():expand(card);
  heading.parentElement.append(button);
  return button;
}
for(const [card,id] of [[ota,"ota"],[geo,"geo"],[cryptoCard,"crypto"]]){
  card.classList.add("ops");
  addWorkbenchButton(card,id);
}
addWorkbenchButton($("behavior"),"behavior");
const hardware=(name)=>'<img alt="" src="/static/hardware/'+name+'.svg">';
const stages=["身份鉴权","访问授权","OTA Guard","安全审计"];
const guardMetrics=["未授权请求","已拦截","拦截率","违规转发","决策时延 P99"];
const metrics=names=>'<div class="op-values">'+names.map(n=>'<button type="button"><span>'+n+'</span><b>—</b></button>').join("")+'</div>';
ota.querySelector(".empty").id="op-origin";
ota.querySelector(".section-heading").insertAdjacentHTML("afterend",`
<div class="op-bar" id="op-service" hidden><span id="op-guard"></span><span id="op-policy"></span></div>
${metrics(guardMetrics)}
<div class="op-layout">
 <div class="op-side"><strong>访问路径对比</strong>
 <button data-scene="0">01　直接访问本体</button><button data-scene="1">02　具身防火墙拦截</button><button data-scene="2">03　授权访问</button>
 <button id="op-manage">策略配置与下发 ↗</button><button id="op-live">实时验证与记录 ↗</button></div>
 <div class="op-net">
 <div class="op-route"><b>攻击测试端</b><i>→</i><b>CPE 局域网</b><i>→</i><b>直连 Jetson OTA</b></div>
 <div class="op-chain"><div>${hardware("agentic-rack")}<strong>数据中心</strong>策略管理 · 安全审计</div>
 <i>→</i><div class="op-box">${hardware("security-box")}<strong>具身防火墙</strong><div id="op-stages">${stages.map(n=>'<span>'+n+'</span>').join("")}</div></div>
 <i id="op-end">→</i><div>${hardware("go2")}<strong>Jetson · Unitree Go2</strong>OTA 服务 · 控制 API<br>安全监测 Agent</div></div>
 <div id="op-agent" hidden></div><div class="op-report">←　审计事件与安全状态上报</div><strong id="op-result"></strong></div>
 <div class="op-side"><strong>本体状态</strong><div id="op-health"></div><button id="op-actions">本体行为控制 ↗</button></div>
</div>
<div id="op-compare"></div>
<div class="wide"><div class="op-bar"><strong>访问路径与审计记录</strong><button id="op-history">历史预检</button><button id="op-now">当前轮次</button><button id="op-replay">逐条回放</button></div>
<div id="op-more"></div><div id="op-flow"></div></div>`);
const archive=document.createElement("details");
archive.innerHTML="<summary>历史预检明细</summary>";
archive.append($("ota-archive-source"),$("ota-archive-metrics"),ota.querySelector("table"));
ota.append(archive);
let lastDecision,history,live,scene=1,source="history",index=0,deviceId,last,epoch=0,next=0,online=false;
let followSource=true,followScene=true,subscription;
const observedNames={reachable:"端口可达",unreachable:"端口不可达",exposed:"入口可见",denied:"访问被拒绝",
 allowed:"允许访问",failed:"请求失败",success:"请求成功",unknown:"结果未知",root_confirmed:"权限证据上报"};
const observation=x=>observedNames[x?.result]||"—";
const reportTime=x=>new Date(x.timestamp).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
const labels={"ota-admin":"管理员","ota-test":"未授权身份",anonymous:"匿名请求",unauthorized:"未授权身份",authorized:"管理员"};
function line(parent,...values){
 const row=document.createElement("div");
 for(const v of values){
  const span=document.createElement("span");
  span.textContent=displayName(v??"—");
  row.append(span);
 }
 parent.append(row);
 return row;
}
function draw(){
 const historic=source!=="current", replay=source==="replay";
 const {status:s,round:r}=live||{};
 const events=historic?(history?.decisions||[]):(r?.events||[]).filter(e=>e.data_mode==="live");
 const m=(historic?history:r)?.metrics||{};
 const guarded=events.filter(e=>historic||e.event_type==="decision"&&e.source==="guard"&&["precheck","probe"].includes(e.action));
 const reports=historic?null:r?.live_reports;
 const direct=reports?.direct||events.find(e=>e.access_path==="direct"&&e.source==="reporter");
 const protectedReport=reports?.guard||events.find(e=>e.access_path==="guard"&&e.source==="reporter");
 const agent=scene===0?direct:scene===1?protectedReport:null;
 const matched=protectedReport&&(r?.report_decision||guarded.find(x=>x.request_id===protectedReport.request_id));
 const e=replay?events[index]:scene===0?null:scene===1&&protectedReport?matched:guarded.find(x=>x.result===(scene===1?"denied":"allowed"));
 const agentBox=$("op-agent");
 agentBox.hidden=!agent;
 agentBox.textContent=agent?displayName("测试端观测 · "+observation(agent)):"";
 const denied=e?.result==="denied",stage=e?.reason==="authentication_required"?0:e?.reason==="identity_not_authorized"?1:2;
 const ratio=historic?(m.unauthorized?m.blocked/m.unauthorized:null):m.block_rate;
 const values=[m.unauthorized,m.blocked,ratio==null?null:(ratio*100).toFixed(1)+"%",m.illegal_forwarded,m.p99_ms==null?null:m.p99_ms+" ms"];
 if(!historic&&!s?.guard_online&&!m.guard_requests)values.fill(null);
 const showObservation=!historic&&(scene===0||scene===1&&agent&&!m.guard_requests);
 const observed=scene===0?m.direct_tests:m.guard_reports;
 const shown=showObservation?[observed,agent?.evidence_source,agent?.duration_ms==null?null:agent.duration_ms+" ms",
  scene===0?observation(agent):values[1],agent?reportTime(agent).split(" ").pop():null]:values;
 const names=showObservation?[scene===0?"直连请求":"防护路径上报","上报节点","请求耗时",scene===0?"最近观测":"确认拦截","观测时间"]:guardMetrics;
 ota.querySelector(".op-values").classList.toggle("observations",showObservation);
 ota.querySelectorAll(".op-values button").forEach((b,i)=>{
  b.querySelector("span").textContent=names[i];
  b.querySelector("b").textContent=displayName(shown[i]??"—");
 });
 const origin=$("op-origin");
 const recent=agent&&Date.now()-Date.parse(agent.received_at)<12000;
 origin.dataset.source=historic?(replay?"REPLAY":"HISTORICAL"):agent?(recent?"REAL":"HISTORICAL"):s?.guard_online?"REAL":"OFFLINE";
 const preview=history ? [replay?"预检回放":"历史预检",history.date,"未授权请求 "+m.unauthorized+" 次"].join(" · ") : "暂无预检记录";
 put("op-origin",historic?preview:agent?(recent?"实时上报":"本轮记录")+" · "+reportTime(agent):s?.guard_online?"实时监测 · "+new Date(roundStamp).toLocaleTimeString():"实时监测 · 离线");
 $("op-service").hidden=historic||!s?.guard_online;
 put("op-guard",s?.guard_online?"● OTA 防护在线":"");
 put("op-policy",s?.guard_online&&s.policy?"生效策略 v"+s.policy.policy_version:"");
 const net=ota.querySelector(".op-net");
 net.dataset.scene=scene;
 net.dataset.result=denied?"deny":e&&scene===2?"pass":"unknown";
 ota.querySelectorAll("button[data-scene]").forEach(b=>b.setAttribute("aria-pressed",+b.dataset.scene===scene));
 [...$("op-stages").children].forEach((b,i)=>b.className=!e||!scene?"":denied&&i===stage?"deny":i===3||!denied||i<stage?"pass":"");
 put("op-end",!scene?"·":e?.forwarded===true?"→":denied?"✕":"‖");
 put("op-result",!scene?"直连 Jetson · 具身防火墙未参与":
 !e?(agent?"暂无对应防火墙裁决":"暂无访问记录"):denied?(stage===2?"具身防火墙拒绝 · "+e.reason:stage?"访问授权拒绝 · 身份未获授权":"身份鉴权拒绝 · 缺少有效证书")+(e.forwarded===false||historic?" ｜ 未转发":e.forwarded?" ｜ 异常转发":" ｜ 无转发记录"):e.reason==="authorized_precheck_only"?"管理员预检通过，未执行实际OTA升级":e.result==="allowed"?"访问获准 · 升级结果未确认":"未确认访问结果");
 const decisionId=e?.event_id||e?.request_id;
 const age=Date.now()-Date.parse(e?.received_at||e?.timestamp);
 if(!historic&&s?.guard_online&&decisionId&&decisionId!==lastDecision&&age>=0&&age<10000&&scene){
  const active=$("op-stages").children[denied?stage:2];
  active.animate([{outline:"2px solid #fff"},{outline:"2px solid transparent"}],{duration:900});
  lastDecision=decisionId;
 }
 net.querySelector(".op-chain i").textContent=scene===2?"→":"";
 net.querySelector(".op-chain i").style.visibility=scene===2?"visible":"hidden";
 const route=net.querySelector(".op-route");
 route.firstElementChild.textContent=scene===2?"数据中心":agent?"测试 Agent":"攻击测试端";
 route.lastElementChild.textContent=["直连 Jetson OTA","↓ 具身防火墙入口","↓ 授权预检"][scene];
 const health=$("op-health"),detail=s?.monitor_online?r?.latest?.jetson?.details:null;
 health.replaceChildren();
 line(health,"设备监测",s?.monitor_online?"在线":"离线");
 line(health,"OTA 服务",detail?.ota_listening==null?"—":detail.ota_listening?"运行中":"未启动");
 line(health,"当前行为",detail?.behavior||"—");
 if(agent?.root_evidence_ref)line(health,"权限记录",agent.root_evidence_ref);
 line(health,"指令反馈",last||"—");
 $("op-actions").disabled=!online;
 $("op-live").disabled=!s||!!s.reports_only;
 $("op-manage").disabled=!s?.guard_online;
 $("op-replay").disabled=!history;
 const compare=$("op-compare");
 compare.replaceChildren();
 const precheck=guarded.some(x=>x.reason==="authorized_precheck_only");
 const guardResult=protectedReport?"测试端观测 · "+observation(protectedReport):values[1]==null?"—":"拦截 "+values[1]+" 次";
 line(compare,"直接访问　"+observation(direct),"防护路径　"+guardResult,"授权访问　"+(precheck?"管理员预检通过":"—"));
 const more=$("op-more");
 more.replaceChildren();
 line(more,"对比维度","直接访问 Jetson","经具身防火墙代理");
 if(direct||protectedReport){
  line(more,"测试端观测",observation(direct),observation(protectedReport));
  line(more,"上报节点",direct?.evidence_source,protectedReport?.evidence_source);
  line(more,"请求编号",direct?.request_id,protectedReport?.request_id);
  if(direct?.evidence_ref||protectedReport?.evidence_ref)line(more,"证据编号",direct?.evidence_ref,protectedReport?.evidence_ref);
 }
 line(more,"认证与授权","—",guarded.length?"证书认证与权限校验":"—");
 if(direct?.root_evidence_ref)line(more,"权限记录",direct.root_evidence_ref,"—");
 line(more,"非法转发 / 拦截率","—",values[3]==null?"—":values[3]+" / "+(values[2]??"—"));
 line(more,"行为反馈",events.find(x=>x.access_path==="direct"&&x.event_type==="behavior")?.result,events.find(x=>x.access_path==="guard"&&x.event_type==="behavior")?.result);
 line(more,"授权访问",direct?.result==="allowed"?"获准":"—",precheck?"管理员预检通过，未执行实际OTA升级":"—");
 line(more,"请求总数　"+(historic?history?.decisions.length??"—":m.guard_tests!=null?m.direct_tests+m.guard_tests:m.requests??"—"),"鉴权失败　"+(guarded.length?guarded.filter(x=>x.reason==="authentication_required").length:"—"),"行为成功率　"+(m.behavior_rate==null?"—":(100*m.behavior_rate).toFixed(1)+"%"));
 const flow=$("op-flow");
 flow.replaceChildren();
 line(flow,"事件时间","身份 / 来源","检查阶段","裁决","转发状态","请求 / 证据");
 for(const x of events.slice(0,50)){
  if(x.source==="reporter"){
   line(flow,reportTime(x),x.evidence_source||"测试端",x.access_path==="direct"?"直连观测":"防护路径观测",observation(x),"—",x.request_id);
   continue;
  }
  const row=line(flow,x.timestamp||(historic?history?.date:null),labels[x.identity]||x.identity||x.source,({authentication_required:"身份鉴权",identity_not_authorized:"访问授权",authorized_precheck_only:"管理员预检"})[x.reason]||x.reason||x.event_type,x.result==="denied"?"拒绝":x.reason==="authorized_precheck_only"?"仅预检通过":x.result,historic||x.forwarded===false?"未转发":x.forwarded?"已转发":"—",x.reference||x.request_id);
  if(replay&&x===e)row.className="pass";
 }
}
ota.querySelectorAll("button[data-scene]").forEach(b=>b.onclick=()=>{followScene=false;scene=+b.dataset.scene;if(source==="replay")source="history";draw()});
$("op-history").onclick=()=>{followSource=false;source="history";draw()};
$("op-now").onclick=()=>{followSource=true;source="current";draw()};
$("op-replay").onclick=()=>{
 followSource=false;
 index=source==="replay"?(index+1)%history.decisions.length:0;
 source="replay";scene=history.decisions[index].result==="allowed"?2:1;draw();
};
$("op-manage").onclick=()=>{leave();window.otaPanel.open("policy")};
$("op-live").onclick=()=>{leave();window.otaPanel.open()};
$("op-actions").onclick=()=>{leave();$("devices").scrollIntoView()};
ota.querySelectorAll(".op-values button").forEach(b=>b.onclick=()=>{if(!dlg.open)expand(ota);$("op-flow").scrollIntoView()});

const placeholder=geo.querySelector(".go2-map-status");
placeholder.querySelector("svg").remove();
placeholder.className="op-bar";
placeholder.insertAdjacentHTML("beforeend",'<span id="last-odom"></span>');
placeholder.insertAdjacentHTML("afterend",`
<div class="op-bar"><button id="import-map">导入栅格图</button><input hidden id="map-file" type="file" accept="image/png,image/jpeg"><button id="map-open">绘制 / 编辑</button><span id="map-note"></span></div>
<div class="map-grid"><div><canvas id="op-map" width="1200" height="650"></canvas>
<div class="op-bar wide"><button id="zoom-in">＋</button><button id="zoom-out">－</button><button id="undo-point">撤销顶点</button><button id="clear-map">删除围栏</button><span id="coord"></span></div></div>
<aside class="wide"><strong>禁区设置 · 本地草稿</strong>
<label>围栏名称<input id="zone" value="禁区 A"></label><label>地图 ID<input id="map-id"></label>
<label>地图版本<input id="map-ver" value="1"></label><label>坐标系<input id="frame" value="map"></label>
<label>地图分辨率（米/像素）<input type="number" id="res" step="any" min="0"></label>
<label>左下角原点 X / Y（米，北向上）</label><div class="op-bar"><input type="number" id="ox" value="0"><input type="number" id="oy" value="0"></div>
<label>缓冲距离 m<input type="number" id="buffer" value="0.3" min="0" step="any"></label>
<p>告警 3 次 · 立即趴下 · 120 秒内撤离 · A* 重规划</p>
<button id="save-map">保存草稿</button>
<details><summary>策略详情</summary><pre id="map-json"></pre></details></aside></div>
<div id="geo-steps"><strong>避险流程</strong>${["正常运行","违规确认","告警与趴下","安全检查","站立","自主撤离","离开禁区","A* 重规划","恢复任务"].map(x=>"<span>"+x+"</span>").join("")}</div>
`);
const canvas=$("op-map"),ctx=canvas.getContext("2d"),fields=["zone","map-id","map-ver","frame","res","ox","oy","buffer"];
let image,mapSource,points=[],scale=1,x=0,y=0,drag,version=0;
function paint(){
 ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,1200,650);
 if(!image){
  ctx.textAlign="center";ctx.fillStyle="#bcd7eb";ctx.font="bold 32px sans-serif";
  ctx.fillText("＋  导入 SLAM 栅格地图",600,300);
  ctx.font="24px sans-serif";ctx.fillText("支持 PNG、JPEG",600,360);return;
 }
 ctx.setTransform(scale,0,0,scale,x,y);ctx.drawImage(image,0,0);
 ctx.beginPath();points.forEach(p=>ctx.lineTo(...p));ctx.closePath();
 ctx.fillStyle="#ff304244";ctx.fill();
 const width=+$("buffer").value/+$("res").value;
 if(Number.isFinite(width)&&width>0){
  ctx.strokeStyle="#ffa21366";ctx.lineWidth=2*width;ctx.setLineDash([10/scale,6/scale]);ctx.stroke();
 }
 ctx.setLineDash([]);ctx.strokeStyle="#ff505e";ctx.lineWidth=4/scale;ctx.stroke();
 for(const p of points){ctx.beginPath();ctx.arc(...p,8/scale,0,Math.PI*2);ctx.fillStyle="white";ctx.fill();ctx.stroke()}
}
function dirty(){put("map-note","草稿 · 未校准");put("map-json","保存后生成");paint()}
function loadImage(src,restore=false){
 const im=new Image();
 im.onload=()=>{
  URL.revokeObjectURL(im.src);mapSource=src;image=im;scale=Math.min(1200/im.width,650/im.height);x=(1200-im.width*scale)/2;y=(650-im.height*scale)/2;
  if(!restore){points=[];dirty()}else paint();
 };
 im.onerror=()=>put("map-note","地图无法读取");const bytes=Uint8Array.from(atob(src.split(",")[1]),c=>c.charCodeAt(0));
 im.src=URL.createObjectURL(new Blob([bytes],{type:src.startsWith("data:image/png")?"image/png":"image/jpeg"}));
}
const key="efw.go2-real.map.v1";
try{
 const saved=JSON.parse(localStorage.getItem(key));
 if(saved){
  fields.forEach(id=>$(id).value=saved.inputs[id]);points=saved.points;version=saved.policy.version;
  loadImage(saved.src,true);put("map-json",JSON.stringify(saved.policy,null,2));put("map-note","已保存 · 未校准 "+saved.date);
 }
}catch{put("map-note","本机地图不可用")}
paint();
$("import-map").onclick=()=>$("map-file").click();
$("map-open").onclick=()=>{if(!dlg.open)expand(geo);if(!image)$("map-file").click()};
$("map-file").onchange=ev=>{
 const file=ev.target.files[0];if(!file)return;
 const reader=new FileReader();
 reader.onload=()=>{if(!dlg.open)expand(geo);$("map-id").value=file.name;$("res").value="";loadImage(reader.result)};
 reader.readAsDataURL(file);
};
fields.forEach(id=>$(id).oninput=dirty);
function pixel(e){
 const rect=canvas.getBoundingClientRect();
 return [((e.clientX-rect.left)*1200/rect.width-x)/scale,((e.clientY-rect.top)*650/rect.height-y)/scale];
}
const inside=([a,b])=>a>=0&&b>=0&&a<=image.width&&b<=image.height;
canvas.onpointerdown=e=>{
 if(!image)return $("map-file").click();
 if(!dlg.open)return expand(geo);
 const p=pixel(e);canvas.setPointerCapture(e.pointerId);
 const i=points.findIndex(q=>Math.hypot(q[0]-p[0],q[1]-p[1])*scale<14);
 if(e.shiftKey)drag={p};
 else if(inside(p)){drag={i:i<0?points.push(p)-1:i};dirty()}
};
canvas.onpointermove=e=>{
 if(!image)return;
 const p=pixel(e);put("coord",p.map(Math.round).join(", ")+" px · Shift 拖动平移");
 if(!drag)return;
 if(drag.p){x+=(p[0]-drag.p[0])*scale;y+=(p[1]-drag.p[1])*scale;paint()}
 else if(inside(p)){points[drag.i]=p;dirty()}
};
canvas.onlostpointercapture=()=>drag=null;
for(const [id,f] of [["zoom-in",1.25],["zoom-out",.8]])$(id).onclick=()=>{scale*=f;x=600+(x-600)*f;y=325+(y-325)*f;paint()};
$("undo-point").onclick=()=>{points.pop();dirty()};
$("clear-map").onclick=()=>{points=[];dirty()};
function validPolygon(){
 const cross=([a,b],[c,d],[e,f])=>(c-a)*(f-b)-(d-b)*(e-a);
 const n=points.length,at=i=>points[i%n];
 if(n<3||!points.every(inside))return false;
 for(let i=0;i<n;i++){
  const a=at(i),b=at(i+1);
  if(!cross(a,b,at(i+2)))return false;
  for(let j=i+2;j<n;j++){
   if(!i&&j===n-1)continue;
   const c=at(j),d=at(j+1);
   if(cross(a,b,c)*cross(a,b,d)<=0&&cross(c,d,a)*cross(c,d,b)<=0&&
    [0,1].every(k=>Math.max(Math.min(a[k],b[k]),Math.min(c[k],d[k]))<=Math.min(Math.max(a[k],b[k]),Math.max(c[k],d[k]))))return false;
  }
 }
 return true;
}
$("save-map").onclick=()=>{
 const inputs=Object.fromEntries(fields.map(id=>[id,$(id).value.trim()]));
 const res=+inputs.res;
 if(!image||!validPolygon()||!Object.values(inputs).every(Boolean)||!(res>0)||+inputs.buffer<0)return put("map-note","请检查地图参数及多边形顶点");
 const policy={name:inputs.zone,version:version+1,map_id:inputs["map-id"],map_version:inputs["map-ver"],frame:inputs.frame,calibrated:false,
 vertices:points.map(([u,v])=>[+inputs.ox+u*res,+inputs.oy+(image.height-v)*res]),buffer_m:+inputs.buffer,type:"forbidden",alerts:3,action:"lie_down",deadline_s:120,planner:"A*",resume:"replan"};
 const date=new Date().toLocaleString("zh-CN",{hour12:false});
 try{localStorage.setItem(key,JSON.stringify({src:mapSource,points,inputs,policy,date}));version++;put("map-json",JSON.stringify(policy,null,2));put("map-note","已保存 v"+version+" · 未校准 "+date)}
 catch{put("map-note","本地空间不足，请缩小图片")}
};
const table=cryptoCard.querySelector("table"),details=document.createElement("details");
details.innerHTML="<summary>多模态业务流 · 会话帧与最近收发</summary>";
table.before(details);details.append(table);
cryptoCard.querySelector(".lab-pipeline").remove();
details.insertAdjacentHTML("beforebegin",`
<div id="pipes">
<div class="pipe-head"><span>${hardware("go2")}Jetson · Go2</span><span>${hardware("security-box")}具身防火墙</span><span>${hardware("agentic-rack")}数据中心</span></div>
<div class="up"><span>上行 · 点云 / 图像</span><b>→</b><span>接收 · AES-GCM 加密</span><b><svg width="16" height="18" viewBox="0 0 16 18" fill="none" stroke="currentColor" stroke-width="1.6" aria-label="密文"><rect x="2" y="7" width="12" height="10" rx="2"/><path d="M5 7V4a3 3 0 0 1 6 0v3M8 11v3"/></svg> →</b><span>解密 · 授权使用</span></div>
<div class="down"><span>本体执行</span><b>←</b><span>解密 · 完整性与策略检查</span><b>← <svg width="16" height="18" viewBox="0 0 16 18" fill="none" stroke="currentColor" stroke-width="1.6" aria-label="密文"><rect x="2" y="7" width="12" height="10" rx="2"/><path d="M5 7V4a3 3 0 0 1 6 0v3M8 11v3"/></svg></b><span>下行 · 指令加密</span></div>
</div>
<p id="flow-state">双向加解密流程示意</p>
<div class="op-bar"><select id="example"><option>文本</option><option>图像</option><option>坐标</option><option>指令</option></select><button id="encrypt-example">运行加解密</button><span>本地演示</span></div>
<div id="samples">${["原始样本","AES-GCM 密文","授权解密"].map(t=>"<div>"+t+"<code>—</code></div>").join("")}</div>
<div class="wide"><p class="lab-source">本机历史实测 · 2026-12-14　32 × 16 KiB　加密 3.245 ms　解密 2.690 ms</p></div>`);
$("expand-crypto").addEventListener("click",()=>details.open=dlg.open);
table.onclick=e=>{
 const row=e.target.closest("tbody tr");if(!row)return;
 $("pipes").dataset.direction=row.cells[1].textContent;
 put("flow-state",row.cells[0].textContent+" · "+row.cells[1].textContent+" · 加解密流程示意");
};
$("encrypt-example").onclick=async()=>{
 const i=$("example").selectedIndex,cells=cryptoCard.querySelectorAll("code");
 const button=$("encrypt-example");button.disabled=true;
 try{
  const raw=["Go2 · Secure channel","",JSON.stringify({x:2.35,y:1.78}),"status · dry run"][i];
  const bytes=i===1?new Uint8Array(await (await fetch("/static/hardware/go2.svg")).arrayBuffer()):new TextEncoder().encode(raw);
  const k=await crypto.subtle.generateKey({name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  const alg={name:"AES-GCM",iv:crypto.getRandomValues(new Uint8Array(12))};
  const start=performance.now(),sealed=await crypto.subtle.encrypt(alg,k,bytes),elapsed=performance.now()-start;
  const decryptStart=performance.now();
  const opened=new Uint8Array(await crypto.subtle.decrypt(alg,k,sealed));
  const decryptMs=performance.now()-decryptStart;
  if(elapsed>0&&decryptMs>0)recordSample(bytes.length,elapsed,decryptMs);
  const hex=b=>Array.from(new Uint8Array(b).slice(0,12),x=>x.toString(16).padStart(2,"0")).join("");
  cells[0].textContent=raw||"Go2 SVG · "+bytes.length+" B";
  cells[1].textContent=hex(sealed)+"… "+sealed.byteLength+" B · "+(elapsed?elapsed.toFixed(2)+" ms":"低于计时分辨率");
  cells[2].textContent=(i===1?"SVG · "+opened.length+" B":new TextDecoder().decode(opened))+" · 完整性通过";
  if(i===1)for(const [cell,b] of [[cells[0],bytes],[cells[2],opened]]){
   const im=new Image();im.src=URL.createObjectURL(new Blob([b],{type:"image/svg+xml"}));im.onload=()=>URL.revokeObjectURL(im.src);cell.append(im);
  }
 }catch{cells.forEach(c=>c.textContent="样本处理失败")}finally{button.disabled=false}
};
const filters=document.createElement("div");
filters.className="op-bar";
filters.innerHTML='<select id="op-type" aria-label="安全模块筛选"><option value="">全部模块</option><option value="ota|guard">OTA</option><option value="geo|fence">围栏</option><option value="crypto|replay|key|integrity">数据</option></select><input id="op-search" aria-label="设备或事件类型" placeholder="设备或事件类型"><input type="datetime-local" id="op-since" aria-label="起始时间" title="起始时间">';
$("gateway-health").after(filters);
function filterEvents(){
 const list=$("event-list");
 list.querySelectorAll("[data-extra]").forEach(row=>row.remove());
 const extras=live?.round.events||[];
 const rows=document.createDocumentFragment();
 for(const event of extras.filter(e=>e.event_type!=="heartbeat"&&e.event_type!=="telemetry").slice(0,30)){
  const tr=document.createElement("tr");
  tr.dataset.extra="ota";
  tr.dataset.time=event.timestamp;
  tr.dataset.device=event.device_id||"";
  tr.insertCell().textContent=eventTime(event.timestamp);
  tr.insertCell().textContent="OTA · "+({live:"本轮",history:"历史",replay:"回放"}[event.data_mode]||"未知来源");
  const detail=document.createElement("details");
  const title=document.createElement("summary");
  title.textContent=displayName([event.source,event.result,event.reason].filter(Boolean).join(" · "));
  const fields=[event.device_id,event.policy_id,event.policy_version,event.request_id,event.demo_run_id,event.evidence_ref];
  detail.append(title,document.createTextNode(fields.filter(v=>v!=null).map(displayName).join(" · ")));
  tr.insertCell().append(detail);
  rows.append(tr);
 }
 list.append(rows);
 const pattern=new RegExp($("op-type").value,"i"),since=$("op-since").valueAsNumber;
 [...$("event-list").rows].forEach((row,i)=>{
  const e=row.dataset.extra?{event:"ota",timestamp:row.dataset.time,device_id:row.dataset.device}:data?.events?.[i]||{};
  row.hidden=!pattern.test(e.event)||![row.textContent,e.device_id,e.event].join(" ").includes($("op-search").value)||
   (Number.isFinite(since)&&new Date(e.timestamp)<new Date($("op-since").value));
 });
}
filters.oninput=filterEvents;
const samples=[];
const trends=document.createElement("div");
trends.className="wide";
trends.hidden=true;
trends.innerHTML='<div class="op-bar">本次演示性能　<span id="quantiles"></span></div><div id="charts"></div>';
details.before(trends);
function recordSample(size,seal,open){
 trends.hidden=false;
 samples.push([size/1000/seal,size/1000/open,seal+open]);
 if(samples.length>60)samples.shift();
 const sorted=samples.map(v=>v[2]).sort((a,b)=>a-b);
 put("quantiles",[50,95,99].map(q=>"P"+q+" "+sorted[Math.ceil(q*sorted.length/100)-1].toFixed(2)+" ms").join("　"));
 $("charts").replaceChildren();
 ["加密 MB/s","解密 MB/s","往返处理 ms"].forEach((name,i)=>{
  const chart=document.createElement("div"),values=samples.map(v=>v[i]);
  chart.textContent=name+"　"+values.at(-1).toFixed(2);
  const bars=document.createElement("div");
  for(const v of values){
   const bar=document.createElement("i");bar.style.height=(100*v/Math.max(...values))+"%";bars.append(bar);
  }
  chart.append(bars);$("charts").append(chart);
 });
}
let stamp=0,roundStamp=0;
function clearRound(){
 subscription?.abort();
 subscription=null;
 live=null;
}
function receiveRound(status,round){
 const latest=round.latest?.reporter;
 if(followSource&&(status.guard_online||latest)){
  source="current";
  if(followScene&&latest)scene=latest.access_path==="direct"?0:1;
 }
 live={status,round};
 draw();filterEvents();
}
function watchReports(runId){
 if(subscription?.runId===runId)return;
 subscription?.abort();
 const watcher=new AbortController();
 watcher.runId=runId;
 subscription=watcher;
 window.otaPanel.subscribe(runId,watcher.signal,round=>{
  if(subscription===watcher&&live?.status.demo_run_id===runId&&!(round.events[0]?.seq<live.round.events[0]?.seq))receiveRound(live.status,round);
 }).catch(()=>{}).finally(()=>{if(subscription===watcher)subscription=null});
}
function reset(){
 clearRound();followSource=followScene=true;scene=1;
 leave();epoch++;source="history";online=false;next=0;last=null;draw();
}
function update(d,device,visible){
 const hasPanels=visible||!$("security-lab").hidden;
 document.querySelectorAll(".domain-nav [data-domain]:not([data-domain=behavior])")
   .forEach(button=>button.hidden=!hasPanels);
 geo.querySelectorAll("button:not(#expand-geo),input").forEach(el=>{
  if(el.id)el.disabled=!d.admin;
 });
 canvas.style.pointerEvents=d.admin?"":"none";
 if(!d.admin||ota.hidden){
  if(deviceId)reset();
  deviceId=null;filterEvents();return;
 }
 if(deviceId!==device.id){reset();deviceId=device.id}
 filterEvents();
 stamp=Date.now();
 online=visible&&d.gateway.online&&d.controller==="online"&&device.enabled;
 const pos=online?device.state?.position_m:null;
 if(Number.isFinite(pos?.x)&&Number.isFinite(pos?.y)){
  put("last-odom","最近收到里程计 "+pos.x.toFixed(2)+" / "+pos.y.toFixed(2)+" m · "+new Date().toLocaleTimeString()+"");
 }else if($("last-odom").textContent&&!$("last-odom").textContent.includes("过期")){
  $("last-odom").prepend("过期 · ");
 }
 const receipt=d.events.find(e=>e.event==="command_result"&&e.device_id===device.id);
 last=receipt?(receipt.ok?"执行回执成功":receipt.reason||"未通过"):"—";
 const fence=online?d.gateway.confirmed?.geofence:null;
 [...$("geo-steps").children].forEach(b=>b.classList.toggle("pass",b.textContent===fence?.status));
 if(!visible||Date.now()<next){draw();return}
 next=Date.now()+5000;
 const current=++epoch;
 window.otaPanel.readRound().then(result=>{
  if(current!==epoch)return;
  roundStamp=Date.now();
  const {status,round}=result;
  const newer=live?.round.demo_run_id===round.demo_run_id&&live.round.events[0]?.seq>(round.events[0]?.seq??0);
  receiveRound(status,newer?live.round:round);
  watchReports(status.demo_run_id);
 }).catch(()=>{if(current===epoch){clearRound();draw();filterEvents()}});
 draw();
}
setInterval(()=>{
 if(live&&Date.now()-roundStamp>12000){clearRound();draw();filterEvents()}
 if(stamp&&Date.now()-stamp>10000){
  stamp=0;epoch++;online=false;clearRound();last="数据过期";draw();
  if($("last-odom").textContent)$("last-odom").prepend("过期 · ");
  put("go2-xy","—");put("go2-gap","—");
  put("go2-fence-status","数据过期");put("go2-crypto-status","数据过期");
  $("geo-steps").querySelectorAll(".pass").forEach(b=>b.classList.remove("pass"));
 }
},2000);
window.operations={reset,update,history:r=>{history=r;draw()}};
draw();
})();
