const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- helpers ---------- */
function say(message, bad) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.className = bad ? "bad show" : "show";
  clearTimeout(say.timer);
  say.timer = setTimeout(() => { toast.className = ""; }, 4500);
}

async function api(path, { method = "GET", body, token, staff = false } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["X-Edit-Token"] = token;
  if (staff) headers["X-Staff-Key"] = $("#staffKey").value.trim();
  const response = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  let data = null;
  try { data = await response.json(); } catch (e) { /* no body */ }
  if (!response.ok) {
    let message = response.statusText;
    if (data && typeof data.detail === "string") message = data.detail;
    else if (data && Array.isArray(data.detail)) message = data.detail.map((d) => d.msg).join("; ");
    throw new Error(message);
  }
  return data;
}

// Wrap a click handler: disables the button while it runs and shows errors as a toast.
function action(button, handler) {
  button.addEventListener("click", async () => {
    button.disabled = true;
    try { await handler(); } catch (error) { say(error.message, true); } finally { button.disabled = false; }
  });
}

const tag = (status) => `<span class="tag ${esc(status)}">${esc(status)}</span>`;
const dateOnly = (value) => (value ? String(value).slice(0, 10) : "");

/* ---------- navigation ---------- */
$$("#nav button").forEach((button) => button.addEventListener("click", () => {
  $$("#nav button").forEach((b) => b.classList.toggle("on", b === button));
  $$(".view").forEach((v) => v.classList.toggle("on", v.id === "view-" + button.dataset.view));
}));
$("#staffKey").value = sessionStorage.getItem("staffKey") || "";
$("#staffKey").addEventListener("input", (e) => sessionStorage.setItem("staffKey", e.target.value));

/* ---------- apply ---------- */
const saved = () => JSON.parse(localStorage.getItem("mh_app") || "null");

function showApplication(app) {
  $("#appState").textContent = `Application #${app.id} is ${app.status}.`;
  const submitted = app.status !== "draft";
  $("#submitApp").disabled = submitted;
  $("#saveDraft").disabled = submitted;
}

async function loadCycles() {
  const cycles = await api("/cycles");
  const options = cycles.map((c) => `<option value="${c.id}">${esc(c.name)} (${c.is_open ? "open" : "closed"})</option>`).join("");
  $("#cycle").innerHTML = options || "<option value=''>No intake yet</option>";
  $("#fCycle").innerHTML = "<option value=''>All</option>" + cycles.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
}

async function restoreDraft() {
  const current = saved();
  if (!current) return;
  try {
    const app = await api(`/applications/${current.id}`, { token: current.token });
    $("#name").value = app.name;
    $("#email").value = app.email;
    $("#email").disabled = true;
    $("#program").value = (app.data || {}).program || "";
    $("#phone").value = (app.data || {}).phone || "";
    $("#cycle").value = app.cycle_id;
    showApplication(app);
  } catch (e) { localStorage.removeItem("mh_app"); }
}

action($("#saveDraft"), async () => {
  const data = { program: $("#program").value.trim(), phone: $("#phone").value.trim() };
  const current = saved();
  let app;
  if (current) {
    app = await api(`/applications/${current.id}`, { method: "PUT", token: current.token, body: { name: $("#name").value.trim(), data } });
  } else {
    app = await api("/applications", { method: "POST", body: { cycle_id: Number($("#cycle").value), name: $("#name").value.trim(), email: $("#email").value.trim(), data } });
    localStorage.setItem("mh_app", JSON.stringify({ id: app.id, token: app.edit_token }));
    $("#email").disabled = true;
  }
  showApplication(app);
  say("Draft saved");
});

action($("#submitApp"), async () => {
  const current = saved();
  if (!current) throw new Error("Save a draft first");
  const data = { program: $("#program").value.trim(), phone: $("#phone").value.trim() };
  await api(`/applications/${current.id}`, { method: "PUT", token: current.token, body: { name: $("#name").value.trim(), data } });
  const app = await api(`/applications/${current.id}/submit`, { method: "POST", token: current.token });
  showApplication(app);
  say("Application submitted");
});

$("#newApp").addEventListener("click", () => {
  localStorage.removeItem("mh_app");
  ["name", "email", "program", "phone"].forEach((id) => { $("#" + id).value = ""; });
  $("#email").disabled = false;
  $("#saveDraft").disabled = false;
  $("#submitApp").disabled = false;
  $("#appState").textContent = "No application started yet.";
});

