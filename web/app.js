(() => {
  const D = window.PCB_COPILOT_DATA;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  let activeView = "overview";
  let activeStageIdx = 6; // Highlight S6 repair loop showcase initially
  let simTimer = null;
  let simStep = -1;
  let activeExpCat = "全部";
  let expQuery = "";
  let activeSkillIdx = 0;

  function toast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 2000);
  }

  function copyText(text, label = "已复制到剪贴板") {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast(label)).catch(() => fallbackCopy(text, label));
    } else {
      fallbackCopy(text, label);
    }
  }

  function fallbackCopy(text, label) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
    toast(label);
  }

  // Theme
  function initTheme() {
    const params = new URLSearchParams(window.location.search);
    const qTheme = params.get("theme");
    const saved = localStorage.getItem("pcb_copilot_theme");
    const theme = (qTheme === "light" || qTheme === "dark") ? qTheme : (saved || (window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
    document.documentElement.setAttribute("data-theme", theme);
    updateThemeIcon();
    $("#themeToggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("pcb_copilot_theme", next);
      updateThemeIcon();
    });
  }

  function updateThemeIcon() {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    $("#themeToggle").textContent = isDark ? "☀︎ 浅色" : "☾ 深色";
  }

  // Navigation
  function switchView(view) {
    activeView = view;
    $$(".seg-btn").forEach(b => b.classList.toggle("active", b.dataset.view === view));
    $$(".view").forEach(v => v.classList.toggle("active", v.id === `view-${view}`));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // KPIs
  function renderKpis() {
    $("#kpiGrid").innerHTML = D.kpis.map(k => `
      <div class="kpi">
        <div class="kpi-top">
          <span>${k.label}</span>
          <span class="led ${k.led}"></span>
        </div>
        <div class="kpi-val tnum">${k.value}</div>
        <div class="kpi-sub">${k.sub}</div>
      </div>
    `).join("");
  }

  // Wish Simulator
  function renderWishes() {
    const tabs = $("#wishTabs");
    tabs.innerHTML = D.wishes.map((w, i) => `
      <button class="wish-tab ${i === 0 ? "active" : ""}" data-idx="${i}">${w.label}</button>
    `).join("");
    const show = (idx) => {
      const w = D.wishes[idx];
      $$(".wish-tab", tabs).forEach((b, i) => b.classList.toggle("active", i === idx));
      $("#wishBody").innerHTML = `
        <div>
          <div class="wish-prompt-box">
            <span class="tag">许愿</span>
            <span>${w.prompt}</span>
          </div>
          <div style="font-size:0.78rem;color:var(--text-muted);margin-bottom:4px;">自动激活的工作流阶段</div>
          <div class="stage-chips">
            ${w.stages.map(s => `<span class="stage-chip mono">${s}</span>`).join("")}
          </div>
          <div class="delta-list">
            ${w.deltas.map(d => `<div class="delta-item"><strong>${d.k}</strong><span class="mono">${d.v}</span></div>`).join("")}
          </div>
          <div class="badge amber" style="margin-top:12px;border-radius:10px;padding:8px 11px;display:flex;line-height:1.45;">
            <span>⚠ ${w.caveat}</span>
          </div>
        </div>
        <div>
          <div class="wish-img" data-lightbox="${w.image}" data-cap="${w.caption}">
            <img src="${w.image}" alt="${w.label}" />
          </div>
          <div class="wish-cap">${w.caption}（点击放大查看原图）</div>
        </div>
      `;
      bindLightboxTriggers($("#wishBody"));
    };
    tabs.addEventListener("click", (e) => {
      const btn = e.target.closest(".wish-tab");
      if (btn) show(Number(btn.dataset.idx));
    });
    show(0);
  }

  // Gallery
  function renderGallery() {
    $("#galleryGrid").innerHTML = D.gallery.map(g => `
      <figure class="g-card" style="margin:0;" data-lightbox="${g.src}" data-cap="${g.title} — ${g.desc}">
        <img src="${g.src}" alt="${g.title}" loading="lazy" />
        <figcaption>
          <div class="t">${g.title}</div>
          <div class="d">${g.desc}</div>
        </figcaption>
      </figure>
    `).join("");
    bindLightboxTriggers($("#galleryGrid"));
  }

  // Lightbox
  function bindLightboxTriggers(root = document) {
    $$("[data-lightbox]", root).forEach(el => {
      el.addEventListener("click", () => {
        $("#lightboxImg").src = el.dataset.lightbox;
        $("#lightboxCap").textContent = el.dataset.cap || "";
        $("#lightbox").classList.add("open");
      });
    });
  }

  function initLightbox() {
    const lb = $("#lightbox");
    lb.addEventListener("click", (e) => {
      if (e.target === lb || e.target.id === "lightboxClose") lb.classList.remove("open");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") lb.classList.remove("open");
    });
  }

  // Workflow SVG DAG
  function renderWorkflowSvg() {
    const phaseColor = {
      Plan: "#5e5ce6",
      Guard: "#ff9f0a",
      Build: "#0a84ff",
      Verify: "#30d158",
      Deliver: "#0a84ff",
      Release: "#30d158"
    };
    const nodes = D.stages.map((s, i) => `
      <g class="wf-node" data-idx="${i}" transform="translate(${s.x}, ${s.y})">
        <rect x="-49" y="-36" width="98" height="72" rx="12" fill="var(--bg-card)" stroke="var(--line-strong)" stroke-width="1.4" />
        <circle cx="-35" cy="-20" r="3.6" fill="${phaseColor[s.phase]}" />
        <text x="-27" y="-17" font-size="8.6" font-weight="700" fill="var(--text-muted)" font-family="var(--font-mono)">${s.id}·${s.phase}</text>
        <text x="0" y="6" text-anchor="middle" font-size="11.8" font-weight="700" fill="var(--text)">${s.short}</text>
        <text x="0" y="24" text-anchor="middle" font-size="9.3" fill="var(--text-secondary)" class="wf-sub">${s.id === "S6" ? "DRC/CAM/丝印" : s.id === "S8" ? "HOLD 评审" : "门禁校验"}</text>
      </g>
    `).join("");

    const links = D.stages.slice(0, -1).map((s, i) => {
      const n = D.stages[i + 1];
      return `<line x1="${s.x + 49}" y1="${s.y}" x2="${n.x - 52}" y2="${n.y}" stroke="var(--line-strong)" stroke-width="1.8" marker-end="url(#arr)" />`;
    }).join("");

    $("#wfSvg").innerHTML = `
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#71717a" />
        </marker>
        <marker id="arrAmber" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#ff9f0a" />
        </marker>
        <marker id="arrRed" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#ff453a" />
        </marker>
      </defs>
      <text x="18" y="26" font-size="10.5" fill="var(--text-muted)" font-family="var(--font-mono)">PCB Copilot · pcb-wish-loop v1.0 · lceda-pro V4.1.140 · click any stage node to inspect</text>
      <!-- Repair Loop S6 -> S4/S5 -->
      <path d="M 738 84 C 738 42, 622 42, 622 81" fill="none" stroke="#ff9f0a" stroke-width="1.8" stroke-dasharray="5 4" marker-end="url(#arrAmber)" />
      <rect x="615" y="27" width="130" height="22" rx="6" fill="var(--bg-card)" stroke="rgba(255,159,10,0.45)" stroke-width="1.2" />
      <text x="680" y="42" text-anchor="middle" font-size="10" font-weight="600" fill="#ff9f0a">自动修复回环 (≤5轮)</text>
      <path d="M 738 156 C 738 192, 506 192, 506 159" fill="none" stroke="#ff9f0a" stroke-width="1.4" stroke-dasharray="4 4" marker-end="url(#arrAmber)" opacity="0.75" />
      <text x="622" y="200" text-anchor="middle" font-size="9.5" fill="var(--amber)">器件干涉/阻焊连窗 → 回退 S4 重摆</text>
      <!-- Safety Exits -->
      <line x1="158" y1="156" x2="158" y2="206" stroke="#ff453a" stroke-width="1.4" stroke-dasharray="3 3" marker-end="url(#arrRed)" />
      <rect x="96" y="209" width="124" height="24" rx="7" fill="var(--red-soft)" stroke="rgba(255,69,58,0.4)" />
      <text x="158" y="225" text-anchor="middle" font-size="10" font-weight="700" fill="#ff453a">ABORT · 零写入退出</text>

      <line x1="274" y1="156" x2="274" y2="206" stroke="#ff9f0a" stroke-width="1.4" stroke-dasharray="3 3" marker-end="url(#arrAmber)" />
      <rect x="214" y="209" width="120" height="24" rx="7" fill="var(--amber-soft)" stroke="rgba(255,159,10,0.4)" />
      <text x="274" y="225" text-anchor="middle" font-size="10" font-weight="700" fill="#ff9f0a">HOLD · 冲突停机报告</text>
      ${links}
      ${nodes}
    `;

    $$(".wf-node", $("#wfSvg")).forEach(g => {
      g.addEventListener("click", () => {
        stopSim();
        selectStage(Number(g.dataset.idx));
      });
    });
    selectStage(activeStageIdx);
  }

  function selectStage(idx, mode = "active") {
    activeStageIdx = idx;
    const s = D.stages[idx];
    $$(".wf-node", $("#wfSvg")).forEach((g, i) => {
      g.classList.remove("active", "done", "repair");
      if (i < idx) g.classList.add("done");
      if (i === idx) g.classList.add(mode);
    });
    const pct = Math.round(((idx + 1) / D.stages.length) * 100);
    $("#simStageText").textContent = `${s.id} / S8 (${pct}%)`;
    $("#simProgFill").style.width = `${pct}%`;

    $("#stageInspector").innerHTML = `
      <div class="badge-row" style="margin-bottom:8px;">
        <span class="badge blue mono">${s.id}</span>
        <span class="badge indigo">${s.phase}</span>
        ${s.id === "S6" ? `<span class="badge amber">支持修复回环</span>` : ""}
      </div>
      <h3 style="margin:0 0 6px;font-size:1.1rem;">${s.name}</h3>
      <div style="font-size:0.8rem;color:var(--text-muted);font-family:var(--font-mono);margin-bottom:10px;">工具：${s.tools}</div>
      <div class="kv-grid">
        <div class="kv-box"><div class="label">输入</div><div class="val">${s.inputs}</div></div>
        <div class="kv-box"><div class="label">输出</div><div class="val">${s.outputs}</div></div>
      </div>
      <div style="margin-top:12px;font-size:0.78rem;font-weight:700;color:var(--text);">必过门禁</div>
      <ul class="inspector-list">
        ${s.gates.map(g => `<li>${g}</li>`).join("")}
      </ul>
      <div style="margin-top:10px;padding:9px 11px;border-radius:9px;background:var(--bg-subtle);border:1px solid var(--line);font-size:0.8rem;color:var(--text-secondary);">
        <strong style="color:var(--text);">Lab2350 实战：</strong>${s.caseNote}
      </div>
      <div style="margin-top:8px;font-size:0.78rem;color:var(--amber);">异常/回退：${s.fail}</div>
    `;

    const term = $("#termBody");
    const logLines = s.logs.map(([cls, txt]) => `<div class="t-${cls}">${txt}</div>`).join("");
    term.innerHTML = `<div class="t-dim">[pcb-wish-loop] stage=${s.id} (${s.name}) · timestamp=2026-12-27</div>\n${logLines}`;
  }

  function stopSim() {
    if (simTimer) {
      clearInterval(simTimer);
      simTimer = null;
    }
    $("#simPlay").textContent = "▶ 播放闭环演示";
  }

  function runSim() {
    if (simTimer) {
      stopSim();
      return;
    }
    // Includes a realistic S6 -> S5 repair bounce demonstration!
    const seq = [
      { idx: 0, mode: "active" },
      { idx: 1, mode: "active" },
      { idx: 2, mode: "active" },
      { idx: 3, mode: "active" },
      { idx: 4, mode: "active" },
      { idx: 5, mode: "active" },
      { idx: 6, mode: "repair" },
      { idx: 5, mode: "repair" },
      { idx: 6, mode: "active" },
      { idx: 7, mode: "active" },
      { idx: 8, mode: "done" }
    ];
    simStep = 0;
    $("#simPlay").textContent = "⏸ 暂停演示";
    const tick = () => {
      const item = seq[simStep];
      selectStage(item.idx, item.mode);
      if (simStep === 6) {
        $("#termBody").innerHTML += `\n<div class="t-warn">↺ 触发修复回环：ESP_5V_EN 间距不足，回流 S5 左移拐点 0.18 mm…</div>`;
      } else if (simStep === 7) {
        $("#termBody").innerHTML = `<div class="t-dim">[repair-loop round=2] stage=S5 (局部微调拐点)</div>\n<div class="t-cmd">$ pcb-copilot nudge-track --net ESP_5V_EN --dx -0.18mm</div>\n<div class="t-ok">✓ rebuilt copper · re-exported Gerber_HOLD.zip</div>`;
      }
      simStep++;
      if (simStep >= seq.length) {
        stopSim();
        toast("Workflow 9 阶段闭环（含修复回环）演示完成");
      }
    };
    tick();
    simTimer = setInterval(tick, 1450);
  }

  // Progress / Timeline & Charts
  function renderTimeline() {
    const strip = $("#timelineStrip");
    strip.innerHTML = D.versions.map((v, i) => `
      <button class="tl-pill ${i === D.versions.length - 1 ? "active" : ""}" data-idx="${i}">
        <div class="ver mono">${v.version}</div>
        <div class="drc">DRC: <strong style="color:${v.drc === 0 ? "var(--green)" : "var(--amber)"}">${v.drc}</strong></div>
      </button>
    `).join("");
    const show = (i) => {
      const v = D.versions[i];
      $$(".tl-pill", strip).forEach((b, k) => b.classList.toggle("active", k === i));
      $("#timelineDetail").innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
          <strong style="font-size:1.05rem;">${v.version} · ${v.title}</strong>
          <span class="badge ${v.drc === 0 ? "green" : "amber"} mono">DRC ${v.drc} · ${v.date}</span>
        </div>
        <p style="margin:0;color:var(--text-secondary);font-size:0.88rem;">${v.detail}</p>
      `;
    };
    strip.addEventListener("click", (e) => {
      const b = e.target.closest(".tl-pill");
      if (b) show(Number(b.dataset.idx));
    });
    show(D.versions.length - 1);
  }

  function renderCharts() {
    // 1. DRC Trend SVG
    const W = 540, H = 220, padL = 42, padR = 24, padT = 22, padB = 34;
    const pts = D.versions.filter(v => ["V3","V4","V4.1","V4.2","V4.3","V4.3.4","V4.3.9"].includes(v.version));
    const maxY = 70;
    const xOf = (i) => padL + (i * (W - padL - padR)) / (pts.length - 1);
    const yOf = (val) => padT + (1 - val / maxY) * (H - padT - padB);
    const pathD = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(p.drc).toFixed(1)}`).join(" ");
    const areaD = `${pathD} L${xOf(pts.length - 1).toFixed(1)},${yOf(0).toFixed(1)} L${xOf(0).toFixed(1)},${yOf(0).toFixed(1)} Z`;

    $("#drcChart").innerHTML = `
      <svg viewBox="0 0 ${W} ${H}">
        <defs>
          <linearGradient id="drcGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#0a84ff" stop-opacity="0.32" />
            <stop offset="100%" stop-color="#30d158" stop-opacity="0.02" />
          </linearGradient>
        </defs>
        ${[0, 20, 40, 60].map(y => `
          <line x1="${padL}" y1="${yOf(y)}" x2="${W - padR}" y2="${yOf(y)}" stroke="var(--line)" stroke-dasharray="3 3" />
          <text x="${padL - 8}" y="${yOf(y) + 4}" text-anchor="end" font-size="10" fill="var(--text-muted)" font-family="var(--font-mono)">${y}</text>
        `).join("")}
        <path d="${areaD}" fill="url(#drcGrad)" />
        <path d="${pathD}" fill="none" stroke="#0a84ff" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round" />
        ${pts.map((p, i) => `
          <circle cx="${xOf(i)}" cy="${yOf(p.drc)}" r="4.5" fill="${p.drc === 0 ? "#30d158" : "#0a84ff"}" stroke="var(--bg-card)" stroke-width="2" />
          <text x="${xOf(i)}" y="${yOf(p.drc) - 10}" text-anchor="middle" font-size="10.5" font-weight="700" fill="${p.drc === 0 ? "var(--green)" : "var(--text)"}" font-family="var(--font-mono)">${p.drc}</text>
          <text x="${xOf(i)}" y="${H - 12}" text-anchor="middle" font-size="10.5" fill="var(--text-secondary)" font-family="var(--font-mono)">${p.version}</text>
        `).join("")}
      </svg>
    `;

    // 2. Length spread V3 vs V4
    const maxLen = 70;
    $("#lengthBars").innerHTML = D.lengthSpread.map(r => {
      const worse = r.v4 > r.v3;
      return `
        <div style="margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;font-size:0.79rem;margin-bottom:4px;">
            <strong>${r.group}</strong>
            <span class="mono" style="color:${worse ? "var(--amber)" : "var(--green)"}">${r.v3.toFixed(1)} → ${r.v4.toFixed(1)} mm ${worse ? "↑ 退步保留" : "↓"}</span>
          </div>
          <div class="bar-track" style="height:8px;margin-bottom:3px;">
            <div class="bar-fill" style="width:${(r.v3 / maxLen) * 100}%;background:var(--text-muted);opacity:0.45;"></div>
          </div>
          <div class="bar-track" style="height:8px;">
            <div class="bar-fill" style="width:${(r.v4 / maxLen) * 100}%;background:${worse ? "var(--amber)" : "var(--green)"};"></div>
          </div>
        </div>
      `;
    }).join("") + `<div style="font-size:0.72rem;color:var(--text-muted);">灰条 = V3，彩条 = V4（诚实披露退步项：ADC2 +2.986 mm、时钟 +0.274 mm）。</div>`;

    // 3. Layer copper gaps V4.3.9
    $("#layerGapBars").innerHTML = D.layerGaps.map(l => `
      <div class="bar-row">
        <span class="mono">${l.layer}</span>
        <div class="bar-track">
          <div class="bar-fill" style="width:${Math.min(100, (l.gap / 0.24) * 100)}%;background:${l.gap < 0.123 ? "var(--amber)" : "var(--green)"};"></div>
          <div title="0.120 mm 工艺警戒线" style="position:absolute;left:${(0.12 / 0.24) * 100}%;top:0;bottom:0;width:2px;background:var(--red);"></div>
        </div>
        <span class="mono" style="text-align:right;font-weight:700;">${l.gap.toFixed(4)}</span>
      </div>
    `).join("") + `<div style="font-size:0.72rem;color:var(--text-muted);margin-top:6px;">红线 = 0.120 mm 警戒阈值；GTL 余量小（0.120563 mm），需板厂 DFM 确认。</div>`;

    // 4. BOM plans
    $("#bomBars").innerHTML = D.bomPlans.map(b => `
      <div style="margin-bottom:13px;">
        <div style="display:flex;justify-content:space-between;font-size:0.81rem;margin-bottom:5px;">
          <strong>${b.name}</strong>
          <span class="mono" style="font-weight:700;color:var(--blue);">¥${b.cost.toFixed(2)}</span>
        </div>
        <div class="bar-track" style="height:12px;">
          <div class="bar-fill" style="width:${(b.cost / 400) * 100}%;background:linear-gradient(90deg,#0a84ff,#5e5ce6);"></div>
        </div>
        <div style="font-size:0.72rem;color:var(--text-muted);margin-top:3px;">${b.note}</div>
      </div>
    `).join("");

    // Matrix
    $("#matPassed").innerHTML = D.matrix.passed.map(x => `<li>${x}</li>`).join("");
    $("#matEst").innerHTML = D.matrix.estimated.map(x => `<li>${x}</li>`).join("");
    $("#matHold").innerHTML = D.matrix.hold.map(x => `<li>${x}</li>`).join("");
  }

  // Experience Library
  function renderExperiences() {
    const cats = ["全部", ...new Set(D.experiences.map(e => e.cat))];
    const chips = $("#expChips");
    chips.innerHTML = cats.map(c => `<button class="chip ${c === activeExpCat ? "active" : ""}" data-cat="${c}">${c}</button>`).join("");
    const draw = () => {
      const q = expQuery.trim().toLowerCase();
      const list = D.experiences.filter(e => {
        const okCat = activeExpCat === "全部" || e.cat === activeExpCat;
        const okQ = !q || `${e.title} ${e.problem} ${e.fix} ${e.cat} ${e.code}`.toLowerCase().includes(q);
        return okCat && okQ;
      });
      $("#expCount").textContent = `${list.length} / ${D.experiences.length} 条实战经验`;
      $("#expGrid").innerHTML = list.map((e, i) => `
        <article class="exp-card">
          <div class="exp-head">
            <div>
              <div class="badge-row" style="margin-bottom:6px;">
                <span class="badge blue">${e.cat}</span>
                <span class="badge ${e.sev === "高危" ? "red" : e.sev === "关键" ? "green" : "amber"}">${e.sev}</span>
              </div>
              <h3>${e.title}</h3>
            </div>
            <button class="btn sm" data-copy-exp="${i}">复制</button>
          </div>
          <p><strong style="color:var(--text);">现象：</strong>${e.problem}</p>
          <p><strong style="color:var(--text);">对策：</strong>${e.fix}</p>
          <div class="code-snip">${e.code}</div>
        </article>
      `).join("");
      $$("[data-copy-exp]", $("#expGrid")).forEach(btn => {
        btn.addEventListener("click", () => {
          const item = list[Number(btn.dataset.copyExp)];
          copyText(`${item.title}\n现象：${item.problem}\n对策：${item.fix}\n\n${item.code}`, "已复制该条经验与片段");
        });
      });
    };
    chips.addEventListener("click", (e) => {
      const b = e.target.closest(".chip");
      if (!b) return;
      activeExpCat = b.dataset.cat;
      $$(".chip", chips).forEach(c => c.classList.toggle("active", c.dataset.cat === activeExpCat));
      draw();
    });
    $("#expSearch").addEventListener("input", (e) => {
      expQuery = e.target.value;
      draw();
    });
    draw();
  }

  // Skill Browser
  function renderSkillBrowser() {
    const list = $("#skillFileList");
    list.innerHTML = D.skillFiles.map((f, i) => `
      <button class="file-btn ${i === activeSkillIdx ? "active" : ""}" data-idx="${i}">${f.path.split("/").slice(-2).join("/")}</button>
    `).join("");
    const show = (i) => {
      activeSkillIdx = i;
      const f = D.skillFiles[i];
      $$(".file-btn", list).forEach((b, k) => b.classList.toggle("active", k === i));
      $("#skillFilePath").textContent = f.path;
      $("#skillFileView").textContent = f.content;
    };
    list.addEventListener("click", (e) => {
      const b = e.target.closest(".file-btn");
      if (b) show(Number(b.dataset.idx));
    });
    $("#copySkillBtn").addEventListener("click", () => copyText(D.skillFiles[activeSkillIdx].content, "已复制当前文件内容"));
    $("#copyInstallCodex").addEventListener("click", () => copyText("cp -R skills/pcb-copilot-lceda ~/.agents/skills/", "已复制安装命令"));
    show(0);
  }

  // Submission
  function getSubmissionText() {
    return D.submissionSections.map(s => `${s.title}：\n${s.body}`).join("\n\n");
  }

  function renderSubmission() {
    const full = getSubmissionText();
    const len = full.length;
    $("#subCount").textContent = `${len} / 2000`;
    $("#subFill").style.width = `${Math.min(100, (len / 2000) * 100)}%`;
    $("#subBody").innerHTML = D.submissionSections.map(s => `
      <div class="sub-block">
        <h3>${s.title}</h3>
        <p>${s.body}</p>
      </div>
    `).join("");
    $("#copySubBtn").addEventListener("click", () => copyText(full, `已复制申报书正文（${len} 字）`));
    $("#heroCopySub").addEventListener("click", () => copyText(full, `已复制申报书正文（${len} 字）`));
  }

  // Init
  function init() {
    initTheme();
    initLightbox();
    $$(".seg-btn").forEach(b => b.addEventListener("click", () => switchView(b.dataset.view)));
    $("#heroPlayWf").addEventListener("click", () => {
      switchView("workflow");
      setTimeout(runSim, 260);
    });
    $("#simPlay").addEventListener("click", runSim);
    $("#simStep").addEventListener("click", () => {
      stopSim();
      selectStage((activeStageIdx + 1) % D.stages.length);
    });
    $("#simReset").addEventListener("click", () => {
      stopSim();
      selectStage(0);
    });

    renderKpis();
    renderWishes();
    renderGallery();
    renderWorkflowSvg();
    renderTimeline();
    renderCharts();
    renderExperiences();
    renderSkillBrowser();
    renderSubmission();

    const params = new URLSearchParams(window.location.search);
    const qView = params.get("view");
    if (qView && $(`#view-${qView}`)) {
      switchView(qView);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
