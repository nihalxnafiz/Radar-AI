import { RADAR_URL } from "./config.js";
import "./places.js";   // defines globalThis.RadarPlaces

// ---------- autofill
export async function fillTab(tabId) {
  const { profile } = await chrome.storage.local.get("profile");
  if (!profile || !(profile.firstName || profile.email)) {
    return { ok: false, message: "Add your info first (My info tab)." };
  }
  try {
    // Load the filler everywhere, then send your info ONLY to the frames that qualify:
    // the page itself, same-site frames, and known application systems.
    await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, files: ["fill.js"] });
    const checks = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true }, func: () => (window.__radarEligible ? window.__radarEligible() : false),
    });
    const frameIds = checks.filter((c) => c.result === true).map((c) => c.frameId);
    const results = frameIds.length ? await chrome.scripting.executeScript({
      target: { tabId, frameIds }, func: (p) => (window.__radarFill ? window.__radarFill(p) : null), args: [profile],
    }) : [];
    let fields = 0, resume = false;
    const elsewhere = new Set();
    for (const r of results) {
      if (!r.result) continue;
      fields += r.result.filled.length;
      resume = resume || r.result.resume;
      if (r.frameId !== 0 && (r.result.filled.length || r.result.resume)) elsewhere.add(r.result.frame);
    }
    const tab = await chrome.tabs.get(tabId).catch(() => null);
    const topHost = tab && tab.url ? new URL(tab.url).hostname : "";
    elsewhere.delete(topHost);
    const via = elsewhere.size ? ` Some went to the application form from ${[...elsewhere].join(", ")}.` : "";
    const message = fields || resume
      ? `Filled ${fields} field${fields === 1 ? "" : "s"}${resume ? " and attached your resume" : ""} (outlined in green).${via} Check them, answer the rest, then submit yourself.`
      : "No basic fields found here. Open the application form (click Apply on the job page) and try again.";
    await chrome.scripting.executeScript({
      target: { tabId }, func: (m) => window.__radarToast && window.__radarToast(m), args: [message],
    }).catch(() => {});
    return { ok: fields > 0 || resume, message };
  } catch (e) {
    return { ok: false, message: "Can't fill this page (browser pages and the Web Store are off-limits). Open a job application and try again." };
  }
}

// ---------- alerts
export const TYPE_LABEL = { internship: "internships", "new-grad": "new-grad jobs", "full-time": "new-grad jobs", "part-time": "part-time jobs", any: "jobs" };

export function matchesPrefs(job, prefs) {
  const types = job.types || [];
  const t = prefs.type || "internship";
  if (t === "internship" && !(job.stage === "internship" || types.includes("internship"))) return false;
  if ((t === "new-grad" || t === "full-time") && job.stage !== "entry") return false;   // "full-time" = older saved choice
  if (t === "part-time" && !types.includes("part-time")) return false;
  const words = (prefs.keywords || "").toLowerCase().split(",").map((s) => s.trim()).filter(Boolean);
  const title = (job.title + " " + job.company).toLowerCase();
  if (words.length && !words.some((w) => title.includes(w))) return false;
  // Any number of places, comma-separated: "New York, NY, Boston, MA, Remote"
  return globalThis.RadarPlaces.matches(job.location || "", globalThis.RadarPlaces.parse(prefs.location));
}

function prefsKey(p) {
  return JSON.stringify([p.type, p.keywords, p.location]);
}

// Fetch the Radar site's job list and notify about matches we haven't seen.
export async function checkForJobs({ silent = false } = {}) {
  const { alerts = {}, known = null, knownKey = "", recent = [] } =
    await chrome.storage.local.get(["alerts", "known", "knownKey", "recent"]);
  if (!alerts.on) return { count: 0 };
  const res = await fetch(RADAR_URL + "jobs.json", { cache: "no-cache" });
  if (!res.ok) throw new Error("Radar site returned " + res.status);
  const data = await res.json();
  const weekAgo = Date.now() / 1000 - 7 * 86400;
  const matches = data.jobs.filter((j) => matchesPrefs(j, alerts) && (j.posted || j.found || 0) >= weekAgo);
  const key = prefsKey(alerts);
  // First check (or you changed what to watch): remember what's there without notifying.
  const baseline = !known || knownKey !== key;
  const knownSet = new Set(known || []);
  const fresh = baseline ? [] : matches.filter((j) => !knownSet.has(j.id));
  const keep = [...new Set([...(baseline ? [] : known), ...matches.map((j) => j.id)])].slice(-5000);
  const newRecent = [...fresh.map((j) => ({ id: j.id, title: j.title, company: j.company, location: j.location, url: j.url, at: Date.now() })), ...(baseline ? [] : recent)].slice(0, 30);
  await chrome.storage.local.set({ known: keep, knownKey: key, recent: newRecent, lastCheck: Date.now() });
  if (fresh.length) {
    const { unread = 0 } = await chrome.storage.local.get("unread");
    await chrome.storage.local.set({ unread: unread + fresh.length });
    chrome.action.setBadgeText({ text: String(Math.min(unread + fresh.length, 99)) });
    chrome.action.setBadgeBackgroundColor({ color: "#2563eb" });
    if (!silent) notify(fresh, alerts);
  }
  return { count: fresh.length, total: matches.length, baseline };
}

function notify(fresh, alerts) {
  const one = fresh.length === 1;
  const j = fresh[0];
  chrome.notifications.create(one ? "job:" + j.url : "radar:" + Date.now(), {
    type: "basic",
    iconUrl: "icons/icon128.png",
    title: one ? `New: ${j.title}` : `${fresh.length} new ${TYPE_LABEL[alerts.type || "internship"]}`,
    message: one
      ? `${j.company}${j.location ? " · " + j.location : ""}`
      : fresh.slice(0, 3).map((x) => `${x.company} — ${x.title}`).join("\n"),
    priority: 1,
  });
}

export function radarLink(alerts = {}) {
  const tab = { internship: "internship", "new-grad": "new-grad", "full-time": "new-grad", "part-time": "part-time", any: "all" }[alerts.type || "internship"];
  const p = new URLSearchParams({ tab });
  if (alerts.keywords) p.set("q", alerts.keywords.split(",")[0].trim());
  if (alerts.location) p.set("where", alerts.location);
  return RADAR_URL + "#" + p;
}
