let charts = {};

function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((el) => el.classList.add("hidden"));
  document.getElementById(`tab-${tabName}`).classList.remove("hidden");

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.remove("bg-emerald-500", "text-slate-950");
    btn.classList.add("bg-slate-800", "text-slate-300");
  });
  const activeBtn = document.getElementById(`tab-btn-${tabName}`);
  activeBtn.classList.remove("bg-slate-800", "text-slate-300");
  activeBtn.classList.add("bg-emerald-500", "text-slate-950");

  if (tabName === "analytics") loadAnalytics();
  if (tabName === "viva") loadVivaSql();
}

async function loadOverview() {
  const res = await fetch("/api/analytics/overview");
  const data = await res.json();
  document.getElementById("kpi-sessions").textContent = data.total_sessions;
  document.getElementById("kpi-energy").textContent = `${data.total_energy_kwh} kWh`;
  document.getElementById("kpi-revenue").textContent = `₹${data.total_revenue.toLocaleString()}`;
  document.getElementById("kpi-peak").textContent = `${data.max_peak_load_kw} kW`;
  document.getElementById("kpi-stations").textContent = data.active_stations;
}

async function loadFormOptions() {
  const [chargers, vehicles, tariffs] = await Promise.all([
    fetch("/api/chargers").then((r) => r.json()),
    fetch("/api/vehicles").then((r) => r.json()),
    fetch("/api/tariffs").then((r) => r.json()),
  ]);

  document.getElementById("form-charger").innerHTML = chargers
    .map((c) => `<option value="${c.charger_id}">#${c.charger_id} • ${c.station_name} (${c.connector_type} ${c.max_power_kw}kW)</option>`)
    .join("");

  document.getElementById("form-vehicle").innerHTML = vehicles
    .map((v) => `<option value="${v.vehicle_id}">${v.owner_name} — ${v.make} ${v.model} (${v.license_plate})</option>`)
    .join("");

  document.getElementById("form-tariff").innerHTML = tariffs
    .map((t) => `<option value="${t.tariff_id}">${t.plan_name} (₹${t.rate_per_kwh}/kWh)</option>`)
    .join("");
}

async function loadSessions() {
  const res = await fetch("/api/sessions?limit=50");
  const rows = await res.json();
  const tbody = document.getElementById("sessions-tbody");
  tbody.innerHTML = rows
    .map((r) => {
      const badge =
        r.payment_status === "Paid"
          ? "bg-emerald-500/20 text-emerald-300"
          : r.payment_status === "Pending"
          ? "bg-amber-500/20 text-amber-300"
          : "bg-rose-500/20 text-rose-300";
      return `
        <tr class="hover:bg-slate-800/40">
          <td class="px-3 py-2.5 text-slate-400">#${r.session_id}</td>
          <td class="px-3 py-2.5">
            <div class="font-medium text-white">${r.full_name}</div>
            <div class="text-xs text-slate-400">${r.vehicle_name} • ${r.license_plate}</div>
          </td>
          <td class="px-3 py-2.5">
            <div class="text-slate-200">${r.station_name}</div>
            <div class="text-xs text-slate-400">${r.connector_type} • ${r.start_time.slice(0, 16)}</div>
          </td>
          <td class="px-3 py-2.5 font-medium text-emerald-400">${r.energy_kwh}</td>
          <td class="px-3 py-2.5 text-sky-300">₹${r.total_cost}</td>
          <td class="px-3 py-2.5">
            <button onclick="toggleStatus(${r.session_id}, '${r.payment_status}')"
              class="px-2 py-0.5 rounded-full text-xs font-medium ${badge}" title="Click to toggle status">
              ${r.payment_status}
            </button>
          </td>
          <td class="px-3 py-2.5 text-right">
            <button onclick="deleteSession(${r.session_id})"
              class="text-xs text-rose-400 hover:text-rose-300">Delete</button>
          </td>
        </tr>`;
    })
    .join("");
}

