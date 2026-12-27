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
    v3d: { yaw: 0.66, pitch: 0.46, zoom: 1.0, explode: 0.18, wireframe: false, spin: false, dragging: false, lx: 0, ly: 0, raf: null },
    activeSkillIdx: 0,
  };

  const STAGE_NAMES = [
    ["S0", "需求解析"], ["S1", "备份守卫"], ["S2", "约束建模"],
    ["S3", "原理图校验"], ["S4", "布局门禁"], ["S5", "布线层序"],
    ["S6", "实铜核验"], ["S7", "2D/3D 预览"], ["S8", "归档/HOLD"]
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
    const theme = p.get("theme") || saved || "dark";
    document.documentElement.setAttribute("data-theme", theme);
    const update = () => $("#themeToggle").textContent = document.documentElement.getAttribute("data-theme") === "dark" ? "☀︎ 浅色" : "☾ 深色";
    update();
    $("#themeToggle").addEventListener("click", () => {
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
    $$(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.view === name));
    $$(".view").forEach(v => v.classList.toggle("active", v.id === `view-${name}`));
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
          <div class="ss">${st.summary || "—"}</div>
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
      ? `已连接配置：${prov} · ${model}`
      : "未配置 API Key（当前使用本地规则规划，点右侧「配置 AI」接入大模型）";
  }

  // Project scan & view hydration
  async function loadProject(path) {
    if (!state.serverMode) return;
    try {
      const scan = await api("/api/project/select", { method: "POST", body: JSON.stringify({ path }) });
      if (!scan.ok) throw new Error(scan.error || "扫描失败");
      applyScan(scan);
      toast(`已加载工程：${scan.name}`);
    } catch (err) {
      toast(`加载失败：${err.message}`);
    }
  }

  function applyScan(scan) {
    state.scan = scan;
    state.activeProject = scan.root;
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
            <span class="mono">${s.board_hint ? `${s.board_hint} / ` : ""}${s.name}</span>
            <span class="badge ${s.schema_ok ? "green" : "amber"}">${s.schema_ok ? "格式通过" : `告警: 缺 strikeout=${s.texts_missing_strikeout}`}</span>
          </h4>
          <div style="font-size:0.78rem;color:var(--text-secondary);display:flex;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
            <span>记录 ${s.total_records}</span>
            <span>器件 ${s.parts_count}</span>
            <span>引脚 ${s.pins_count}</span>
            <span>导线 ${s.wires_count}</span>
            <span>网络 ${s.named_nets_count}</span>
          </div>
          ${s.sample_designators?.length ? `<div style="font-size:0.73rem;color:var(--text-muted);" class="mono">位号: ${s.sample_designators.slice(0, 12).join(", ")}</div>` : ""}
          <div style="margin-top:8px;">
            <button class="btn sm" data-validate-sch="${s.file}">调用校验（CLI / 静态）</button>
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
      $("#schPdfBox").innerHTML = `<div style="margin-bottom:8px;font-size:0.78rem;" class="mono">${schPdf.name} · <a href="${url}" target="_blank">新窗口打开 ↗</a></div><iframe class="pdf-frame" src="${url}"></iframe>`;
    } else {
      $("#schPdfBox").textContent = "当前工程未包含 PDF 原理图（可从嘉立创 EDA 导出 PDF 后自动预览）。";
    }

    const imgs = (scan.images || []).slice(0, 12);
    if (imgs.length) {
      $("#schImagesGallery").innerHTML = imgs.map(im => {
        const u = `/api/asset?file=${encodeURIComponent(im.path)}`;
        return `<figure class="g-card" data-lightbox="${u}" data-cap="${im.rel}"><img src="${u}" alt="${im.name}" loading="lazy" /><figcaption class="mono">${im.name}</figcaption></figure>`;
      }).join("");
      bindLightbox($("#schImagesGallery"));
    } else {
      $("#schImagesGallery").innerHTML = `<div style="font-size:0.82rem;color:var(--text-muted);">当前工程未含 PNG/JPG 预览图。切换至本机 Lab2350 或前往「3D 视图」查看参考实图。</div>`;
    }
  }

  // PCB Gerber Interactive Canvas Viewer
  async function loadGerberLayers(scan) {
    state.pcbLayers = {};
    const list = $("#pcbLayerList");
    const camBox = $("#pcbCamSummary");

    if (scan.cam_audit) {
      const ca = scan.cam_audit;
      const gaps = Object.entries(ca.inter_island_spacing || {}).map(([k, v]) => `<tr><td class="mono">${k}</td><td class="mono">${(v.min_spacing_mm || 0).toFixed(4)} mm</td><td>${v.islands ?? "-"}</td></tr>`).join("");
      camBox.innerHTML = `
        <div class="badge-row" style="margin-bottom:8px;">
          <span class="badge blue mono">${ca.named_net_count || 0} 命名网络</span>
          <span class="badge ${Object.keys(ca.opens||{}).length===0?'green':'red'}">开路 ${Object.keys(ca.opens||{}).length}</span>
          <span class="badge ${Object.keys(ca.shorts||{}).length===0?'green':'red'}">短路 ${Object.keys(ca.shorts||{}).length}</span>
        </div>
        ${gaps ? `<div class="table-wrap"><table><thead><tr><th>层</th><th>最小间距</th><th>铜岛</th></tr></thead><tbody>${gaps}</tbody></table></div>` : ""}
      `;
    } else {
      camBox.textContent = "未检测到 cam_audit.json。";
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
        state.pcbLayers[g.role] = { ...st, visible: st.on, file: g.name, data: res };
        loaded++;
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
        const el = $(`[data-role="${g.role}"]`, list);
        if (el) el.lastElementChild.textContent = "失败";
      }
    }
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
    $("#pcbFitBtn").addEventListener("click", fitPcb);
    $("#pcbReloadBtn").addEventListener("click", () => state.scan && loadGerberLayers(state.scan));
  }

  // Zero-dependency 3D Orbit & Explode Stackup Viewer
  function render3dMeta(scan) {
    const s3 = scan.scene_3d || { boxes: [], source: "none", meta: {} };
    $("#v3dSourcePill").textContent = `3D Scene · ${s3.source} · ${s3.boxes.length} objects`;
    const m = s3.meta || {};
    $("#v3dMeta").innerHTML = `
      <div>数据源：<code class="mono">${s3.source}</code></div>
      ${m.groups ? `<div style="margin-top:4px;">实体统计：${Object.entries(m.groups).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>` : ""}
      ${m.boolean_cross_group_tests !== undefined ? `<div style="margin-top:4px;">跨组布尔求交：${m.boolean_cross_group_tests} 组（交叠记录 ${m.intersections_count} 项）</div>` : ""}
    `;
    const steps = scan.steps || [];
    $("#stepFileList").innerHTML = steps.length
      ? steps.map(s => `<div style="margin-bottom:5px;" class="mono">• ${s.name} (${(s.size / 1024 / 1024).toFixed(1)} MB)</div>`).join("")
      : "当前目录未包含 .step 文件（切换至本机 Lab2350 可查看完整整机 STEP）。";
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

    const boxes = state.scan?.scene_3d?.boxes || [
      { label: "Bottom_IO", group: 0, kind: "pcb", color: "#1f6f50", bounds: [4, 0, 0, 46, 67, 1.6] },
      { label: "Mid_Core", group: 1, kind: "pcb", color: "#245c8f", bounds: [4, 0, 8.2, 46, 46, 9.8] },
      { label: "Top_RF_Display", group: 2, kind: "pcb", color: "#3c4b7a", bounds: [4, 0, 17.9, 46, 46, 19.5] },
    ];

    // Compute scene center
    let cx = 0, cy = 0, cz = 0, count = 0;
    let maxSpan = 10;
    for (const b of boxes) {
      const [x1, y1, z1, x2, y2, z2] = b.bounds;
      cx += (x1 + x2) / 2; cy += (y1 + y2) / 2; cz += (z1 + z2) / 2; count++;
      maxSpan = Math.max(maxSpan, x2 - x1, y2 - y1, z2 - z1);
    }
    cx /= Math.max(1, count); cy /= Math.max(1, count); cz /= Math.max(1, count);

    const { yaw, pitch, zoom, explode, wireframe } = state.v3d;
    const cyaw = Math.cos(yaw), syaw = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    const scale = (Math.min(rect.width, rect.height) * 0.0085 * 52 / Math.max(30, maxSpan)) * zoom;

    const proj = (x, y, z) => {
      const dx = x - cx, dy = y - cy, dz = z - cz;
      const rx = dx * cyaw - dy * syaw;
      const ry = dx * syaw + dy * cyaw;
      const rz = dz * cp - ry * sp;
      const depth = dz * sp + ry * cp;
      const persp = 420 / (420 - depth * 1.4);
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
      const dzExp = (b.group || 0) * explode * 26;
      const pts = [
        [x1,y1,z1+dzExp],[x2,y1,z1+dzExp],[x2,y2,z1+dzExp],[x1,y2,z1+dzExp],
        [x1,y1,z2+dzExp],[x2,y1,z2+dzExp],[x2,y2,z2+dzExp],[x1,y2,z2+dzExp],
      ].map(p => proj(p[0], p[1], p[2]));
      const alpha = b.kind === "envelope" ? 0.32 : 0.9;
      for (const [a, c, d, e, shade] of faceIdx) {
        const zAvg = (pts[a][2] + pts[c][2] + pts[d][2] + pts[e][2]) / 4;
        facesToDraw.push({ pts: [pts[a], pts[c], pts[d], pts[e]], z: zAvg, color: hexShade(b.color || "#2d6a4f", shade), alpha });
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
    $("#explodeRange").addEventListener("input", (e) => {
      state.v3d.explode = Number(e.target.value) / 100;
      $("#explodeVal").textContent = `${e.target.value}%`;
      draw3d();
    });
    $("#wireframeToggle").addEventListener("change", (e) => { state.v3d.wireframe = e.target.checked; draw3d(); });
    $("#v3dResetBtn").addEventListener("click", () => { state.v3d.yaw = 0.66; state.v3d.pitch = 0.46; state.v3d.zoom = 1.0; draw3d(); });
    $("#v3dSpinBtn").addEventListener("click", () => {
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
    $("#stepRefGallery").innerHTML = D.gallery.slice(0, 6).map(g =>
      `<figure class="g-card" data-lightbox="${g.src}" data-cap="${g.title} — ${g.desc}"><img src="${g.src}" alt="${g.title}" loading="lazy" /><figcaption><strong>${g.title}</strong> · ${g.desc}</figcaption></figure>`
    ).join("");
    bindLightbox($("#stepRefGallery"));
  }

  // Chat & Real Workflow Runner
  function appendMsg(role, text, meta = "") {
    const el = document.createElement("div");
    el.className = `msg ${role}`;
    el.innerHTML = `${meta ? `<div class="meta">${meta}</div>` : ""}`;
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
        body: JSON.stringify({ messages: state.chatHistory, ai: getInlineAiCfg() }),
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
          create_backup: $("#backupToggle").checked,
          ai: getInlineAiCfg(),
        }),
      });
      const runId = res.run_id;
      $("#termTitle").textContent = `run ${runId} · SSE streaming`;
      const es = new EventSource(`/api/runs/${runId}/events`);
      state.currentEs = es;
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
      const rows = data.runs || [];
      $("#runsTableBody").innerHTML = rows.length
        ? rows.map(r => `<tr><td class="mono">${r.id}</td><td>${(r.project_dir || "").split("/").pop()}</td><td style="max-width:210px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${r.wish}</td><td><span class="badge ${r.status==='done'?'green':r.status==='running'?'blue':'amber'}">${r.status}</span></td><td class="mono">${(r.created_at || "").replace("T", " ").slice(5)}</td></tr>`).join("")
        : `<tr><td colspan="5" style="color:var(--text-muted);">暂无运行记录</td></tr>`;
    } catch {}
  }

  // Knowledge, Charts & Submission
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
    $("#expSearch").addEventListener("input", e => drawExp(e.target.value));

    const list = $("#skillFileList");
    list.innerHTML = D.skillFiles.map((f, i) => `<button class="file-btn ${i===0?'active':''}" data-i="${i}">${f.path.split("/").slice(-2).join("/")}</button>`).join("");
    const showSkill = (i) => {
      state.activeSkillIdx = i;
      $$(".file-btn", list).forEach((b, k) => b.classList.toggle("active", k === i));
      $("#skillFilePath").textContent = D.skillFiles[i].path;
      $("#skillFileView").textContent = D.skillFiles[i].content;
    };
    list.addEventListener("click", e => { const b = e.target.closest(".file-btn"); if (b) showSkill(Number(b.dataset.i)); });
    $("#copySkillBtn").addEventListener("click", () => copyText(D.skillFiles[state.activeSkillIdx].content, "已复制文件"));
    $("#copyInstallCmd").addEventListener("click", () => copyText("cp -R skills/pcb-copilot-lceda ~/.agents/skills/", "已复制安装命令"));
    showSkill(0);

    const fullSub = D.submissionSections.map(s => `${s.title}：\n${s.body}`).join("\n\n");
    $("#subCountLabel").textContent = `正文字符数：${fullSub.length} / 2000`;
    $("#subBody").innerHTML = D.submissionSections.map(s => `<div class="sub-block"><h3>${s.title}</h3><p>${s.body}</p></div>`).join("");
    $("#copySubBtn").addEventListener("click", () => copyText(fullSub, `已复制申报书（${fullSub.length} 字）`));
  }

  function renderEdaDoctor(doc) {
    if (!doc) return;
    $("#edaDoctorBox").innerHTML = doc.available
      ? `CLI：<code>${doc.cli_path}</code> · connected=<strong>${doc.connected}</strong> · 活动会话 <strong>${(doc.sessions || []).length}</strong>`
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
    renderStageCards();
    renderKnowledge();
    initPcbEvents();
    init3dEvents();
    bindLightbox();

    $$(".seg-btn").forEach(b => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#lightbox").addEventListener("click", e => { if (e.target.id === "lightbox" || e.target.id === "lightboxClose") $("#lightbox").classList.remove("open"); });
    document.addEventListener("keydown", e => { if (e.key === "Escape") $("#lightbox").classList.remove("open"); });

    $("#gotoAiSettings").addEventListener("click", () => switchView("settings"));
    $("#sendChatBtn").addEventListener("click", sendChat);
    $("#wishInput").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); } });
    $("#runWorkflowBtn").addEventListener("click", () => startWorkflowRun());
    $("#quickRunBtn").addEventListener("click", () => { switchView("workbench"); startWorkflowRun(); });
    $("#refreshRunsBtn").addEventListener("click", refreshRuns);
    $("#quickWishChips").addEventListener("click", e => {
      const b = e.target.closest(".chip");
      if (b) { $("#wishInput").value = b.dataset.wish; }
    });

    $("#aiProvider").addEventListener("change", () => {
      const p = state.presets[$("#aiProvider").value];
      if (p) { $("#aiBaseUrl").value = p.base_url; $("#aiModel").value = p.model; }
      updateAiStatusLabel();
    });

    $("#saveAiBtn").addEventListener("click", async () => {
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

    $("#testAiBtn").addEventListener("click", async () => {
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

    $("#loadProjectBtn").addEventListener("click", () => loadProject($("#projectPathInput").value.trim()));
    $("#rescanBtn").addEventListener("click", () => state.activeProject && loadProject(state.activeProject));
    $("#edaRefreshBtn").addEventListener("click", async () => renderEdaDoctor(await api("/api/eda/doctor")));
    $("#edaCloseCliBtn").addEventListener("click", async () => {
      const r = await api("/api/eda/close-cli", { method: "POST", body: "{}" });
      toast(`已清理 ${(r.closed || []).length} 个 CLI 会话`);
      renderEdaDoctor(await api("/api/eda/doctor"));
    });

    try {
      const health = await api("/api/health");
      state.serverMode = true;
      state.presets = health.presets || {};
      $("#serverModeBadge").className = "badge green";
      $("#serverModeBadge").innerHTML = `<span class="led green"></span>Live · v${health.version}`;
      renderEdaDoctor(health.eda);

      // AI presets
      const sel = $("#aiProvider");
      sel.innerHTML = Object.entries(state.presets).map(([k, v]) => `<option value="${k}">${v.label}</option>`).join("");
      const sv = health.saved_ai || {};
      sel.value = sv.provider || "deepseek";
      $("#aiBaseUrl").value = sv.base_url || state.presets[sel.value]?.base_url || "";
      $("#aiModel").value = sv.model || state.presets[sel.value]?.model || "";
      updateAiStatusLabel(sv);

      // Known projects
      const known = health.known_projects || [];
      const psel = $("#quickProjectSelect");
      psel.innerHTML = known.map(p => `<option value="${p.path}">${p.label}</option>`).join("");
      psel.value = health.active_project;
      psel.addEventListener("change", () => loadProject(psel.value));
      $("#loadSampleBtn").addEventListener("click", () => known[0] && loadProject(known[0].path));

      await loadProject(health.active_project);
      await refreshRuns();
    } catch {
      // Graceful static fallback
      $("#serverModeBadge").className = "badge amber";
      $("#serverModeBadge").innerHTML = `<span class="led amber"></span>静态预览`;
      $("#offlineBanner").style.display = "block";
      $("#topProjectSub").textContent = "运行 ./start.sh 解锁全功能";
      draw3d();
    }

    const qView = new URLSearchParams(location.search).get("view");
    if (qView && $(`#view-${qView}`)) switchView(qView);
  }

  document.addEventListener("DOMContentLoaded", bootstrap);
})();
