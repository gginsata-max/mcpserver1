const state = {
  projects: [],
  currentProject: null,
  graph: { nodes: [], edges: [] },
  zoom: 1,
  clientConfigs: null,
  activeCfgKey: "claude_desktop_http",
  lastExportMd: "",
};

const EDGE_COLORS = {
  http: "#38bdf8",
  event: "#a855f7",
  frontend_api: "#22c55e",
  fk: "#f59e0b",
  import: "#71717a",
};

function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(msg, type = "ok") {
  const root = document.getElementById("toast-root");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  root.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, {
    ...opts,
    headers: { "X-Requested-With": "AntigravityDashboard", ...(opts.headers || {}) },
  });
  return res.json();
}

function renderProjects(list) {
  const nav = document.getElementById("project-nav");
  document.getElementById("project-count").textContent = list.length;
  nav.textContent = "";
  const groups = {};
  list.forEach((p) => {
    (groups[p.category || "Workspace"] ||= []).push(p);
  });
  Object.entries(groups).forEach(([cat, items]) => {
    const hdr = document.createElement("div");
    hdr.className = "cat-header";
    hdr.textContent = `${cat} (${items.length})`;
    nav.appendChild(hdr);
    items.forEach((p) => {
      const item = document.createElement("div");
      item.className = "nav-item" + (state.currentProject === p.path ? " active" : "");
      const title = document.createElement("span");
      title.textContent = p.name;
      const badge = document.createElement("span");
      badge.className = "tag " + (p.has_v3_db ? "tag-v3" : p.has_legacy_mb ? "tag-legacy" : "");
      badge.textContent = p.has_v3_db ? "V3" : p.has_legacy_mb ? "Legacy" : "Yeni";
      item.append(title, badge);
      item.addEventListener("click", () => selectProject(p.path));
      nav.appendChild(item);
    });
  });
}

async function loadTelemetry() {
  try {
    const t = await apiJson("/api/system/telemetry");
    document.getElementById("chip-model").textContent = `⚡ ${t.model || "Agent"}`;
    document.getElementById("chip-ctx").textContent = `📊 ${t.total_tokens || 0} (%${t.context_pct || 0})`;
    const ip = t.network_ips?.primary_lan || t.network_ips?.localhost || "127.0.0.1";
    document.getElementById("chip-ip").textContent = `🌐 ${ip}:8321`;
  } catch (e) {
    console.error(e);
  }
}

async function selectProject(path) {
  state.currentProject = path;
  renderProjects(state.projects);
  const status = await apiJson(`/api/status?project=${encodeURIComponent(path)}`);
  document.getElementById("hero-name").textContent = status.name || path;
  document.getElementById("hero-path").textContent = status.path || path;
  const fmtEl = document.getElementById("hero-format");
  fmtEl.textContent = status.initialized ? "V3 SQLite" : "İndekslenmedi";
  fmtEl.className = "tag " + (status.initialized ? "tag-v3" : "");
  document.getElementById("s-stage").textContent = status.stage || "-";
  document.getElementById("s-last").textContent = status.last_done || "-";
  document.getElementById("s-next").textContent = status.next_step || "-";
  const c = status.counts || {};
  document.getElementById("s-counts").textContent =
    `${c.files || 0} Dosya · ${c.api_endpoints || 0} Rota · ${c.api_clients || 0} İstemci · ${c.events || 0} Olay · ${c.test_links || 0} Test`;

  await Promise.all([
    loadGraph(),
    loadComponents(),
    loadRoutesAndClients(),
    loadEventsAndFlags(),
    loadModels(),
    loadMemory(),
    loadTasks(),
    loadCoord(),
    loadFiles(),
  ]);
}

async function loadGraph() {
  if (!state.currentProject) return;
  state.graph = await apiJson(`/api/graph?project=${encodeURIComponent(state.currentProject)}`);
  drawGraph();
}

