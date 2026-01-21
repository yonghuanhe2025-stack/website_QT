// static/app.js
// One script for both index.html and watch.html

/* ---- analytics: visitor_id / page_view / heartbeat ---- */
function getVisitorId(){
  const key = "web_v07_visitor_id";
  let id = localStorage.getItem(key);
  if(!id){
    id = (crypto?.randomUUID ? crypto.randomUUID() : (Date.now()+"-"+Math.random()));
    localStorage.setItem(key, id);
  }
  return id;
}
function trackPageView(){
  fetch("/api/track/page_view", {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({ visitor_id: getVisitorId(), path: location.pathname })
  }).catch(()=>{});
}
trackPageView();

function startHeartbeat(videoEl, videoId, videoTitle){
  let lastTs = Date.now();
  setInterval(() => {
    const now = Date.now();
    const delta = (now - lastTs) / 1000.0;
    lastTs = now;
    const isPlaying = (!!videoEl && !videoEl.paused && !videoEl.ended && videoEl.readyState >= 2);
    fetch("/api/track/heartbeat", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({
        visitor_id: getVisitorId(),
        path: location.pathname,
        video_id: videoId || "",
        video_title: videoTitle || document.title || "",
        seconds_delta: delta,
        current_time: (videoEl ? (videoEl.currentTime||0) : 0),
        is_playing: isPlaying
      })
    }).catch(()=>{});
  }, 5000);
}
/* ---- /analytics ---- */

async function loadData() {
  const r = await fetch("/data/videos.json?_=" + Date.now());
  if (!r.ok) throw new Error("无法加载 /data/videos.json");
  return await r.json();
}

function b64decode(b64) {
  try { return decodeURIComponent(escape(atob(b64))); }
  catch { return atob(b64); }
}

function qs(name) {
  const u = new URL(location.href);
  return u.searchParams.get(name);
}

function normalize(s){ return (s||"").toLowerCase().trim(); }

/* ---- video thumbnail (first-frame preview) ----
   说明：
   - 不使用 canvas 抽帧（跨域视频常见无 CORS，会被浏览器拦截）
   - 使用 <video> preload=metadata，并 seek 到 0.1s 来显示首帧
   - 使用 IntersectionObserver 懒加载，避免首页一次性请求大量视频
*/
let _thumbIO = null;
function ensureThumbObserver(){
  if (_thumbIO) return _thumbIO;
  _thumbIO = new IntersectionObserver((entries)=>{
    for (const ent of entries){
      if (!ent.isIntersecting) continue;
      const v = ent.target;
      _thumbIO.unobserve(v);
      const src = v.dataset.src || "";
      if (!src) continue;

      // 绑定一次性元数据加载后 seek
      const onMeta = ()=>{
        try{
          // 部分浏览器 currentTime=0 不一定出首帧，取 0.1s 更稳定
          v.currentTime = 0.1;
        }catch(_){ /* ignore */ }
      };
      const onSeeked = ()=>{ try{ v.pause(); }catch(_){ } };
      const onErr = ()=>{ try{ v.removeAttribute('src'); v.load(); }catch(_){ } };

      v.addEventListener('loadedmetadata', onMeta, { once:true });
      v.addEventListener('seeked', onSeeked);
      v.addEventListener('error', onErr, { once:true });

      v.src = src;
      try{ v.load(); }catch(_){ }
      try{ v.pause(); }catch(_){ }
    }
  }, { root: null, rootMargin: '200px 0px', threshold: 0.01 });
  return _thumbIO;
}

function setupThumbs(root){
  const io = ensureThumbObserver();
  const scope = root || document;
  const vids = scope.querySelectorAll('video.thumb-video[data-src]');
  vids.forEach(v=> io.observe(v));
}
/* ---- /video thumbnail ---- */

function buildCategories(items){
  const map = new Map();
  for (const it of items){
    const c = it.category || "未分类";
    map.set(c, (map.get(c)||0) + 1);
  }
  // sort by count desc then name
  return [...map.entries()].sort((a,b)=> b[1]-a[1] || a[0].localeCompare(b[0], "zh"));
}

function matchQuery(it, q){
  if (!q) return true;
  const t = normalize(it.title);
  const d = normalize(it.desc);
  const c = normalize(it.category);
  return t.includes(q) || d.includes(q) || c.includes(q);
}