action($("#uploadBtn"), async () => {
  const current = saved();
  if (!current) throw new Error("Save a draft first, then attach a document");
  const file = $("#file").files[0];
  if (!file) throw new Error("Choose a file first");
  $("#uploadState").textContent = "Checking the file…";
  const signed = await api("/uploads/sign", { method: "POST", token: current.token,
    body: { owner_type: "application", owner_id: current.id, filename: file.name, content_type: file.type, size_bytes: file.size } });
  $("#uploadState").textContent = "Uploading…";
  let sent;
  if (signed.method === "PUT") {               // providers such as Cloudflare R2 and Backblaze B2
    sent = await fetch(signed.url, { method: "PUT", headers: signed.headers, body: file });
  } else {                                     // MinIO / AWS S3 signed form
    const form = new FormData();
    Object.entries(signed.fields).forEach(([key, value]) => form.append(key, value));
    form.append("file", file);                 // the file field must come last
    sent = await fetch(signed.url, { method: "POST", body: form });
  }
  if (!sent.ok) throw new Error("Storage refused the file (" + sent.status + "). It may be too large or the wrong type.");
  const done = await api(`/uploads/${signed.upload_id}/confirm`, { method: "POST", token: current.token });
  $("#uploadState").textContent = `Uploaded: ${done.filename || file.name}`;
  say("Document uploaded");
});

/* ---------- review ---------- */
async function loadApplications() {
  const params = new URLSearchParams({ limit: "200" });
  if ($("#fCycle").value) params.set("cycle_id", $("#fCycle").value);
  if ($("#fStatus").value) params.set("status", $("#fStatus").value);
  const apps = await api("/applications?" + params, { staff: true });
  $("#appsTable tbody").innerHTML = apps.map((a) =>
    `<tr><td><input type="checkbox" class="pick" value="${a.id}"></td><td class="mono">${a.id}</td><td>${esc(a.name)}</td><td>${esc(a.email)}</td><td>${tag(a.status)}</td></tr>`).join("")
    || "<tr><td colspan='5'>No applications match these filters.</td></tr>";
  $("#checkAll").checked = false;
}
action($("#loadApps"), loadApplications);
$("#checkAll").addEventListener("change", (e) => $$(".pick").forEach((box) => { box.checked = e.target.checked; }));

$$("[data-decide]").forEach((button) => action(button, async () => {
  const ids = $$(".pick:checked").map((box) => Number(box.value));
  if (!ids.length) throw new Error("Tick at least one application");
  const decision = button.dataset.decide;
  const result = await api("/applications/bulk-decision", { method: "POST", staff: true,
    body: { application_ids: ids, decision, reason: $("#reason").value.trim() || null } });
  const problems = result.results.filter((r) => !r.ok).map((r) => `#${r.id}: ${r.error}`);
  say(`${result.ok} updated${problems.length ? ", " + problems.length + " skipped (" + problems.join("; ") + ")" : ""}`, result.ok === 0);
  await loadApplications();
}));

action($("#compareBtn"), async () => {
  const r = await api(`/cycles/compare?year_a=${$("#yearA").value}&year_b=${$("#yearB").value}`, { staff: true });
  const statuses = Object.keys(r.a.by_status);
  $("#compareOut").innerHTML = `<table><thead><tr><th></th><th>${r.a.year}</th><th>${r.b.year}</th><th>Change</th></tr></thead><tbody>
    <tr><td>Submitted</td><td>${r.a.submitted_total}</td><td>${r.b.submitted_total}</td><td>${r.delta.submitted_total}</td></tr>
    <tr><td>Selected</td><td>${r.a.selected}</td><td>${r.b.selected}</td><td>${r.delta.selected}</td></tr>
    <tr><td>Selection rate</td><td>${(r.a.selection_rate * 100).toFixed(1)}%</td><td>${(r.b.selection_rate * 100).toFixed(1)}%</td><td>${(r.delta.selection_rate * 100).toFixed(1)} pts</td></tr>
    ${statuses.map((s) => `<tr><td>${tag(s)}</td><td>${r.a.by_status[s]}</td><td>${r.b.by_status[s]}</td><td>${r.b.by_status[s] - r.a.by_status[s]}</td></tr>`).join("")}
  </tbody></table>`;
});

action($("#histBtn"), async () => {
  const rows = await api(`/applications/${$("#histId").value}/history`, { staff: true });
  $("#histOut").innerHTML = `<table><thead><tr><th>When (UTC)</th><th>From</th><th>To</th><th>By</th><th>Reason</th></tr></thead><tbody>${
    rows.map((r) => `<tr><td class="mono">${esc(String(r.at).replace("T", " ").slice(0, 19))}</td><td>${r.from ? tag(r.from) : ""}</td><td>${tag(r.to)}</td><td>${esc(r.actor)}</td><td>${esc(r.reason || "")}</td></tr>`).join("")}</tbody></table>`;
});