function drawGraph() {
  const vp = document.getElementById("graph-viewport");
  vp.textContent = "";
  vp.setAttribute("transform", `translate(${480 * (1 - state.zoom)},${260 * (1 - state.zoom)}) scale(${state.zoom})`);
  const { nodes, edges } = state.graph;
  if (!nodes || !nodes.length) return;

  const active = new Set(Array.from(document.querySelectorAll("#graph-filters input:checked")).map((el) => el.value));
  const cx = 480, cy = 260, rx = 385, ry = 205;
  const pos = {};
  nodes.forEach((n, idx) => {
    const angle = (2 * Math.PI * idx) / nodes.length - Math.PI / 2;
    pos[n.id] = { x: cx + rx * Math.cos(angle), y: cy + ry * Math.sin(angle) };
  });

  edges.forEach((e) => {
    if (!active.has(e.type) || !pos[e.source] || !pos[e.target]) return;
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", pos[e.source].x);
    line.setAttribute("y1", pos[e.source].y);
    line.setAttribute("x2", pos[e.target].x);
    line.setAttribute("y2", pos[e.target].y);
    line.setAttribute("stroke", EDGE_COLORS[e.type] || "#52525b");
    line.setAttribute("stroke-width", "1.5");
    line.setAttribute("stroke-opacity", "0.7");
    line.setAttribute("marker-end", "url(#arrow)");
    vp.appendChild(line);
  });

  nodes.forEach((n) => {
    const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
    g.style.cursor = "pointer";
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    rect.setAttribute("x", pos[n.id].x - 62);
    rect.setAttribute("y", pos[n.id].y - 16);
    rect.setAttribute("width", "124");
    rect.setAttribute("height", "32");
    rect.setAttribute("rx", "6");
    rect.setAttribute("fill", "#18181b");
    rect.setAttribute("stroke", "#3f3f46");
    const txt = document.createElementNS("http://www.w3.org/2000/svg", "text");
    txt.setAttribute("x", pos[n.id].x);
    txt.setAttribute("y", pos[n.id].y + 4);
    txt.setAttribute("text-anchor", "middle");
    txt.setAttribute("fill", "#f4f4f5");
    txt.setAttribute("font-size", "11");
    txt.textContent = n.name.slice(0, 17);
    g.append(rect, txt);
    g.addEventListener("click", () => {
      const outs = edges.filter((e) => e.source === n.id).map((e) => `${e.type}→${e.target}`);
      const ins = edges.filter((e) => e.target === n.id).map((e) => `${e.source}→${e.type}`);
      const strip = document.getElementById("graph-node-detail");
      strip.innerHTML =
        `<span><strong>${escapeHtml(n.name)}</strong> (${n.file_count} dosya, ${n.endpoint_count} rota, ${n.model_count} model) · Giden: ${escapeHtml(outs.slice(0, 5).join(", ") || "yok")} · Gelen: ${escapeHtml(ins.slice(0, 5).join(", ") || "yok")}</span>` +
        `<button class="btn-xs" id="btn-node-impact">🎯 Etki Analizinde Aç</button>`;
      document.getElementById("btn-node-impact").addEventListener("click", () => {
        document.getElementById("impact-input").value = n.id.replace(/^svc_|^pkg_/, "");
        document.querySelector('[data-tab="tab-impact"]').click();
        runImpact();
      });
    });
    vp.appendChild(g);
  });
}

async function runImpact() {
  const t = document.getElementById("impact-input").value.trim();
  if (!state.currentProject || !t) return;
  const d = await apiJson(`/api/impact?project=${encodeURIComponent(state.currentProject)}&target=${encodeURIComponent(t)}`);
  renderImpactVisual(d);
}

async function runBrief(overrideFile = "") {
  const t = overrideFile || document.getElementById("impact-input").value.trim();
  if (!state.currentProject || !t) return;
  document.getElementById("impact-input").value = t;
  const d = await apiJson(`/api/brief?project=${encodeURIComponent(state.currentProject)}&file=${encodeURIComponent(t)}`);
  renderBriefVisual(d);
}

