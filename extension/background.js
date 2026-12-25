import { fillTab, checkForJobs, radarLink } from "./shared.js";
import { RADAR_URL } from "./config.js";

const schedule = () => chrome.alarms.create("check", { periodInMinutes: 15, delayInMinutes: 1 });
chrome.runtime.onInstalled.addListener((d) => {
  schedule();
  if (d.reason === "install") chrome.tabs.create({ url: chrome.runtime.getURL("popup.html?welcome=1") });
});
chrome.runtime.onStartup.addListener(schedule);

chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "check") checkForJobs().catch((e) => console.warn("Radar check failed:", e));
});

// Keyboard shortcut (Alt+Shift+F by default): fill the current tab.
chrome.commands.onCommand.addListener(async (cmd, tab) => {
  if (cmd !== "fill-application") return;
  const t = tab || (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
  if (t) fillTab(t.id);
});

chrome.notifications.onClicked.addListener(async (id) => {
  let url = id.startsWith("job:") ? id.slice(4) : radarLink((await chrome.storage.local.get("alerts")).alerts);
  if (!/^https:\/\//i.test(url)) url = RADAR_URL;          // only ever open normal web pages
  chrome.tabs.create({ url });
  chrome.notifications.clear(id);
});