/* ---------- alumni ---------- */
function renderAlumni(rows) {
  $("#alumniOut").innerHTML = rows.length
    ? `<table><thead><tr><th>ID</th><th>Name</th><th>Role</th><th>Company</th><th>Source</th></tr></thead><tbody>${
      rows.map((a) => `<tr><td class="mono">${a.id}</td><td>${esc(a.name)}</td><td>${esc(a.role ? a.role.title : "")}</td><td>${esc(a.role ? a.role.company : "")}</td><td>${esc(a.role ? a.role.source : "")}</td></tr>`).join("")}</tbody></table>`
    : "<p class='hint'>No alumni found.</p>";
}
action($("#qBtn"), async () => {
  const params = new URLSearchParams({ company: $("#qCompany").value.trim(), ever: $("#qEver").checked });
  renderAlumni(await api("/alumni?" + params, { staff: true }));
});
action($("#listAlumni"), async () => renderAlumni(await api("/alumni", { staff: true })));

action($("#pBtn"), async () => {
  const p = await api(`/alumni/${$("#pId").value}/profile`, { staff: true });
  const line = (e) => `<div class="card"><strong>${esc(e.title)}</strong> at ${esc(e.company)}<br><small>${dateOnly(e.start_date)} to ${e.end_date ? dateOnly(e.end_date) : "present"} · source: ${esc(e.source)}${e.company_as_entered !== e.company ? " · entered as “" + esc(e.company_as_entered) + "”" : ""}</small></div>`;
  $("#profileOut").innerHTML = `<h3>${esc(p.alumnus.name)}</h3>${p.current ? "<p class='hint'>Current</p>" + line(p.current) : "<p class='hint'>No current role.</p>"}<p class='hint'>History</p>${p.history.map(line).join("") || "<p class='hint'>No career entries yet.</p>"}`;
});

action($("#aBtn"), async () => {
  const a = await api("/alumni", { method: "POST", staff: true, body: { name: $("#aName").value.trim(), email: $("#aEmail").value.trim() || null } });
  say(`Alumnus added with ID ${a.id}`);
});

action($("#cBtn"), async () => {
  const body = { company: $("#cCompany").value.trim(), title: $("#cTitle").value.trim(), start_date: $("#cStart").value, end_date: $("#cEnd").value || null, source: $("#cSource").value };
  const r = await api(`/alumni/${$("#cId").value}/career`, { method: "POST", staff: true, body });
  say(`Added at ${r.company}`);
});

/* ---------- event log ---------- */
action($("#rBtn"), async () => {
  const mode = $("#rMode").value;
  const body = { consumer: "notifier", mode };
  if (mode === "time") {
    if (!$("#rTime").value) throw new Error("Choose a start time");
    body.from_time = new Date($("#rTime").value).toISOString();
  }
  const r = await api("/replay", { method: "POST", staff: true, body });
  $("#rOut").textContent = `Looked at ${r.events_seen} events. Emails sent: ${r.side_effects}. Duplicates avoided: ${r.duplicates_suppressed}. Already handled: ${r.skipped}.`;
});

action($("#emBtn"), async () => {
  const r = await api("/emails", { staff: true });
  const bookmarks = Object.entries(r.bookmarks).map(([k, v]) => `${k}: event ${v}`).join(", ");
  $("#emOut").innerHTML = `<p class="hint">Worker bookmark: ${esc(bookmarks || "none yet")}</p><table><thead><tr><th>To</th><th>Subject</th><th>When (UTC)</th></tr></thead><tbody>${
    r.emails.map((m) => `<tr><td>${esc(m.to)}</td><td>${esc(m.subject)}</td><td class="mono">${esc(String(m.sent_at).replace("T", " ").slice(0, 19))}</td></tr>`).join("")}</tbody></table>`;
});

action($("#evBtn"), async () => {
  const events = await api("/events?limit=40&order=desc", { staff: true });
  $("#evOut").innerHTML = events.map((e) => `<li><span class="type">${esc(e.event_type)}</span> <span class="meta">#${e.id} · ${esc(e.aggregate_type)} ${esc(e.aggregate_id)} · ${esc(String(e.created_at).replace("T", " ").slice(0, 19))}</span><pre>${esc(JSON.stringify(e.payload))}</pre></li>`).join("") || "<li>No events yet.</li>";
});

/* ---------- start ---------- */
loadCycles().then(restoreDraft).catch((e) => say(e.message, true));
