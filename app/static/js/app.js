"use strict";
const $ = (s, r = document) => r.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const label = (s) => esc((s || "").replace(/_/g, " "));
const store = { get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} } };

async function api(path, opts = {}) {
  const r = await fetch("/api" + path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : (data.detail?.[0]?.msg || "Request failed (" + r.status + ")"));
  return data;
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), 3500); }

/* ---------- navigation ---------- */
const loaders = { overview: loadOverview, leads: loadLeads, history: loadHistory, templates: renderTemplates, settings: loadSettings };
function show(page) {
  document.querySelectorAll(".page").forEach((p) => (p.hidden = p.id !== "p-" + page));
  document.querySelectorAll("#nav button").forEach((b) => {
    const active = b.dataset.page === page;
    b.classList.toggle("on", active);
    if (active) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  const crumb = $("#crumb");
  if (crumb) crumb.textContent = ({ overview: "Overview", find: "Find leads", leads: "All leads", history: "Search history", templates: "Message templates", settings: "Settings" })[page] || "Workspace";
  $("#side").classList.remove("open");
  loaders[page]?.();
}
$("#nav").addEventListener("click", (e) => { const button = e.target.closest("button[data-page]"); if (button) show(button.dataset.page); });
document.addEventListener("click", (e) => { const button = e.target.closest("[data-go]"); if (button) { e.preventDefault(); show(button.dataset.go); } });
$("#menu").onclick = () => $("#side").classList.toggle("open");

/* ---------- health ---------- */
async function loadHealth() {
  try {
    const h = await api("/health"), el = $("#cfg");
    el.className = "cfg" + (h.configured ? " ok" : "");
    el.innerHTML = h.configured ? '<span class="status-dot"></span><b>Ready</b><span>· ' + esc(h.model) + "</span>" : '<span class="status-dot"></span><b>Setup needed</b><span>· demo mode available</span>';
    return h;
  } catch { $("#cfg").innerHTML = '<span class="status-dot"></span><b>Server unreachable</b>'; }
}

/* ---------- overview / history ---------- */
const jobRow = (j) => `<div><span><b>${esc(j.industry)}</b> in ${esc(j.location)}${j.is_demo ? ' <span class="pill demo">demo</span>' : ""}<br><small>${esc(new Date(j.created_at + "Z").toLocaleString())} · ${j.total_discovered} found · ${j.total_verified} verified · ${j.total_qualified} qualified</small>${j.error_message ? `<br><small style="color:var(--bad)">${esc(j.error_message)}</small>` : ""}</span><span class="pill">${esc(j.search_status)}</span></div>`;
async function loadOverview() {
  const s = await api("/stats");
  const items = [["Leads discovered", s.total_leads], ["Verified leads", s.verified], ["Qualified leads", s.qualified], ["Valid phone numbers", s.valid_phone], ["Completed searches", s.completed_searches]];
  $("#stats").innerHTML = items.map(([k, v]) => `<div class="stat"><strong>${v}</strong><span>${k}</span></div>`).join("");
  const jobs = await api("/search-history?page_size=5");
  $("#recent").innerHTML = jobs.length ? jobs.map(jobRow).join("") : '<p class="empty">No searches yet. Open Find Leads to start your first one.</p>';
}
async function loadHistory() { const j = await api("/search-history"); $("#hist").innerHTML = j.length ? j.map(jobRow).join("") : '<p class="empty">Your searches will be listed here.</p>'; }

/* ---------- settings / templates ---------- */
function profile() { return store.get("profile", {}); }
async function loadSettings() {
  const f = $("#profile"), p = profile();
  for (const el of f.elements) if (el.name && p[el.name]) el.value = p[el.name];
  const h = await loadHealth();
  if (h) $("#sysinfo").innerHTML = `<p>Gemini model: <b>${esc(h.model || "not set")}</b></p><p>Configuration: ${h.configured ? '<span class="pill valid">complete</span>' : '<span class="pill invalid">missing ' + esc(h.missing_config.join(", ")) + "</span>"}</p>`;
}
$("#profile").addEventListener("submit", (e) => { e.preventDefault(); const o = {}; for (const el of e.target.elements) if (el.name) o[el.name] = el.value; store.set("profile", o); $("#saved").textContent = "Profile saved in this browser."; });

function renderTemplates() {
  const t = store.get("templates", []);
  $("#tpl-list").innerHTML = t.length ? t.map((x, i) => `<div><span><b>${esc(x.name)}</b><br><small>${esc(x.text)}</small></span><span><button class="ghost" data-use="${i}">Use</button> <button class="ghost" data-del="${i}">Delete</button></span></div>`).join("") : '<p class="empty">No templates yet.</p>';
}
$("#tpl-save").onclick = () => { const n = $("#tpl-name").value.trim(), x = $("#tpl-text").value.trim(); if (!n || !x) return toast("Add a name and instructions"); const t = store.get("templates", []); t.push({ name: n, text: x }); store.set("templates", t); $("#tpl-name").value = $("#tpl-text").value = ""; renderTemplates(); };
$("#tpl-list").addEventListener("click", (e) => {
  const t = store.get("templates", []);
  const del = e.target.closest("[data-del]"), use = e.target.closest("[data-use]");
  if (del) { t.splice(+del.dataset.del, 1); store.set("templates", t); renderTemplates(); }
  if (use) { $("#form").elements.custom_instructions.value = t[+use.dataset.use].text; show("find"); toast("Template applied"); }
});

/* ---------- find leads + live activity ---------- */
let currentJob = null, poll = null;
$("#form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements, p = profile(), btn = $("#start");
  const body = { industry: f.industry.value, location: f.location.value, lead_count: +f.lead_count.value, target_profile: f.target_profile.value || null,
    keywords: f.keywords.value || null, purpose: f.purpose.value || null, demo_mode: f.demo_mode.checked,
    message_options: { sender_intro: p.sender_intro || null, services: p.services || null, cta: p.cta || null, portfolio_url: p.portfolio_url || null, contact_details: p.contact_details || null, tone: f.tone.value, length: f.length.value, custom_instructions: f.custom_instructions.value || null } };
  btn.disabled = true;
  try { const job = await api("/search-jobs", { method: "POST", body }); currentJob = job.id; $("#run-empty").hidden = true; $("#run-body").hidden = false; $("#goleads").hidden = true; $("#cancel").hidden = false; $("#log").innerHTML = ""; clearInterval(poll); poll = setInterval(tick, 1500); tick(); }
  catch (err) { toast(err.message); btn.disabled = false; }
});
async function tick() {
  if (!currentJob) return;
  try {
    const j = await api("/search-jobs/" + currentJob);
    $("#bar").style.width = j.progress + "%";
    $("#counts").innerHTML = `<span>Discovered <b>${j.total_discovered}</b></span><span>Verified <b>${j.total_verified}</b></span><span>Qualified <b>${j.total_qualified}</b></span>`;
    $("#progress-label").textContent = j.search_status === "completed" ? "Complete" : j.search_status === "failed" ? "Needs attention" : j.search_status === "cancelled" ? "Cancelled" : `${j.progress}%`;
    const log = $("#log"), near = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    log.innerHTML = j.activity.map((a) => `<div class="ev"><time>${esc(a.t.slice(11))}</time><span class="tag ${esc(a.stage)}">${esc(a.stage)}</span><span>${esc(a.message)}</span></div>`).join("");
    if (near) log.scrollTop = log.scrollHeight;
    if (["completed", "failed", "cancelled"].includes(j.search_status)) {
      clearInterval(poll); $("#start").disabled = false; $("#cancel").hidden = true;
      if (j.search_status === "failed") log.insertAdjacentHTML("beforeend", `<div class="warnbox">Search failed: ${esc(j.error_message || "unknown error")}</div>`);
      $("#goleads").hidden = false; $("#goleads").onclick = (e) => { e.preventDefault(); show("leads"); };
    }
  } catch (err) { clearInterval(poll); $("#start").disabled = false; toast(err.message); }
}
$("#cancel").onclick = async () => { try { await api(`/search-jobs/${currentJob}/cancel`, { method: "POST" }); toast("Cancelling after the current step"); } catch (e) { toast(e.message); } };

/* ---------- leads table ---------- */
const selected = new Set();
let leadCache = [];
function qs() {
  const p = new URLSearchParams({ sort: $("#f-sort").value, page_size: 200, include_demo: $("#f-demo").checked });
  for (const [id, k] of [["f-q", "q"], ["f-loc", "location"], ["f-ind", "industry"], ["f-ver", "verification"], ["f-ph", "has_phone"]]) if ($("#" + id).value) p.set(k, $("#" + id).value);
  return p;
}
async function loadLeads() {
  const d = await api("/leads?" + qs()); leadCache = d.items;
  $("#leads-empty").hidden = d.items.length > 0;
  $("#tbl tbody").innerHTML = d.items.map((l) => `<tr data-id="${l.id}"><td><input type="checkbox" class="sel" data-id="${l.id}" ${selected.has(l.id) ? "checked" : ""} aria-label="Select ${esc(l.organization_name)}"></td>
    <td><b>${esc(l.organization_name)}</b>${l.is_demo ? ' <span class="pill demo">demo</span>' : ""}${l.reviewed ? ' <span class="pill valid">reviewed</span>' : ""}<small>${esc(l.website || "no website found")}</small></td>
    <td>${esc(l.phone_e164 || l.phone_raw || "none found")}<small>${label(l.phone_validation_status)}</small></td><td>${esc(l.location || "")}</td>
    <td><span class="pill ${esc(l.verification_status)}">${label(l.verification_status)}</span></td><td class="score">${l.qualification_score ?? "-"}</td>
    <td>${label(l.outreach_status)}</td><td><button class="ghost" data-open="${l.id}">Details</button></td></tr>`).join("");
  updateSel();
}
["f-q", "f-loc", "f-ind"].forEach((id) => $("#" + id).addEventListener("input", () => { clearTimeout(loadLeads.t); loadLeads.t = setTimeout(loadLeads, 300); }));
["f-ver", "f-ph", "f-sort", "f-demo"].forEach((id) => $("#" + id).addEventListener("change", loadLeads));
function updateSel() { $("#sel-count").textContent = selected.size + " selected"; }
$("#tbl").addEventListener("change", (e) => { if (e.target.classList.contains("sel")) { e.target.checked ? selected.add(+e.target.dataset.id) : selected.delete(+e.target.dataset.id); updateSel(); } });
$("#sel-all").onchange = (e) => { leadCache.forEach((l) => (e.target.checked ? selected.add(l.id) : selected.delete(l.id))); loadLeads(); };
$("#tbl").addEventListener("click", (e) => { const id = e.target.dataset.open; if (id) openDrawer(+id); });
$("#exp-all").onclick = () => (location.href = "/api/export/excel");
$("#exp-demo").onclick = () => (location.href = "/api/export/excel?demo=true");
$("#exp-sel").onclick = () => selected.size ? (location.href = "/api/export/excel?ids=" + [...selected].join(",")) : toast("Select at least one lead");

/* ---------- lead drawer ---------- */
async function openDrawer(id) {
  const l = await api("/leads/" + id), ev = (() => { try { return JSON.parse(l.source_evidence || "{}"); } catch { return {}; } })();
  const evs = Object.entries(ev.evidence || {}).map(([k, v]) => `<div class="ev-item"><b>${label(k)}:</b> ${esc(v)}</div>`).join("") || '<p class="empty">No verbatim evidence was captured.</p>';
  const fld = (n, t, v) => `<label>${t}<input name="${n}" value="${esc(v)}"></label>`;
  $("#drawer-in").innerHTML = `<div class="row"><h2 style="margin:0">${esc(l.organization_name)}</h2><button class="ghost" id="dclose" style="flex:0">Close</button></div>
   ${l.is_demo ? '<div class="warnbox">Synthetic demo record. Not a real business.</div>' : ""}
   ${ev.injection_suspected ? '<div class="warnbox">The page contained text that looked like instructions to an AI. It was treated as data and ignored.</div>' : ""}
   <p>Verification: <span class="pill ${esc(l.verification_status)}">${label(l.verification_status)}</span> · confidence ${Math.round(l.confidence_score * 100)}% · score <b>${l.qualification_score ?? "-"}</b></p>
   <p class="hint">${esc(l.qualification_reason || "")}</p>
   <h3>Source evidence</h3><p><a href="${esc(l.source_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--blue)">${esc(l.source_url)}</a><br><small class="hint">Retrieved ${esc(ev.retrieved_at || "n/a")}. ${esc(ev.phone_note || "")}</small></p>${evs}
   <h3>Edit details</h3><form id="edit">${fld("organization_name", "Business name", l.organization_name)}${fld("contact_person_name", "Contact person", l.contact_person_name)}${fld("phone_raw", "Phone (re-validated on save)", l.phone_raw)}${fld("location", "Location", l.location)}${fld("website", "Website", l.website)}${fld("industry", "Industry", l.industry)}
   <div class="row"><label>Consent status<select name="consent_status">${["unknown", "consented", "no_consent", "do_not_contact"].map((o) => `<option ${o === l.consent_status ? "selected" : ""} value="${o}">${label(o)}</option>`).join("")}</select></label>
   <label>Outreach status<select name="outreach_status">${["not_contacted", "drafted", "contacted", "replied", "not_interested", "do_not_contact"].map((o) => `<option ${o === l.outreach_status ? "selected" : ""} value="${o}">${label(o)}</option>`).join("")}</select></label></div>
   <label class="check"><input type="checkbox" name="reviewed" ${l.reviewed ? "checked" : ""}> I have reviewed this lead and its source</label>
   <h3>WhatsApp draft (editable)</h3><textarea name="message_draft" rows="6">${esc(l.message_draft)}</textarea>
   <div class="row"><button class="primary">Save changes</button><button type="button" class="ghost" id="regen">Regenerate draft</button></div></form>
   <p>${l.whatsapp_link ? `<a class="ghost btn" target="_blank" rel="noopener noreferrer" href="${esc(l.whatsapp_link)}">Open draft in WhatsApp</a><br><small class="hint">Opens a pre-filled draft only. You choose whether to send. A valid number does not prove the business uses WhatsApp.</small>` : '<span class="hint">No WhatsApp link: this lead needs a valid, mobile-capable phone number and a saved draft.</span>'}</p>
   <button class="ghost" id="del" style="color:var(--bad)">Delete lead</button>`;
  $("#drawer").hidden = false;
  $("#dclose").onclick = () => ($("#drawer").hidden = true);
  $("#edit").onsubmit = async (e) => { e.preventDefault(); const f = e.target.elements, b = {}; for (const n of ["organization_name", "contact_person_name", "phone_raw", "location", "website", "industry", "consent_status", "outreach_status", "message_draft"]) b[n] = f[n].value || null; b.organization_name ||= l.organization_name; b.reviewed = f.reviewed.checked;
    try { await api("/leads/" + id, { method: "PATCH", body: b }); toast("Saved"); loadLeads(); openDrawer(id); } catch (err) { toast(err.message); } };
  $("#regen").onclick = async () => { const p = profile(); toast("Generating draft…"); try { await api(`/leads/${id}/generate-message`, { method: "POST", body: { ...p, tone: "professional and friendly", purpose: p.services || null } }); loadLeads(); openDrawer(id); } catch (err) { toast(err.message); } };
  $("#del").onclick = async () => { if (!confirm("Delete this lead permanently?")) return; await api("/leads/" + id, { method: "DELETE" }); $("#drawer").hidden = true; selected.delete(id); loadLeads(); };
}
document.addEventListener("keydown", (e) => e.key === "Escape" && ($("#drawer").hidden = true));

loadHealth(); loadOverview();
