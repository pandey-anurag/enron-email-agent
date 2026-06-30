const views = {
  files: {
    title: "Files",
    subtitle: "Indexed file metadata and parser cache status.",
    endpoint: "/files?limit=500",
    columns: ["Name", "Type", "Size", "Path"],
    search: ["name", "type", "path"],
    row: item => [
      `<strong>${escapeHtml(item.name)}</strong><span class="mono">${escapeHtml(item.id)}</span>`,
      `<span class="badge">${escapeHtml(item.type || "file")}</span>`,
      formatBytes(item.size_bytes),
      `<span class="mono">${escapeHtml(item.path || "")}</span>`,
    ],
    detail: item => loadFileDetail(item),
  },
  emails: {
    title: "Emails",
    subtitle: "Enron corpus — real email messages from the Enron investigation dataset.",
    endpoint: "/mail/messages?limit=500",
    columns: ["Subject", "From", "Folder", "Date"],
    search: ["subject", "from_addr", "folder_name", "mailbox"],
    row: item => [
      `<strong>${escapeHtml(item.subject || "(no subject)")}</strong>${item.is_read ? "" : '<span class="badge ink">unread</span>'}`,
      escapeHtml(item.from_addr || ""),
      `<span class="mono">${escapeHtml(item.mailbox || "")} / ${escapeHtml(item.folder_name || "")}</span>`,
      escapeHtml(item.date || ""),
    ],
    detail: item => loadMailDetail(item),
  },
  chats: {
    title: "Chats",
    subtitle: "Support conversations indexed for agent retrieval.",
    endpoint: "/chats?limit=500",
    columns: ["Topic", "Participants", "Messages", "Start"],
    search: ["topic", "participants"],
    row: item => [
      `<strong>${escapeHtml(item.topic || "Support thread")}</strong><span class="mono">${escapeHtml(item.id)}</span>`,
      formatList(item.participants),
      item.message_count ?? 0,
      escapeHtml(item.start_date || ""),
    ],
    detail: item => loadChatDetail(item),
  },
  orders: {
    title: "Orders",
    subtitle: "Northwind ERP orders with customer, shipping, and freight fields.",
    endpoint: "/db/orders?limit=500",
    columns: ["Order", "Customer", "Ship to", "Freight"],
    search: ["order_id", "customer_id", "ship_name", "ship_city", "ship_country"],
    row: item => [
      `<strong>#${escapeHtml(item.order_id)}</strong><span class="mono">${escapeHtml(item.order_date || "")}</span>`,
      escapeHtml(item.customer_id || ""),
      `${escapeHtml(item.ship_city || "")}<span class="mono"> ${escapeHtml(item.ship_country || "")}</span>`,
      formatCurrency(item.freight),
    ],
    detail: item => loadOrderDetail(item),
  },
  shipments: {
    title: "Shipments",
    subtitle: "DataCo shipment records, carrier fields, delivery status, and delay signals.",
    endpoint: "/db/shipments?limit=500",
    columns: ["Route", "Carrier", "Status", "Delay"],
    search: ["origin", "destination", "carrier_name", "status", "product_category"],
    row: item => [
      `<strong>${escapeHtml(item.origin || "Unknown")} → ${escapeHtml(item.destination || "Unknown")}</strong><span class="mono">${escapeHtml(item.shipment_id)}</span>`,
      escapeHtml(item.carrier_name || item.shipping_mode || ""),
      `<span class="badge">${escapeHtml(item.status || "unknown")}</span>`,
      `${Number(item.delay_days || 0).toFixed(1)} days`,
    ],
    detail: item => Promise.resolve(item),
  },
  suppliers: {
    title: "Suppliers",
    subtitle: "Supplier master data loaded from the ERP dataset.",
    endpoint: "/db/suppliers?limit=500",
    columns: ["Company", "Contact", "Country", "Phone"],
    search: ["company_name", "contact_name", "country", "phone"],
    row: item => [
      `<strong>${escapeHtml(item.company_name || "")}</strong><span class="mono">#${escapeHtml(item.supplier_id)}</span>`,
      escapeHtml(item.contact_name || ""),
      escapeHtml(item.country || ""),
      escapeHtml(item.phone || ""),
    ],
    detail: item => Promise.resolve(item),
  },
  bills: {
    title: "Bills of lading",
    subtitle: "OEC bill of lading records and linked document references where available.",
    endpoint: "/db/bills-of-lading?limit=500",
    columns: ["Cargo", "Shipper", "Ports", "Weight"],
    search: ["cargo_description", "shipper", "consignee", "port_of_lading", "port_of_unlading"],
    row: item => [
      `<strong>${escapeHtml(item.cargo_description || "Cargo")}</strong><span class="mono">${escapeHtml(item.bol_id)}</span>`,
      escapeHtml(item.shipper || ""),
      `${escapeHtml(item.port_of_lading || "")} → ${escapeHtml(item.port_of_unlading || "")}`,
      item.weight_kg ? `${Number(item.weight_kg).toLocaleString()} kg` : "",
    ],
    detail: item => Promise.resolve(item),
  },
};