function renderIndex(payload){
  const items = payload.items || [];
  const grid = document.getElementById("grid");
  const empty = document.getElementById("empty");
  const qEl = document.getElementById("q");
  const badge = document.getElementById("countBadge");
  const catList = document.getElementById("catList");

  // activeCat === null 表示“总览/按分类分组展示”，但侧栏不显示“全部”入口
  let activeCat = null;
  let query = "";

  // 分类清单来自“分类”列（item.category），并按数量排序
  const cats = buildCategories(items);
  function renderCats(){
    catList.innerHTML = "";

    for (const [c,count] of cats){
      const el = document.createElement("div");
      el.className = "cat";
      el.textContent = `${c} (${count})`;
      el.onclick = ()=>{
        activeCat = c;
        // set active class
        [...catList.querySelectorAll(".cat")].forEach(x=>x.classList.remove("active"));
        el.classList.add("active");
        sync();
      };
      catList.appendChild(el);
    }
  }

  function filtered(){
    const q = normalize(query);
    return items.filter(it=>{
      const catOk = (activeCat===null) || (it.category===activeCat);
      return catOk && matchQuery(it, q);
    });
  }

  function cardFor(it){
    const card = document.createElement("div");
    card.className = "card";
    card.onclick = ()=> location.href = `/static/watch.html?id=${encodeURIComponent(it.id)}`;

    const thumb = document.createElement("div");
    thumb.className = "thumb";

    // 首帧预览：用 video 元素直接显示（跨域也可显示首帧，但不能 canvas 抽帧）
    const url = b64decode(it.url_b64 || "");
    const typ = (it.type || "video").toLowerCase();
    if (typ === "video" && url){
      const v = document.createElement('video');
      v.className = 'thumb-video';
      v.muted = true;
      v.playsInline = true;
      v.preload = 'metadata';
      v.setAttribute('muted','');
      v.setAttribute('playsinline','');
      v.setAttribute('webkit-playsinline','');
      // 懒加载：先不设 src，进入视口再加载
      v.dataset.src = url;
      thumb.appendChild(v);
    }

    const icon = document.createElement("div");
    icon.className = "play-icon";
    icon.textContent = "▶";
    thumb.appendChild(icon);

    const meta = document.createElement("div");
    meta.className = "meta";
    const title = document.createElement("div");
    title.className = "title";
    title.textContent = it.title || "(未命名)";
    const desc = document.createElement("div");
    desc.className = "desc";
    desc.textContent = it.desc || "";
    const tags = document.createElement("div");
    tags.className = "tags";
    const tag = document.createElement("div");
    tag.className = "tag";
    tag.textContent = it.category || "未分类";
    tags.appendChild(tag);

    meta.appendChild(title);
    meta.appendChild(desc);
    meta.appendChild(tags);

    card.appendChild(thumb);
    card.appendChild(meta);
    return card;
  }

  function groupByCategory(arr){
    const m = new Map();
    for (const it of arr){
      const c = it.category || "未分类";
      if (!m.has(c)) m.set(c, []);
      m.get(c).push(it);
    }
    // follow sidebar order (cats) first, then any residual categories
    const ordered = [];
    const seen = new Set();
    for (const [c] of cats){
      if (m.has(c)) { ordered.push([c, m.get(c)]); seen.add(c); }
    }
    for (const [c, list] of m.entries()){
      if (!seen.has(c)) ordered.push([c, list]);
    }
    return ordered;
  }

  function renderGrouped(arr){
    grid.innerHTML = "";
    const groups = groupByCategory(arr);
    for (const [c, list] of groups){
      const sec = document.createElement("div");
      sec.className = "section";

      const head = document.createElement("div");
      head.className = "section-head";

      const h = document.createElement("div");
      h.className = "section-title";
      h.textContent = c;

      const more = document.createElement("button");
      more.className = "btn ghost mini";
      more.textContent = `查看全部 (${list.length})`;
      more.onclick = (e)=>{
        e.stopPropagation();
        // 进入该分类视图
        activeCat = c;
        [...catList.querySelectorAll(".cat")].forEach(x=>x.classList.remove("active"));
        const hit = [...catList.querySelectorAll(".cat")].find(x=>x.textContent.startsWith(c + " ("));
        if (hit) hit.classList.add("active");
        sync();
      };

      head.appendChild(h);
      head.appendChild(more);

      // 与播放页风格一致：首页分组采用「纵向列表」，避免卡片被挤窄导致标题竖排
      const inner = document.createElement("div");
      inner.className = "section-list";
      // 每个分类在首页最多展示 10 个（横向滑动不容易拉长页面）
      for (const it of list.slice(0, 6)) inner.appendChild(cardFor(it));

      sec.appendChild(head);
      sec.appendChild(inner);
      grid.appendChild(sec);
    }
  }

  function sync(){
    const arr = filtered();
    badge.textContent = arr.length.toString();

    // 首页默认“总览”视图：按分类分组展示（更符合教程中心的管理方式）
    // 只要存在搜索词或进入单一分类，则回退为平铺列表。
    const q = normalize(query);
    const useGrouped = (activeCat === null) && (!q);

    // grouped 模式下：容器改为纵向 panel 列表（非网格），确保与子页面视觉一致
    grid.classList.toggle("grouped", useGrouped);

    if (useGrouped){
      renderGrouped(arr);
    } else {
      grid.innerHTML = "";
      for (const it of arr) grid.appendChild(cardFor(it));
    }
    empty.classList.toggle("hidden", arr.length !== 0);

    // 为新渲染的卡片绑定首帧预览懒加载
    setupThumbs(grid);
  }

  document.getElementById("btnSearch").onclick = ()=>{
    query = qEl.value || "";
    sync();
  };
  document.getElementById("btnClear").onclick = ()=>{
    qEl.value = "";
    query = "";
    activeCat = null;
    // reset active class（清空时取消所有选中）
    [...catList.querySelectorAll(".cat")].forEach(x=>x.classList.remove("active"));
    sync();
  };
  qEl.addEventListener("keydown", (e)=>{
    if (e.key === "Enter"){
      query = qEl.value || "";
      sync();
    }
  });

  renderCats();
  sync();
}

