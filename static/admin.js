const loginBox = document.getElementById("loginBox");
const mainBox  = document.getElementById("mainBox");
const statsBox = document.getElementById("statsBox");
const btnLogout = document.getElementById("btnLogout");

const u = document.getElementById("u");
const p = document.getElementById("p");
const msgLogin = document.getElementById("msgLogin");

const file = document.getElementById("file");
const msgUpload = document.getElementById("msgUpload");

const active5m = document.getElementById("active5m");
const uvToday  = document.getElementById("uvToday");
const srvTime  = document.getElementById("srvTime");

const tbWatchers = document.getElementById("tbWatchers");
const tbVideos = document.getElementById("tbVideos");

const cvUv = document.getElementById("cvUv");
const cvWatch = document.getElementById("cvWatch");
const btnRangeToday = document.getElementById("btnRangeToday");
const btnRangeWeek = document.getElementById("btnRangeWeek");
const btnExportCsv = document.getElementById("btnExportCsv");

let currentRange = "today";

function fmtSec(sec){
  sec = Math.round(sec||0);
  const h = Math.floor(sec/3600);
  const m = Math.floor((sec%3600)/60);
  const s = sec%60;
  if(h>0) return `${h}h ${m}m ${s}s`;
  if(m>0) return `${m}m ${s}s`;
  return `${s}s`;
}
function fmtTime(ts){
  if(!ts) return "-";
  return new Date(ts*1000).toLocaleString();
}

function drawLineChart(canvas, labels, values){
  if(!canvas) return;
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0,0,W,H);

  // frame
  ctx.globalAlpha = 0.25;
  ctx.beginPath();
  ctx.rect(0.5,0.5,W-1,H-1);
  ctx.stroke();
  ctx.globalAlpha = 1;

  if(!values || values.length===0){
    ctx.globalAlpha = 0.7;
    ctx.fillText("暂无数据", 10, 20);
    ctx.globalAlpha = 1;
    return;
  }

  const maxV = Math.max(...values, 1);
  const minV = Math.min(...values, 0);
  const padL=36, padR=10, padT=10, padB=24;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  // axes
  ctx.globalAlpha = 0.35;
  ctx.beginPath();
  ctx.moveTo(padL, padT);
  ctx.lineTo(padL, H-padB);
  ctx.lineTo(W-padR, H-padB);
  ctx.stroke();
  ctx.globalAlpha = 1;

  // line
  ctx.beginPath();
  values.forEach((v, i)=>{
    const x = padL + (values.length===1 ? 0 : (i/(values.length-1))*plotW);
    const y = padT + (1 - ((v-minV)/(maxV-minV || 1))) * plotH;
    if(i===0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
  });
  ctx.stroke();

  // points
  values.forEach((v, i)=>{
    const x = padL + (values.length===1 ? 0 : (i/(values.length-1))*plotW);
    const y = padT + (1 - ((v-minV)/(maxV-minV || 1))) * plotH;
    ctx.beginPath();
    ctx.arc(x,y,2,0,Math.PI*2);
    ctx.fill();
  });

  // ticks (last 6 labels)
  ctx.globalAlpha = 0.75;
  ctx.font = "12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
  const n = values.length;
  const step = Math.max(1, Math.floor(n/6));
  for(let i=0;i<n;i+=step){
    const x = padL + (n===1 ? 0 : (i/(n-1))*plotW);
    const t = labels[i] || "";
    ctx.fillText(t, Math.max(0, x-12), H-6);
  }
  ctx.globalAlpha = 1;
}

async function login(){
  msgLogin.textContent = "";
  const username = (u.value||"").trim();
  const password = (p.value||"").trim();
  const r = await fetch("/api/admin/login", {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({username, password})
  });
  const j = await r.json().catch(()=>({ok:false,msg:"登录失败"}));
  if(!r.ok || !j.ok){
    msgLogin.textContent = j.msg || "登录失败";
    return;
  }
  loginBox.style.display="none";
  mainBox.style.display="";
  statsBox.style.display="";
  btnLogout.style.display="";
  msgUpload.textContent = "登录成功。";
  await refreshStats();
}

