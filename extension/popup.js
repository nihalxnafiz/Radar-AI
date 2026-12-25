import { fillTab, checkForJobs, radarLink } from "./shared.js";

const $ = (id) => document.getElementById(id);
const isPage = new URLSearchParams(location.search).has("welcome");
if (isPage) document.body.classList.add("page");

// ---------- tabs
function showTab(name) {
  document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  for (const t of ["fill", "info", "alerts"]) $("tab-" + t).hidden = t !== name;
}
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));

// ---------- load saved data
const store = await chrome.storage.local.get(["profile", "alerts", "recent", "lastCheck", "unread"]);
let profile = store.profile || {};
let alerts = store.alerts || { on: false, type: "internship", keywords: "", location: "" };
$("openRadar").href = radarLink(alerts);

if (!profile.firstName && !profile.email) {
  $("welcome").hidden = false;
  if (isPage) showTab("info");
}
if (isPage) $("fillBtn").hidden = true;

// ---------- Fill tab
$("fillBtn").addEventListener("click", async () => {
  const msg = $("fillMsg");
  msg.className = "msg"; msg.textContent = "Filling…";
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const r = await fillTab(tab.id);
  msg.className = "msg " + (r.ok ? "ok" : "warn");
  msg.textContent = r.message;
});

function renderRecent(list) {
  $("recentWrap").hidden = !list.length;
  $("recent").innerHTML = "";
  for (const j of list.slice(0, 6)) {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = /^https?:/.test(j.url) ? j.url : "#";
    a.target = "_blank";
    const b = document.createElement("b"); b.textContent = j.title;
    const s = document.createElement("small"); s.textContent = j.company + (j.location ? " · " + j.location : "");
    a.append(b, s); li.append(a); $("recent").append(li);
  }
}
renderRecent(store.recent || []);
// Opening the popup counts as seeing the new jobs.
if (store.unread) $("unreadDot").hidden = false;
chrome.storage.local.set({ unread: 0 });
chrome.action.setBadgeText({ text: "" });

// ---------- My info tab (saves automatically)
const form = $("info");
for (const [k, v] of Object.entries(profile)) if (form.elements[k] && typeof v === "string") form.elements[k].value = v;
let saveTimer;
function saveProfile() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    for (const el of form.elements) if (el.name) profile[el.name] = el.value.trim();
    await chrome.storage.local.set({ profile });
    $("savedMsg").textContent = "Saved ✓";
    setTimeout(() => ($("savedMsg").textContent = ""), 1500);
  }, 300);
}
form.addEventListener("input", saveProfile);

function showResume() {
  const has = profile.resume && profile.resume.name;
  $("resumeName").textContent = has ? "📄 " + profile.resume.name : "No file yet";
  $("resumeName").classList.toggle("has", !!has);
  $("resumeRemove").hidden = !has;
}
showResume();
$("resumeFile").addEventListener("change", (e) => {
  const f = e.target.files[0];
  if (!f) return;
  if (f.size > 5 * 1024 * 1024) { $("savedMsg").className = "msg warn"; $("savedMsg").textContent = "That file is over 5 MB. Please use a smaller PDF."; return; }
  const r = new FileReader();
  r.onload = async () => {
    profile.resume = { name: f.name, type: f.type, dataUrl: r.result };
    await chrome.storage.local.set({ profile });
    showResume();
    $("savedMsg").className = "msg ok"; $("savedMsg").textContent = "Resume saved ✓";
  };
  r.readAsDataURL(f);
});
$("resumeRemove").addEventListener("click", async () => {
  delete profile.resume;
  await chrome.storage.local.set({ profile });
  showResume();
});

// ---------- Alerts tab
$("alertsOn").checked = !!alerts.on;
$("aType").value = alerts.type === "full-time" ? "new-grad" : alerts.type || "internship";
$("aKeywords").value = alerts.keywords || "";
$("aLocation").value = alerts.location || "";
const syncOff = () => $("alertPrefs").classList.toggle("off", !$("alertsOn").checked);
syncOff();
// Show how the locations were understood: "New York, NY" stays one place.
function showPlaces() {
  const places = globalThis.RadarPlaces.parse($("aLocation").value);
  const box = $("placeChips");
  box.textContent = "";
  if (!places.length) return;
  box.append(places.length === 1 ? "Watching 1 place:" : `Watching ${places.length} places:`);
  for (const p of places) {
    const c = document.createElement("span");
    c.className = "chip"; c.textContent = p.label;
    box.append(c);
  }
}
showPlaces();
$("aLocation").addEventListener("input", showPlaces);
function showLast(t) { $("lastCheck").textContent = t ? "Last checked " + new Date(t).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : ""; }
showLast(store.lastCheck);

let alertTimer;
async function saveAlerts() {
  alerts = { on: $("alertsOn").checked, type: $("aType").value, keywords: $("aKeywords").value.trim(), location: $("aLocation").value.trim() };
  await chrome.storage.local.set({ alerts });
  $("openRadar").href = radarLink(alerts);
  syncOff();
  if (alerts.on) runCheck(true);
}
$("alertsOn").addEventListener("change", saveAlerts);
$("aType").addEventListener("change", saveAlerts);
for (const id of ["aKeywords", "aLocation"]) $(id).addEventListener("input", () => { clearTimeout(alertTimer); alertTimer = setTimeout(saveAlerts, 700); });

async function runCheck(quiet) {
  const msg = $("alertMsg");
  if (!alerts.on) { msg.className = "msg warn"; msg.textContent = "Turn alerts on first."; return; }
  msg.className = "msg"; msg.textContent = "Checking…";
  try {
    const r = await checkForJobs({ silent: true });
    const s = await chrome.storage.local.get(["recent", "lastCheck"]);
    renderRecent(s.recent || []);
    showLast(s.lastCheck);
    msg.className = "msg ok";
    msg.textContent = r.baseline
      ? `Watching ${r.total} current match${r.total === 1 ? "" : "es"} from the past week. You'll be notified about new ones.`
      : r.count ? `${r.count} new job${r.count === 1 ? "" : "s"} — see the Fill tab.` : `No new jobs yet (${r.total} matches this week).`;
    if (quiet && r.baseline) return;
  } catch (e) {
    msg.className = "msg warn";
    msg.textContent = "Couldn't reach your Radar site: " + e.message;
  }
}
$("checkNow").addEventListener("click", () => runCheck(false));
