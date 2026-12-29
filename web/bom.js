// Local pricing worksheet. Never overwrite the original supplier or engineering BOM.
(() => {
  const el = id => document.getElementById("bom" + id);
  const source = el("Source"), plan = el("Plan"), count = el("Count"), board = el("Board");
  const search = el("Query"), missing = el("Missing"), rows = el("Rows");
  const csv = el("Csv"), json = el("Json");
  const money = cents => cents == null ? "待询价" : "¥" + (cents / 100).toFixed(2);
  const colors = ["var(--blue)", "var(--green)", "var(--copper)", "var(--indigo)"];
  let sources = [], items = [], edits = new Map(), project = "", report;
  const current = () => sources[source.selectedIndex];
  const isLab = () => current()?.kind === "lab2350";
  const key = item => [source.selectedIndex, plan.selectedIndex, item.id].join("/");
  const price = item => edits.has(key(item)) ? edits.get(key(item)) : item.prices[plan.selectedIndex];
  const parsePrice = value => {
    const s = String(value ?? "").trim().replace(/^[¥￥]/, "");
    return /^\d+(\.\d{1,4})?$/.test(s) && +s <= 10000000 ? +s : null;
  };

  function normalize(r, id) {
    if (isLab()) {
      const [board, refs, part, footprint, maker, code, qty] = r;
      return {id, board, refs, part, footprint, maker, code, qty, note: r[16],
        prices: [10,12,14].map(i => r[i] == null ? null : r[i] / 100)};
    }
    const qty = Number(r.Quantity ?? r.Qty ?? r["数量"]);
    return {id, qty, board: r.Board || r["板卡"] || "本板", refs: r.Designator || r["位号"],
      part: r["值"] || r["型号"] || r.Value || r.Comment || r["物料"] || r["Manufacturer Part"], footprint: r.Footprint || r["封装"],
      maker: r["厂牌"] || r.Manufacturer, code: r["Supplier Part"] || r["LCSC_候选"] || r["料号"],
      note: r.Note || r["备注"], prices: [parsePrice(r["估计单价元"] ?? r.UnitPrice_CNY ?? r["单价"])]};
  }

  function loadSource() {
    const src = current();
    items = (src?.rows || []).map(normalize);
    plan.hidden = !isLab();
    plan.selectedIndex = 0;
    search.value = "";
    missing.checked = false;
    board.replaceChildren(new Option("全部板卡", ""));
    for (const b of new Set(items.map(i => i.board))) board.add(new Option(b, b));
    board.hidden = board.options.length < 3;
    const invalid = items.some(i => !Number.isSafeInteger(i.qty) || i.qty <= 0);
    const error = src?.error || (!items.length ? "未找到有效 BOM，请在设置中加载包含 BOM.csv 的工程。" :
      invalid ? "数量缺失或无效，请检查 Quantity、Qty 或数量列。" : "");
    el("Body").hidden = !!error;
    csv.disabled = json.disabled = !!error;
    el("Message").textContent = error || (src.dnp?.length ? "HOLD · "+src.dnp.join(" / ")+" 空装。 " : "") + (isLab() ?
      "工程报价快照 · A/B 含替代料估价，须复核。按单套用量摊算，未计起订、运费和贴装。" :
      "按 CSV 估价，空白表示缺价。生成的候选物料禁止直接采购。") + " 核算和导出仅含筛选结果。改价仅在本次加载有效。";
    if (!error) render();
  }

  function calculate() {
    const sets = count.valueAsNumber;
    const q = search.value.trim().toLowerCase();
    let pieces = 0, unpriced = 0, unit = 0, total = 0;
    const groups = new Map(), lines = [];
    for (const i of items) {
      const value = price(i);
      if ((board.value && board.value !== i.board) || (missing.checked && value != null)) continue;
      if (q && ![i.refs,i.part,i.code,i.footprint,i.maker].join(" ").toLowerCase().includes(q)) continue;
      // Integer 1/10000 CNY for multiplication. Round each line once, to fen.
      const scaled = value == null ? null : Math.round(value * 10000);
      const qty = i.qty * sets;
      if (!Number.isSafeInteger(qty) || !Number.isSafeInteger(scaled * qty)) return null;
      const cents = scaled == null ? null : Math.round(scaled * qty / 100);
      pieces += qty;
      if (cents == null) unpriced += qty;
      else {
        unit += Math.round(scaled * i.qty / 100);
        total += cents;
      }
      groups.set(i.board, (groups.get(i.board) || 0) + (cents || 0));
      lines.push({id:i.id, board:i.board, refs:i.refs, part:i.part, footprint:i.footprint,
        maker:i.maker, code:i.code, qty_per_set:i.qty, qty, price_cny:value, subtotal_fen:cents,
        edited:edits.has(key(i)), note:i.note, original:current().rows[i.id]});
    }
    if (![pieces,total,unit].every(Number.isSafeInteger)) return null;
    return {project,hold:"HOLD",dnp:current().dnp || [], source:current().rel, plan:isLab() ? plan.selectedOptions[0].text : "CSV",
      sets, pieces, unpriced, quoted_per_set_fen:unit, quoted_batch_fen:total,
      board_totals_fen:Object.fromEntries(groups), lines};
  }

  function render() {
    report = count.validity.valid ? calculate() : null;
    csv.disabled = json.disabled = !report?.lines.length;
    const stats = el("Stats"), bar = el("Bar"), legend = el("Legend");
    for (const node of [stats, bar, legend, rows]) node.replaceChildren();
    if (!report) {
      stats.textContent = "请输入 1 至 100000 的整数套数，并检查数量与单价范围。";
      return;
    }
    const {quoted_per_set_fen:unit, quoted_batch_fen:total, lines, pieces, unpriced} = report;
    for (const [label, amount] of [["估价 · 单套",money(unit)],["估价 · 批量",money(total)],
      ["物料行 / 总件数",lines.length + " / " + pieces],["待询价 · 件",unpriced]]) {
      const box = document.createElement("div"), strong = document.createElement("strong");
      strong.textContent = amount;
      box.append(label, strong);
      stats.append(box);
    }
    Object.entries(report.board_totals_fen).forEach(([name, cents], index) => {
      const swatch = document.createElement("span"), tag = document.createElement("span");
      const color = colors[index % colors.length];
      swatch.style.background = tag.style.borderColor = color;
      swatch.style.width = (total ? cents * 100 / total : 0) + "%";
      tag.textContent = name + "  " + money(cents);
      bar.append(swatch);
      legend.append(tag);
    });
    for (const line of lines) {
      const tr = rows.insertRow();
      const cell = value => {
        const td = tr.insertCell();
        td.textContent = value || "—";
        return td;
      };
      cell(line.board);
      cell(line.refs);
      const detail = cell(line.part), sub = document.createElement("small");
      sub.textContent = line.footprint || "";
      detail.append(sub);
      detail.title = line.note || "";
      cell(line.code);
      cell(line.qty_per_set);
      cell(line.qty);
      const input = document.createElement("input");
      input.type = "number";
      input.min = "0";
      input.step = "0.0001";
      input.placeholder = "待询价";
      input.value = line.price_cny ?? "";
      input.setAttribute("aria-label", line.board + " " + line.refs + " 单价");
      input.onchange = () => {
        const val = parsePrice(input.value);
        if (input.validity.badInput || (input.value && val == null)) {
          input.value = line.price_cny ?? "";
          window.alert("请输入非负单价，最多四位小数，上限 1000 万元。");
          return;
        }
        edits.set(key(line), val);
        render();
      };
      tr.insertCell().append(input);
      cell(money(line.subtotal_fen));
    }
    if (!lines.length) legend.textContent = "没有匹配的物料。";
  }

  function quote(value) {
    let s = String(value ?? "");
    if (/^\s*[=+@-]/.test(s)) s = "'" + s;
    return '"' + s.replaceAll('"','""') + '"';
  }
  function download(format) {
    if (!report?.lines.length) return;
    const r = report;
    let body = JSON.stringify(r,null,2);
    if (format === "csv") {
      const data = [["Board","Designator","Value","Footprint","Manufacturer","Supplier Part","Qty","Sets",
        "BatchQty","UnitPrice_CNY","BatchSubtotal_CNY","Status","Plan","Note","DNP","Release"], ...r.lines.map(i =>
        [i.board,i.refs,i.part,i.footprint,i.maker,i.code,i.qty_per_set,r.sets,i.qty,i.price_cny,
          i.subtotal_fen == null ? "" : (i.subtotal_fen / 100).toFixed(2),
          i.price_cny == null ? "待询价" : i.edited ? "手动单价" : "估价",r.plan,i.note,r.dnp.join(","),"HOLD"])];
      body = "\ufeff" + data.map(row => row.map(quote).join(",")).join("\r\n");
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], {type:format === "csv" ? "text/csv;charset=utf-8" : "application/json"}));
    a.download = project + "-BOM-" + r.sets + "sets." + format;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 3000);
    window.dispatchEvent(new CustomEvent("bom-export", {detail: "已生成 " + format.toUpperCase() + " · " + r.lines.length + " 行"}));
  }
  csv.onclick = () => download("csv");
  json.onclick = () => download("json");
  source.onchange = loadSource;
  plan.onchange = board.onchange = missing.onchange = count.oninput = search.oninput = render;
  el("Reset").onclick = () => {
    for (const i of items) edits.delete(key(i));
    render();
  };
  window.loadBom = scan => {
    project = scan.name;
    edits.clear();
    sources = scan.bom_sources || (scan.bom ? [scan.bom] : []);
    count.value = 1;
    source.replaceChildren(...sources.map((s,i) => new Option(s.rel || s.name, i)));
    source.selectedIndex = Math.max(0, sources.findIndex(s => s.rows.length));
    loadSource();
  };
})();
