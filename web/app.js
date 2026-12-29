(() => {
  const D = window.PCB_COPILOT_DATA;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  const state = {
    serverMode: false,
    presets: {},
    activeProject: null,
    scan: null,
    chatHistory: [],
    currentEs: null,
    pcbLayers: {}, // role -> { visible, color, label, path, data }
    pcbView: { scale: 8, ox: 40, oy: 40, dragging: false, lx: 0, ly: 0 },
    v3d: { yaw: 0.66, pitch: 0.65, zoom: 1.0, explode: 0.18, wireframe: false, spin: false, dragging: false, lx: 0, ly: 0, raf: null },
    activeSkillIdx: 0,
  };

  const STAGE_NAMES = [
    ["S0", "需求解析"], ["S1", "备份守卫"], ["S2", "约束建模"],
    ["S3", "原理图校验"], ["S4", "布局门禁"], ["S5", "布线层序"],
    ["S6", "CAM 记录复核"], ["S7", "2D/3D 预览"], ["S8", "归档/HOLD"]
  ];

  const LAYER_STYLE = {
    outline:       { label: "板框 (GKO)",     color: "#f5c542", on: true },
    top_copper:    { label: "顶层铜 (GTL)",   color: "#ff453a", on: true },
    inner1:        { label: "内层1 (G1)",     color: "#ff9f0a", on: false },
    inner2:        { label: "内层2 (G2)",     color: "#5e5ce6", on: true },
    bottom_copper: { label: "底层铜 (GBL)",   color: "#0a84ff", on: true },
    top_silk:      { label: "顶层丝印 (GTO)", color: "#e5e7eb", on: true },
    bottom_silk:   { label: "底层丝印 (GBO)", color: "#94a3b8", on: false },
    top_mask:      { label: "顶层阻焊 (GTS)", color: "#30d158", on: false },
    bottom_mask:   { label: "底层阻焊 (GBS)", color: "#22c55e", on: false },
  };

  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 2200);
  }

  window.addEventListener("bom-export", event => toast(event.detail));
  function copyText(t, label = "已复制") {
    navigator.clipboard?.writeText(t).then(() => toast(label)).catch(() => {
      const ta = document.createElement("textarea");
      ta.value = t; document.body.appendChild(ta); ta.select();
      document.execCommand("copy"); document.body.removeChild(ta); toast(label);
    });
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json();
    if (!res.ok && data.error) throw new Error(data.error);
    return data;
  }

  // Theme
  function initTheme() {
    const p = new URLSearchParams(location.search);
    const saved = localStorage.getItem("pcb_copilot_theme");
    // 未显式选择时跟随系统外观（dark-mode.md › Best practices）
    const systemTheme = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    const theme = p.get("theme") || saved || systemTheme;
    document.documentElement.setAttribute("data-theme", theme);
    const update = () => $("#themeToggle").textContent = document.documentElement.getAttribute("data-theme") === "dark" ? "☀︎ 浅色" : "☾ 深色";
    update();
    // 用户未手动选择时，随系统外观实时切换
    window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", e => {
      if (localStorage.getItem("pcb_copilot_theme")) return;
      document.documentElement.setAttribute("data-theme", e.matches ? "light" : "dark");
      update();
    });
    $("#themeToggle")?.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("pcb_copilot_theme", next);
      update();
      drawPcb();
      draw3d();
    });
  }

  // Tabs
  function switchView(name) {
    window.scrollTo(0,0);
    $$(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.view === name));
    $$(".view").forEach(v => v.classList.toggle("active", v.id === `view-${name}`));
    if(name!=="view3d" && state.v3d.spin){state.v3d.spin=false;$("#v3dSpinBtn").textContent="自动旋转"}
    if (name === "flow") requestAnimationFrame(dagPaint);
    if (name === "schematic") Studio.open();
    if (name === "pcb") setTimeout(() => { resizeCanvas($("#pcbCanvas")); fitPcb(); }, 40);
    if (name === "view3d") setTimeout(() => { resizeCanvas($("#view3dCanvas")); draw3d(); }, 40);
  }

  // Stage Grid
  function renderStageCards(stagesObj = null) {
    let doneCount = 0;
    $("#stageGrid").innerHTML = STAGE_NAMES.map(([id, label]) => {
      const st = stagesObj?.[id] || { status: "pending", summary: "待执行" };
      if (["done", "warn"].includes(st.status)) doneCount++;
      const badgeCls = st.status === "done" ? "green" : st.status === "running" ? "blue" : st.status === "warn" ? "amber" : st.status === "failed" ? "red" : "";
      const txt = st.status === "done" ? "完成" : st.status === "running" ? "运行中" : st.status === "warn" ? "告警" : st.status === "failed" ? "失败" : "待执行";
      return `
        <div class="stage-card ${st.status}">
          <div class="sh"><span class="mono">${id}</span><span class="badge ${badgeCls}" style="padding:1px 6px;font-size:0.66rem;">${txt}</span></div>
          <div class="sn">${label}</div>
          <div class="ss">${esc(st.summary || "—")}</div>
        </div>
      `;
    }).join("");
    const pct = Math.round((doneCount / 9) * 100);
    $("#runProgressLabel").textContent = `${doneCount === 9 ? "已完成" : "进度"} · ${doneCount} / 9 (${pct}%)`;
    $("#runProgressBar").style.width = `${pct}%`;
  }

  // AI Config helpers
  function getInlineAiCfg() {
    const provider = $("#aiProvider").value || "deepseek";
    const key = $("#aiKey").value.trim();
    return {
      provider,
      protocol: state.presets[provider]?.protocol || "openai",
      base_url: $("#aiBaseUrl").value.trim(),
      model: $("#aiModel").value.trim(),
      ...(key ? { api_key: key } : {}),
    };
  }

  function updateAiStatusLabel(savedAi = null) {
    const hasKey = Boolean($("#aiKey").value.trim() || savedAi?.has_saved_key);
    const prov = $("#aiProvider").value || savedAi?.provider || "deepseek";
    const model = $("#aiModel").value || savedAi?.model || "";
    $("#aiStatusLabel").textContent = hasKey || prov === "ollama"
      ? `已选择配置：${prov} · ${model}`
      : "未配置 API Key（当前使用本地规则规划，点右侧「配置 AI」接入大模型）";
  }

  // Project scan & view hydration
  let loadId=0, layerId=0;
  async function loadProject(path) {
    const id=++loadId;
    if (!state.serverMode) return;
    try {
      const scan = await api("/api/project/select", { method: "POST", body: JSON.stringify({ path }) });
      if(id!==loadId)return;
      if (!scan.ok) throw new Error(scan.error || "扫描失败");
      applyScan(scan);
      toast(`已加载工程：${scan.name}`);
      return scan;
    } catch (err) {
      toast(`加载失败：${err.message}`);
    }
  }

  function applyScan(scan) {
    if (state.activeProject!==scan.root){
      $("#enableAI").checked=false;$("#useExperts").checked=false;
      state.chatHistory=[];state.currentEs?.close();state.currentEs=null;
      $("#liveLogBody").textContent="";$("#termTitle").textContent="等待巡检";renderStageCards();
      $("#chatBody")?.replaceChildren();
      state.v3d.spin=false;
      $("#v3dSpinBtn").textContent="自动旋转";
    }
    state.scan = scan;
    sessionStorage.setItem("activeWorkspace",scan.root);
    Studio.load(scan);
    const select=$("#layerBoard");
    select.replaceChildren(...(scan.variants||[]).map((v,i)=>new Option(v.name,i)));
    select.hidden=!select.options.length;
    select.onchange=()=>loadGerberLayers(scan);
    state.activeProject = scan.root;
    const projects = $("#quickProjectSelect");
    if (![...projects.options].some(o => o.value === scan.root)) {
      projects.add(new Option(scan.name, scan.root));
    }
    projects.value = scan.root;
    window.loadBom(scan);
    $("#topProjectSub").textContent = scan.name;
    $("#activeProjBadge").textContent = scan.name;
    $("#projectPathInput").value = scan.root;
    const c = scan.counts;
    $("#activeProjStats").innerHTML = `
      <span>板卡 <strong>${scan.boards.length}</strong></span>
      <span>原理图 <strong>${c.esch2}</strong></span>
      <span>PCB <strong>${c.epcb2}</strong></span>
      <span>Gerber <strong>${c.gerbers}</strong></span>
      <span>STEP <strong>${c.steps}</strong></span>
      <span>BOM <strong>${scan.bom ? scan.bom.row_count + " 行" : "无"}</strong></span>
    `;
    renderSchematicView(scan);
    loadGerberLayers(scan);
    render3dMeta(scan);
    draw3d();
  }

  function renderSchematicView(scan) {
    const box = $("#schList");
    if (!scan.schematics?.length) {
      box.innerHTML = `<div style="font-size:0.82rem;color:var(--text-muted);">未在该目录检测到 .esch2 文件。</div>`;
    } else {
      box.innerHTML = scan.schematics.map(s => `
        <div class="sch-card">
          <h4>
            <span class="mono">${s.board_hint ? `${esc(s.board_hint)} / ` : ""}${esc(s.name)}</span>
            <span class="badge ${s.schema_ok ? "green" : "amber"}">${s.schema_ok ? "静态检查通过" : `告警: 缺 strikeout=${s.texts_missing_strikeout}`}</span>
          </h4>
          <div style="font-size:0.78rem;color:var(--text-secondary);display:flex;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
            <span>记录 ${s.total_records}</span>
            <span>器件 ${s.parts_count}</span>
            <span>引脚 ${s.pins_count}</span>
            <span>导线 ${s.wires_count}</span>
            <span>网络 ${s.named_nets_count}</span>
          </div>
          ${s.sample_designators?.length ? `<div style="font-size:0.73rem;color:var(--text-muted);" class="mono">位号: ${esc(s.sample_designators.slice(0, 12).join(", "))}</div>` : ""}
          <div style="margin-top:8px;">
            <button class="btn sm" data-validate-sch="${esc(s.file)}">调用校验（CLI / 静态）</button>
          </div>
        </div>
      `).join("");
      $$("[data-validate-sch]", box).forEach(btn => {
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            const r = await api("/api/eda/validate", { method: "POST", body: JSON.stringify({ file: btn.dataset.validateSch }) });
            toast(r.passed ? `${r.name} 校验通过` : `${r.name} 检出缺失 strikeout=${r.static_check.texts_missing_strikeout}`);
          } catch (e) { toast(e.message); }
          finally { btn.disabled = false; }
        });
      });
    }

    const schPdf = (scan.pdfs || []).find(p => /sch/i.test(p.name)) || scan.pdfs?.[0];
    if (schPdf) {
      const url = `/api/asset?file=${encodeURIComponent(schPdf.path)}`;
      $("#schPdfBox").innerHTML = `<div style="margin-bottom:8px;font-size:0.78rem;" class="mono">${esc(schPdf.name)} · <a href="${url}" target="_blank">新窗口打开 ↗</a></div><iframe class="pdf-frame" src="${url}"></iframe>`;
    } else {
      $("#schPdfBox").textContent = "当前工程未包含 PDF 原理图（可从嘉立创 EDA 导出 PDF 后自动预览）。";
    }

    const imgs = (scan.images || []).slice(0, 12);
    if (imgs.length) {
      $("#schImagesGallery").innerHTML = imgs.map(im => {
        const u = `/api/asset?file=${encodeURIComponent(im.path)}`;
        return `<figure class="g-card" data-lightbox="${u}" data-cap="${esc(im.rel)}"><img src="${u}" alt="${esc(im.name)}" loading="lazy" /><figcaption class="mono">${esc(im.name)}</figcaption></figure>`;
      }).join("");
      bindLightbox($("#schImagesGallery"));
    } else {
      $("#schImagesGallery").innerHTML = `<div style="font-size:0.82rem;color:var(--text-muted);">当前工程未含 PNG/JPG 预览图。</div>`;
    }
  }

  // PCB Gerber Interactive Canvas Viewer
  async function loadGerberLayers(scan) {
    const id=++layerId;
    scan={...scan,...scan.variants?.[$("#layerBoard").selectedIndex]};
    $("#pcbHudTitle").textContent="读取图层…";
    state.pcbLayers = {};
    const list = $("#pcbLayerList");
    const camBox = $("#pcbCamSummary");

    if (Number.isInteger(scan.cam_audit?.named_net_count) && scan.cam_audit.named_net_count>0 &&
        ["opens","shorts","missing_pads"].every(k=>scan.cam_audit[k] && typeof scan.cam_audit[k]==="object")) {
      const ca = scan.cam_audit;
      const gaps = Object.entries(ca.inter_island_spacing || {}).map(([k, v]) => `<tr><td class="mono">${esc(k)}</td><td class="mono">${Number.isFinite(v?.min_spacing_mm)?v.min_spacing_mm.toFixed(4)+" mm":"待核"}</td><td>${esc(v?.islands ?? "-")}</td></tr>`).join("");
      camBox.innerHTML = `
        <div class="badge-row" style="margin-bottom:8px;">
          <span class="badge blue mono">已有记录 · ${ca.named_net_count} 命名网络</span>
          <span class="badge ${Object.keys(ca.opens||{}).length===0?'green':'red'}">开路 ${Object.keys(ca.opens||{}).length}</span>
          <span class="badge ${Object.keys(ca.shorts||{}).length===0?'green':'red'}">短路 ${Object.keys(ca.shorts||{}).length}</span>
        </div>
        ${gaps ? `<div class="table-wrap"><table><thead><tr><th>层</th><th>最小间距</th><th>记录数</th></tr></thead><tbody>${gaps}</tbody></table></div>` : ""}
      `;
    } else {
      camBox.textContent = "未检测到完整的 CAM 记录，开短路待核。";
    }

    const layers = (scan.gerber_layers || []).filter(g => LAYER_STYLE[g.role]);
    if (!layers.length) {
      list.innerHTML = `<div style="font-size:0.8rem;color:var(--text-muted);">当前工程未检测到 Gerber 图层。</div>`;
      $("#pcbHudTitle").textContent = "无 Gerber 图层";
      drawPcb();
      return;
    }
    list.innerHTML = layers.map(g => {
      const st = LAYER_STYLE[g.role];
      return `<div class="layer-toggle ${st.on ? "active" : ""}" data-role="${g.role}"><span><span class="swatch" style="background:${st.color};"></span>${st.label}</span><span class="mono" style="font-size:0.7rem;color:var(--text-muted);">加载中…</span></div>`;
    }).join("");

    let loaded = 0;
    for (const g of layers) {
      const st = LAYER_STYLE[g.role];
      try {
        const res = await api(`/api/gerber?file=${encodeURIComponent(g.path)}`);
        if(id!==layerId)return;
        state.pcbLayers[g.role] = { ...st, visible: st.on, file: g.name, data: res };
        loaded++;
        if(id!==layerId)return;
        const el = $(`[data-role="${g.role}"]`, list);
        if (el) {
          el.lastElementChild.textContent = `${res.segments_count}线/${res.flashes_count}焊`;
          el.addEventListener("click", () => {
            state.pcbLayers[g.role].visible = !state.pcbLayers[g.role].visible;
            el.classList.toggle("active", state.pcbLayers[g.role].visible);
            drawPcb();
          });
        }
      } catch (e) {
        if(id!==layerId)return;
        const el = $(`[data-role="${g.role}"]`, list);
        if (el) el.lastElementChild.textContent = "失败";
      }
    }
    if(id!==layerId)return;
    $("#pcbHudTitle").textContent = `${scan.name} · 已加载 ${loaded} 层 RS-274X Gerber`;
    fitPcb();
  }

  function resizeCanvas(canvas) {
    if (!canvas) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const rect = canvas.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      canvas.width = Math.round(rect.width * dpr);
      canvas.height = Math.round(rect.height * dpr);
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
  }

  function getPcbBounds() {
    let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
    const src = state.pcbLayers.outline ? [state.pcbLayers.outline] : Object.values(state.pcbLayers);
    for (const l of src) {
      if (!l.data?.bbox_mm) continue;
      const [a, b, c, d] = l.data.bbox_mm;
      if (a < x1) x1 = a; if (b < y1) y1 = b; if (c > x2) x2 = c; if (d > y2) y2 = d;
    }
    if (!isFinite(x1)) return [0, 0, 50, 40];
    return [x1, y1, x2, y2];
  }

  function fitPcb() {
    const canvas = $("#pcbCanvas");
    if (!canvas) return;
    resizeCanvas(canvas);
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10) return;
    const [x1, y1, x2, y2] = getPcbBounds();
    const bw = Math.max(1, x2 - x1), bh = Math.max(1, y2 - y1);
    const scale = Math.min((rect.width - 90) / bw, (rect.height - 90) / bh);
    state.pcbView.scale = scale;
    state.pcbView.ox = (rect.width - bw * scale) / 2 - x1 * scale;
    state.pcbView.oy = (rect.height + bh * scale) / 2 + y1 * scale;
    drawPcb();
  }

  function drawPcb() {
    const canvas = $("#pcbCanvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10) return;
    const ctx = canvas.getContext("2d");
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    ctx.fillStyle = isDark ? "#080b10" : "#111820";
    ctx.fillRect(0, 0, rect.width, rect.height);

    // Subtle mm grid
    const { scale, ox, oy } = state.pcbView;
    const stepMm = scale > 16 ? 2 : scale > 6 ? 5 : 10;
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    const minXmm = Math.floor((-ox / scale) / stepMm) * stepMm;
    const maxXmm = Math.ceil(((rect.width - ox) / scale) / stepMm) * stepMm;
    const minYmm = Math.floor(((oy - rect.height) / scale) / stepMm) * stepMm;
    const maxYmm = Math.ceil((oy / scale) / stepMm) * stepMm;
    ctx.beginPath();
    for (let x = minXmm; x <= maxXmm; x += stepMm) {
      const sx = ox + x * scale; ctx.moveTo(sx, 0); ctx.lineTo(sx, rect.height);
    }
    for (let y = minYmm; y <= maxYmm; y += stepMm) {
      const sy = oy - y * scale; ctx.moveTo(0, sy); ctx.lineTo(rect.width, sy);
    }
    ctx.stroke();

    const order = ["bottom_copper", "inner2", "inner1", "top_copper", "top_mask", "bottom_mask", "top_silk", "bottom_silk", "outline"];
    for (const role of order) {
      const l = state.pcbLayers[role];
      if (!l || !l.visible || !l.data) continue;
      ctx.strokeStyle = l.color;
      ctx.fillStyle = l.color;
      ctx.globalAlpha = role === "outline" || role.includes("silk") ? 0.95 : 0.78;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";

      for (const [x1, y1, x2, y2, w] of l.data.segments) {
        ctx.lineWidth = Math.max(role === "outline" ? 1.8 : 0.8, w * scale);
        ctx.beginPath();
        ctx.moveTo(ox + x1 * scale, oy - y1 * scale);
        ctx.lineTo(ox + x2 * scale, oy - y2 * scale);
        ctx.stroke();
      }
      for (const [x, y, w, h, shape] of l.data.flashes) {
        const sx = ox + x * scale, sy = oy - y * scale;
        const pw = Math.max(1.5, w * scale), ph = Math.max(1.5, h * scale);
        if (shape === 1) ctx.fillRect(sx - pw / 2, sy - ph / 2, pw, ph);
        else { ctx.beginPath(); ctx.arc(sx, sy, pw / 2, 0, Math.PI * 2); ctx.fill(); }
      }
    }
    ctx.globalAlpha = 1;
    $("#pcbZoomLabel").textContent = `${Math.round((scale / 8) * 100)}%`;
  }

  function initPcbEvents() {
    const c = $("#pcbCanvas");
    c.addEventListener("mousedown", (e) => { state.pcbView.dragging = true; state.pcbView.lx = e.clientX; state.pcbView.ly = e.clientY; });
    window.addEventListener("mouseup", () => { state.pcbView.dragging = false; state.v3d.dragging = false; });
    window.addEventListener("mousemove", (e) => {
      if (state.pcbView.dragging) {
        state.pcbView.ox += e.clientX - state.pcbView.lx;
        state.pcbView.oy += e.clientY - state.pcbView.ly;
        state.pcbView.lx = e.clientX; state.pcbView.ly = e.clientY;
        drawPcb();
      }
      if (state.v3d.dragging) {
        state.v3d.yaw += (e.clientX - state.v3d.lx) * 0.01;
        state.v3d.pitch = Math.max(-1.2, Math.min(1.4, state.v3d.pitch + (e.clientY - state.v3d.ly) * 0.01));
        state.v3d.lx = e.clientX; state.v3d.ly = e.clientY;
        draw3d();
      }
    });
    c.addEventListener("mousemove", (e) => {
      const r = c.getBoundingClientRect();
      const x = (e.clientX - r.left - state.pcbView.ox) / state.pcbView.scale;
      const y = (state.pcbView.oy - (e.clientY - r.top)) / state.pcbView.scale;
      $("#pcbCursorCoord").textContent = `X: ${x.toFixed(2)} mm · Y: ${y.toFixed(2)} mm`;
    });
    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = c.getBoundingClientRect();
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      const factor = e.deltaY < 0 ? 1.15 : 0.87;
      const next = Math.max(1.2, Math.min(80, state.pcbView.scale * factor));
      const ratio = next / state.pcbView.scale;
      state.pcbView.ox = mx - (mx - state.pcbView.ox) * ratio;
      state.pcbView.oy = my - (my - state.pcbView.oy) * ratio;
      state.pcbView.scale = next;
      drawPcb();
    }, { passive: false });
    $("#pcbFitBtn")?.addEventListener("click", fitPcb);
    $("#pcbReloadBtn")?.addEventListener("click", () => state.scan && loadGerberLayers(state.scan));
  }

  // Zero-dependency 3D Orbit & Explode Stackup Viewer
  function render3dMeta(scan) {
    const s3 = scan.scene_3d || { boxes: [], source: "none", meta: {} };
    $("#v3dSourcePill").textContent = `3D 包络 · ${s3.source} · ${s3.boxes.length} objects`;
    const m = s3.meta || {};
    $("#v3dMeta").innerHTML = `
      <div>数据源：<code class="mono">${esc(s3.source)}</code></div>
      ${(s3.warnings||[]).map(w=>`<div>${esc(w)}</div>`).join("")}
      ${m.groups ? `<div style="margin-top:4px;">实体统计：${Object.entries(m.groups).map(([k, v]) => `${esc(k)} ${esc(v)}`).join(" · ")}</div>` : ""}
      ${m.clearance?.method==="AABB" ? `<div>器件包络 ${Number(m.clearance.pairs)} 对 · 重叠 ${m.intersections_count} 对 · 非 STEP 实体验证</div>` : ""}
      ${m.boolean_cross_group_tests ? `<div style="margin-top:4px;">跨组布尔求交：${Number(m.boolean_cross_group_tests)} 组（交叠记录 ${m.intersections_count} 项）</div>` : ""}
    `;
    const steps = scan.steps || [];
    $("#stepFileList").innerHTML = steps.length
      ? steps.map(s => `<div style="margin-bottom:5px;" class="mono">• ${esc(s.name)} (${(s.size / 1024 / 1024).toFixed(1)} MB)</div>`).join("")
      : "当前目录未包含 STEP 文件，三维视图仅展示包络。";
  }

  function hexShade(hex, amt) {
    const n = parseInt(hex.replace("#", ""), 16);
    const r = Math.min(255, Math.max(0, ((n >> 16) & 255) + amt));
    const g = Math.min(255, Math.max(0, ((n >> 8) & 255) + amt));
    const b = Math.min(255, Math.max(0, (n & 255) + amt));
    return `rgb(${r},${g},${b})`;
  }

  function draw3d() {
    const canvas = $("#view3dCanvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10) return;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#080b10";
    ctx.fillRect(0, 0, rect.width, rect.height);

    const boxes = state.scan?.scene_3d?.boxes || [];
    if(!boxes.length){ctx.fillStyle="#bcd";ctx.fillText("缺少三维包络与板框",30,50);return}

    const { yaw, pitch, zoom, explode, wireframe } = state.v3d;
    const cyaw = Math.cos(yaw), syaw = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    const assembled = boxes.some(b=>b.kind==="component");
    const lift = b => (b.kind==="component" ? 0.6 : b.group || 0) * explode * 26;
    const extent = i => [
      Math.min(...boxes.map(b=>b.bounds[i]+(i===2?lift(b):0))),
      Math.max(...boxes.map(b=>b.bounds[i+3]+(i===2?lift(b):0)))
    ];
    const extents=[0,1,2].map(extent);
    const [cx,cy,cz]=extents.map(([lo,hi])=>(lo+hi)/2);
    const span=Math.max(10,...extents.map(([lo,hi])=>hi-lo));
    const scale=Math.min(rect.width*.59,rect.height*.84)/span*zoom;

    const proj = (x, y, z) => {
      const dx = x - cx, dy = y - cy, dz = z - cz;
      const rx = dx * cyaw - dy * syaw;
      const ry = dx * syaw + dy * cyaw;
      const rz = dz * cp - ry * sp;
      const depth = dz * sp + ry * cp;
      const persp = 5 * span / (5 * span - depth);
      return [rect.width / 2 + rx * scale * persp, rect.height / 2 - rz * scale * persp, depth];
    };

    const facesToDraw = [];
    const faceIdx = [
      [0,1,2,3, -10], // bottom
      [4,5,6,7,  24], // top
      [0,1,5,4,   4],
      [2,3,7,6,  -6],
      [1,2,6,5,  14],
      [3,0,4,7, -14],
    ];
    for (const b of boxes) {
      const [x1, y1, z1, x2, y2, z2] = b.bounds;
      const dzExp = lift(b);
      const pts = [
        [x1,y1,z1+dzExp],[x2,y1,z1+dzExp],[x2,y2,z1+dzExp],[x1,y2,z1+dzExp],
        [x1,y1,z2+dzExp],[x2,y1,z2+dzExp],[x2,y2,z2+dzExp],[x1,y2,z2+dzExp],
      ].map(p => proj(p[0], p[1], p[2]));
      const alpha = b.kind === "envelope" ? 0.32 : 0.9;
      for (const [a, c, d, e, shade] of faceIdx) {
        const zAvg = (pts[a][2] + pts[c][2] + pts[d][2] + pts[e][2]) / 4;
        facesToDraw.push({ pts: [pts[a], pts[c], pts[d], pts[e]], z: zAvg + (assembled && b.kind==="component" ? Math.sign(sp)*span*3 : 0),
          color: hexShade((b.kind==="component" ? (/^J/.test(b.label) ? "#ba8b4a" : /^U/.test(b.label) ? "#253143" : "#56889a") : b.color) || "#2d6a4f", shade), alpha });
      }
    }
    facesToDraw.sort((a, b) => a.z - b.z);

    for (const f of facesToDraw) {
      ctx.beginPath();
      ctx.moveTo(f.pts[0][0], f.pts[0][1]);
      for (let i = 1; i < 4; i++) ctx.lineTo(f.pts[i][0], f.pts[i][1]);
      ctx.closePath();
      if (!wireframe) {
        ctx.globalAlpha = f.alpha;
        ctx.fillStyle = f.color;
        ctx.fill();
      }
      ctx.globalAlpha = wireframe ? 0.85 : 0.38;
      ctx.strokeStyle = wireframe ? "#60a5fa" : "rgba(255,255,255,0.45)";
      ctx.lineWidth = wireframe ? 1 : 0.7;
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    $("#v3dAngleLabel").textContent = `yaw ${Math.round((yaw * 180) / Math.PI)}° · pitch ${Math.round((pitch * 180) / Math.PI)}°`;
  }

  function init3dEvents() {
    const c = $("#view3dCanvas");
    c.addEventListener("mousedown", (e) => { state.v3d.dragging = true; state.v3d.lx = e.clientX; state.v3d.ly = e.clientY; });
    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      state.v3d.zoom = Math.max(0.45, Math.min(3.5, state.v3d.zoom * (e.deltaY < 0 ? 1.12 : 0.89)));
      draw3d();
    }, { passive: false });
    $("#explodeRange")?.addEventListener("input", (e) => {
      state.v3d.explode = Number(e.target.value) / 100;
      $("#explodeVal").textContent = `${e.target.value}%`;
      draw3d();
    });
    $("#wireframeToggle")?.addEventListener("change", (e) => { state.v3d.wireframe = e.target.checked; draw3d(); });
    $("#v3dResetBtn")?.addEventListener("click", () => { state.v3d.yaw = 0.66; state.v3d.pitch = 0.65; state.v3d.zoom = 1.0; draw3d(); });
    $("#v3dSpinBtn")?.addEventListener("click", () => {
      state.v3d.spin = !state.v3d.spin;
      $("#v3dSpinBtn").textContent = state.v3d.spin ? "停止旋转" : "自动旋转";
      const loop = () => {
        if (!state.v3d.spin) return;
        state.v3d.yaw += 0.012;
        draw3d();
        state.v3d.raf = requestAnimationFrame(loop);
      };
      if (state.v3d.spin) loop();
    });
    $("#stepRefGallery").innerHTML = D.gallery.map(g =>
      `<figure class="g-card" data-lightbox="${g.src}" data-cap="${g.title} — ${g.desc}"><img src="${g.src}" alt="${g.title}" loading="lazy" /><figcaption><strong>${g.title}</strong> · ${g.desc}</figcaption></figure>`
    ).join("");
    bindLightbox($("#stepRefGallery"));
  }

  // Chat & Real Workflow Runner
  function appendMsg(role, text, meta = "") {
    const el = document.createElement("div");
    el.className = `msg ${role}`;
    el.innerHTML = `${meta ? `<div class="meta">${esc(meta)}</div>` : ""}`;
    const body = document.createElement("div");
    body.textContent = text;
    el.appendChild(body);
    $("#chatMessages").appendChild(el);
    $("#chatMessages").scrollTop = $("#chatMessages").scrollHeight;
  }

  async function sendChat() {
    const txt = $("#wishInput").value.trim();
    if (!txt) return;
    $("#wishInput").value = "";
    appendMsg("user", txt, "You");
    state.chatHistory.push({ role: "user", content: txt });
    if (!state.serverMode) {
      appendMsg("assistant", "当前为静态模式，请运行 `./start.sh` 或 `python3 -m server` 后接入任意 AI API 进行真实对话。", "Static Mode");
      return;
    }
    $("#sendChatBtn").disabled = true;
    try {
      const res = await api("/api/ai/chat", {
        method: "POST",
        body: JSON.stringify({ use_ai: $("#enableAI").checked, messages: state.chatHistory, project_dir:state.activeProject, ai: getInlineAiCfg() }),
      });
      state.chatHistory.push({ role: "assistant", content: res.text });
      appendMsg("assistant", res.text, `${res.provider} · ${res.model}`);
    } catch (err) {
      appendMsg("assistant", `调用失败：${err.message}`, "Error");
    } finally {
      $("#sendChatBtn").disabled = false;
    }
  }

  async function startWorkflowRun(customWish = null) {
    if (!state.serverMode) {
      toast("静态预览模式无法执行后台流水线，请运行 ./start.sh");
      return;
    }
    if(state.currentEs)return toast("已有巡检运行中");
    const wish = (customWish ?? $("#wishInput").value.trim()) || "全工程巡检：格式校验、Gerber 实铜门禁与 3D 装配包络";
    if (state.currentEs) { state.currentEs.close(); state.currentEs = null; }
    const stagesReset = Object.fromEntries(STAGE_NAMES.map(([id]) => [id, { status: "pending", summary: "排队中…" }]));
    renderStageCards(stagesReset);
    $("#liveLogBody").textContent = "";
    $("#termTitle").textContent = `starting run · ${state.scan?.name || ""}`;

    try {
      const res = await api("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          wish,
          project_dir: state.activeProject,
          use_ai: $("#enableAI").checked,
          create_backup: $("#backupToggle").checked,
          ai: getInlineAiCfg(),
        }),
      });
      const runId = res.run_id;
      $("#termTitle").textContent = `run ${runId} · SSE streaming`;
      const es = new EventSource(`/api/runs/${runId}/events`);
      state.currentEs = es;state.auditId=runId;
      es.onerror=()=>{es.close();state.currentEs=null;$("#termTitle").textContent="巡检连接中断，请刷新运行记录";refreshRuns()};
      const liveStages = { ...stagesReset };
      es.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "stage") {
          const d = msg.data;
          liveStages[d.id] = { status: d.status, summary: d.summary };
          renderStageCards(liveStages);
          if (d.log) {
            $("#liveLogBody").textContent += `[${msg.ts} ${d.id}] ${d.log}\n`;
            $("#liveLogBody").scrollTop = $("#liveLogBody").scrollHeight;
          }
        } else if (msg.type === "done") {
          $("#termTitle").textContent = `run ${runId} · ${msg.data.status}`;
          es.close(); state.currentEs = null;
          refreshRuns();
          toast(msg.data.status === "done" ? "9 阶段闭环执行完成（维持 HOLD 评审）" : `执行结束：${msg.data.status}`);
        }
      };
    } catch (err) {
      toast(`启动失败：${err.message}`);
    }
  }

  async function refreshRuns() {
    if (!state.serverMode) return;
    try {
      const data = await api("/api/runs");
      const rows = (data.runs || []).filter(r=>r.project_dir===state.activeProject);
      $("#runsTableBody").innerHTML = rows.length
        ? rows.map(r => `<tr><td class="mono">${esc(r.id)}</td><td>${esc((r.project_dir || "").split("/").pop())}</td><td style="max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(r.wish)}</td><td><span class="badge ${r.status==='done'?'green':r.status==='running'?'blue':'amber'}">${esc(r.status)}</span></td><td class="mono">${esc((r.created_at || "").replace("T", " ").slice(5))}</td></tr>`).join("")
        : `<tr><td colspan="5" style="color:var(--text-muted);">暂无运行记录</td></tr>`;
    } catch { $("#runsTableBody").textContent = "历史读取失败，请刷新重试"; }
  }

  // Knowledge, Charts
  function renderKnowledge() {
    const W = 500, H = 190, pl = 38, pr = 20, pt = 18, pb = 28;
    const pts = D.versions.filter(v => ["V3","V4","V4.1","V4.2","V4.3","V4.3.4","V4.3.9"].includes(v.version));
    const xOf = (i) => pl + (i * (W - pl - pr)) / (pts.length - 1);
    const yOf = (val) => pt + (1 - val / 70) * (H - pt - pb);
    const pathD = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(p.drc).toFixed(1)}`).join(" ");
    $("#drcChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;">
      <path d="${pathD}" fill="none" stroke="#0a84ff" stroke-width="2.5" stroke-linejoin="round" />
      ${pts.map((p, i) => `<circle cx="${xOf(i)}" cy="${yOf(p.drc)}" r="4" fill="${p.drc===0?'#30d158':'#0a84ff'}" /><text x="${xOf(i)}" y="${yOf(p.drc)-9}" text-anchor="middle" font-size="10" fill="var(--text)" font-family="var(--font-mono)">${p.drc}</text><text x="${xOf(i)}" y="${H-8}" text-anchor="middle" font-size="10" fill="var(--text-secondary)" font-family="var(--font-mono)">${p.version}</text>`).join("")}
    </svg>`;

    $("#layerGapBars").innerHTML = D.layerGaps.map(l => `
      <div class="bar-row"><span class="mono">${l.layer}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100,(l.gap/0.24)*100)}%;background:${l.gap<0.123?'var(--amber)':'var(--green)'};"></div><div style="position:absolute;left:${(0.12/0.24)*100}%;top:0;bottom:0;width:2px;background:var(--red);"></div></div><span class="mono" style="text-align:right;font-weight:700;">${l.gap.toFixed(4)}</span></div>
    `).join("") + `<div style="font-size:0.72rem;color:var(--text-muted);margin-top:6px;">红线 = 0.120 mm；GTL 余量小，待板厂 DFM。</div>`;

    const drawExp = (q = "") => {
      const ql = q.trim().toLowerCase();
      const list = D.experiences.filter(e => !ql || `${e.title} ${e.problem} ${e.fix} ${e.cat} ${e.code}`.toLowerCase().includes(ql));
      $("#expGrid").innerHTML = list.map(e => `
        <article class="exp-card">
          <div class="badge-row"><span class="badge blue">${e.cat}</span><span class="badge ${e.sev==='高危'?'red':e.sev==='关键'?'green':'amber'}">${e.sev}</span></div>
          <h3>${e.title}</h3>
          <p><strong>现象：</strong>${e.problem}</p>
          <p><strong>对策：</strong>${e.fix}</p>
          <div class="code-snip">${e.code}</div>
        </article>`).join("");
    };
    drawExp();
    $("#expSearch")?.addEventListener("input", e => drawExp(e.target.value));

    const list = $("#skillFileList");
    list.innerHTML = D.skillFiles.map((f, i) => `<button class="file-btn ${i===0?'active':''}" data-i="${i}">${f.path.split("/").slice(-2).join("/")}</button>`).join("");
    const showSkill = (i) => {
      state.activeSkillIdx = i;
      $$(".file-btn", list).forEach((b, k) => b.classList.toggle("active", k === i));
      $("#skillFilePath").textContent = D.skillFiles[i].path;
      $("#skillFileView").textContent = D.skillFiles[i].content;
    };
    list.addEventListener("click", e => { const b = e.target.closest(".file-btn"); if (b) showSkill(Number(b.dataset.i)); });
    $("#copySkillBtn")?.addEventListener("click", () => copyText(D.skillFiles[state.activeSkillIdx].content, "已复制文件"));
    $("#copyInstallCmd")?.addEventListener("click", () => copyText("cp -R skills/pcb-copilot-lceda ~/.agents/skills/", "已复制安装命令"));
    showSkill(0);


  }

  function renderEdaDoctor(doc) {
    if (!doc) return;
    $("#edaDoctorBox").innerHTML = doc.available
      ? `CLI：<code>${esc(doc.cli_path)}</code> · connected=<strong>${doc.connected}</strong> · 活动会话 <strong>${(doc.sessions || []).length}</strong>`
      : `${doc.message || "未检测到 lceda-pro CLI"}`;
  }

  function bindLightbox(root = document) {
    $$("[data-lightbox]", root).forEach(el => {
      el.addEventListener("click", () => {
        $("#lightboxImg").src = el.dataset.lightbox;
        $("#lightboxCap").textContent = el.dataset.cap || "";
        $("#lightbox").classList.add("open");
      });
    });
  }

  async function bootstrap() {
    initTheme();
    // 逐个容错：任何模块抛错都不能阻断视图切换等核心绑定
    [renderStageCards, renderKnowledge, initPcbEvents, init3dEvents, bindLightbox].forEach(fn => {
      try { fn(); } catch (e) { console.warn("[init]", fn.name, e); }
    });

    $$(".seg-btn").forEach(b => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#lightbox")?.addEventListener("click", e => { if (e.target.id === "lightbox" || e.target.id === "lightboxClose") $("#lightbox").classList.remove("open"); });
    document.addEventListener("keydown", e => { if (e.key === "Escape") $("#lightbox").classList.remove("open"); });

    $("#gotoAiSettings")?.addEventListener("click", () => switchView("settings"));
    $("#sendChatBtn")?.addEventListener("click", sendChat);
    $("#wishInput")?.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } });
    $("#runWorkflowBtn")?.addEventListener("click", () => startWorkflowRun());
    $("#quickRunBtn")?.addEventListener("click", () => { switchView("workbench"); startWorkflowRun(); });
    $("#refreshRunsBtn")?.addEventListener("click", refreshRuns);
    $("#quickWishChips")?.addEventListener("click", e => {
      const b = e.target.closest(".chip");
      if (b) { $("#wishInput").value = b.dataset.wish; }
    });

    $("#clearKey").onclick=async()=>{
      $("#aiKey").value="";
      $("#persistKeyToggle").checked=false;
      const r=await api("/api/config/ai",{method:"POST",body:JSON.stringify({...getInlineAiCfg(),clear_key:true})});
      updateAiStatusLabel(r.saved_ai);toast("已清除本地保存的密钥");
    };
    $("#aiBaseUrl").oninput=()=>{$("#aiKey").value="";$("#persistKeyToggle").checked=false;updateAiStatusLabel()};
    $("#stopAudit").onclick=async()=>{
      if(!state.currentEs)return toast("没有正在执行的巡检");
      await api("/api/runs/"+state.auditId+"/cancel",{method:"POST",body:"{}"});toast("已请求停止巡检");
    };
    $("#aiProvider")?.addEventListener("change", () => {
      $("#aiKey").value="";
      $("#persistKeyToggle").checked=false;
      const p = state.presets[$("#aiProvider").value];
      if (p) { $("#aiBaseUrl").value = p.base_url; $("#aiModel").value = p.model; }
      updateAiStatusLabel();
    });

    $("#saveAiBtn")?.addEventListener("click", async () => {
      if (!state.serverMode) return toast("请先启动本地后端 ./start.sh");
      const cfg = getInlineAiCfg();
      try {
        const r = await api("/api/config/ai", {
          method: "POST",
          body: JSON.stringify({ ...cfg, persist_key: $("#persistKeyToggle").checked }),
        });
        updateAiStatusLabel(r.saved_ai);
        toast("AI 配置已保存");
      } catch (e) { toast(e.message); }
    });

    $("#testAiBtn")?.addEventListener("click", async () => {
      if (!state.serverMode) return toast("请先启动本地后端 ./start.sh");
      $("#aiTestResult").textContent = "测试中…";
      try {
        const r = await api("/api/ai/test", { method: "POST", body: JSON.stringify({ ai: getInlineAiCfg() }) });
        $("#aiTestResult").textContent = `✓ ${r.text}`;
        $("#aiTestResult").style.color = "var(--green)";
      } catch (e) {
        $("#aiTestResult").textContent = `✗ ${e.message}`;
        $("#aiTestResult").style.color = "var(--red)";
      }
    });

    $("#loadProjectBtn")?.addEventListener("click", () => loadProject($("#projectPathInput").value.trim()));
    $("#rescanBtn")?.addEventListener("click", () => state.activeProject && loadProject(state.activeProject));
    $("#edaRefreshBtn")?.addEventListener("click", async () => renderEdaDoctor(await api("/api/eda/doctor")));
    try {
      const health = await api("/api/health");
      state.serverMode = true;
      state.presets = health.presets || {};
      $("#serverModeBadge").className = "badge green";
      $("#serverModeBadge").innerHTML = `<span class="led green"></span>Live · v${health.version}`;
      $("#edaDoctorBox").textContent=health.eda.message||"请刷新 EDA 状态";

      // AI presets
      const sel = $("#aiProvider");
      sel.innerHTML = Object.entries(state.presets).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("");
      const sv = health.saved_ai || {};
      sel.value = sv.provider || "deepseek";
      $("#persistKeyToggle").checked = Boolean(sv.has_saved_key);
      $("#aiBaseUrl").value = sv.base_url || state.presets[sel.value]?.base_url || "";
      $("#aiModel").value = sv.model || state.presets[sel.value]?.model || "";
      updateAiStatusLabel(sv);

      // Known projects
      const known = health.known_projects || [];
      const psel = $("#quickProjectSelect");
      psel.innerHTML = known.map(p => `<option value="${p.path}">${p.label}</option>`).join("");
      psel.value = health.active_project;
      psel.addEventListener("change", () => loadProject(psel.value));
      $("#loadSampleBtn")?.addEventListener("click", () => known[0] && loadProject(known[0].path));

      const previous=sessionStorage.getItem("activeWorkspace");
      if(!previous||!await loadProject(previous))await loadProject(health.active_project);
      await refreshRuns();
    } catch {
      // Graceful static fallback
      $("#serverModeBadge").className = "badge amber";
      $("#serverModeBadge").innerHTML = `<span class="led amber"></span>静态预览`;
      $("#offlineBanner").style.display = "block";
      $("#topProjectSub").textContent = "后端连接异常，正在重连";
      const reconnect=setInterval(async()=>{
        try{await api("/api/health");clearInterval(reconnect);location.reload()}catch{}
      },4000);
      draw3d();
    }

    const qView = new URLSearchParams(location.search).get("view");
    if (qView && $(`#view-${qView}`)) switchView(qView);
  }


  // ==================== 任意硬件一键开发 + 工作流 DAG ====================
  const HW = {
    categories: [], cat: null, params: {}, wish: "",
    templates: [], template: null, wf: null, layout: null,
    run: null, runId: null, es: null,
    dag: { scale: 1, tx: 16, ty: 16, drag: false, lx: 0, ly: 0 },
    selNode: null,
  };
  const KIND_COLOR = { ai: "#8a6fb5", gen: "#4c956c", verify: "#5b8db8", export: "#e0a458", gate: "#c06c5b" };
  const KIND_NAME = { ai: "AI", gen: "生成", verify: "校验", export: "导出", gate: "门禁" };
  const HW_STATUS = { cancelled:"已取消",interrupted:"已中断",pending: "待运行", running: "执行中", done: "完成", failed: "失败", skipped: "跳过", warn: "告警" };
  // 统一线性图标语言：24×24 视框 / 1.7 描边 / currentColor（icons.md：图标共享同一视觉语言）
  const HW_ICONS = {
    sensor_hub: '<path d="M3 15l4-6 3 7 4-9 3 8 4-4"/><path d="M3 20h18"/>',
    mcu_core: '<rect x="7" y="7" width="10" height="10" rx="2.2"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/>',
    power_board: '<rect x="2.5" y="7" width="16" height="10" rx="3"/><path d="M21.5 10.5v3"/><path d="M12 9l-2.2 3.6h2.8L10.6 16"/>',
    motor_driver: '<circle cx="12" cy="12" r="3.1"/><path d="M12 2.8v2.7M12 18.5v2.7M2.8 12h2.7M18.5 12h2.7M5.6 5.6l1.9 1.9M16.5 16.5l1.9 1.9M18.4 5.6l-1.9 1.9M7.5 16.5l-1.9 1.9"/>',
    carrier: '<rect x="3" y="8.5" width="18" height="7" rx="2"/><path d="M7 8.5V5M11 8.5V5M15 8.5V5M19 8.5V5M7 15.5v3.5M11 15.5v3.5M15 15.5v3.5M19 15.5v3.5"/>',
    hmi_board: '<rect x="3" y="4.5" width="18" height="11.5" rx="2.2"/><path d="M8.5 20h7M12 16v4"/>',
    wireless: '<path d="M4.2 15.8a11 11 0 0 1 15.6 0"/><path d="M7.6 12.4a6.4 6.4 0 0 1 8.8 0"/><path d="M10.6 9.2a2.6 2.6 0 0 1 2.8 0"/><circle cx="12" cy="18.6" r="1.3" fill="currentColor" stroke="none"/>',
    daq: '<path d="M3 20h18"/><path d="M5 16.5l4-5.2 3.2 3.4L16 7l3 4.2"/>',
    led_driver: '<path d="M9.2 18.2h5.6"/><path d="M10.2 21h3.6"/><path d="M12 3.2a6 6 0 0 1 3.5 10.8c-.8.6-1.1 1.3-1.1 2.2H9.6c0-.9-.3-1.6-1.1-2.2A6 6 0 0 1 12 3.2z"/>',
    custom: '<path d="M4 8h9M17.5 8H20M4 16h3.5M12 16h8"/><circle cx="15" cy="8" r="2.1"/><circle cx="9.5" cy="16" r="2.1"/>',
  };
  const HW_HUE = {
    sensor_hub: 172, mcu_core: 218, power_board: 32, motor_driver: 265,
    carrier: 205, hmi_board: 288, wireless: 195, daq: 148,
    led_driver: 45, custom: 232,
    rpi_hat: 330, arduino_shield: 130, som_carrier: 258,
  };

  function hwIcon(id, size = 22) {
    return `<svg class="ic-svg" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${HW_ICONS[id] || HW_ICONS.custom}</svg>`;
  }


  function esc(s) {
    const M = { "&": "\u0026amp;", "<": "\u0026lt;", ">": "\u0026gt;", '"': "\u0026quot;", "'": "\u0026#39;" };
    return String(s ?? "").replace(/[&<>"']/g, c => M[c]);
  }

  function hwLog(text, cls = "") {
    const box = $("#flowLog");
    if (!box) return;
    if (box.querySelector(".hint")) box.innerHTML = "";
    const line = document.createElement("div");
    line.className = "log-line " + cls;
    line.innerHTML = `<span class="log-ts">${new Date().toTimeString().slice(0, 8)}</span>${esc(text)}`;
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
    while (box.children.length > 400) box.removeChild(box.firstChild);
  }

  // ---------- 右栏空态：产物能力 + 执行流程（填充留白，information over decoration） ----------
  function hwRenderSideEmpty() {
    const pb = $("#devPreviewBody"), rb = $("#devRunBody");
    if (pb) pb.innerHTML = `
      <div class="cap-grid">
        <div class="cap"><div class="cap-ic">${hwIcon("mcu_core", 18)}</div><div><b>可编辑原理图</b><span>DEVICE / SYMBOL / SCH_PAGE，可用 CLI 校验</span></div></div>
        <div class="cap"><div class="cap-ic">${hwIcon("daq", 18)}</div><div><b>PCB 与 Gerber</b><span>网格布局 + 双面 A* 布线，RS-274X 光绘</span></div></div>
        <div class="cap"><div class="cap-ic">${hwIcon("custom", 18)}</div><div><b>BOM / CPL / 3D</b><span>物料与成本、贴片坐标、装配包络</span></div></div>
        <div class="cap"><div class="cap-ic">${hwIcon("power_board", 18)}</div><div><b>ERC / CAM 门禁</b><span>开路、短路、间距均为真实几何复核</span></div></div>
      </div>`;
    if (rb) {
      const wf = HW.wf || (HW.templates[0] && HW.templates[0].workflow);
      if (!wf) { rb.innerHTML = '<div class="hint">尚未启动。点右上角「▶ 一键开发」，工作流会在后台真正生成工程并实时回报进度。</div>'; return; }
      rb.innerHTML = `<div class="tl">${wf.nodes.map((n, i) => `
        <div class="tl-item"><span class="tl-dot"></span>
          <div class="tl-body"><b>${esc(n.id)} · ${esc(n.title)}</b><span>${esc(n.desc || "")}</span></div>
          <span class="tl-est mono">${esc(n.est)}s</span>
        </div>`).join("")}</div>`;
    }
  }

  // ---------- 品类与参数表单 ----------
  function hwRenderCategories() {
    const grid = $("#catGrid");
    grid.innerHTML = HW.categories.map(c => `
      <div class="cat-card ${HW.cat && HW.cat.id === c.id ? "sel" : ""}" data-cat="${c.id}" style="--hue:${HW_HUE[c.id] || 218}" tabindex="0" role="button" aria-pressed="${HW.cat && HW.cat.id === c.id}">
        <div class="ic">${hwIcon(c.id, 21)}</div>
        <div class="nm">${esc(c.name)}</div>
        <div class="tg">${esc(c.tagline)}</div>
        <svg class="go" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>
      </div>`).join("");
    grid.querySelectorAll(".cat-card").forEach(el => {
      const pick = () => {
        HW.cat = HW.categories.find(c => c.id === el.dataset.cat);
        HW.params = {};
        hwRenderCategories();
        hwRenderParamForm();
      };
      el.addEventListener("click", pick);
      el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    });
  }

  function hwRenderParamForm() {
    const box = $("#paramForm");
    if (!HW.cat) { box.innerHTML = '<div class="hint">先选择一个硬件品类。</div>'; return; }
    box.innerHTML = HW.cat.params.map(p => {
      const val = HW.params[p.key] !== undefined ? HW.params[p.key] : p.default;
      if (p.type === "select") {
        return `<div class="param-field"><label>${esc(p.label)}${p.unit ? "（" + esc(p.unit) + "）" : ""}</label>
          <select data-pk="${p.key}">${p.options.map(o => `<option value="${esc(o)}" ${String(o) === String(val) ? "selected" : ""}>${esc(p.key==="mode"?({auto:"自动匹配",concept:"概念设计", "pin-review":"仅脚号评审"}[o]):o)}</option>`).join("")}</select></div>`;
      }
      if (p.type === "multi") {
        const on = Array.isArray(val) ? val : [];
        return `<div class="param-field" style="grid-column:1/-1"><label>${esc(p.label)}</label>
          <div class="param-multi" data-pk="${p.key}">${p.options.map(o => `<button type="button" class="chip ${on.includes(o) ? "on" : ""}" data-v="${esc(o)}">${esc(o)}</button>`).join("")}</div></div>`;
      }
      if (p.type === "toggle") {
        return `<div class="param-field"><label>${esc(p.label)}</label>
          <select data-pk="${p.key}"><option value="true" ${val ? "selected" : ""}>开启</option><option value="false" ${!val ? "selected" : ""}>关闭</option></select></div>`;
      }
      if (p.type === "text") {
        return `<div class="param-field" style="grid-column:1/-1"><label>${esc(p.label)}</label>
          <input data-pk="${p.key}" type="text" value="${esc(val)}" placeholder="${esc(p.help || "")}"></div>`;
      }
      return `<div class="param-field"><label>${esc(p.label)}${p.unit ? "（" + esc(p.unit) + "）" : ""}</label>
        <input data-pk="${p.key}" type="number" step="any" value="${esc(val)}" ${p.min != null ? `min="${p.min}"` : ""} ${p.max != null ? `max="${p.max}"` : ""}></div>`;
    }).join("");
    box.querySelectorAll("input[data-pk],select[data-pk]").forEach(el => el.addEventListener("change", () => {
      const spec = HW.cat.params.find(p => p.key === el.dataset.pk);
      let v = el.value;
      if (spec && spec.type === "number") v = Number(v);
      if (spec && spec.type === "toggle") v = el.value === "true";
      HW.params[el.dataset.pk] = v;
    }));
    box.querySelectorAll(".param-multi").forEach(mw => mw.addEventListener("click", e => {
      const b = e.target.closest(".chip"); if (!b) return;
      const key = mw.dataset.pk;
      const cur = Array.isArray(HW.params[key]) ? HW.params[key].slice()
        : (HW.cat.params.find(p => p.key === key)?.default || []);
      const v = b.dataset.v;
      const i = cur.indexOf(v);
      if (i >= 0) cur.splice(i, 1); else cur.push(v);
      HW.params[key] = cur;
      b.classList.toggle("on");
    }));
  }

  function hwCollect() {
    if (!HW.cat) { toast("请先选择硬件品类"); return null; }
    if($$("#paramForm input").some(el=>!el.reportValidity()))return null;
    HW.wish = $("#devWish").value.trim();
    return { category_id: HW.cat.id, params: HW.params, wish: HW.wish };
  }

  // ---------- 方案预览 ----------
  async function hwPreview() {
    $("#devPreviewPanel").hidden=false;$("#livePanel").hidden=true;
    const payload = hwCollect();
    if (!payload) return;
    $("#devPreviewBody").innerHTML = '<div class="hint">正在推导方案…</div>';
    try {
      const data = await api("/api/hw/plan", { method: "POST", body: JSON.stringify(payload) });
      HW.wf = data.workflow; HW.preview = data.preview;
      const p = data.preview;
      const est = (p.parts || []).reduce((s, x) => s + (x.price || 0), 0);
      $("#devPreviewBody").innerHTML = `
        <div class="stat-row">
          <div class="stat-pill"><b>${p.board.length_mm}×${p.board.width_mm}</b> mm</div>
          <div class="stat-pill"><b>${p.board.layers}</b> 层</div>
          <div class="stat-pill"><b>${p.parts_count}</b> 器件</div>
          <div class="stat-pill"><b>${p.nets_count}</b> 网络</div>
          <div class="stat-pill"><b>¥${est.toFixed(2)}</b> 器件估算</div>
          <div class="stat-pill"><b>${data.workflow.node_count}</b> 工作流节点</div>
        </div>
        <div class="block-chips">${p.blocks.map(b => `<span class="block-chip" style="background:${b.color}">${esc(b.name)}</span>`).join("")}</div>
        <h4 style="margin:12px 0 4px;font-size:0.82rem;">关键器件（含 LCSC 候选料号）</h4>
        <table class="metric-table">
          ${p.parts.filter(x => x.kind !== "passive").slice(0, 8).map(x => `<tr><td>${esc(x.ref)}</td><td>${esc(x.value)}<div class="hint" style="font-size:0.7rem">${esc(x.footprint)} · ${esc(x.lcsc || "待选型")} · ${esc(x.confidence)}</div></td></tr>`).join("")}
        </table>
        <h4 style="margin:12px 0 4px;font-size:0.82rem;">风险与提示</h4>
        <ul class="risk-list">${p.risks.map(r => `<li>${esc(r)}</li>`).join("")}</ul>`;
    } catch (e) {
      $("#devPreviewBody").innerHTML = `<div class="hint">方案预览失败：${esc(e.message)}</div>`;
    }
  }

  // ---------- 运行与进度 ----------
  function updateStatus(){
    const run=HW.run,busy=run?.status==="running"||HW.starting;
    $("#devRunBtn").disabled=$("#flowRunBtn").disabled=!!busy;
    $("#stopGen").disabled=!busy;
    $("#retry").disabled=!run||!!busy;
    $("#savedRuns").disabled=!!busy;
    const names={done:"生成完成 · HOLD",failed:"失败",interrupted:"服务中断",cancelled:"已取消",running:"执行中",done_with_failures:"部分失败"};
    $("#runState").textContent=HW.starting?"正在建立任务…":run?(names[run.status]||run.status)+" · "+(run.progress?.percent||0)+"% · "+run.id+" "+(run.error||""):"本地规则 · 等待输入";
  }
  async function historyList(restore=false){
    const list=await api("/api/hw/runs");
    const menu=$("#savedRuns");
    menu.replaceChildren(new Option("历史生成任务",""),...list.runs.map(r=>new Option(r.created_at.slice(5).replace("T"," ")+"  "+(r.params?.name||r.category_id)+" · "+r.id,r.id)));
    const previous=sessionStorage.getItem("lastHardwareRun");
    if(restore && !HW.runId && list.runs.some(r=>r.id===previous))await restoreRun(previous);
    menu.value=HW.runId||"";
  }
  async function restoreRun(id){
    if(!id)return;
    const {run}=await api("/api/hw/runs/"+id);
    if(HW.starting && HW.runId!==id)return;
    HW.run=run;HW.runId=id;sessionStorage.setItem("lastHardwareRun",id);
    if(run.workflow.nodes){HW.wf=run.workflow;$("#flowTemplateSel").value=run.category_id;dagPaint()}
    hwRenderRun();updateStatus();
    if(run.status==="running")hwOpenEvents(id);
  }
  function expertConfig(){
    const use_ai=$("#useExperts").checked;
    const routes=Object.fromEntries($$(".rr-sel").map(sel=>[sel.dataset.role,sel.value]));
    return use_ai?{use_ai,routes,ai:getInlineAiCfg()}:{};
  }
  async function hwRun(arg) {
    if(HW.starting||HW.run?.status==="running")return;
    const payload = arg?.category_id?arg:hwCollect();
    if (!payload) return;
    try {
      window.scrollTo(0,0);HW.starting=true;updateStatus();
      $("#livePanel").hidden=true;
      Object.assign(payload,expertConfig());
      const data = await api("/api/hw/runs", { method: "POST", body: JSON.stringify(payload) });
      sessionStorage.setItem("lastHardwareRun",data.run_id); HW.runId = data.run_id; HW.run = data.run;
      HW.wf=HW.run.workflow;$("#flowTemplateSel").value=HW.run.category_id;dagPaint();
      hwLog(`▶ 启动一键开发 run=${data.run_id}（${HW.run.workflow.name}）`);
      hwRenderRun();
      hwOpenEvents(data.run_id);
    } catch (e) {
      toast("启动失败：" + e.message);
    }finally{HW.starting=false;updateStatus()}
  }

  function hwOpenEvents(runId) {
    if (HW.es) { HW.es.close(); HW.es = null; }
    const es = new EventSource(`/api/hw/runs/${runId}/events`);
    HW.es = es;
    es.onmessage = async (msg) => {
      let ev; try { ev = JSON.parse(msg.data); } catch { return; }
      const d = ev.data || {};
      if(runId!==HW.runId)return;
      if(ev.type==="drawing"){Studio.live(d);return}
      if (ev.type === "node") {
        if (HW.run && HW.run.nodes[d.id]) {
          Object.assign(HW.run.nodes[d.id], { status: d.status, summary: d.summary, duration: d.duration, metrics: d.metrics || HW.run.nodes[d.id].metrics });
        }
        if (d.log) hwLog(`[${d.id}] ${d.log}`, d.status === "failed" ? "err" : "");
        if (HW.template && HW.layout) dagPaint();
        hwRenderRun();
        if (HW.selNode === d.id) hwRenderNodeDetail();
      } else if (ev.type === "progress") {
        HW.run.progress=d;hwRenderRun();updateStatus();
      } else if (ev.type === "plan") {
        hwLog(`◈ 规划模式：${d.mode || "-"}`);
      } else if (ev.type === "done") {
        hwLog(`运行结束：${d.status}${d.failed && d.failed.length ? "（失败节点 " + d.failed.join(",") + "）" : ""}`);
        es.close(); HW.es=null;
        HW.run.status=d.status;updateStatus();
        await restoreRun(runId);await historyList();
      }
    };
    es.onerror=()=>{
      es.close();if(HW.runId!==runId)return;
      $("#runState").textContent="连接中断 · 正在恢复";
      const recover=async()=>{
        if(HW.runId!==runId)return;
        try{await restoreRun(runId)}catch{setTimeout(recover,2000)}
      };
      setTimeout(recover,1200);
    };
  }

  function hwRenderRun() {
    const box = $("#devRunBody");
    const run = HW.run;
    if (!run) return;
    const nodes = Object.values(run.nodes || {});
    const done = nodes.filter(n => ["done", "skipped"].includes(n.status)).length;
    const pct = run.progress ? run.progress.percent : Math.round(100 * done / Math.max(1, nodes.length));
    const res = run.result;
    const verdict = res ? res.verdict : null;
    box.innerHTML = `
      <div class="run-head">
        <div><b>${esc((run.workflow && run.workflow.name) || "工作流")}</b>
          <div class="hint" style="font-size:0.72rem">run=${esc(run.id || HW.runId || "")} · ${done}/${nodes.length} 节点</div></div>
        ${verdict ? `<span class="verdict-chip ${verdict.startsWith("PASS") ? "verdict-pass" : "verdict-hold"}">${esc(verdict)}</span>` : ""}
      </div>
      <div class="run-progress"><i id="generationProgressBar" style="width:${pct}%"></i></div>
      <div class="mini-node-list">
        ${nodes.map(n => `<div class="mini-node"><span class="st st-${n.status}"></span>
          <span class="st-text st-${n.status}">${esc(HW_STATUS[n.status] || n.status)}</span>
          <span style="flex:1">${esc(n.id)} · ${esc(n.title)}</span>
          <span class="hint">${esc(n.summary ? n.summary.slice(0, 46) : "")}</span></div>`).join("")}
      </div>
      ${res ? hwRunResultHtml(res) : ""}`;
    $("#openCostBtn")?.addEventListener("click", async () => {
      if (res?.project_dir && await loadProject(res.project_dir)) switchView("bom");
    });
    const openBtn = $("#openProjectBtn");
    if (openBtn && res && res.project_dir) openBtn.addEventListener("click", () => {
      loadProject(res.project_dir).then(scan=>{if(scan)switchView("schematic")});
    });
  }

  function hwRunResultHtml(res) {
    const arts = res.artifacts || [];
    return `
      <strong>${res.summary?.mode==="pin-review"?"脚号评审 · 部分参考焊盘":"概念模式 · 逻辑引脚"} · HOLD 禁购禁产</strong>
      <p class="hint">${esc((res.summary?.limitations||[]).join(" "))}</p>
      <p class="hint">${esc((res.summary?.native_format||[]).map(c=>c.file+" 格式"+(c.passed?"通过":"待核")).join(" · "))}</p>
      <h4 style="margin:12px 0 4px;font-size:0.82rem;">真实产物（${arts.filter(a => a.exists).length}/${arts.length}）</h4>
      <div class="artifact-list">
        ${arts.map(a => `<a class="artifact ${a.exists ? "" : "missing"}" href="/api/asset?file=${encodeURIComponent((res.project_dir || "") + "/" + a.path)}" target="_blank">${esc(a.name)}</a>`).join("")}
      </div>
      <div class="stat-row" style="margin-top:10px">
        <div class="stat-pill"><b>${res.parts_count}</b> 器件</div>
        <div class="stat-pill"><b>${res.nets_count}</b> 网络</div>
        <div class="stat-pill"><b>${res.vias_count}</b> 过孔</div>
        <div class="stat-pill"><b>¥${(res.cost || 0).toFixed(2)}</b> 含 PCB 与贴装估算</div>
        <div class="stat-pill"><b>${res.min_gap_mm}</b> mm 最小间距</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
        <button class="btn sm" id="openProjectBtn" type="button">在工作台打开该工程</button>
        <button class="btn sm" id="openCostBtn" type="button">核算成本与导出 BOM</button>
        <button class="btn sm" id="gotoFlowBtn" type="button">在工作流视图查看 DAG</button>
      </div>`;
  }

  // ---------- DAG 布局与绘制 ----------
  function dagLayout(wf) {
    // 拓扑层级 + 按画布宽高比折行：节点保持可读尺寸、铺满画布（而非缩成一条细带）
    const nodes = wf.nodes.map(n => ({ ...n }));
    const byId = {}; nodes.forEach(n => byId[n.id] = n);
    const level = {};
    const calc = (n) => {
      if (level[n.id] != null) return level[n.id];
      level[n.id] = 1 + Math.max(-1, ...n.deps.map(d => byId[d] ? calc(byId[d]) : -1));
      return level[n.id];
    };
    nodes.forEach(calc);
    const maxLevel = Math.max(...Object.values(level));
    const levels = {};
    nodes.forEach(n => { (levels[level[n.id]] = levels[level[n.id]] || []).push(n); });
    const W = 212, H = 90, GX = 56, GY = 22, ROW_GAP = 64;
    const wrap = document.querySelector(".dag-wrap");
    const ar = (wrap && wrap.clientWidth > 200 && wrap.clientHeight > 200) ? wrap.clientWidth / wrap.clientHeight : 2.1;
    const perRow = Math.max(2, Math.min(4, Math.max(...Object.values(levels).map(a => a.length))));
    const lpr = Math.max(3, Math.min(6, Math.round(Math.sqrt((maxLevel + 1) * ar * 1.35))));
    let width = 0, height = 0;
    const rowSpan = perRow * (H + GY) + ROW_GAP;
    for (let li = 0; li <= maxLevel; li++) {
      const arr = levels[li] || [];
      const row = Math.floor(li / lpr), col = li % lpr;
      arr.forEach((n, i) => {
        n.x = 16 + col * (W + GX);
        n.y = 16 + row * rowSpan + i * (H + GY);
        n.w = W; n.h = H;
        width = Math.max(width, n.x + W);
        height = Math.max(height, n.y + H);
      });
    }
    return { nodes, byId, edges: wf.edges, width: width + 16, height: height + 16 };
  }

  function dagRender() {
    const wf = HW.wf;
    const svg = $("#dagCanvas");
    if (!wf || !svg) return;
    HW.layout = dagLayout(wf);
    const NS = "http://www.w3.org/2000/svg";
    svg.innerHTML = "";
    const root = document.createElementNS(NS, "g");
    root.setAttribute("id", "dagRoot");
    svg.appendChild(root);

    const defs = document.createElementNS(NS, "defs");
    defs.innerHTML = `
      <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="rgba(255,255,255,0.22)"/></marker>
      <marker id="arrowCrit" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--copper)"/></marker>`;
    svg.appendChild(defs);

    const L = HW.layout;
    L.edges.forEach(e => {
      const a = L.byId[e.from], b = L.byId[e.to];
      if (!a || !b) return;
      const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2;
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", `M ${x1} ${y1} C ${x1 + 40} ${y1}, ${x2 - 40} ${y2}, ${x2} ${y2}`);
      const crit = (HW.wf.critical_path || []).includes(e.from) && (HW.wf.critical_path || []).includes(e.to);
      path.setAttribute("class", "dag-edge" + (crit ? " crit" : ""));
      path.setAttribute("marker-end", crit ? "url(#arrowCrit)" : "url(#arrow)");
      root.appendChild(path);
    });

    L.nodes.forEach(n => {
      const g = document.createElementNS(NS, "g");
      g.setAttribute("class", "dag-node");
      g.setAttribute("transform", `translate(${n.x},${n.y})`);
      g.dataset.node = n.id;
      const status = (HW.run && HW.run.nodes[n.id] && HW.run.nodes[n.id].status) || "pending";
      const color = KIND_COLOR[n.kind] || "#5b8db8";
      const crit = (HW.wf.critical_path || []).includes(n.id);
      const done = status === "done";
      const running = status === "running";
      const failed = status === "failed";
      const fill = running ? `hsl(218 70% 55% / 0.16)` : "var(--bg-card)";
      const stroke = failed ? "#ff6b6b" : running ? "#5b96ff" : done ? "rgba(255,255,255,0.14)" : "rgba(255,255,255,0.1)";
      g.innerHTML = `
        <rect width="${n.w}" height="${n.h}" rx="13" fill="${fill}" stroke="${stroke}" stroke-width="1.2"></rect>
        <rect width="3.5" height="${n.h - 20}" x="0" y="10" rx="2" fill="${color}" opacity="${done || running ? 1 : 0.55}"></rect>
        <text x="17" y="21" font-size="12.5" font-weight="650" fill="var(--text)" letter-spacing="-0.2">${esc(n.title.slice(0, 11))}</text>
        <text x="17" y="37" font-size="9.5" fill="var(--text-muted)" letter-spacing="0.4">${esc(n.id)} · ${esc(KIND_NAME[n.kind] || n.kind)}${crit ? " · 关键路径" : ""}</text>
        <g transform="translate(17, ${n.h - 16})">
          <rect x="-2" y="-9" width="${running ? 52 : done ? 40 : failed ? 40 : 44}" height="15" rx="7.5"
            fill="${done ? "rgba(61,220,151,0.16)" : running ? "rgba(91,150,255,0.2)" : failed ? "rgba(255,107,107,0.18)" : "var(--bg-subtle)"}"
            stroke="${done ? "rgba(61,220,151,0.4)" : running ? "rgba(91,150,255,0.45)" : failed ? "rgba(255,107,107,0.4)" : "var(--line)"}"></rect>
          <text x="5" y="2.5" font-size="8.6" font-weight="600" fill="${done ? "#3ddc97" : running ? "#8ab6ff" : failed ? "#ff8f8f" : "var(--text-muted)"}">${
            running ? "执行中" : done ? (n.duration != null ? n.duration + "s 完成" : "完成") : failed ? "失败" : "待运行"}</text>
        </g>
        ${crit && !running ? `<circle cx="${n.w - 14}" cy="16" r="3.2" fill="var(--copper)"></circle>` : ""}
        ${running ? `<circle cx="${n.w - 14}" cy="16" r="9" fill="none" stroke="#5b96ff" stroke-width="2"><animate attributeName="r" values="6;11;6" dur="1.3s" repeatCount="indefinite"/><animate attributeName="opacity" values="0.9;0;0.9" dur="1.3s" repeatCount="indefinite"/></circle>` : ""}`;
      g.addEventListener("click", () => { HW.selNode = n.id; dagRender(); hwRenderNodeDetail(); });
      root.appendChild(g);
    });
    dagFit();
  }

  function dagPaint() { if (HW.wf) dagRender(); }

  function dagApply() {
    const root = $("#dagRoot");
    if (root) root.setAttribute("transform", `translate(${HW.dag.tx},${HW.dag.ty}) scale(${HW.dag.scale})`);
  }

  function dagFit() {
    const wrap = $(".dag-wrap");
    const L = HW.layout;
    if (!wrap || !L) return;
    const sx = (wrap.clientWidth - 32) / L.width, sy = (wrap.clientHeight - 32) / L.height;
    HW.dag.scale = Math.min(1.25, Math.max(0.3, Math.min(sx, sy)));
    // 双轴居中铺满
    HW.dag.tx = Math.max(12, (wrap.clientWidth - L.width * HW.dag.scale) / 2);
    HW.dag.ty = Math.max(12, (wrap.clientHeight - L.height * HW.dag.scale) / 2);
    dagApply();
  }

  function hwRenderNodeDetail() {
    const box = $("#nodeDetailBody");
    const id = HW.selNode;
    const wfNode = HW.wf && HW.wf.nodes.find(n => n.id === id);
    const runNode = HW.run && HW.run.nodes[id];
    if (!wfNode) { box.innerHTML = '<div class="hint">点击左侧 DAG 中的任意节点查看详情。</div>'; return; }
    const n = { ...wfNode, ...(runNode || {}) };
    const metrics = n.metrics && Object.keys(n.metrics).length ? `
      <h4 style="margin:10px 0 4px;font-size:0.8rem;">真实度量</h4>
      <table class="metric-table">${Object.entries(n.metrics).map(([k, v]) =>
      `<tr><td>${esc(k)}</td><td>${esc(typeof v === "object" ? JSON.stringify(v) : v)}</td></tr>`).join("")}</table>` : "";
    const logs = (n.logs || []).length ? `
      <h4 style="margin:10px 0 4px;font-size:0.8rem;">执行日志</h4>
      <div class="log-stream" style="max-height:160px">${n.logs.map(l => `<div class="log-line">${esc(l)}</div>`).join("")}</div>` : "";
    box.innerHTML = `
      <div class="run-head"><b>${esc(n.id)} · ${esc(n.title)}</b>
        <span class="verdict-chip ${n.status === "done" ? "verdict-pass" : n.status === "failed" ? "verdict-hold" : ""}">${esc(n.status || "pending")}</span></div>
      <p class="hint" style="margin:8px 0;font-size:0.78rem;">${esc(n.desc || "")}</p>
      <table class="metric-table">
        <tr><td>类型</td><td>${esc(KIND_NAME[n.kind] || n.kind)}</td></tr>
        <tr><td>依赖</td><td>${esc((n.deps || []).join("、") || "无（入口节点）")}</td></tr>
        <tr><td>预计耗时</td><td>${esc(n.est)} s</td></tr>
        <tr><td>实际耗时</td><td>${n.duration != null ? esc(n.duration) + " s" : "—"}</td></tr>
        <tr><td>产出</td><td>${esc((n.outputs || []).join("、") || "—")}</td></tr>
      </table>
      ${metrics}${logs}`;
  }

  // ---------- 模板与运行入口 ----------
  async function hwLoadTemplates() {
    try {
      const data = await api("/api/hw/templates");
      HW.templates = data.templates || [];
      const sel = $("#flowTemplateSel");
      sel.innerHTML = HW.templates.map(t => `<option value="${t.category_id}">${t.icon} ${esc(t.name)} · ${t.node_count} 节点</option>`).join("");
      sel.addEventListener("change", () => hwSelectTemplate(sel.value));
      if (HW.templates.length) hwSelectTemplate(HW.templates[0].category_id);
      try { hwRenderSideEmpty(); } catch (e) { console.warn("[init]", e); }
      try { hwRenderRouter(); } catch (e) { console.warn("[router]", e); }
    } catch (e) { /* 服务未就绪时静默 */ }
  }

  function hwSelectTemplate(categoryId) {
    const t = HW.templates.find(x => x.category_id === categoryId);
    if (!t) return;
    HW.template = t; HW.wf = t.workflow;
    $("#flowMeta").innerHTML = `
      <div class="stat-pill"><b>${t.node_count}</b> 节点</div>
      <div class="stat-pill"><b>${t.edge_count}</b> 依赖边</div>
      <div class="stat-pill"><b>${t.estimated_seconds}s</b> 预计串行耗时</div>
      <div class="stat-pill"><b>3</b> 路并行调度</div>
      <div class="stat-pill">关键路径 <b>${esc(t.critical_path.join(" → "))}</b></div>`;
    HW.selNode = null;
    dagRender();
    hwRenderNodeDetail();
  }

  async function hwFlowRun() {
    const cat = HW.template ? HW.template.category_id : "sensor_hub";
    return hwRun({category_id:cat,params:HW.cat?.id===cat?HW.params:{},wish:$("#devWish").value.trim()});
  }

  async function hwFlowCancel() {
    if (!HW.runId) { toast("当前没有运行中的工作流"); return; }
    await api(`/api/hw/runs/${HW.runId}/cancel`, { method: "POST", body: "{}" });
    hwLog("⛔ 已请求取消", "err");
  }

  function initHw() {
    api("/api/hw/catalog").then(async data => {
      try { const h = await api("/api/health"); HW.presets = h.presets || {}; } catch (e) { HW.presets = {}; }
      HW.categories = data.categories || [];
      HW.cat = HW.categories[0];
      hwRenderCategories();
      hwRenderParamForm();
      try { hwRenderSideEmpty(); hwRenderRouter(); await historyList(true); } catch (e) { console.warn("[init]", e); }
    }).catch(() => { });
    hwLoadTemplates();
    $("#savedRuns").onchange=e=>restoreRun(e.target.value);
    $("#retry").onclick=()=>hwRun({category_id:HW.run.category_id,params:HW.run.params||{},wish:HW.run.wish,disabled_nodes:HW.run.disabled_nodes||[]});
    $("#stopGen").onclick=hwFlowCancel;
    $("#interpret").onclick=async()=>{
      const wish=$("#devWish").value.trim();
      if(!wish)return toast("请先输入需求");
      const r=await api("/api/interpret",{method:"POST",body:JSON.stringify({wish})});
      if(r.category_id && HW.cat.id!==r.category_id){HW.cat=HW.categories.find(c=>c.id===r.category_id);HW.params={}}
      Object.assign(HW.params,r.params);
      hwRenderCategories();hwRenderParamForm();hwSelectTemplate(HW.cat.id);$("#flowTemplateSel").value=HW.cat.id;
      $("#interpreted").textContent=HW.cat.name+" · "+Object.values(r.params).join(" / ")+"。"+r.notice;
      await hwPreview();
    };
    $("#devPreviewBtn")?.addEventListener("click", hwPreview);
    $("#devRunBtn")?.addEventListener("click", hwRun);
    $("#flowRunBtn")?.addEventListener("click", hwFlowRun);
    $("#flowCancelBtn")?.addEventListener("click", hwFlowCancel);
    $("#devWishChips")?.addEventListener("click", e => {
      const b = e.target.closest(".chip"); if (!b) return;
      $("#devWish").value = b.dataset.wish; $("#interpret").click();
    });
    $("#dagZoomIn")?.addEventListener("click", () => { HW.dag.scale = Math.min(2, HW.dag.scale * 1.15); dagApply(); });
    $("#dagZoomOut")?.addEventListener("click", () => { HW.dag.scale = Math.max(0.3, HW.dag.scale / 1.15); dagApply(); });
    $("#dagFit")?.addEventListener("click", dagFit);
    const wrap = $(".dag-wrap");
    if (wrap) {
      wrap.addEventListener("mousedown", e => { HW.dag.drag = true; HW.dag.lx = e.clientX; HW.dag.ly = e.clientY; });
      window.addEventListener("mouseup", () => HW.dag.drag = false);
      window.addEventListener("mousemove", e => {
        if (!HW.dag.drag) return;
        HW.dag.tx += e.clientX - HW.dag.lx; HW.dag.ty += e.clientY - HW.dag.ly;
        HW.dag.lx = e.clientX; HW.dag.ly = e.clientY;
        dagApply();
      });
      wrap.addEventListener("wheel", e => {
        e.preventDefault();
        HW.dag.scale = Math.max(0.3, Math.min(2, HW.dag.scale * (e.deltaY < 0 ? 1.1 : 0.9)));
        dagApply();
      }, { passive: false });
    }
    document.addEventListener("click", e => {
      if (e.target && e.target.id === "gotoFlowBtn") switchView("flow");
    });
    hwLog("工作流引擎就绪：选择模板后点「▶ 运行工作流」。");
  }

  // ---------- 模型路由：按专家分配模型 ----------
  const ROUTER_ROLES = [
    { id: "architect", name: "系统架构师", desc: "顶层方案 · 芯片选型 · 风险评估", m: ["o3", "claude-sonnet-4-6", "deepseek-chat", "glm-4.7"] },
    { id: "schematic", name: "原理图专家", desc: "网络表生成 · ERC · 电气规则", m: ["deepseek-chat", "qwen3-max", "kimi-k2.6", "gpt-5.2"] },
    { id: "layout", name: "PCB 布局专家", desc: "叠层 · 布局 · 阻抗与 DFM", m: ["claude-sonnet-4-6", "gpt-5.2", "glm-4.7"] },
    { id: "router", name: "布线专家", desc: "布线策略 · 等长 · 串扰与过孔", m: ["deepseek-chat", "kimi-k2.6", "qwen3-max"] },
    { id: "cam", name: "CAM / DFM 审核", desc: "Gerber 审核 · 间距 · 工艺", m: ["gemini-3.1-pro", "deepseek-chat", "gpt-5.2"] },
    { id: "bom", name: "BOM 与成本", desc: "选型替代 · 库存 · 成本", m: ["qwen3-max", "deepseek-chat", "grok-4.20"] },
  ];
  let ROUTES = {};
  try { ROUTES = JSON.parse(localStorage.getItem("pcb_copilot_router") || "{}"); } catch (e) { ROUTES = {}; }
  function hwRouteOptions() {
    const seen = new Set(), out = [];
    Object.entries(HW.presets || {}).forEach(([pid, pr]) => {
      const models = (pr.models && pr.models.length ? pr.models : [pr.model]).filter(Boolean);
      models.forEach(m => { const key = pid + "::" + m; if (!seen.has(key)) { seen.add(key); out.push({ key, label: (pr.name || pid) + " · " + m, pid, m }); } });
    });
    return out;
  }
  function hwRenderRouter() {
    const box = $("#routerBody"); if (!box) return;
    const panel = $("#routerPanel"); if (panel) panel.hidden = false;
    const opts = hwRouteOptions();
    if (!opts.length) { box.innerHTML = '<div class="hint">正在载入 API 预设…</div>'; setTimeout(hwRenderRouter, 600); return; }
    box.innerHTML = ROUTER_ROLES.map(role => {
      const used = Object.entries(ROUTES).filter(([rid, key]) => rid !== role.id && opts.some(o => o.key === key && role.m.includes(o.m))).map(([rid]) => (ROUTER_ROLES.find(x => x.id === rid) || {}).name).filter(Boolean);
      const def = opts.find(o => role.m.includes(o.m)) || opts[0];
      const cur = ROUTES[role.id] || "";
      return `<div class="router-row"><div class="rr-ic">${hwIcon("custom", 17)}</div>
        <div class="rr-txt"><b>${esc(role.name)}</b><span>${esc(role.desc)}</span></div>
        <select class="rr-sel" data-role="${role.id}" aria-label="${esc(role.name)} 使用的模型">
          <option value="">本地规则</option>
          <option value="current" ${cur==="current"?"selected":""}>当前 API 与自定义模型</option>
          ${opts.map(o => `<option value="${esc(o.key)}" ${o.key === cur ? "selected" : ""}>${esc(o.label)}${used.length && o.key === cur ? "（" + esc(used.join("/")) + " 同款）" : ""}</option>`).join("")}
        </select></div>`;
    }).join("");
    box.querySelectorAll(".rr-sel").forEach(sel => sel.addEventListener("change", () => {
      ROUTES[sel.dataset.role] = sel.value;
      localStorage.setItem("pcb_copilot_router", JSON.stringify(ROUTES));
      hwRenderRouter();
      toast("已更新「" + (ROUTER_ROLES.find(r => r.id === sel.dataset.role) || {}).name + "」的模型");
    }));
  }

  document.addEventListener("DOMContentLoaded", initHw);

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