function renderImpactVisual(d) {
  const box = document.getElementById("impact-visual");
  document.getElementById("impact-output").textContent = JSON.stringify(d, null, 2);
  document.getElementById("impact-raw-wrap").classList.remove("hidden");
  if (!d.found) {
    box.innerHTML = `<div class="card">Eşleşme bulunamadı: ${escapeHtml(d.target || "")}</div>`;
    return;
  }
  const pytestBar = d.pytest_command
    ? `<div class="pytest-bar"><span>🧪 Hedef Test Komutu: <code>${escapeHtml(d.pytest_command)}</code></span><button class="btn-xs" id="btn-copy-pytest">📋 Kopyala</button></div>`
    : "";
  box.innerHTML =
    pytestBar +
    `<div class="card-grid">
      <div class="card"><strong>Etkilenen Bileşenler (${(d.affected_components || []).length})</strong><div>${(d.affected_components || []).map((c) => `<span class="tag">${escapeHtml(c)}</span>`).join(" ") || "-"}</div></div>
      <div class="card"><strong>Etkilenen Dosyalar (${(d.affected_files || []).length})</strong><div>${(d.affected_files || []).slice(0, 15).map((f) => `<span class="tag" style="cursor:pointer" data-brief-file="${escapeHtml(f)}">${escapeHtml(f)}</span>`).join(" ") || "-"}</div></div>
      <div class="card"><strong>API Uçları (${(d.endpoints || []).length})</strong><div>${(d.endpoints || []).slice(0, 10).map((e) => `<div class="tag">${escapeHtml(e.http_method)} ${escapeHtml(e.route_path)}</div>`).join(" ") || "-"}</div></div>
      <div class="card"><strong>Ön Yüz / İstemciler (${(d.clients || []).length})</strong><div>${(d.clients || []).slice(0, 10).map((c) => `<div class="tag">${escapeHtml(c.client_kind)}: ${escapeHtml(c.file_path)}</div>`).join(" ") || "-"}</div></div>
      <div class="card"><strong>EventBus (${(d.events || []).length})</strong><div>${(d.events || []).slice(0, 10).map((e) => `<div class="tag">${escapeHtml(e.direction)}: ${escapeHtml(e.topic_name)}</div>`).join(" ") || "-"}</div></div>
      <div class="card"><strong>Bağlı Testler (${(d.tests || []).length})</strong><div>${(d.tests || []).slice(0, 10).map((t) => `<div class="tag">${escapeHtml(t.test_file)}</div>`).join(" ") || "-"}</div></div>
    </div>`;
  document.getElementById("btn-copy-pytest")?.addEventListener("click", () => {
    navigator.clipboard.writeText(d.pytest_command);
    toast("Test komutu panoya kopyalandı");
  });
  box.querySelectorAll("[data-brief-file]").forEach((el) =>
    el.addEventListener("click", () => runBrief(el.dataset.briefFile))
  );
}

function renderBriefVisual(d) {
  const box = document.getElementById("impact-visual");
  document.getElementById("impact-output").textContent = JSON.stringify(d, null, 2);
  document.getElementById("impact-raw-wrap").classList.remove("hidden");
  if (!d.found) {
    box.innerHTML = `<div class="card">${escapeHtml(d.error || "Dosya bulunamadı.")}</div>`;
    return;
  }
  box.innerHTML = `<div class="card-grid">
    <div class="card"><strong>📄 ${escapeHtml(d.file.path)}</strong><div>Bileşen: <span class="tag">${escapeHtml(d.file.component_key)}</span> · ${d.file.line_count} satır</div></div>
    <div class="card"><strong>Semboller (${(d.symbols || []).length})</strong><div>${(d.symbols || []).slice(0, 12).map((s) => `<span class="tag">${escapeHtml(s.name)}</span>`).join(" ") || "-"}</div></div>
    <div class="card"><strong>Rotalar (${(d.endpoints || []).length}) & Çağıranlar (${(d.incoming_route_callers || []).length})</strong><div>${(d.endpoints || []).slice(0, 8).map((e) => `<div class="tag">${escapeHtml(e.http_method)} ${escapeHtml(e.route_path)}</div>`).join(" ") || "-"}</div></div>
    <div class="card"><strong>Kararlar (${(d.decisions || []).length}) & Hatalar (${(d.errors || []).length})</strong><div>${(d.decisions || []).map((x) => `<div class="tag">🧠 ${escapeHtml(x.title)}</div>`).join(" ")}${(d.errors || []).map((x) => `<div class="tag">🐞 ${escapeHtml(x.title)}</div>`).join(" ") || "-"}</div></div>
  </div>`;
}