const state = {
  activeView: "files",
  rows: {},
  summary: {},
  filteredType: "all",
  search: "",
};

const els = {
  body: document.body,
  sidebar: document.getElementById("sidebar"),
  sidebarBackdrop: document.getElementById("sidebarBackdrop"),
  menuBtn: document.getElementById("menuBtn"),
  refreshBtn: document.getElementById("refreshBtn"),
  search: document.getElementById("searchInput"),
  viewTitle: document.getElementById("viewTitle"),
  tableTitle: document.getElementById("tableTitle"),
  tableSub: document.getElementById("tableSub"),
  typeFilters: document.getElementById("typeFilters"),
  tableHead: document.getElementById("tableHead"),
  tableBody: document.getElementById("tableBody"),
  empty: document.getElementById("emptyState"),
  drawer: document.getElementById("drawer"),
  drawerClose: document.getElementById("drawerClose"),
  drawerKicker: document.getElementById("drawerKicker"),
  drawerTitle: document.getElementById("drawerTitle"),
  drawerBody: document.getElementById("drawerBody"),
};

document.querySelectorAll(".nav-item").forEach(button => {
  button.addEventListener("click", () => {
    setView(button.dataset.view);
    closeSidebar();
  });
});

els.refreshBtn.addEventListener("click", () => loadAll(true));
els.search.addEventListener("input", event => {
  state.search = event.target.value.trim().toLowerCase();
  renderTable();
});
els.search.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    els.search.value = "";
    state.search = "";
    renderTable();
  }
});
document.addEventListener("keydown", event => {
  if (event.key === "/" && document.activeElement !== els.search) {
    event.preventDefault();
    els.search.focus();
  }
  if (event.key === "Escape") {
    closeDrawer();
    closeSidebar();
  }
});
els.drawerClose.addEventListener("click", closeDrawer);
els.menuBtn.addEventListener("click", openSidebar);
els.sidebarBackdrop.addEventListener("click", closeSidebar);

loadAll();

async function loadAll(force = false) {
  els.refreshBtn.disabled = true;
  els.refreshBtn.textContent = "Refreshing";
  try {
    const tasks = Object.entries(views).map(async ([key, view]) => {
      if (!force && state.rows[key]) return;
      const rows = await fetchJson(view.endpoint);
      state.rows[key] = Array.isArray(rows) ? rows : [];
    });
    tasks.push(fetchJson("/db/summary").then(summary => {
      state.summary = summary || {};
    }));
    await Promise.all(tasks);
    updateCounts();
    renderTypeFilters();
    renderKpis();
    renderTable();
  } catch (error) {
    showError(error);
  } finally {
    els.refreshBtn.disabled = false;
    els.refreshBtn.innerHTML = `<svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.64-6.36" /><path d="M21 3v7h-7" /></svg>Refresh`;
  }
}

function setView(viewName) {
  state.activeView = viewName;
  state.filteredType = "all";
  state.search = "";
  els.search.value = "";
  document.querySelectorAll(".nav-item").forEach(button => {
    button.classList.toggle("active", button.dataset.view === viewName);
  });
  renderTypeFilters();
  renderTable();
}

function updateCounts() {
  const counts = {
    files: state.summary.files,
    emails: state.summary.emails,
    chats: state.summary.chats,
    orders: state.summary.orders,
    shipments: state.summary.shipments,
    suppliers: state.summary.suppliers,
    bills: state.summary.bills,
  };
  for (const [key, value] of Object.entries(counts)) {
    const el = document.getElementById(`count-${key}`);
    if (el) el.textContent = compactNumber(value || 0);
  }
}

function renderKpis() {
  document.getElementById("totalRows").textContent = compactNumber(state.summary.total_rows || 0);
  document.getElementById("fileTypes").textContent = state.summary.file_types || 0;
  document.getElementById("emailThreads").textContent = compactNumber(state.summary.email_threads || 0);
  document.getElementById("delayAvg").textContent = Number(state.summary.shipment_delay_avg || 0).toFixed(1);
}

