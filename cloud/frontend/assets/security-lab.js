"use strict";
(() => {
  const panel = by("security-lab"), canvas = by("lab-map"), ctx = canvas.getContext("2d");
  const field = key => by("lab-"+key);
  let fence=null, pending=false, queued=false, generation=0;

  function draw() {
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if (!w || !h) return;
    const ratio=window.devicePixelRatio || 1;
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
    ctx.scale(ratio,ratio);
    const point=fence?.position, extent=Math.max(6.4,Math.abs(point?.[0]||0)+.6);
    const height=Math.max(3.45,Math.abs(point?.[1]||0)+.65);
    const k=Math.min(w/(2*extent),h/(2*height));
    const X=x=>w/2+x*k,Y=y=>h/2-y*k;
    function line(points,color,width=1,dashes=[]) {
      ctx.beginPath();ctx.setLineDash(dashes);ctx.strokeStyle=color;ctx.lineWidth=width;
      for(const [x,y] of points) ctx.lineTo(X(x),Y(y));
      ctx.stroke();ctx.setLineDash([]);
    }
    function box(x,y,dx,dy,fill,border) {
      ctx.fillStyle=fill;ctx.fillRect(X(x),Y(y+dy),dx*k,dy*k);
      if(border){ctx.lineWidth=1.4;ctx.strokeStyle=border;ctx.strokeRect(X(x),Y(y+dy),dx*k,dy*k);}
    }
    function text(s,x,y,color="#9eb6cb",size=12) {
      ctx.fillStyle=color;ctx.font="500 "+size+"px system-ui, sans-serif";
      ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(s,x,y);
    }
    for(let i=-14;i<=14;i++){
      const color=i%2?"#10253b":"#18314a";
      line([[i/2,-7],[i/2,7]],color);line([[-7,i/2],[7,i/2]],color);
    }
    line([[-6,5.8],[5.8,5.8],[5.8,-6]],"#607991",4);
    line([[5.72,-1.25],[5.72,1.25]],"#7eb4ca",6);
    for(const side of [-1,1]) line([[-4.55,side*.84],[5.32,side*.84]],"#54758d",1.6,[.53*k,.19*k]);
    for(let i=0;i<3;i++) box(2.84+.16*i,-2.08,.12,.64,"#7e7666");
    if(fence){
      const [[x,y],,[u,v]]=fence.boundary,b=fence.buffer;
      ctx.setLineDash([5,4]);box(x-b,y-b,u-x+2*b,v-y+2*b,"#e8a54b12","#e9b866");ctx.setLineDash([]);
      box(x,y,u-x,v-y,"#e8815520","#ff9168");
      for(let j=0;j<6;j++){
        const left=-3.725+j*1.55;
        box(left,1.715,1.45,.65,"#533c3d","#b47c68");
        for(let i=0;i<3;i++) box(left+.06+.465*i,1.79,.394,.5,"#916152");
      }
      const labelWidth=w>500?82:62;
      ctx.fillStyle="#462e29";ctx.fillRect(X(.8)-labelWidth/2,Y(2.04)-11,labelWidth,22);
      text("货架禁区",X(.8),Y(2.04),"#fff0d9",w>500?14:11);
      line(fence.track,"#59d5ff",3);
    }
    if(point){
      const [x,y]=point;
      for(const [radius,fill] of [[20,"#49e9c225"],[12,"#49e9c250"],[6,"#68ffce"]]){
        ctx.fillStyle=fill;ctx.beginPath();ctx.arc(X(x),Y(y),radius,0,Math.PI*2);ctx.fill();
      }
      text("Go2",X(x),Y(y)-27,"#9fffe1",14);
    } else text("等待 Gazebo 位置回传",w/2,h/2);
    text("N ↑",25,23,"#bdd5ee");
    text("1 m",22+k/2,h-30);
    ctx.fillStyle="#a2bdcf";ctx.fillRect(22,h-18,k,2);
    if(w>480) text("装卸通道",X(-3.4),Y(-1.27));
  }

  function renderFence(value){
    fence=value;
    field("frame").textContent=value?"仓库地图 v"+value.map_version+" · 货架禁区 · 里程计接收 "+eventTime(value.received_at*1000).slice(-8):"仿真仓库 · 等待状态上报";
    field("state").textContent=value?.status||"等待定位";
    field("state").classList.toggle("ok",value?.status==="安全区内");
    field("gap").textContent=value?.distance==null?"—":Math.abs(value.distance).toFixed(2)+" m";
    field("xy").textContent=value?.position?value.position.map(v=>Math.abs(v)<.005?"0.00":v.toFixed(2)).join(" / ")+" m":"—";
    field("policy").textContent=value?"v"+value.version+" · 已验签":"—";
    field("buffer").textContent=value?"缓冲区 "+value.buffer+" m":"缓冲区";
    draw();
  }
  function renderTraffic(session, batch) {
    const gw=data?.gateway;
    const local=gw?.local;
    const both=session && gw?.robot_tls==="TLSv1.3";
    field("crypto").textContent=both?"双段 mTLS":session?"中心与网关已认证":"等待网关连接";
    field("crypto").classList.toggle("ok",!!both);
    field("cipher").textContent="中心 ↔ 网关 · "+(session?"TLS 1.3 · "+(session.cipher||"套件未回传"):"等待协商");
    field("gateway").textContent=local?"本机网关":"安全网关";
    renderFlows("lab",session,batch?.streams);
  }
  function renderBatch(batch){
    const text=batch?"本机样本 "+batch.streams.length+"/"+batch.total+" 通过 · "+batch.elapsed_ms+" ms":"本机 AES-256-GCM 样本未验证";
    field("result").textContent=text;
  }
  async function refresh(run=false){
    if(pending){if(run) queued=true;return;}
    if(panel.hidden || !token || !data || document.hidden) return;
    const session=token, epoch=generation;
    pending=true;
    if(run) field("run").disabled=true;
    try{
      const result=await request("/api/security-lab/normal",run?{}:undefined);
      if(epoch!==generation || token!==session || panel.hidden) return;
      renderFence(result.fence);
      renderTraffic(result.session,result.crypto);
      renderBatch(result.crypto);
    } catch(error){
      if(epoch!==generation || token!==session) return;
      renderFence(null);
      renderTraffic(null);
      if(run) renderBatch(null);
      field("result").textContent="未取得服务回执，请重试";
    } finally {pending=false;field("run").disabled=false;if(queued){queued=false;refresh(true);}}
  }
  field("run").onclick=()=>refresh(true);
  new ResizeObserver(draw).observe(canvas);
  by("logout").addEventListener("click",()=>{generation++;queued=false;renderBatch(null);renderFence(null);renderTraffic(null);});
  setInterval(()=>refresh(),500);
})();