async function uploadExcel(){
  msgUpload.textContent = "";
  const f = file.files[0];
  if(!f){ msgUpload.textContent = "请选择 .xlsx 文件"; return; }
  const fd = new FormData();
  fd.append("file", f);
  const r = await fetch("/api/admin/upload_excel", {method:"POST", body: fd});
  const j = await r.json().catch(()=>({ok:false,msg:"上传失败"}));
  if(!r.ok || !j.ok){
    msgUpload.textContent = j.msg || "上传失败";
    return;
  }
  msgUpload.textContent = `上传成功：条目数 ${j.count}，生成时间 ${fmtTime(j.generated_at)}`;
}

async function logout(){
  await fetch("/api/admin/logout", {method:"POST"}).catch(()=>{});
  location.href="/admin";
}

async function refreshStats(){
  const r = await fetch(`/api/admin/stats_detail?range=${encodeURIComponent(currentRange)}&_=${Date.now()}`);
  const j = await r.json().catch(()=>null);
  if(!j || !j.ok) return;

  active5m.textContent = j.active_visitors_5m;
  // 兼容 UI 文案：range=week 时显示“本周UV”
  uvToday.textContent = j.unique_visitors;
  srvTime.textContent = fmtTime(j.server_time);

  // charts
  const series = (j.series_hourly || []);
  const labels = series.map(x=>{
    const d = new Date((x.bucket||0)*1000);
    const hh = String(d.getHours()).padStart(2,"0");
    return hh;
  });
  drawLineChart(cvUv, labels, series.map(x=>Number(x.uv||0)));
  drawLineChart(cvWatch, labels, series.map(x=>Math.round(Number(x.watch_seconds||0)/60)));

  tbWatchers.innerHTML = "";
  (j.top_watchers || []).slice(0,30).forEach(x=>{
    const tr = document.createElement("tr");
    tr.innerHTML = `<td style="font-family:monospace">${x.visitor_id}</td><td>${fmtSec(x.watch_seconds)}</td>`;
    tbWatchers.appendChild(tr);
  });
  if(!tbWatchers.children.length){
    tbWatchers.innerHTML = `<tr><td colspan="2" style="color:rgba(255,255,255,.6)">暂无数据</td></tr>`;
  }

  tbVideos.innerHTML = "";
  (j.by_video || []).slice(0,30).forEach(x=>{
    const name = (x.video_title || x.video_id || "(unknown)").slice(0,40);
    const tr = document.createElement("tr");
    tr.innerHTML = `<td title="${(x.video_title||"")}" style="max-width:360px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${name}</td><td>${x.video_uv||0}</td><td>${fmtSec(x.watch_seconds)}</td>`;
    tbVideos.appendChild(tr);
  });
  if(!tbVideos.children.length){
    tbVideos.innerHTML = `<tr><td colspan="2" style="color:rgba(255,255,255,.6)">暂无数据</td></tr>`;
  }
}

function setRange(r){
  currentRange = r;
  btnRangeToday.classList.toggle("primary", r==="today");
  btnRangeWeek.classList.toggle("primary", r==="week");
  refreshStats();
}

function exportCsv(){
  // 直接下载（保持 cookie/session）
  window.open(`/api/admin/export_csv?range=${encodeURIComponent(currentRange)}`, "_blank");
}

document.getElementById("btnLogin").addEventListener("click", login);
document.getElementById("btnUpload").addEventListener("click", uploadExcel);
btnLogout.addEventListener("click", logout);
p.addEventListener("keydown",(e)=>{ if(e.key==="Enter") login(); });

btnRangeToday.addEventListener("click", ()=>setRange("today"));
btnRangeWeek.addEventListener("click", ()=>setRange("week"));
btnExportCsv.addEventListener("click", exportCsv);

setInterval(()=>{ if(mainBox.style.display!=="none") refreshStats(); }, 5000);