async function loadComponents() {
  const data = await apiJson(`/api/code/map?scope=components&project=${encodeURIComponent(state.currentProject)}`);
  document.getElementById("components-grid").innerHTML = (data.items || [])
    .map(
      (c) => `<div class="card">
        <div style="display:flex;justify-content:space-between;"><strong>${escapeHtml(c.name)}</strong><span class="tag">${escapeHtml(c.category)}</span></div>
        <div style="font-size:12px;color:var(--muted);">${escapeHtml(c.description)}</div>
        <div style="font-size:11px;">${c.files.length} dosya · ${c.endpoints.length} rota · ${c.models.length} model</div>
      </div>`
    )
    .join("");
}

async function loadRoutesAndClients() {
  const [routes, clients] = await Promise.all([
    apiJson(`/api/code/map?scope=routes&project=${encodeURIComponent(state.currentProject)}`),
    apiJson(`/api/code/map?scope=clients&project=${encodeURIComponent(state.currentProject)}`),
  ]);
  document.getElementById("routes-container").innerHTML =
    `<h4>Backend Rotaları (${(routes.items || []).length})</h4><table><thead><tr><th>Metot</th><th>Rota</th><th>Dosya</th></tr></thead><tbody>` +
    (routes.items || []).slice(0, 120).map((r) => `<tr><td><span class="tag">${escapeHtml(r.http_method)}</span></td><td>${escapeHtml(r.route_path)}</td><td>${escapeHtml(r.file_path)}#${r.lineno}</td></tr>`).join("") +
    `</tbody></table><h4 style="margin-top:14px;">İstemci / Fetch / Servis Çağrıları (${(clients.items || []).length})</h4><table><thead><tr><th>Tip</th><th>Hedef</th><th>Dosya</th></tr></thead><tbody>` +
    (clients.items || []).slice(0, 120).map((c) => `<tr><td><span class="tag">${escapeHtml(c.client_kind)}</span></td><td>${escapeHtml(c.raw_target)}</td><td>${escapeHtml(c.file_path)}#${c.lineno}</td></tr>`).join("") +
    `</tbody></table>`;
}

async function loadEventsAndFlags() {
  const [events, flags] = await Promise.all([
    apiJson(`/api/code/map?scope=events&project=${encodeURIComponent(state.currentProject)}`),
    apiJson(`/api/code/map?scope=flags&project=${encodeURIComponent(state.currentProject)}`),
  ]);
  document.getElementById("events-container").innerHTML =
    `<h4>EventBus (${(events.items || []).length})</h4><table><thead><tr><th>Yön</th><th>Topic</th><th>Dosya</th></tr></thead><tbody>` +
    (events.items || []).slice(0, 100).map((e) => `<tr><td><span class="tag">${escapeHtml(e.direction)}</span></td><td>${escapeHtml(e.topic_name)}</td><td>${escapeHtml(e.file_path)}#${e.lineno}</td></tr>`).join("") +
    `</tbody></table><h4 style="margin-top:14px;">Config & Özellik Bayrakları (${(flags.items || []).length})</h4><table><thead><tr><th>Tür</th><th>Anahtar</th><th>Değer</th><th>Dosya</th></tr></thead><tbody>` +
    (flags.items || []).slice(0, 100).map((f) => `<tr><td><span class="tag">${escapeHtml(f.kind)}</span></td><td>${escapeHtml(f.key_name)}</td><td>${escapeHtml(f.default_value)}</td><td>${escapeHtml(f.file_path)}#${f.lineno}</td></tr>`).join("") +
    `</tbody></table>`;
}

async function loadModels() {
  const data = await apiJson(`/api/code/map?scope=models&project=${encodeURIComponent(state.currentProject)}`);
  document.getElementById("models-container").innerHTML = (data.items || [])
    .map(
      (m) => `<div class="card" style="margin-bottom:8px;">
        <strong>${escapeHtml(m.class_name)}</strong> <span class="tag">${escapeHtml(m.table_name)}</span>
        <div style="font-size:11px;color:var(--muted);">${escapeHtml(m.file_path)}#${m.lineno} · FK: ${escapeHtml((m.foreign_keys || []).map((f) => `${f.column}->${f.references}`).join(", ") || "yok")}</div>
      </div>`
    )
    .join("");
}

