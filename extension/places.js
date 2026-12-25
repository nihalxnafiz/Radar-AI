// Location matching shared by the Radar website and Radar Helper.
// "New York, NY, London, United Kingdom, Remote" -> New York (NY) · London (UK) · Remote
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
  // Canadian provinces (none of these clash with US state codes).
  const PROVINCES = { AB: "alberta", BC: "british columbia", MB: "manitoba", NB: "new brunswick",
    NL: "newfoundland and labrador", NS: "nova scotia", ON: "ontario", PE: "prince edward island",
    QC: "quebec", SK: "saskatchewan", NT: "northwest territories", NU: "nunavut", YT: "yukon" };
  const PROV_BY_NAME = Object.fromEntries(Object.entries(PROVINCES).map(([k, v]) => [v, k]));
  // Countries: proper name -> other ways job boards write it. Two-letter codes that clash
  // with US states (CA, DE, IN, ...) are left out on purpose.
  const COUNTRY_LIST = {
    "United States": ["united states", "united states of america", "usa", "us", "u.s.", "u.s.a."],
    "United Kingdom": ["united kingdom", "uk", "u.k.", "gb", "great britain", "england", "scotland", "wales", "northern ireland"],
    "Canada": ["canada"], "Mexico": ["mexico"], "Brazil": ["brazil", "brasil"], "Argentina": ["argentina"],
    "Chile": ["chile"], "Colombia": ["colombia"], "Peru": ["peru"], "Costa Rica": ["costa rica"],
    "Ireland": ["ireland"], "France": ["france"], "Germany": ["germany", "deutschland"], "Spain": ["spain", "españa"],
    "Portugal": ["portugal"], "Italy": ["italy", "italia"], "Netherlands": ["netherlands", "the netherlands", "holland"],
    "Belgium": ["belgium"], "Luxembourg": ["luxembourg"], "Switzerland": ["switzerland"], "Austria": ["austria"],
    "Sweden": ["sweden"], "Norway": ["norway"], "Denmark": ["denmark"], "Finland": ["finland"], "Iceland": ["iceland"],
    "Poland": ["poland"], "Czechia": ["czechia", "czech republic"], "Hungary": ["hungary"], "Romania": ["romania"],
    "Bulgaria": ["bulgaria"], "Greece": ["greece"], "Croatia": ["croatia"], "Serbia": ["serbia"], "Ukraine": ["ukraine"],
    "Lithuania": ["lithuania"], "Latvia": ["latvia"], "Estonia": ["estonia"], "Slovakia": ["slovakia"], "Slovenia": ["slovenia"],
    "Turkey": ["turkey", "türkiye", "turkiye"], "Israel": ["israel"], "United Arab Emirates": ["united arab emirates", "uae"],
    "Saudi Arabia": ["saudi arabia"], "Qatar": ["qatar"], "Egypt": ["egypt"], "Morocco": ["morocco"],
    "Nigeria": ["nigeria"], "Kenya": ["kenya"], "South Africa": ["south africa"], "Ghana": ["ghana"],
    "India": ["india"], "Pakistan": ["pakistan"], "Bangladesh": ["bangladesh"], "Sri Lanka": ["sri lanka"],
    "China": ["china"], "Hong Kong": ["hong kong", "hong kong sar"], "Taiwan": ["taiwan"], "Japan": ["japan"],
    "South Korea": ["south korea", "korea", "republic of korea"], "Singapore": ["singapore"], "Malaysia": ["malaysia"],
    "Thailand": ["thailand"], "Vietnam": ["vietnam", "viet nam"], "Philippines": ["philippines"], "Indonesia": ["indonesia"],
    "Australia": ["australia"], "New Zealand": ["new zealand"],
  };
  // Big job cities outside the US, so a listing that only says "Tokyo" still counts as Japan.
  const CITY_COUNTRY = {
    "United Kingdom": ["london", "manchester", "birmingham", "edinburgh", "glasgow", "bristol", "cambridge", "oxford", "leeds", "belfast", "reading", "cardiff", "liverpool", "newcastle", "sheffield", "nottingham"],
    "Canada": ["toronto", "vancouver", "montreal", "montréal", "ottawa", "calgary", "waterloo", "edmonton", "mississauga", "markham", "kitchener", "winnipeg", "halifax", "victoria", "québec city", "quebec city"],
    "Japan": ["tokyo", "osaka", "kyoto", "yokohama", "fukuoka", "nagoya"],
    "India": ["bangalore", "bengaluru", "hyderabad", "mumbai", "pune", "chennai", "gurgaon", "gurugram", "noida", "new delhi", "delhi", "kolkata", "ahmedabad"],
    "Germany": ["berlin", "munich", "münchen", "hamburg", "frankfurt", "cologne", "köln", "stuttgart", "düsseldorf", "dusseldorf"],
    "France": ["paris", "lyon", "toulouse", "marseille", "nice", "grenoble"],
    "Ireland": ["dublin", "cork", "galway", "limerick"], "Netherlands": ["amsterdam", "rotterdam", "eindhoven", "the hague", "utrecht", "delft"],
    "Spain": ["madrid", "barcelona", "valencia", "seville", "malaga"], "Portugal": ["lisbon", "porto"],
    "Italy": ["milan", "rome", "turin", "bologna"], "Switzerland": ["zurich", "zürich", "geneva", "basel", "lausanne"],
    "Sweden": ["stockholm", "gothenburg", "malmö", "malmo"], "Denmark": ["copenhagen", "aarhus"], "Norway": ["oslo"], "Finland": ["helsinki"],
    "Poland": ["warsaw", "krakow", "kraków", "wroclaw", "wrocław", "gdansk"], "Czechia": ["prague", "brno"], "Austria": ["vienna"],
    "Belgium": ["brussels", "antwerp", "ghent"], "Israel": ["tel aviv", "jerusalem", "haifa", "herzliya"],
    "United Arab Emirates": ["dubai", "abu dhabi"], "China": ["beijing", "shanghai", "shenzhen", "guangzhou", "hangzhou"],
    "South Korea": ["seoul", "busan"], "Taiwan": ["taipei", "hsinchu"], "Australia": ["sydney", "melbourne", "brisbane", "perth", "adelaide", "canberra"],
    "New Zealand": ["auckland", "wellington"], "Brazil": ["são paulo", "sao paulo", "rio de janeiro"], "Mexico": ["mexico city", "guadalajara", "monterrey"],
    "Argentina": ["buenos aires"], "Colombia": ["bogotá", "bogota", "medellín", "medellin"], "Philippines": ["manila"], "Indonesia": ["jakarta"],
    "Vietnam": ["ho chi minh city", "hanoi"], "Thailand": ["bangkok"], "Malaysia": ["kuala lumpur"], "Nigeria": ["lagos"], "Kenya": ["nairobi"],
    "South Africa": ["cape town", "johannesburg"], "Egypt": ["cairo"], "Turkey": ["istanbul", "ankara"], "Greece": ["athens"], "Romania": ["bucharest"],
  };
  // Every other country and territory (names from the countries-list package, MIT).
  const MORE_COUNTRIES = [
    "Afghanistan", "Aland", "Albania", "Algeria", "American Samoa", "Andorra", "Angola", "Anguilla",
    "Antarctica", "Antigua and Barbuda", "Armenia", "Aruba", "Ascension Island", "Azerbaijan", "Bahamas",
    "Bahrain", "Barbados", "Belarus", "Belize", "Benin", "Bermuda", "Bhutan", "Bolivia", "Bonaire",
    "Bosnia and Herzegovina", "Botswana", "Bouvet Island", "British Indian Ocean Territory",
    "British Virgin Islands", "Brunei", "Burkina Faso", "Burundi", "Cabo Verde", "Cambodia", "Cameroon",
    "Cayman Islands", "Central African Republic", "Chad", "Christmas Island", "Cocos (Keeling) Islands",
    "Comoros", "Cook Islands", "Cuba", "Curacao", "Cyprus", "Democratic Republic of the Congo", "Djibouti",
    "Dominica", "Dominican Republic", "East Timor", "Ecuador", "El Salvador", "Equatorial Guinea", "Eritrea",
    "Eswatini", "Ethiopia", "Falkland Islands", "Faroe Islands", "Fiji", "French Guiana", "French Polynesia",
    "French Southern Territories", "Gabon", "Gambia", "Gibraltar", "Greenland", "Grenada", "Guadeloupe",
    "Guam", "Guatemala", "Guernsey", "Guinea", "Guinea-Bissau", "Guyana", "Haiti",
    "Heard Island and McDonald Islands", "Honduras", "Iran", "Iraq", "Isle of Man", "Ivory Coast", "Jamaica",
    "Jersey", "Jordan", "Kazakhstan", "Kiribati", "Kosovo", "Kuwait", "Kyrgyzstan", "Laos", "Lebanon",
    "Lesotho", "Liberia", "Libya", "Liechtenstein", "Macao", "Madagascar", "Malawi", "Maldives", "Mali",
    "Malta", "Marshall Islands", "Martinique", "Mauritania", "Mauritius", "Mayotte", "Micronesia", "Moldova",
    "Monaco", "Mongolia", "Montenegro", "Montserrat", "Mozambique", "Myanmar", "Namibia", "Nauru", "Nepal",
    "New Caledonia", "Nicaragua", "Niger", "Niue", "Norfolk Island", "North Korea", "North Macedonia",
    "Northern Mariana Islands", "Oman", "Palau", "Palestine", "Panama", "Papua New Guinea", "Paraguay",
    "Pitcairn Islands", "Puerto Rico", "Republic of the Congo", "Reunion", "Russia", "Rwanda",
    "Saint Barthelemy", "Saint Helena", "Saint Kitts and Nevis", "Saint Lucia", "Saint Martin",
    "Saint Pierre and Miquelon", "Saint Vincent and the Grenadines", "Samoa", "San Marino",
    "Sao Tome and Principe", "Senegal", "Seychelles", "Sierra Leone", "Sint Maarten", "Solomon Islands",
    "Somalia", "South Georgia and the South Sandwich Islands", "South Sudan", "Sudan", "Suriname",
    "Svalbard and Jan Mayen", "Syria", "Tajikistan", "Tanzania", "Togo", "Tokelau", "Tonga",
    "Trinidad and Tobago", "Tristan da Cunha", "Tunisia", "Turkmenistan", "Turks and Caicos Islands",
    "Tuvalu", "U.S. Minor Outlying Islands", "U.S. Virgin Islands", "Uganda", "Uruguay", "Uzbekistan",
    "Vanuatu", "Vatican City", "Venezuela", "Wallis and Futuna", "Western Sahara", "Yemen", "Zambia",
    "Zimbabwe",
  ];
  for (const n of MORE_COUNTRIES) COUNTRY_LIST[n] = [n.toLowerCase()];
  // "Georgia" means the US state, except after the country's own cities.
  COUNTRY_LIST["Georgia"] = [];
  const GEORGIA_CITIES = new Set(["tbilisi", "batumi", "kutaisi", "rustavi", "zugdidi", "gori", "poti"]);
  const COUNTRY = {};
  for (const [name, alts] of Object.entries(COUNTRY_LIST)) for (const a of alts) COUNTRY[a] = name;
  const KNOWN_CITY = {};   // "paris" -> "France"
  for (const [name, list] of Object.entries(CITY_COUNTRY)) for (const c of list) KNOWN_CITY[c] = name;
  // City-states: the city and the country have the same name.
  const CITY_STATES = new Set(["Singapore", "Hong Kong", "Luxembourg"]);
  const countryOf = (t) => COUNTRY[t.toLowerCase().replace(/\s+/g, " ")] || "";
  // Which country a single comma-separated piece of a job location points to ("NY" -> United States).
  function pieceCountry(piece) {
    const t = piece.trim();
    if (/^[A-Z]{2}$/.test(t) && STATES[t]) return "United States";
    if (/^[A-Z]{2}$/.test(t) && PROVINCES[t]) return "Canada";
    const l = t.toLowerCase();
    if (BY_NAME[l] && l !== "georgia") return "United States";
    if (PROV_BY_NAME[l]) return "Canada";
    return countryOf(t);
  }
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
  // Patterns are reused thousands of times when counting jobs, so build each one once.
  const RX = new Map();
  const rx = (src, flags = "") => {
    const key = flags + "/" + src;
    let r = RX.get(key);
    if (!r) { r = new RegExp(src, flags); RX.set(key, r); }
    r.lastIndex = 0;
    return r;
  };
  const has = (loc, term) => term.length <= 3
    ? rx("(^|[^a-z])" + esc(term) + "([^a-z]|$)", "i").test(loc)   // short: whole word only
    : loc.toLowerCase().includes(term);
  const hasCode = (loc, code) => rx("(^|[^A-Za-z])" + code + "([^A-Za-z]|$)").test(loc); // case-sensitive "NY"

  // Text -> [{label, city, state, country}]
  // "London, United Kingdom, Tokyo, Japan, New York, NY" -> three places.
  function parse(text) {
    const out = [];
    const parts = String(text || "").replace(/\(\+\d+ more\)/g, "")   // "Austin, TX (+2 more)"
      .split(/[,;\n]/).map((t) => t.trim()).filter(Boolean);
    for (let i = 0; i < parts.length; i++) {
      const t = parts[i];
      const lower = t.toLowerCase();
      const code = t.toUpperCase();
      const prev = out[out.length - 1];
      const open = prev && prev.city && !prev.done;        // a city still waiting for its state/country
      const nextUS = i + 1 < parts.length && ((/^[A-Z]{2}$/.test(parts[i + 1]) && STATES[parts[i + 1]]) || (BY_NAME[parts[i + 1].toLowerCase()] && parts[i + 1].toLowerCase() !== "georgia"));
      const country = nextUS && t.length > 2 && countryOf(t) !== "United States" ? "" : countryOf(t);
      if (country && !(country === "United States" && t.length === 2 && STATES[code] && t !== "US")) {
        if (open && (!prev.country || prev.country === country)) {
          if (!prev.country) { prev.country = country; if (country !== "United States" || !prev.state) prev.label = prev.cityLabel + (prev.state && country === "United States" ? ", " + prev.state : ", " + country); }
          prev.done = true;
        } else if (prev && prev.city && prev.country === country) {
          // "London, England, United Kingdom": the country written twice
        } else if (CITY_STATES.has(country)) {
          out.push({ label: country, city: country.toLowerCase(), cityLabel: country, state: "", country, done: true });
        } else {
          out.push({ label: country, city: "", state: "", country, done: true });
        }
        continue;
      }
      if (t.length === 2 && STATES[code]) {
        if (open && !prev.state && (!prev.country || prev.country === "United States")) { prev.state = code; prev.country = "United States"; prev.label = prev.cityLabel + ", " + code; }
        else out.push({ label: code, city: "", state: code, country: "United States", done: true });
        continue;
      }
      if (t.length === 2 && PROVINCES[code] && open && !prev.country) { prev.region = code; prev.country = "Canada"; prev.label = prev.cityLabel + ", Canada"; continue; }
      if (lower === "georgia" && open && GEORGIA_CITIES.has(prev.city) && !prev.country) {
        prev.country = "Georgia"; prev.label = prev.cityLabel + ", Georgia"; prev.done = true; continue;
      }
      if (BY_NAME[lower] && !ALIASES[lower]) {
        if (open && !prev.state && !prev.country) { prev.state = BY_NAME[lower]; prev.country = "United States"; prev.label = prev.cityLabel + ", " + prev.state; }
        else out.push({ label: t, city: "", state: BY_NAME[lower], country: "United States", done: true });
        continue;
      }
      if (PROV_BY_NAME[lower] && open && !prev.country) { prev.region = PROV_BY_NAME[lower]; prev.country = "Canada"; prev.label = prev.cityLabel + ", Canada"; continue; }
      // "Bengaluru, Karnataka, India": an unknown piece between a city and a country is a region.
      if (open && !prev.state && !prev.country && !prev.region && i + 1 < parts.length && countryOf(parts[i + 1]) && !countryOf(prev.cityLabel)) {
        prev.region = t; continue;
      }
      out.push({ label: t, city: lower, cityLabel: t, state: "", country: "" });
    }
    return out.map(({ done, ...p }) => p);
  }

  // Does a job location mention this country anywhere?
  function inCountry(loc, country) {
    if (country === "United States") {
      if (/(^|[^A-Za-z])(USA|US|U\.S\.A?\.?)([^A-Za-z]|$)/.test(loc) || /united states/i.test(loc)) return true;
      return loc.split(/[,;|/]| - /).some((piece) => pieceCountry(piece) === "United States");
    }
    const lower = loc.toLowerCase();
    for (const a of COUNTRY_LIST[country] || []) {
      if (a.length <= 3 ? rx("(^|[^a-z])" + esc(a) + "([^a-z]|$)", "i").test(loc) : lower.includes(a)) return true;
    }
    const pieces = loc.split(/[,;|/]/);
    if (country === "Canada" && pieces.some((piece) => pieceCountry(piece) === "Canada")) return true;
    // A known city with no other country written right after it ("Tokyo" -> Japan).
    for (const city of CITY_COUNTRY[country] || []) {
      const m = rx("(^|[^a-z])" + esc(city) + "(?=[^a-z]|$)", "i").exec(loc);
      if (!m) continue;
      const said = loc.slice(m.index + m[0].length).split(/[,;|]/).slice(1, 3).map(pieceCountry).find(Boolean);
      if (!said || said === country) return true;
    }
    return false;
  }

  function matchOne(location, p) {
    const loc = location || "";
    const lower = loc.toLowerCase();
    if (!p.city && p.state) return hasCode(loc, p.state) || lower.includes(STATES[p.state]);
    if (!p.city) return inCountry(loc, p.country);
    const terms = [p.city, ...(ALIASES[p.city] || [])];
    for (const t of terms) {
      const re = rx("(^|[^a-z])(" + esc(t) + ")(?=[^a-z]|$)", "gi");
      let m;
      while ((m = re.exec(loc))) {
        const after = loc.slice(m.index + m[0].length);
        if (!p.state) {
          if (!p.country) return true;
          // Check the next pieces written after the city: "London, ON, Canada" is not the UK.
          const pieces = after.split(/[,;|]/).slice(1, 3);
          const said = pieces.map(pieceCountry).find(Boolean);
          if (said) { if (said === p.country) return true; continue; }
          if (KNOWN_CITY[p.city] && KNOWN_CITY[p.city] !== p.country) continue;   // bare "London" is the UK one
          return true;
        }
        // Look only at what's written right after this city: "Portland, ME" vs "Portland, OR".
        const code = after.match(/^\s*,\s*([A-Z]{2})(?![A-Za-z])/);
        const name = after.match(/^\s*,\s*([A-Za-z]+(?: [A-Za-z]+)?)/);
        const nameCode = name && (BY_NAME[name[1].toLowerCase()] || BY_NAME[name[1].toLowerCase().split(" ")[0]]);
        if (code && STATES[code[1]]) { if (code[1] === p.state || terms.includes(code[1].toLowerCase())) return true; continue; }
        const nextPiece = after.split(/[,;|]/)[1] || "";
        const said = pieceCountry(nextPiece);
        if (said && said !== "United States") continue;   // "Paris, France" is not Paris, TX
        if (nameCode && !ALIASES[name[1].toLowerCase()]) { if (nameCode === p.state) return true; continue; }
        // Nothing written next to it (e.g. "NYC", "Paris"): a well-known city counts for its own country only.
        if (KNOWN_CITY[p.city] && KNOWN_CITY[p.city] !== "United States") continue;
        return true;
      }
    }
    return false;
  }

  // Empty list matches everything.
  function matches(location, places) {
    return !places.length || places.some((p) => matchOne(location, p));
  }

  globalThis.RadarPlaces = { parse, matches, countryOf };
})();