function renderWatch(payload){
  const items = payload.items || [];
  const id = qs("id");
  const it = items.find(x=>x.id===id) || items[0];

  const videoEl = document.getElementById("video");
  const nonVideo = document.getElementById("nonVideo");
  const titleEl = document.getElementById("title");
  const descEl = document.getElementById("desc");
  const catBadge = document.getElementById("catBadge");
  const recList = document.getElementById("recList");

  // 返回“教程中心”主界面（初始状态，不保留筛选/搜索参数）
  document.getElementById("btnGoHome").onclick = ()=> location.href = "/home";
  const q2 = document.getElementById("q2");
  q2.addEventListener("keydown", (e)=>{
    if (e.key === "Enter"){
      const q = q2.value || "";
      // 直接跳转到教程中心（而非 landing），并带入搜索参数
      location.href = "/home?q=" + encodeURIComponent(q);
    }
  });

  if (!it){
    titleEl.textContent = "未找到内容";
    descEl.textContent = "请返回教程中心。";
    return;
  }

  titleEl.textContent = it.title || "(未命名)";
  descEl.textContent = it.desc || "";
  catBadge.textContent = it.category || "未分类";

  const url = b64decode(it.url_b64 || "");
  const typ = (it.type || "video").toLowerCase();

  if (typ === "video"){
    nonVideo.classList.add("hidden");
    videoEl.classList.remove("hidden");
    videoEl.src = url;
    videoEl.play().catch(()=>{ /* ignore autoplay blocked */ });
  } else {
    // non-video resources
    videoEl.classList.add("hidden");
    nonVideo.classList.remove("hidden");
    nonVideo.innerHTML = `
      <div style="font-weight:800;margin-bottom:8px;">资源类型：${typ}</div>
      <div style="margin-bottom:10px;color:#a8a8b3;">此资源不使用播放器展示，将在新窗口打开。</div>
      <button class="btn" id="openRes">打开资源</button>
    `;
    document.getElementById("openRes").onclick = ()=> window.open(url, "_blank");
  }

  // 推荐：同分类优先，其次按顺序补足
  const sameCat = items.filter(x=>x.category===it.category && x.id!==it.id);
  const other = items.filter(x=>x.category!==it.category && x.id!==it.id);
  const rec = [...sameCat, ...other].slice(0, 12);

  recList.innerHTML = "";
  for (const r of rec){
    const row = document.createElement("div");
    row.className = "rec-item";
    row.onclick = ()=> location.href = `/static/watch.html?id=${encodeURIComponent(r.id)}`;

    const th = document.createElement("div");
    th.className = "rec-thumb";
    th.textContent = "▶";

    const main = document.createElement("div");
    main.className = "rec-main";
    const t = document.createElement("div");
    t.className = "rec-title";
    t.textContent = r.title || "(未命名)";
    const s = document.createElement("div");
    s.className = "rec-sub";
    s.textContent = r.category || "未分类";

    main.appendChild(t);
    main.appendChild(s);

    row.appendChild(th);
    row.appendChild(main);
    recList.appendChild(row);
  }
}

(async ()=>{
  try{
    const payload = await loadData();
    const isWatch = location.pathname.endsWith("/watch.html") || location.pathname.endsWith("/static/watch.html");
    if (isWatch) {
      const videoEl = document.getElementById('video');
      const vid = qs('id') || '';
      const titleEl = document.getElementById('title');
      const vtitle = titleEl ? (titleEl.textContent||'') : (document.title||'');
      startHeartbeat(videoEl, vid, vtitle);
    }
    if (isWatch){
      renderWatch(payload);
    } else {
      renderIndex(payload);
      // optional: support query from url
      const u = new URL(location.href);
      const q = u.searchParams.get("q");
      if (q){
        const qEl = document.getElementById("q");
        if (qEl){ qEl.value = q; document.getElementById("btnSearch").click(); }
      }
    }
  }catch(err){
    console.error(err);
    // show friendly error（避免把运维/构建命令暴露到界面上）
    const el = document.createElement("div");
    el.className = "empty";
    el.innerHTML = `加载数据失败：${err.message}<br/><br/>请联系管理员检查资源文件是否已更新。`;
    document.body.appendChild(el);
  }
})();