async function toggleStatus(id, current) {
  const next = current === "Paid" ? "Pending" : "Paid";
  await fetch(`/api/sessions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ payment_status: next }),
  });
  loadSessions();
}

async function deleteSession(id) {
  await fetch(`/api/sessions/${id}`, { method: "DELETE" });
  loadOverview();
  loadSessions();
}

document.getElementById("session-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    charger_id: document.getElementById("form-charger").value,
    vehicle_id: document.getElementById("form-vehicle").value,
    tariff_id: document.getElementById("form-tariff").value,
    energy_kwh: document.getElementById("form-energy").value,
    peak_load_kw: document.getElementById("form-peak").value,
    payment_status: document.getElementById("form-status").value,
  };
  const res = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    const msg = document.getElementById("form-msg");
    msg.textContent = "Session recorded successfully!";
    msg.classList.remove("hidden");
    setTimeout(() => msg.classList.add("hidden"), 2500);
    loadOverview();
    loadSessions();
  }
});

async function loadAnalytics() {
  const [hourly, stations, connectors, topUsers] = await Promise.all([
    fetch("/api/analytics/hourly-load").then((r) => r.json()),
    fetch("/api/analytics/station-utilization").then((r) => r.json()),
    fetch("/api/analytics/connector-breakdown").then((r) => r.json()),
    fetch("/api/analytics/top-users").then((r) => r.json()),
  ]);

  Object.values(charts).forEach((c) => c.destroy());

  charts.hourly = new Chart(document.getElementById("chart-hourly"), {
    type: "line",
    data: {
      labels: hourly.map((h) => `${String(h.hour_of_day).padStart(2, "0")}:00`),
      datasets: [
        {
          label: "Total Energy (kWh)",
          data: hourly.map((h) => h.total_energy_kwh),
          borderColor: "#34d399",
          backgroundColor: "rgba(52, 211, 153, 0.15)",
          fill: true,
          tension: 0.35,
        },
        {
          label: "Avg Peak Load (kW)",
          data: hourly.map((h) => h.avg_peak_load_kw),
          borderColor: "#fbbf24",
          tension: 0.35,
        },
      ],
    },
    options: { plugins: { legend: { labels: { color: "#cbd5e1" } } }, scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } } },
  });

  charts.stations = new Chart(document.getElementById("chart-stations"), {
    type: "bar",
    data: {
      labels: stations.map((s) => s.station_name),
      datasets: [
        {
          label: "Energy Delivered (kWh)",
          data: stations.map((s) => s.total_energy_kwh),
          backgroundColor: "#38bdf8",
          borderRadius: 6,
        },
      ],
    },
    options: { plugins: { legend: { labels: { color: "#cbd5e1" } } }, scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } } },
  });

  charts.connectors = new Chart(document.getElementById("chart-connectors"), {
    type: "doughnut",
    data: {
      labels: connectors.map((c) => c.connector_type),
      datasets: [
        {
          data: connectors.map((c) => c.total_energy_kwh),
          backgroundColor: ["#34d399", "#38bdf8", "#fbbf24", "#a78bfa"],
        },
      ],
    },
    options: { plugins: { legend: { labels: { color: "#cbd5e1" } } } },
  });

  document.getElementById("top-users-tbody").innerHTML = topUsers
    .map(
      (u) => `
      <tr>
        <td class="px-3 py-2 font-medium text-white">${u.full_name}</td>
        <td class="px-3 py-2 text-slate-300">${u.membership_tier}</td>
        <td class="px-3 py-2 text-slate-300">${u.sessions}</td>
        <td class="px-3 py-2 text-emerald-400 font-medium">${u.total_kwh} kWh</td>
        <td class="px-3 py-2 text-sky-300">₹${u.total_spent}</td>
      </tr>`
    )
    .join("");
}

async function loadVivaSql() {
  const res = await fetch("/api/viva/sql");
  const data = await res.json();
  document.getElementById("viva-schema-code").textContent = data.schema_sql;

  const container = document.getElementById("viva-queries-container");
  container.innerHTML = data.queries
    .map(
      (q) => `
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-5">
        <h3 class="text-base font-semibold text-white">${q.title}</h3>
        <p class="text-xs text-slate-400 mb-3">${q.description}</p>
        <pre class="bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs text-emerald-300 overflow-x-auto mb-3">${q.sql}</pre>
        <details class="text-xs">
          <summary class="cursor-pointer text-sky-400 hover:text-sky-300 font-medium">View Live Query Output (${q.results.length} rows)</summary>
          <pre class="mt-2 bg-slate-950 border border-slate-800 rounded-lg p-3 text-slate-300 overflow-x-auto max-h-60">${JSON.stringify(q.results, null, 2)}</pre>
        </details>
      </div>`
    )
    .join("");
}

// Initial load
loadOverview();
loadFormOptions();
loadSessions();
