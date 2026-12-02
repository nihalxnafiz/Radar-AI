// Location matching shared by the Radar website and Radar Helper.
// "New York, NY, Boston, MA, Remote" -> New York (NY) · Boston (MA) · Remote
(function () {
  const STATES = {
    AL: "alabama", AK: "alaska", AZ: "arizona", AR: "arkansas", CA: "california", CO: "colorado",
    CT: "connecticut", DE: "delaware", DC: "district of columbia", FL: "florida", GA: "georgia",
    HI: "hawaii", ID: "idaho", IL: "illinois", IN: "indiana", IA: "iowa", KS: "kansas", KY: "kentucky",
    LA: "louisiana", ME: "maine", MD: "maryland", MA: "massachusetts", MI: "michigan", MN: "minnesota",
    MS: "mississippi", MO: "missouri", MT: "montana", NE: "nebraska", NV: "nevada", NH: "new hampshire",
    NJ: "new jersey", NM: "new mexico", NY: "new york", NC: "north carolina", ND: "north dakota",
    OH: "ohio", OK: "oklahoma", OR: "oregon", PA: "pennsylvania", RI: "rhode island",
    SC: "south carolina", SD: "south dakota", TN: "tennessee", TX: "texas", UT: "utah", VT: "vermont",
    VA: "virginia", WA: "washington", WV: "west virginia", WI: "wisconsin", WY: "wyoming",
  };
  const BY_NAME = Object.fromEntries(Object.entries(STATES).map(([k, v]) => [v, k]));
  // Nicknames job boards use for big cities.
  const ALIASES = {
    "new york": ["nyc", "new york city", "manhattan", "brooklyn"],
    "nyc": ["new york"],
    "san francisco": ["sf", "bay area", "south sf"],
    "sf": ["san francisco", "bay area"],
    "bay area": ["san francisco", "sf", "palo alto", "mountain view", "san jose", "sunnyvale", "menlo park", "oakland"],
    "los angeles": ["la"],
    "remote": ["anywhere", "work from home", "wfh"],
  };

  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const has = (loc, term) => term.length <= 3
    ? new RegExp("(^|[^a-z])" + esc(term) + "([^a-z]|$)", "i").test(loc)   // short: whole word only
    : loc.toLowerCase().includes(term);
  const hasCode = (loc, code) => new RegExp("(^|[^A-Za-z])" + code + "([^A-Za-z]|$)").test(loc); // case-sensitive "NY"

  // Text -> [{label, city, state}]
  function parse(text) {
    const out = [];
    for (const raw of String(text || "").split(/[,;\n]/)) {
      const t = raw.trim();
      if (!t) continue;
      const code = t.toUpperCase();
      const prev = out[out.length - 1];
      if (t.length === 2 && STATES[code]) {
        if (prev && prev.city && !prev.state) { prev.state = code; prev.label += ", " + code; }
        else out.push({ label: code, city: "", state: code });
        continue;
      }
      if (BY_NAME[t.toLowerCase()] && !ALIASES[t.toLowerCase()]) {
        out.push({ label: t, city: "", state: BY_NAME[t.toLowerCase()] });
        continue;
      }
      out.push({ label: t, city: t.toLowerCase(), state: "" });
    }
    return out;
  }

  function matchOne(location, p) {
    const loc = location || "";
    const lower = loc.toLowerCase();
    if (!p.city) return hasCode(loc, p.state) || lower.includes(STATES[p.state]);
    const terms = [p.city, ...(ALIASES[p.city] || [])];
    for (const t of terms) {
      const re = new RegExp("(^|[^a-z])(" + esc(t) + ")(?=[^a-z]|$)", "gi");
      let m;
      while ((m = re.exec(loc))) {
        if (!p.state) return true;
        // Look only at what's written right after this city: "Portland, ME" vs "Portland, OR".
        const after = loc.slice(m.index + m[0].length);
        const code = after.match(/^\s*,\s*([A-Z]{2})(?![A-Za-z])/);
        const name = after.match(/^\s*,\s*([A-Za-z]+(?: [A-Za-z]+)?)/);
        const nameCode = name && (BY_NAME[name[1].toLowerCase()] || BY_NAME[name[1].toLowerCase().split(" ")[0]]);
        if (code && STATES[code[1]]) { if (code[1] === p.state || terms.includes(code[1].toLowerCase())) return true; continue; }
        if (nameCode && !ALIASES[name[1].toLowerCase()]) { if (nameCode === p.state) return true; continue; }
        return true;   // no state written next to it (e.g. "NYC")
      }
    }
    return false;
  }

  // Empty list matches everything.
  function matches(location, places) {
    return !places.length || places.some((p) => matchOne(location, p));
  }

  globalThis.RadarPlaces = { parse, matches };
})();
