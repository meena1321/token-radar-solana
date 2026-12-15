"use strict";
const state = { pools: [], risky: [], alerts: [], poolsMeta: null,
  expanded: new Set(), filter: "ALL", search: "" };

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
  (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = (v) => v == null ? "—" : "$" + Number(v).toLocaleString("en-US", {maximumFractionDigits: 0});
const num = (v, d) => v == null ? "—" : Number(v).toFixed(d == null ? 1 : d);

function agoText(isoStr) {
  if (!isoStr) return "Scored —";
  const secs = Math.max(0, (Date.now() - new Date(isoStr).getTime()) / 1000);
  if (secs < 90) return "Scored just now";
  if (secs < 3600) return "Scored " + Math.round(secs / 60) + " min ago";
  return "Scored " + (secs / 3600).toFixed(1) + " h ago";
}
function ageText(h) {
  if (h == null) return "";
  if (h < 1) return Math.max(1, Math.round(h * 60)) + "m old";
  if (h < 48) return num(h, 1) + "h old";
  return num(h / 24, 1) + "d old";
}
function scoreCell(value, kind) {
  const v = value == null ? 0 : Math.max(0, Math.min(100, Number(value)));
  const cls = kind === "safety" ? (v < 40 ? " safety-danger" : v < 70 ? " safety-caution" : "") : "";
  return "<div>" + num(value) + " / 100</div><div class=\"bar\"><div class=\"bar-fill" +
    cls + "\" style=\"width:" + v + "%\"></div></div>";
}

function renderHeader() {
  const m = state.poolsMeta; if (!m) return;
  $("data-through").textContent = "Data through " + (m.data_through || "—");
  $("scored-ago").textContent = agoText(m.generated_at);
  const u = m.universe || {}, v = u.verdicts || {};
  $("kpi-scored").textContent = u.pools_scored != null ? u.pools_scored : "—";
  $("kpi-live").textContent = u.live_pools != null ? u.live_pools : "—";
  $("kpi-ok").textContent = v.OK != null ? v.OK : "—";
  $("kpi-caution").textContent = v.CAUTION != null ? v.CAUTION : "—";
  $("kpi-danger").textContent = v.DANGER != null ? v.DANGER : "—";
  $("kpi-alerts").textContent = state.alerts.length;
  const e = m.early_detection || {};
  const line = $("early-detection");
  if (e.caught_before_trending > 0) {
    line.hidden = false;
    line.textContent = "Early detection: " + e.caught_before_trending + " of " +
      e.total_trending_pools + " trending pools appeared in the radar's new-pool feed first" +
      (e.median_lead_hours != null ? " — median lead " + num(e.median_lead_hours) + " h" : "") + ".";
  } else { line.hidden = true; }
}

function renderAlerts() {
  const box = $("alerts-list");
  if (!state.alerts.length) {
    box.innerHTML = "<p class=\"muted\">No drains detected — no rug-in-progress alerts in the feed.</p>";
    return;
  }
  box.innerHTML = state.alerts.map((a) =>
    "<div class=\"alert-row\"><span class=\"sev\">" + esc(a.code) + "</span> " +
    "<strong>" + esc(a.pool_name) + "</strong> <span class=\"muted\">" + esc(a.ts) + "</span><br>" +
    "<span class=\"alert-drop\">−" + num(a.pct_liquidity_lost) + "% liquidity lost</span> " +
    "<span class=\"muted\">reserve " + money(a.reserve_before_usd) + " → " +
    money(a.reserve_after_usd) + "</span><br>" + esc(a.reason) + "</div>").join("");
}

function drawerHTML(p) {
  const parts = Object.entries(p.signal_parts || {})
    .map(([k, v]) => k + ": " + (v == null ? "n/a" : num(v))).join("\n");
  const flags = (p.safety_flags || [])
    .map((f) => "⚑ " + f.code + " (−" + f.deduction + "): " + f.reason).join("\n");
  const reasons = (p.signal_reasons || []).map((r) => "+ " + r).join("\n");
  return "<div class=\"drawer\">Signal parts:\n" + esc(parts) +
    "\n\nAll signal reasons:\n" + esc(reasons || "—") +
    "\n\nSafety flags:\n" + esc(flags || "none") +
    "\n\nAddress: " + esc(p.pool_address) + "</div>";
}

function renderPools() {
  const q = state.search.trim().toLowerCase();
  const rows = state.pools.filter((p) =>
    (state.filter === "ALL" || p.verdict === state.filter) &&
    (!q || (p.name || "").toLowerCase().includes(q) ||
           (p.pool_address || "").toLowerCase().includes(q)));
  $("pools-body").innerHTML = rows.map((p) => {
    const topReasons = (p.signal_reasons || []).slice(0, 2)
      .map((r) => "<div>+ " + esc(r) + "</div>").join("");
    const flags = (p.safety_flags || [])
      .map((f) => "<div class=\"flag\">⚑ " + esc(f.code) + ": " + esc(f.reason) + "</div>").join("");
    const open = state.expanded.has(p.pool_address);
    return "<tr><td>" + p.rank + "</td>" +
      "<td><strong>" + esc(p.name) + "</strong>" +
      (p.in_trending ? "<span class=\"pill\">TRENDING</span>" : "") +
      "<div class=\"muted small\">" + esc(p.dex) + " · " + ageText(p.age_hours) + "</div></td>" +
      "<td>" + scoreCell(p.signal_score, "signal") + "</td>" +
      "<td>" + scoreCell(p.safety_score, "safety") + "</td>" +
      "<td><span class=\"badge badge-" + esc(p.verdict) + "\">" + esc(p.verdict) + "</span></td>" +
      "<td>" + money(p.reserve_usd) + "</td><td>" + money(p.vol_h1) + "</td>" +
      "<td>" + (p.pc_h1 == null ? "—" : num(p.pc_h1) + "%") + "</td>" +
      "<td class=\"reasons\">" + topReasons + flags +
      "<button class=\"expand\" data-addr=\"" + esc(p.pool_address) + "\">" +
      (open ? "Hide details" : "Show all") + "</button>" +
      (open ? drawerHTML(p) : "") + "</td></tr>";
  }).join("");
  document.querySelectorAll("button.expand").forEach((b) =>
    b.addEventListener("click", () => {
      const a = b.getAttribute("data-addr");
      state.expanded.has(a) ? state.expanded.delete(a) : state.expanded.add(a);
      renderPools();
    }));
}

function renderRisky() {
  const box = $("risky-list");
  if (!state.risky.length) {
    box.innerHTML = "<p class=\"muted\">No DANGER pools right now.</p>"; return;
  }
  box.innerHTML = state.risky.map((p) =>
    "<div class=\"risky-item\"><span class=\"badge badge-DANGER\">DANGER</span> " +
    "<strong>" + esc(p.name) + "</strong> <span class=\"muted\">" + esc(p.dex) +
    " · safety " + num(p.safety_score, 0) + " / 100 · reserve " + money(p.reserve_usd) + "</span>" +
    (p.safety_flags || []).map((f) =>
      "<div class=\"flag\">⚑ " + esc(f.code) + " (−" + esc(f.deduction) + "): " +
      esc(f.reason) + "</div>").join("") +
    "<div class=\"muted small\">" + esc(p.pool_address) + "</div></div>").join("");
}

async function refresh() {
  try {
    const [pools, risky, alerts] = await Promise.all([
      fetch("/api/pools").then((r) => r.json()),
      fetch("/api/risky").then((r) => r.json()),
      fetch("/api/alerts").then((r) => r.json()),
    ]);
    state.pools = pools.pools || []; state.poolsMeta = pools;
    state.risky = risky.pools || []; state.alerts = alerts.alerts || [];
    $("live-status").textContent = "● LIVE";
    renderHeader(); renderAlerts(); renderPools(); renderRisky();
  } catch (e) {
    $("live-status").textContent = "● RECONNECTING";
  }
}

$("verdict-filter").addEventListener("change", (e) => { state.filter = e.target.value; renderPools(); });
$("search").addEventListener("input", (e) => { state.search = e.target.value; renderPools(); });
refresh();
setInterval(refresh, 60000);
setInterval(renderHeader, 30000);