function renderTypeFilters() {
  els.typeFilters.innerHTML = "";
  if (state.activeView !== "files") return;
  const files = state.rows.files || [];
  const types = ["all", ...Array.from(new Set(files.map(file => file.type).filter(Boolean))).sort()];
  types.forEach(type => {
    const button = document.createElement("button");
    button.className = `chip ${state.filteredType === type ? "active" : ""}`;
    button.type = "button";
    button.textContent = type;
    button.addEventListener("click", () => {
      state.filteredType = type;
      renderTypeFilters();
      renderTable();
    });
    els.typeFilters.appendChild(button);
  });
}

function renderTable() {
  const view = views[state.activeView];
  const rows = filteredRows();

  els.viewTitle.textContent = view.title;
  els.tableTitle.textContent = view.title;
  els.tableSub.textContent = view.subtitle;
  els.tableHead.innerHTML = `<tr>${view.columns.map(column => `<th>${escapeHtml(column)}</th>`).join("")}</tr>`;
  els.tableBody.innerHTML = "";

  for (const item of rows) {
    const tr = document.createElement("tr");
    tr.className = "clickable";
    tr.innerHTML = view.row(item).map(cell => `<td>${cell}</td>`).join("");
    tr.addEventListener("click", () => openDetail(item));
    els.tableBody.appendChild(tr);
  }

  els.empty.hidden = rows.length > 0;
}

function filteredRows() {
  const view = views[state.activeView];
  let rows = state.rows[state.activeView] || [];
  if (state.activeView === "files" && state.filteredType !== "all") {
    rows = rows.filter(row => row.type === state.filteredType);
  }
  if (!state.search) return rows;
  return rows.filter(row => {
    return view.search.some(key => String(row[key] ?? "").toLowerCase().includes(state.search));
  });
}

async function openDetail(item) {
  const view = views[state.activeView];
  els.drawer.hidden = false;
  els.drawerKicker.textContent = view.title;
  els.drawerTitle.textContent = getTitle(item);
  els.drawerBody.innerHTML = `<div class="detail"><label>Loading</label><div>Fetching full record...</div></div>`;
  try {
    const detail = await view.detail(item);
    renderDetail(detail);
  } catch (error) {
    els.drawerBody.innerHTML = `<div class="detail"><label>Error</label><div>${escapeHtml(error.message)}</div></div>`;
  }
}

function closeDrawer() {
  els.drawer.hidden = true;
}

function openSidebar() {
  els.sidebar.classList.add("open");
  els.sidebarBackdrop.hidden = false;
}

function closeSidebar() {
  els.sidebar.classList.remove("open");
  els.sidebarBackdrop.hidden = true;
}

async function loadFileDetail(item) {
  return fetchJson(`/files/${encodeURIComponent(item.id)}`);
}

async function loadEmailDetail(item) {
  return fetchJson(`/emails/${encodeURIComponent(item.id)}`);
}

async function loadMailDetail(item) {
  return fetchJson(`/mail/messages/${encodeURIComponent(item.id)}`);
}

async function loadChatDetail(item) {
  return fetchJson(`/chats/${encodeURIComponent(item.id)}`);
}

async function loadOrderDetail(item) {
  return fetchJson(`/db/orders/${encodeURIComponent(item.order_id)}`);
}

function renderDetail(detail) {
  const entries = Object.entries(detail).filter(([, value]) => value !== null && value !== undefined && value !== "");
  els.drawerBody.innerHTML = `<div class="detail-grid">${entries.map(([key, value]) => {
    const html = typeof value === "object"
      ? `<div class="pre">${escapeHtml(JSON.stringify(value, null, 2))}</div>`
      : key === "content" || key === "body"
        ? `<div class="pre">${escapeHtml(String(value)).slice(0, 12000)}</div>`
        : `<div>${escapeHtml(String(value))}</div>`;
    return `<div class="detail"><label>${escapeHtml(formatKey(key))}</label>${html}</div>`;
  }).join("")}</div>`;
}

async function fetchJson(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return response.json();
}

function showError(error) {
  els.tableBody.innerHTML = "";
  els.empty.hidden = false;
  els.empty.querySelector("strong").textContent = "Unable to load data";
  els.empty.querySelector("span").textContent = error.message;
}

function getTitle(item) {
  return item.name || item.subject || item.topic || item.company_name || item.cargo_description || item.shipment_id || `#${item.order_id}` || "Details";
}

function formatBytes(value) {
  const bytes = Number(value || 0);
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`;
}

function formatCurrency(value) {
  const amount = Number(value || 0);
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(amount);
}

function compactNumber(value) {
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(value || 0);
}

function formatList(value, className = "badge") {
  const list = Array.isArray(value) ? value : String(value || "").split(",").filter(Boolean);
  if (!list.length) return "";
  return list.slice(0, 3).map(item => `<span class="${className}">${escapeHtml(String(item))}</span>`).join(" ");
}

function formatKey(key) {
  return key.replaceAll("_", " ");
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
