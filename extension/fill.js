// Radar Helper: fills the basic fields of a job application with your saved info
// and attaches your resume. It never submits anything — you finish and send it.
// Injected into the page (and its frames) when you click "Fill this application".
(() => {
  if (window.__radarFill) return;

  // Questions that look like "name"/"email"/"phone" but are about someone else.
  const NOT_YOU = /refer|referral|emergency|reference|recruiter|hiring manager|manager'?s|company name|employer|supervisor|parent|guardian/;

  // Order matters: the first rule that matches a field wins.
  const RULES = [
    ["email", (l, el) => el.type === "email" || /e-?mail/.test(l)],
    ["linkedin", (l) => /linkedin/.test(l)],
    ["github", (l) => /github/.test(l)],
    ["firstName", (l) => /first.?name|given.?name|fname|\bfirst\b|preferred name/.test(l) && !/last/.test(l.split("|")[0])],
    ["lastName", (l) => /last.?name|family.?name|surname|lname|\blast\b/.test(l)],
    ["fullName", (l) => /full.?name|legal.?name|your name|(^|\| ?)name\b(?!.*\b(company|school|university)\b)/.test(l)],
    ["phone", (l, el) => (el.type === "tel" || /phone|mobile|cell/.test(l)) && !/type|country|extension|code/.test(l)],
    ["website", (l) => /website|portfolio|personal (site|url|page)|other url|blog/.test(l)],
    ["gpa", (l) => /\bgpa\b|grade point/.test(l)],
    ["gradDate", (l) => /graduat|grad date|class of|completion date/.test(l)],
    ["major", (l) => /major|discipline|field of study|area of study|concentration/.test(l)],
    ["degree", (l) => /\bdegree\b/.test(l)],
    ["school", (l) => /school|university|college|institution/.test(l)],
    ["city", (l) => /\blocation\b|\bcity\b|where .*(based|located|live)|current address/.test(l) && !/e-?mail|relocat|willing|prefer/.test(l)],
  ];

  // Privacy: your info only goes into the page you're on, or a frame from a known
  // application system. Ads, chat widgets and other sites' frames get nothing.
  const ATS = ["greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "myworkdayjobs.com",
    "myworkdaysite.com", "icims.com", "jobvite.com", "bamboohr.com", "workable.com", "recruitee.com",
    "breezy.hr", "taleo.net", "successfactors.com", "rippling.com", "jazzhr.com", "applytojob.com"];
  const onSite = (host, d) => host === d || host.endsWith("." + d);
  // "jobs.acme.co.uk" -> "acme.co.uk", "careers.acme.com" -> "acme.com"
  function site(host) {
    const p = host.split(".");
    const n = p.length > 2 && /^(co|com|ac|org|net|gov|edu)$/.test(p[p.length - 2]) ? 3 : 2;
    return p.slice(-n).join(".");
  }
  function eligible() {
    if (window.top === window) return true;
    const host = location.hostname;
    if (ATS.some((d) => onSite(host, d))) return true;
    const top = location.ancestorOrigins && location.ancestorOrigins[location.ancestorOrigins.length - 1];
    try { return !!top && site(new URL(top).hostname) === site(host); } catch (e) { return false; }
  }

  const text = (n) => (n && n.textContent ? n.textContent : "").trim();

  function labelOf(el) {
    const direct = [];
    direct.push(el.getAttribute("aria-label"));
    const ids = el.getAttribute("aria-labelledby");
    if (ids) ids.split(/\s+/).forEach((id) => direct.push(text(document.getElementById(id))));
    if (el.id) {
      try { document.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`).forEach((n) => direct.push(text(n))); } catch (e) {}
    }
    const wrap = el.closest("label");
    if (wrap) direct.push(text(wrap));
    let found = direct.filter(Boolean).join(" ");
    if (!found.trim()) {
      // No proper label: look for label-like text in the nearest containers.
      let n = el.parentElement;
      for (let i = 0; i < 4 && n && !found; i++, n = n.parentElement) {
        const cand = n.querySelector("label, legend, [class*='label' i], [class*='question' i], [data-automation-id*='label' i]");
        if (cand && !cand.contains(el) && text(cand).length < 200) found = text(cand);
      }
    }
    const hints = [el.name, el.id, el.placeholder, el.getAttribute("autocomplete"), el.getAttribute("data-automation-id")];
    return [found, ...hints].filter(Boolean).join(" | ").toLowerCase().replace(/[_-]+/g, " ").replace(/\s+/g, " ");
  }

  // A field you can actually see: normal size, on the page, not hidden by its parents.
  // (Tiny or off-screen fields are a known trick for collecting extra info.)
  function visible(el) {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width < 8 || r.height < 8 || cs.visibility === "hidden" || parseFloat(cs.opacity) < 0.1) return false;
    if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    const pageW = Math.max(document.documentElement.scrollWidth, innerWidth);
    const pageH = Math.max(document.documentElement.scrollHeight, innerHeight);
    const left = r.left + scrollX, top = r.top + scrollY;
    return left + r.width > 0 && top + r.height > 0 && left < pageW && top < pageH;
  }

  // Search-as-you-type dropdowns (school pickers, etc.) need you to pick an option,
  // so they're left for you.
  function isPicker(el) {
    return el.getAttribute("role") === "combobox" || el.hasAttribute("aria-autocomplete")
      || el.getAttribute("aria-hidden") === "true" || el.tabIndex === -1;
  }

  function setValue(el, v) {
    const proto = el instanceof HTMLSelectElement ? HTMLSelectElement.prototype
      : el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);   // works with React forms
    for (const t of ["input", "change", "blur"]) el.dispatchEvent(new Event(t, { bubbles: true }));
  }

  function mark(el) {
    el.style.outline = "2px solid #22c55e";
    el.style.outlineOffset = "1px";
  }

  function valueFor(key, p) {
    if (key === "fullName") return [p.firstName, p.lastName].filter(Boolean).join(" ");
    return p[key] || "";
  }

  function pickOption(sel, want) {
    const w = want.toLowerCase();
    const opts = [...sel.options].filter((o) => o.value !== "");
    return opts.find((o) => o.text.trim().toLowerCase() === w)
      || opts.find((o) => o.text.toLowerCase().includes(w))
      || opts.find((o) => w.includes(o.text.trim().toLowerCase()) && o.text.trim().length > 2);
  }

  function base64ToFile(r) {
    const b64 = r.dataUrl.split(",")[1] || "";
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new File([bytes], r.name || "resume.pdf", { type: r.type || "application/pdf" });
  }

  function attachResume(resume) {
    if (!resume || !resume.dataUrl) return false;
    const inputs = [...document.querySelectorAll("input[type=file]")].filter((i) => !i.disabled);
    if (!inputs.length) return false;
    const labelled = inputs.map((i) => [i, labelOf(i)]);
    let target = labelled.find(([, l]) => /resume|résumé|\bcv\b|curriculum/.test(l) && !/cover/.test(l));
    if (!target) {
      const notCover = labelled.filter(([, l]) => !/cover|transcript|portfolio|writing sample/.test(l));
      if (notCover.length === 1 || inputs.length === 1) target = notCover[0] || labelled[0];
    }
    if (!target) return false;
    const input = target[0];
    if (input.files && input.files.length) return false;   // already has a file
    const dt = new DataTransfer();
    dt.items.add(base64ToFile(resume));
    input.files = dt.files;
    for (const t of ["input", "change"]) input.dispatchEvent(new Event(t, { bubbles: true }));
    return true;
  }

  function toast(msg) {
    if (window.top !== window) return;
    const t = document.createElement("div");
    t.textContent = msg;
    t.style.cssText = "position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:340px;" +
      "background:#111827;color:#fff;padding:12px 16px;border-radius:10px;font:14px/1.4 system-ui,sans-serif;" +
      "box-shadow:0 6px 24px rgba(0,0,0,.25)";
    document.body.appendChild(t);
    setTimeout(() => t.remove(), 6000);
  }

  window.__radarFill = function (profile) {
    const filled = [];
    const used = new Set();
    const fields = document.querySelectorAll("input, select");
    for (const el of fields) {
      if (el.disabled || el.readOnly || !visible(el) || isPicker(el)) continue;
      const isSelect = el instanceof HTMLSelectElement;
      if (!isSelect && !["text", "email", "tel", "url", "search", ""].includes(el.type)) continue;
      if (isSelect ? el.selectedIndex > 0 : el.value.trim()) continue;   // don't overwrite your answers
      const label = labelOf(el);
      if (!label || NOT_YOU.test(label)) continue;
      const rule = RULES.find(([, test]) => test(label, el));
      if (!rule) continue;
      const key = rule[0];
      const v = valueFor(key, profile);
      if (!v) continue;
      if (isSelect) {
        if (!["degree", "school", "gradDate", "major"].includes(key)) continue;
        const opt = pickOption(el, v);
        if (!opt) continue;
        setValue(el, opt.value);
      } else {
        if (["firstName", "lastName", "fullName", "email"].includes(key) && used.has(key) && key !== "email") continue;
        setValue(el, v);
        if (el.value !== v) continue;   // the page rejected it (e.g. a location picker)
      }
      used.add(key);
      mark(el);
      filled.push(key);
    }
    const resume = attachResume(profile.resume);
    return { filled, resume, frame: location.hostname };
  };
  window.__radarToast = toast;
  window.__radarEligible = eligible;
})();