async function loadMemory() {
  const m = await apiJson(`/api/memory?project=${encodeURIComponent(state.currentProject)}`);
  document.getElementById("memory-container").innerHTML =
    `<h4>Yol Haritası (${(m.roadmap || []).length})</h4>` +
    (m.roadmap || []).map((r) => `<div class="card" style="margin-bottom:6px;"><strong>${escapeHtml(r.group_name)}</strong> <span class="tag">${escapeHtml(r.status)}</span></div>`).join("") +
    `<h4 style="margin-top:12px;">Mimari Kararlar (${(m.decisions || []).length})</h4>` +
    (m.decisions || []).map((d) => `<div class="card" style="margin-bottom:6px;"><strong>${escapeHtml(d.title)}</strong><div>${escapeHtml(d.decision)}</div></div>`).join("") +
    `<h4 style="margin-top:12px;">Çözülen Hatalar (${(m.errors || []).length})</h4>` +
    (m.errors || []).map((e) => `<div class="card" style="margin-bottom:6px;"><strong>${escapeHtml(e.title)}</strong><div>${escapeHtml(e.symptom)}</div></div>`).join("") +
    `<h4 style="margin-top:12px;">Özellik Bayrakları (${(m.flags || []).length})</h4>` +
    (m.flags || []).map((f) => `<div class="card" style="margin-bottom:6px;"><strong>${escapeHtml(f.name)}</strong> <span class="tag">${escapeHtml(f.status)}</span></div>`).join("");
}

async function loadTasks() {
  const st = document.getElementById("task-filter-status").value;
  const [tasks, sum] = await Promise.all([
    apiJson(`/api/tasks?project=${encodeURIComponent(state.currentProject)}&status=${encodeURIComponent(st)}`),
    apiJson(`/api/tasks/summary?project=${encodeURIComponent(state.currentProject)}`),
  ]);
  document.getElementById("task-summary-row").innerHTML =
    [["Toplam", sum.total], ["Onay Bekleyen", sum.proposed], ["Onaylanan", sum.approved], ["Sürdürülen", sum.in_progress], ["Tamamlanan", sum.done], ["Engellenen", sum.blocked]]
      .map(([lbl, val]) => `<div class="card"><span class="stat-head">${lbl}</span><strong style="font-size:18px;">${val || 0}</strong></div>`)
      .join("");

  document.getElementById("tasks-container").innerHTML =
    `<table><thead><tr><th></th><th>ID</th><th>Başlık</th><th>Durum</th><th>İşlem</th></tr></thead><tbody>` +
    (tasks || [])
      .map(
        (t) => `<tr>
          <td><input type="checkbox" class="task-cb" value="${escapeHtml(t.id)}" ${t.status !== "proposed" ? "disabled" : ""}></td>
          <td><span class="tag">${escapeHtml(t.id)}</span></td>
          <td>${escapeHtml(t.title)}</td>
          <td><span class="tag">${escapeHtml(t.status)}</span></td>
          <td>${t.status === "proposed" ? `<button class="btn-xs" data-approve="${escapeHtml(t.id)}">Onayla</button> <button class="btn-xs" data-reject="${escapeHtml(t.id)}">Reddet</button>` : ""}</td>
        </tr>`
      )
      .join("") +
    `</tbody></table>`;

  document.querySelectorAll("[data-approve]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await apiJson(`/api/tasks/approve?project=${encodeURIComponent(state.currentProject)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: btn.dataset.approve }),
      });
      toast("Görev onaylandı");
      loadTasks();
    })
  );
  document.querySelectorAll("[data-reject]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await apiJson(`/api/tasks/reject?project=${encodeURIComponent(state.currentProject)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: btn.dataset.reject, reason: "Web panelinden reddedildi" }),
      });
      toast("Görev reddedildi");
      loadTasks();
    })
  );
}

async function loadCoord() {
  const [locks, bb] = await Promise.all([
    apiJson(`/api/locks?project=${encodeURIComponent(state.currentProject)}`),
    apiJson(`/api/blackboard?project=${encodeURIComponent(state.currentProject)}`),
  ]);
  document.getElementById("coord-container").innerHTML =
    `<h4>Dosya Kilitleri (${locks.length})</h4>` +
    locks.map((l) => `<div class="card">${escapeHtml(l.file_path)} — ${escapeHtml(l.locked_by_agent_id)}</div>`).join("") +
    `<h4 style="margin-top:12px;">Blackboard (${bb.length})</h4>` +
    bb.map((b) => `<div class="card"><strong>${escapeHtml(b.topic)}</strong> (${escapeHtml(b.agent_id)})<div>${escapeHtml(JSON.stringify(b.payload))}</div></div>`).join("");
}

async function loadFiles() {
  const data = await apiJson(`/api/code/map?scope=files&project=${encodeURIComponent(state.currentProject)}`);
  const sel = document.getElementById("file-selector");
  const dl = document.getElementById("impact-suggestions");
  sel.textContent = "";
  dl.textContent = "";
  (data.items || []).forEach((f) => {
    const opt = document.createElement("option");
    opt.value = f.path;
    opt.textContent = f.path;
    sel.appendChild(opt);
    const opt2 = document.createElement("option");
    opt2.value = f.path;
    dl.appendChild(opt2);
  });
  if (sel.value) showFile(sel.value);
}

async function showFile(relPath) {
  const data = await apiJson(`/api/file?project=${encodeURIComponent(state.currentProject)}&file=${encodeURIComponent(relPath)}`);
  document.getElementById("file-viewer").textContent = data.content || data.error || "";
}

function renderMcpPreview() {
  if (!state.clientConfigs) return;
  const val = state.clientConfigs[state.activeCfgKey];
  document.getElementById("mcp-config-preview").textContent =
    typeof val === "string" ? val : JSON.stringify(val, null, 2);
}

async function init() {
  document.getElementById("btn-sidebar-toggle").addEventListener("click", () =>
    document.getElementById("sidebar").classList.toggle("collapsed")
  );
  document.querySelectorAll(".sidebar-tab-item").forEach((el) => {
    el.addEventListener("click", () => {
      document.querySelectorAll(".sidebar-tab-item").forEach((x) => x.classList.remove("active"));
      document.querySelectorAll(".section-pane").forEach((x) => x.classList.remove("active"));
      el.classList.add("active");
      document.getElementById(el.dataset.tab).classList.add("active");
    });
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) =>
    btn.addEventListener("click", () => document.getElementById(btn.dataset.closeModal).classList.add("hidden"))
  );

  document.querySelectorAll("#graph-filters input").forEach((cb) => cb.addEventListener("change", drawGraph));
  document.getElementById("btn-zoom-in").addEventListener("click", () => { state.zoom = Math.min(2.2, state.zoom + 0.2); drawGraph(); });
  document.getElementById("btn-zoom-out").addEventListener("click", () => { state.zoom = Math.max(0.5, state.zoom - 0.2); drawGraph(); });
  document.getElementById("btn-zoom-reset").addEventListener("click", () => { state.zoom = 1; drawGraph(); });

  document.getElementById("project-search").addEventListener("input", (e) => {
    const q = e.target.value.toLowerCase();
    renderProjects(state.projects.filter((p) => p.name.toLowerCase().includes(q)));
  });

  let searchTimer = null;
  document.getElementById("global-search").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    const q = e.target.value.trim();
    const pop = document.getElementById("global-search-popover");
    if (!q || !state.currentProject) { pop.classList.add("hidden"); return; }
    searchTimer = setTimeout(async () => {
      const hits = await apiJson(`/api/search?project=${encodeURIComponent(state.currentProject)}&q=${encodeURIComponent(q)}`);
      pop.textContent = "";
      (hits || []).slice(0, 12).forEach((h) => {
        const div = document.createElement("div");
        div.className = "search-hit";
        div.innerHTML = `<span class="tag">${escapeHtml(h.entity_type)}</span> <strong>${escapeHtml(h.title)}</strong> <span style="color:var(--muted)">${escapeHtml(h.file_path || "")}</span>`;
        div.addEventListener("click", () => {
          pop.classList.add("hidden");
          if (h.file_path) {
            document.querySelector('[data-tab="tab-impact"]').click();
            runBrief(h.file_path);
          }
        });
        pop.appendChild(div);
      });
      pop.classList.toggle("hidden", !hits || !hits.length);
    }, 200);
  });

  document.getElementById("file-selector").addEventListener("change", (e) => showFile(e.target.value));
  document.getElementById("task-filter-status").addEventListener("change", loadTasks);
  document.getElementById("btn-sync").addEventListener("click", async () => {
    if (!state.currentProject) return;
    toast("İndeksleme başladı...");
    await apiJson(`/api/sync?project=${encodeURIComponent(state.currentProject)}`, { method: "POST" });
    toast("Proje V3 olarak indekslendi");
    selectProject(state.currentProject);
  });
  document.getElementById("btn-sync-all").addEventListener("click", async () => {
    toast("Tüm projeler taranıyor...");
    const r = await apiJson("/api/sync-all", { method: "POST" });
    toast(`${r.synced || 0} proje V3'e eşitlendi`);
    state.projects = await apiJson("/api/projects");
    renderProjects(state.projects);
  });
  document.getElementById("btn-refresh").addEventListener("click", () => state.currentProject && selectProject(state.currentProject));
  document.getElementById("btn-impact").addEventListener("click", runImpact);
  document.getElementById("btn-brief").addEventListener("click", () => runBrief());

  document.getElementById("btn-connect-mcp").addEventListener("click", async () => {
    state.clientConfigs ||= await apiJson("/api/client-configs");
    renderMcpPreview();
    document.getElementById("modal-mcp").classList.remove("hidden");
  });
  document.querySelectorAll("#mcp-client-tabs [data-cfg]").forEach((btn) =>
    btn.addEventListener("click", () => {
      document.querySelectorAll("#mcp-client-tabs [data-cfg]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.activeCfgKey = btn.dataset.cfg;
      renderMcpPreview();
    })
  );
  document.getElementById("btn-copy-mcp-cfg").addEventListener("click", () => {
    navigator.clipboard.writeText(document.getElementById("mcp-config-preview").textContent);
    toast("MCP yapılandırması kopyalandı");
  });

  document.getElementById("btn-export").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const d = await apiJson(`/api/export?project=${encodeURIComponent(state.currentProject)}`);
    state.lastExportMd = d.markdown || "";
    document.getElementById("export-preview").textContent = state.lastExportMd;
    document.getElementById("modal-export").classList.remove("hidden");
  });
  document.getElementById("btn-copy-export").addEventListener("click", () => {
    navigator.clipboard.writeText(state.lastExportMd);
    toast("Rapor panoya kopyalandı");
  });
  document.getElementById("btn-download-export").addEventListener("click", () => {
    const blob = new Blob([state.lastExportMd], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "MEMORY_REPORT.md";
    a.click();
  });

  document.getElementById("btn-new-task").addEventListener("click", () => document.getElementById("modal-task").classList.remove("hidden"));
  document.getElementById("btn-submit-task").addEventListener("click", async () => {
    if (!state.currentProject) return;
    const title = document.getElementById("new-task-title").value.trim();
    if (!title) return;
    await apiJson(`/api/tasks/create?project=${encodeURIComponent(state.currentProject)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project: document.getElementById("new-task-proj").value.trim() || "general",
        title,
        description: document.getElementById("new-task-desc").value.trim(),
      }),
    });
    document.getElementById("modal-task").classList.add("hidden");
    document.getElementById("new-task-title").value = "";
    document.getElementById("new-task-desc").value = "";
    toast("Görev eklendi");
    loadTasks();
  });

  document.getElementById("btn-batch-approve").addEventListener("click", async () => {
    const ids = Array.from(document.querySelectorAll(".task-cb:checked")).map((x) => x.value);
    if (!ids.length) return;
    await apiJson(`/api/tasks/approve?project=${encodeURIComponent(state.currentProject)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task_ids: ids }),
    });
    toast(`${ids.length} görev onaylandı`);
    loadTasks();
  });

  document.getElementById("btn-reset-locks").addEventListener("click", async () => {
    if (!state.currentProject) return;
    await apiJson(`/api/locks/reset?project=${encodeURIComponent(state.currentProject)}`, { method: "POST" });
    toast("Kilitler sıfırlandı");
    loadCoord();
  });

  state.projects = await apiJson("/api/projects");
  renderProjects(state.projects);
  loadTelemetry();
  if (state.projects.length) selectProject(state.projects[0].path);
}

init();
