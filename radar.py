"""Job Radar: watches company job boards and alerts you when a matching job is posted.

Sources it understands (all are free, public job feeds):
  - Greenhouse       boards-api.greenhouse.io
  - Lever            api.lever.co
  - Ashby            api.ashbyhq.com
  - SmartRecruiters  api.smartrecruiters.com
  - Simplify-style GitHub listings.json (community internship / new-grad lists)
  - Adzuna search    api.adzuna.com (optional, needs a free API key)

It never submits applications. It finds new posts fast and pings your phone.

Usage:
  python radar.py              check once, alert on new matches
  python radar.py --dry-run    check once, print matches, send nothing, save nothing
  python radar.py --check      test that every board in config.toml can be reached
  python radar.py --export site/jobs.json   write every job for the search page
  python radar.py --search "robotics" --type internship --where boston
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
USER_AGENT = "job-radar/1.0 (personal job alert tool)"


# ---------------------------------------------------------------- data model
@dataclass
class Job:
    uid: str                    # unique across all sources, e.g. "greenhouse:stripe:12345"
    company: str
    title: str
    url: str
    location: str = ""
    employment: str = ""        # what the board says: "Intern", "Part-time", ...
    terms: list[str] = field(default_factory=list)   # e.g. ["Summer 2027"]
    posted: float | None = None  # unix seconds, if the board gives it
    source: str = ""            # where it came from, e.g. "Stripe (greenhouse)"

    def text(self) -> str:
        """Everything we match keywords against, lowercased."""
        # "full_time" / "FullTime" style values become words we can match.
        emp = self.employment.replace("_", " ")
        return " ".join([self.title, emp, " ".join(self.terms)]).lower()


# ---------------------------------------------------------------- http
def get_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_json(url: str, body: dict, timeout: int = 20, headers: dict | None = None):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                                          "Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------- parsers
# Each parser turns one board's raw JSON into a list of Job. They are kept
# separate from the network code so they can be tested with saved data.
def _iso_to_unix(s: str | None) -> float | None:
    if not s:
        return None
    from datetime import datetime
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_greenhouse(data: dict, company: str, board: str) -> list[Job]:
    jobs = []
    for j in data.get("jobs", []):
        jobs.append(Job(
            uid=f"greenhouse:{board}:{j['id']}",
            company=company,
            title=j.get("title", ""),
            url=j.get("absolute_url", ""),
            location=(j.get("location") or {}).get("name", ""),
            posted=_iso_to_unix(j.get("first_published") or j.get("updated_at")),
        ))
    return jobs


def parse_lever(data: list, company: str, board: str) -> list[Job]:
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        created = j.get("createdAt")
        jobs.append(Job(
            uid=f"lever:{board}:{j['id']}",
            company=company,
            title=j.get("text", ""),
            url=j.get("hostedUrl", ""),
            location=cats.get("location", "") or "",
            employment=cats.get("commitment", "") or "",
            posted=created / 1000 if isinstance(created, (int, float)) else None,
        ))
    return jobs


def parse_ashby(data: dict, company: str, board: str) -> list[Job]:
    jobs = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        jobs.append(Job(
            uid=f"ashby:{board}:{j['id']}",
            company=company,
            title=j.get("title", ""),
            url=j.get("jobUrl", "") or j.get("applyUrl", ""),
            location=j.get("location", "") or "",
            employment=j.get("employmentType", "") or "",
            posted=_iso_to_unix(j.get("publishedAt")),
        ))
    return jobs


def parse_smartrecruiters(data: dict, company: str, board: str) -> list[Job]:
    jobs = []
    for j in data.get("content", []):
        loc = j.get("location") or {}
        where = loc.get("fullLocation") or ", ".join(
            x for x in (loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()) if x)
        if loc.get("remote") and "remote" not in where.lower():
            where = (where + " (Remote)").strip()
        jobs.append(Job(
            uid=f"smartrecruiters:{board}:{j['id']}",
            company=company,
            title=j.get("name", ""),
            url=f"https://jobs.smartrecruiters.com/{board}/{j['id']}",
            location=where,
            employment=(j.get("typeOfEmployment") or {}).get("label", "") or "",
            posted=_iso_to_unix(j.get("releasedDate")),
        ))
    return jobs


def _workday_posted(text: str | None, now: float | None = None) -> float | None:
    """'Posted Today' / 'Posted Yesterday' / 'Posted 3 Days Ago' / 'Posted 30+ Days Ago' -> unix seconds."""
    if not text:
        return None
    now = now if now is not None else time.time()
    t = text.lower()
    if "today" in t:
        return now
    if "yesterday" in t:
        return now - 86400
    m = re.search(r"(\d+)\+?\s*day", t)
    return now - int(m.group(1)) * 86400 if m else None


# Countries Workday sites commonly write before or after the city.
_WD_COUNTRIES = {c.lower(): c for c in [
    "India", "Israel", "Japan", "China", "Canada", "Mexico", "Brazil", "Germany", "France", "United Kingdom", "UK",
    "Ireland", "Netherlands", "Spain", "Italy", "Poland", "Singapore", "Australia", "Taiwan", "Korea", "South Korea",
    "Switzerland", "Sweden", "Denmark", "Finland", "Norway", "Belgium", "Austria", "Czech Republic", "Czechia",
    "Romania", "Philippines", "Vietnam", "Thailand", "Malaysia", "Indonesia", "Argentina", "Chile", "Colombia",
    "Costa Rica", "Portugal", "Hungary", "Greece", "Turkey", "United Arab Emirates", "UAE", "Saudi Arabia", "Egypt",
    "South Africa", "Nigeria", "Kenya", "New Zealand", "Hong Kong", "Peru", "Puerto Rico"]}


_US_STATES = {n.lower(): c for c, n in {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming"}.items()}


def _us_state_city(words: list[str]) -> str | None:
    """['Arizona', 'Phoenix'] / ['New', 'Mexico', 'Albuquerque'] / ['CA', 'Santa', 'Clara'] -> 'City, ST'."""
    for n in (3, 2, 1):
        if len(words) > n:
            head = " ".join(words[:n])
            code = head if n == 1 and re.fullmatch(r"[A-Z]{2}", head) and head.lower() in {v.lower() for v in _US_STATES.values()} else _US_STATES.get(head.lower())
            if code:
                return " ".join(words[n:]) + ", " + code
    return None


_US_NAMES = ("united states", "united states of america", "usa", "us")


def tidy_location(loc: str) -> str:
    """One US place in the usual 'City, ST' form, whatever the board wrote:
    'New York, New York, United States' / 'New York - New York' / 'Kansas City, Missouri'.
    Anything else (other countries, lists of cities) is left alone."""
    loc = (loc or "").strip()
    if ";" in loc:                                  # "New York, New York, United States; Austin, Texas"
        return "; ".join(tidy_location(x) for x in loc.split(";") if x.strip())
    if not loc or re.search(r"[|/]", loc):
        return loc
    loc = re.sub(r"^[A-Z]{3}\s+-\s+", "", loc)                    # "JPN - Tokyo, Japan"
    more = re.search(r"\s*\(\+\d+ more\)$", loc)
    tail = more.group(0) if more else ""
    core = loc[: len(loc) - len(tail)]
    parts = [x.strip() for x in core.split(",") if x.strip()]
    us = bool(parts) and parts[-1].lower() in _US_NAMES
    if us:
        parts = parts[:-1]
    if len(parts) == 1 and " - " in parts[0]:                 # "New York - Pearl River"
        a, b = [x.strip() for x in parts[0].split(" - ", 1)]
        if a.lower() in _US_STATES and (a.lower() != "georgia" or us):
            return f"{b}, {_US_STATES[a.lower()]}" + tail
    if len(parts) == 2:
        st = parts[1].lower()
        # Georgia is also a country: only treat it as the state when the post says United States.
        if st in _US_STATES and (st != "georgia" or us):
            return f"{parts[0]}, {_US_STATES[st]}" + tail
        if re.fullmatch(r"[A-Z]{2}", parts[1]):
            return f"{parts[0]}, {parts[1]}" + tail
    if len(parts) == 1 and parts[0].startswith("United States "):  # "United States New York New York City"
        fixed = _us_state_city(parts[0].split()[2:])
        if fixed:
            return fixed + tail
    if len(parts) == 1 and not us and parts[0].lower() not in _US_STATES:
        words = parts[0].split()
        for n in (3, 2, 1):                                     # "Purchase New York"
            st = " ".join(words[-n:]).lower()
            # Skip names that end cities too: Fort Washington, West Virginia, Georgia (country).
            if len(words) > n and st in _US_STATES and st not in ("georgia", "washington", "virginia"):
                return f"{' '.join(words[:-n])}, {_US_STATES[st]}" + tail
    return loc


def _city_country(words: list[str]) -> str:
    """['Bangalore', 'India'] or ['Japan', 'Tokyo'] -> 'Bangalore, India' / 'Tokyo, Japan'."""
    for n in (3, 2, 1):
        if len(words) > n:
            tail, head = " ".join(words[-n:]), " ".join(words[:n])
            if tail.lower() in _WD_COUNTRIES:
                return " ".join(words[:-n]) + ", " + _WD_COUNTRIES[tail.lower()]
            if head.lower() in _WD_COUNTRIES:
                return " ".join(words[n:]) + ", " + _WD_COUNTRIES[head.lower()]
    return " ".join(words)


def _workday_location(text: str, path: str) -> str:
    """'5 Locations' says nothing, so use the main location in the job link
    ('/job/US-CA-Santa-Clara/...' -> 'Santa Clara, CA (+4 more)')."""
    text = re.sub(r"^(?:USA|US|United States)\s+-\s+", "", (text or "").strip())   # "USA - Hazelwood, MO"
    text = re.sub(r"\b(\w+) \1\b", r"\1", text)                                    # "Shanghai Shanghai, China"
    m = re.fullmatch(r"(\d+) Locations?", text)
    if not m:
        d = re.fullmatch(r"([A-Za-z][A-Za-z .'-]*?)-([A-Z]{2})", text)                    # "Oak Bluffs-MA"
        if d:
            return f"{d.group(1).strip()}, {d.group(2)}"
        # Street address: "1100 SW 57th St, Topeka,KS 66609-1261" -> "Topeka, KS"
        a = re.search(r",\s*([A-Za-z][A-Za-z .'-]+?),\s*([A-Z]{2})\s*\d{5}", text)
        if a:
            return f"{a.group(1).strip()}, {a.group(2)}"
        # Country first: "US, CA, Santa Clara" -> "Santa Clara, CA"
        u = re.fullmatch(r"(?:US|USA|United States)\s*[,-]\s*([A-Za-z ]+?)\s*[,-]\s*(.+)", text)
        if u:
            code = u.group(1) if re.fullmatch(r"[A-Z]{2}", u.group(1)) else _US_STATES.get(u.group(1).lower())
            if code:
                return f"{u.group(2).strip()}, {code}"
        # "Japan - Tokyo", "Israel, Yokneam" -> "Tokyo, Japan", "Yokneam, Israel"
        pieces = [x.strip() for x in re.split(r"\s*[,-]\s+|\s+-\s*", text) if x.strip()]
        if len(pieces) == 2 and pieces[0].lower() in _WD_COUNTRIES and pieces[1].lower() not in _WD_COUNTRIES:
            return f"{pieces[1]}, {_WD_COUNTRIES[pieces[0].lower()]}"
        return text
    slug = (path.split("/job/", 1)[1].split("/", 1)[0] if "/job/" in path else "")
    parts = [x for x in slug.split("-") if x]
    if len(parts) >= 4 and parts[:2] == ["United", "States"]:
        parts = ["US"] + parts[2:]                                     # United-States-New-York-New-York-City
    if len(parts) >= 3 and parts[0] in ("US", "USA"):
        main = _us_state_city(parts[1:]) or " ".join(parts[1:])        # US-CA-Santa-Clara, US-Arizona-Phoenix
    else:
        main = _city_country(parts)
    more = int(m.group(1)) - 1
    return (main + (f" (+{more} more)" if more > 0 else "")) if main else text


def parse_workday(data: dict, company: str, base: str, now: float | None = None) -> list[Job]:
    """One page from a Workday careers site (base = 'https://x.wd5.myworkdayjobs.com/Site')."""
    tenant = urllib.parse.urlparse(base).hostname.split(".")[0]
    out = []
    for p in data.get("jobPostings", []):
        path = p.get("externalPath") or ""
        if not path or not p.get("title"):
            continue
        req_id = (p.get("bulletFields") or [path.rsplit("_", 1)[-1]])[0]
        out.append(Job(
            uid=f"workday:{tenant}:{req_id}",
            company=company,
            title=p["title"].strip(),
            url=base.rstrip("/") + path,
            location=_workday_location(p.get("locationsText", ""), path),
            posted=_workday_posted(p.get("postedOn"), now),
        ))
    return out


ADZUNA_COUNTRIES = {"gb": "United Kingdom", "us": "United States", "at": "Austria", "au": "Australia",
                    "be": "Belgium", "br": "Brazil", "ca": "Canada", "ch": "Switzerland", "de": "Germany",
                    "es": "Spain", "fr": "France", "in": "India", "it": "Italy", "mx": "Mexico",
                    "nl": "Netherlands", "nz": "New Zealand", "pl": "Poland", "sg": "Singapore",
                    "za": "South Africa"}
def _adzuna_location(loc: dict, country: str) -> str:
    """Adzuna gives area = [country, region, ..., town]. Make 'Austin, TX' or 'Leeds, United Kingdom'."""
    area = [a for a in (loc.get("area") or []) if a]
    name = loc.get("display_name", "")
    if len(area) < 2:
        return name or ADZUNA_COUNTRIES.get(country, "")
    town = area[-1]
    if country == "us":
        code = _US_STATES.get(area[1].lower())
        if not code:
            return name
        return f"{town}, {code}" if len(area) > 2 else area[1]          # just a state: "Texas"
    if country == "ca" and len(area) > 2:
        return f"{town}, {area[1]}, Canada"
    return f"{town}, {ADZUNA_COUNTRIES.get(country, area[0])}"


def parse_adzuna(data: dict, search_name: str, country: str = "us") -> list[Job]:
    """Adzuna search results (an aggregator of many job sites)."""
    jobs = []
    emp_words = {"full_time": "Full-time", "part_time": "Part-time",
                 "contract": "Contract", "permanent": "Full-time"}
    for j in data.get("results", []):
        emp = [emp_words.get(j.get(k) or "", "") for k in ("contract_time", "contract_type")]
        jobs.append(Job(
            uid=f"adzuna:{j['id']}",
            company=(j.get("company") or {}).get("display_name", ""),
            title=j.get("title", ""),
            url=j.get("redirect_url", ""),
            location=_adzuna_location(j.get("location") or {}, country),
            employment=" ".join(dict.fromkeys(e for e in emp if e)),
            posted=_iso_to_unix(j.get("created")),
            source=f"Adzuna: {search_name}",
        ))
    return jobs


def parse_listings(data: list, source_name: str, employment: str = "Intern") -> list[Job]:
    """Simplify-style listings.json used by community GitHub job lists."""
    jobs = []
    for j in data:
        if j.get("active") is False or j.get("is_visible") is False:
            continue
        locs = j.get("locations") or []
        jobs.append(Job(
            uid=f"list:{source_name}:{j.get('id') or j.get('url')}",
            company=j.get("company_name", ""),
            title=j.get("title", ""),
            url=j.get("url", ""),
            location=", ".join(locs) if isinstance(locs, list) else str(locs),
            employment=employment,   # whole list is one kind: "Intern" or "Full-time"
            terms=[t for t in (j.get("terms") or []) if t and t != "N/A"],
            posted=j.get("date_posted"),
            source=source_name,
        ))
    return jobs


BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{board}/postings?limit=100&offset={offset}",
}
PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby,
           "smartrecruiters": parse_smartrecruiters}


WORKDAY_HEADERS = {
    # Workday turns away requests that don't look like a browser.
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "en-US",
}


def workday_api(url: str) -> tuple[str, str]:
    """'https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite' ->
    (base for job links, jobs API endpoint)."""
    u = urllib.parse.urlparse(url)
    tenant = u.hostname.split(".")[0]
    segs = [x for x in u.path.split("/") if x and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", x)]
    if not segs:
        raise ValueError(f"Workday url needs the site name, e.g. https://{u.hostname}/SiteName")
    site = segs[0]
    return f"https://{u.hostname}/{site}", f"https://{u.hostname}/wday/cxs/{tenant}/{site}/jobs"


_WORKDAY_LOCK = threading.Lock()   # one Workday site at a time: they share rate limits


def fetch_workday(c: dict) -> list[Job]:
    """Pages of 20, newest first, with a pause between pages (Workday rate-limits), up to max_jobs.
    If Workday says 'too many requests' partway through, keep the pages already read."""
    with _WORKDAY_LOCK:
        return _fetch_workday(c)


def _fetch_workday(c: dict) -> list[Job]:
    base, api = workday_api(c["url"])
    cap = int(c.get("max_jobs", 200))      # newest first, so 200 covers recent postings
    jobs, offset, total = [], 0, None
    while offset < cap:
        for attempt in range(4):
            try:
                data = post_json(api, {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": ""},
                                 headers=WORKDAY_HEADERS)
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 3:
                    if jobs and e.code == 429:
                        return jobs
                    raise
                time.sleep(4 * 2 ** attempt)      # too many requests: wait 4, 8, 16 s and retry
        page = parse_workday(data, c.get("name", base), base)
        jobs += page
        offset += 20
        if total is None:
            total = int(data.get("total") or 0)    # only the first page reports the total
        if not data.get("jobPostings") or offset >= total:
            break
        time.sleep(1.0)
    return jobs


def fetch_company(c: dict) -> list[Job]:
    ats = c["ats"].lower()
    if ats == "workday":
        jobs = fetch_workday(c)
        for j in jobs:
            j.source = f"{c.get('name')} (workday)"
        return jobs
    board = urllib.parse.quote(c["board"])
    name = c.get("name", c["board"])
    if ats == "smartrecruiters":
        # Paged 100 at a time. Big employers have thousands, so cap it.
        jobs, offset, cap = [], 0, int(c.get("max_jobs", 500))
        while offset < cap:
            data = get_json(BOARD_URLS[ats].format(board=board, offset=offset))
            page = parse_smartrecruiters(data, name, c["board"])
            jobs += page
            offset += 100
            if len(page) < 100 or offset >= data.get("totalFound", 0):
                break
    else:
        jobs = PARSERS[ats](get_json(BOARD_URLS[ats].format(board=board)), name, c["board"])
    for j in jobs:
        j.source = f"{name} ({ats})"
    return jobs


def fetch_list(src: dict) -> list[Job]:
    return parse_listings(get_json(src["url"]), src.get("name", "list"), src.get("employment", "Intern"))


ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"


def adzuna_keys() -> tuple[str, str] | None:
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    return (app_id, app_key) if app_id and app_key else None


def fetch_search(src: dict) -> list[Job]:
    """One saved Adzuna search. Skipped (returns []) when no API key is set."""
    keys = adzuna_keys()
    if not keys:
        return []
    jobs = []
    for page in range(1, int(src.get("pages", 1)) + 1):
        q = {"app_id": keys[0], "app_key": keys[1], "results_per_page": 50,
             "what": src.get("what", ""), "where": src.get("where", ""),
             "max_days_old": src.get("max_days_old", 7), "sort_by": "date",
             "content-type": "application/json"}
        if src.get("type") in ("full_time", "part_time", "contract", "permanent"):
            q[src["type"]] = 1
        url = ADZUNA_URL.format(country=src.get("country", "us"), page=page)
        page_jobs = parse_adzuna(get_json(url + "?" + urllib.parse.urlencode({k: v for k, v in q.items() if v != ""})),
                                 src.get("name", src.get("what", "search")), src.get("country", "us"))
        jobs += page_jobs
        if len(page_jobs) < 50:
            break
    return jobs


# ---------------------------------------------------------------- filtering
# Words that tell us what kind of job a posting is.
TYPE_WORDS = {
    "internship": ["intern", "internship", "co-op", "coop", "co op"],
    "part-time": ["part-time", "part time", "parttime"],
    "full-time": ["full-time", "full time", "fulltime", "new grad", "new graduate", "entry level",
                  "permanent"],
    "contract": ["contract", "contractor", "temporary", "temp", "freelance", "seasonal"],
}


def _has_word(text: str, word: str) -> bool:
    # word boundaries so "intern" matches "Intern," but not "internal"
    return re.search(r"(?<![a-z])" + re.escape(word.lower()) + r"(?![a-z])", text) is not None


def job_type_of(job: Job) -> set[str]:
    t = job.text()
    found = {kind for kind, words in TYPE_WORDS.items() if any(_has_word(t, w) for w in words)}
    return found


def matches(job: Job, f: dict) -> tuple[bool, str]:
    """Return (is_match, note). The note explains anything the user should double-check."""
    text = job.text()
    note = ""

    # 1. Job type
    wanted_types = [t.lower() for t in f.get("job_types", [])]
    if wanted_types:
        types = job_type_of(job)
        if not types & set(wanted_types):
            return False, ""

    # 2. Role keywords (any one is enough)
    roles = f.get("role_keywords", [])
    if roles and not any(_has_word(text, r) for r in roles):
        return False, ""

    # 3. Words that rule a job out
    if any(_has_word(text, x) for x in f.get("exclude_keywords", [])):
        return False, ""

    # 4. Term, e.g. "Summer 2027"
    terms = [t.lower() for t in f.get("terms", [])]
    if terms:
        text_n = re.sub(r"\s+", " ", text)
        if not any(t in text_n for t in terms):
            wanted_years = set(re.findall(r"20\d\d", " ".join(terms)))
            # Post names a different season+year (e.g. "Fall 2026")? Skip it.
            if re.search(r"\b(spring|summer|fall|autumn|winter)\s*20\d\d\b", text_n):
                return False, ""
            # Post names only a year; skip if it is not a year we want.
            title_years = set(re.findall(r"\b20\d\d\b", job.title))
            if title_years and not title_years & wanted_years:
                return False, ""
            if f.get("require_term", False):
                return False, ""
            note = "season not stated in post" if title_years else "term not stated in post"

    # 5. Location
    locs = [l.lower() for l in f.get("locations", [])]
    if locs:
        loc = job.location.lower()
        if loc and not any(l in loc for l in locs):
            return False, ""

    # 6. Too old (protects against a flood of old posts from big lists)
    max_age = f.get("max_age_days")
    if max_age and job.posted and job.posted < time.time() - max_age * 86400:
        return False, ""

    return True, note


# ---------------------------------------------------------------- state
def load_seen(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {}


def save_seen(path: Path, seen: dict, keep_days: int = 120):
    cutoff = time.time() - keep_days * 86400
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=0, sort_keys=True))


# ---------------------------------------------------------------- alerts
def send_ntfy(topic: str, job: Job, note: str, server: str = "https://ntfy.sh"):
    lines = [job.company + (" · " + job.location if job.location else "")]
    if note:
        lines.append("Check: " + note)
    lines.append(job.url)
    body = "\n".join(lines).encode("utf-8")
    headers = {
        "Title": f"New: {job.title}"[:200].encode("utf-8"),
        "Click": job.url,
        "Tags": "briefcase",
        "Priority": "high",
        "User-Agent": USER_AGENT,
    }
    req = urllib.request.Request(f"{server.rstrip('/')}/{topic}", data=body, headers=headers, method="POST")
    urllib.request.urlopen(req, timeout=15).read()


def send_discord(webhook: str, job: Job, note: str):
    msg = f"**New: {job.title}**\n{job.company}" + (f" · {job.location}" if job.location else "")
    if note:
        msg += f"\n_Check: {note}_"
    msg += f"\n{job.url}"
    req = urllib.request.Request(
        webhook, data=json.dumps({"content": msg}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT}, method="POST")
    urllib.request.urlopen(req, timeout=15).read()


def alert(job: Job, note: str):
    """Send to every alert channel that is set up. Prints always."""
    print(f"  NEW  {job.company} | {job.title} | {job.location} | {job.url}" + (f"  ({note})" if note else ""))
    topic = os.environ.get("NTFY_TOPIC")
    hook = os.environ.get("DISCORD_WEBHOOK")
    if topic:
        send_ntfy(topic, job, note, os.environ.get("NTFY_SERVER", "https://ntfy.sh"))
    if hook:
        send_discord(hook, job, note)


# ---------------------------------------------------------------- main
NET_ERRORS = (urllib.error.URLError, ValueError, KeyError, TimeoutError, OSError)


def company_key(c: dict) -> str:
    return f"{c['ats'].lower()}:{c.get('board') or c.get('url')}"


def refresh_minutes(c: dict) -> int:
    """How often a source is re-read. Workday sites are rate-limited, so hourly by default;
    Adzuna searches every 6 hours (the free plan allows about 2,500 requests a month)."""
    if "ats" not in c:
        return int(c.get("every_minutes", 360))
    return int(c.get("every_minutes", 60 if c["ats"].lower() == "workday" else 0))


def _pick_due(items: list[dict], cache: dict, now: float, key, limit: int) -> set[str]:
    """Keys of the slow sources to refresh this run: the ones that have waited longest."""
    due = [c for c in items if refresh_minutes(c)
           and now - (cache.get(key(c)) or {}).get("fetched", 0) >= refresh_minutes(c) * 60]
    due.sort(key=lambda c: (cache.get(key(c)) or {}).get("fetched", 0))
    return {key(c) for c in due[:limit]}


def _cached_fetch(c: dict, key: str, fetch, cache: dict | None, allowed: set | None, now: float, label: str):
    """Fetch one source, or reuse its cached results. Returns (jobs, error or None)."""
    hit = (cache or {}).get(key)
    slow = refresh_minutes(c)
    fresh = hit and now - hit["fetched"] < slow * 60
    if fresh or (allowed is not None and slow and key not in allowed):
        return ([Job(**d) for d in hit["jobs"]] if hit else []), None
    try:
        found = fetch(c)
        if cache is not None and slow:
            cache[key] = {"fetched": now, "jobs": [asdict(j) for j in found]}
        return found, None
    except NET_ERRORS as e:
        if hit:
            return [Job(**d) for d in hit["jobs"]], f"{label}: {e} (showing last good results)"
        return [], f"{label}: {e}"


def collect(cfg: dict, cache: dict | None = None) -> tuple[list[Job], list[str]]:
    """Read every source. With a cache (dict kept between runs), boards with
    every_minutes reuse their last results until due, and a board that fails
    falls back to its last good results instead of disappearing."""
    jobs, errors = [], []
    now = time.time()
    companies = cfg.get("companies", [])

    # Slow sources (Workday, Adzuna) are spread out: each run refreshes only the few that
    # have waited longest; the rest show their last results.
    searches = cfg.get("searches", []) if adzuna_keys() else []
    search_key = lambda s: f"search:{s.get('country', 'us')}:{s.get('name')}"
    allowed = None
    if cache is not None:
        allowed = _pick_due(companies, cache, now, company_key, int(cfg.get("slow_boards_per_run", 3)))
        allowed |= _pick_due(searches, cache, now, search_key, int(cfg.get("searches_per_run", 2)))

    # Company boards are fetched 8 at a time (there are dozens); results keep config order.
    def one(c):
        return _cached_fetch(c, company_key(c), fetch_company, cache, allowed, now,
                             f"{c.get('name', c.get('board'))} ({c.get('ats')})")
    with ThreadPoolExecutor(max_workers=8) as pool:
        for found, err in pool.map(one, companies):
            jobs += found
            if err:
                errors.append(err)
    for s in cfg.get("lists", []):
        try:
            jobs += fetch_list(s)
        except NET_ERRORS as e:
            errors.append(f"list {s.get('name')}: {e}")
    for s in searches:
        found, err = _cached_fetch(s, search_key(s), fetch_search, cache, allowed, now, f"search {s.get('name')}")
        jobs += found
        if err:
            errors.append(err)
    # The same job can appear twice (e.g. two overlapping searches).
    unique = {}
    for j in jobs:
        j.location = tidy_location(j.location)
        unique.setdefault(j.uid, j)
    return list(unique.values()), errors


def source_key(uid: str) -> str:
    """'greenhouse:stripe:123' -> 'greenhouse:stripe'. Used to spot newly added sources."""
    return uid.rsplit(":", 1)[0]


def run(cfg: dict, seen_path: Path, dry_run: bool = False, site: Path | None = None) -> int:
    cache_path = seen_path.parent / "cache.json"
    try:
        cache = json.loads(cache_path.read_text())
    except (OSError, ValueError):
        cache = {}
    jobs, errors = collect(cfg, cache)
    if not dry_run:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache))
    for e in errors:
        print("  WARN could not read", e, file=sys.stderr)

    f = cfg.get("filters", {})
    # No alert service set up? Then just record when each job first appeared
    # (the website uses that to show the newest jobs).
    channels = bool(os.environ.get("NTFY_TOPIC") or os.environ.get("DISCORD_WEBHOOK"))
    seen = load_seen(seen_path)
    # A source we've never seen before (first run ever, or a company you just
    # added) is saved quietly, so adding a company doesn't flood your phone.
    known_sources = {source_key(k) for k in seen}
    now = time.time()
    first_seen = sum(1 for j in jobs if j.uid not in seen)
    new_hits = 0
    max_alerts = cfg.get("max_alerts_per_run", 15)

    for job in jobs:
        if job.uid in seen:
            continue
        ok, note = matches(job, f)
        if ok:
            if dry_run:
                print(f"  MATCH {job.company} | {job.title} | {job.location} | {job.url}" + (f"  ({note})" if note else ""))
                new_hits += 1
            elif not channels:
                pass
            elif source_key(job.uid) not in known_sources and not cfg.get("alert_on_first_run", False):
                # First run: remember what is already open so you are not flooded.
                print(f"  (first run, saved without alert) {job.company} | {job.title}")
            elif new_hits < max_alerts:
                try:
                    alert(job, note)
                except urllib.error.URLError as e:
                    print("  WARN alert failed, will retry next run:", e, file=sys.stderr)
                    continue       # leave unseen so we try again
                new_hits += 1
            else:
                continue           # over the cap: leave unseen, alert next run
        seen[job.uid] = now        # mark everything we looked at, match or not

    print(f"Checked {len(jobs)} posts from {len(cfg.get('companies', []))} boards, "
          f"{len(cfg.get('lists', []))} lists and {len(cfg.get('searches', []))} searches. "
          f"New matches: {new_hits}.")
    if not dry_run:
        save_seen(seen_path, seen)
    if site:
        write_export(cfg, jobs, errors, site, seen)
    write_summary(cfg, jobs, errors, first_seen)
    return 0


def write_summary(cfg: dict, jobs: list[Job], errors: list[str], first_seen: int) -> None:
    """Per-source counts and failures: printed, and shown on the GitHub Actions run page."""
    by_source: dict[str, int] = {}
    for j in jobs:
        by_source[j.source or "?"] = by_source.get(j.source or "?", 0) + 1
    lines = [f"Jobs: {len(jobs)} ({first_seen} new this run) from {len(by_source)} sources. Failed: {len(errors)}."]
    lines += [f"  {n:6d}  {name}" for name, n in sorted(by_source.items(), key=lambda kv: -kv[1])]
    lines += [f"  FAILED  {e}" for e in errors]
    if not adzuna_keys() and cfg.get("searches"):
        lines.append("  (Adzuna searches skipped: ADZUNA_APP_ID / ADZUNA_APP_KEY not set)")
    print("\n".join(lines))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    md = [f"### Radar run: {len(jobs):,} jobs, {first_seen:,} new, {len(errors)} failed", ""]
    if errors:
        md += ["**Failed sources**", ""] + [f"- {e}" for e in errors] + [""]
    if not adzuna_keys() and cfg.get("searches"):
        md += ["_Adzuna searches skipped: no API key set._", ""]
    md += ["| Jobs | Source |", "|---:|---|"] + [f"| {n:,} | {name} |" for name, n in sorted(by_source.items(), key=lambda kv: -kv[1])]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")


def check_boards(cfg: dict) -> int:
    bad = 0
    for c in cfg.get("companies", []):
        try:
            n = len(fetch_company(c))
            print(f"  OK   {c['name']:<20} {c['ats']}:{c.get('board') or c.get('url')}  ({n} open jobs)")
        except Exception as e:  # noqa: BLE001 - report every failure
            bad += 1
            print(f"  FAIL {c.get('name'):<20} {c.get('ats')}:{c.get('board') or c.get('url')}  {e}")
    for s in cfg.get("lists", []):
        try:
            print(f"  OK   list {s['name']}  ({len(fetch_list(s))} listings)")
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"  FAIL list {s.get('name')}  {e}")
    for s in cfg.get("searches", []):
        if not adzuna_keys():
            print(f"  SKIP search {s.get('name')}  (set ADZUNA_APP_ID and ADZUNA_APP_KEY to use it)")
            continue
        try:
            print(f"  OK   search {s['name']}  ({len(fetch_search(s))} results)")
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"  FAIL search {s.get('name')}  {e}")
    return 1 if bad else 0


# ---------------------------------------------------------------- search page
def job_types_for_display(job: Job) -> list[str]:
    types = job_type_of(job)
    return sorted(types) if types else ["unspecified"]


def export_jobs(cfg: dict, out: Path) -> int:
    """Fetch everything and write it for the search page. Sends no alerts."""
    jobs, errors = collect(cfg)
    for e in errors:
        print("  WARN could not read", e, file=sys.stderr)
    write_export(cfg, jobs, errors, out, load_seen(HERE / "state" / "seen.json"))
    return 0


def write_export(cfg: dict, jobs: list[Job], errors: list[str], out: Path, seen: dict | None = None) -> None:
    """Write every current job (not just alert matches) as JSON for the search page."""
    max_age = cfg.get("export_max_age_days", 60)
    cutoff = time.time() - max_age * 86400
    seen = seen or {}
    rows = []
    for j in jobs:
        if j.posted and j.posted < cutoff:
            continue
        found = seen.get(j.uid)
        rows.append({
            "id": j.uid, "title": j.title, "company": j.company, "location": j.location,
            "url": j.url, "types": job_types_for_display(j), "terms": j.terms,
            "posted": int(j.posted) if j.posted else None, "source": j.source,
            "found": int(found) if found else None,   # when the radar first saw it
        })
    rows.sort(key=lambda r: r["posted"] or r["found"] or 0, reverse=True)
    payload = {
        "generated": int(time.time()),
        "sources": sorted({r["source"] for r in rows}),
        "errors": errors,
        "alert_filters": cfg.get("filters", {}),
        "jobs": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, separators=(",", ":")))
    print(f"Exported {len(rows)} jobs to {out} ({out.stat().st_size // 1024} KB).")


def search(cfg: dict, words: str, types: list[str], where: str, limit: int = 50) -> int:
    """Quick search from the terminal, ignoring your alert settings."""
    jobs, errors = collect(cfg)
    for e in errors:
        print("  WARN could not read", e, file=sys.stderr)
    f = {"job_types": types, "locations": [where] if where else []}
    want = [w for w in words.lower().split() if w]
    hits = [j for j in jobs if matches(j, f)[0]
            and all(w in (j.title + " " + j.company).lower() for w in want)
            and (not where or where.lower() in j.location.lower())]
    hits.sort(key=lambda j: j.posted or 0, reverse=True)
    for j in hits[:limit]:
        print(f"  {j.company} | {j.title} | {j.location or '-'} | {', '.join(job_types_for_display(j))} | {j.url}")
    print(f"{len(hits)} jobs found" + (f" (showing newest {limit})" if len(hits) > limit else "") + ".")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--state", default=str(HERE / "state" / "seen.json"))
    ap.add_argument("--dry-run", action="store_true", help="print matches; send and save nothing")
    ap.add_argument("--check", action="store_true", help="test that every board can be reached")
    ap.add_argument("--export", metavar="PATH", help="only write all current jobs as JSON for the search page")
    ap.add_argument("--site", metavar="PATH", help="during a normal run, also write the search page's jobs JSON")
    ap.add_argument("--search", metavar="WORDS", help="search all sources for words in the title or company")
    ap.add_argument("--type", action="append", default=[],
                    choices=["internship", "part-time", "full-time", "contract"], help="with --search")
    ap.add_argument("--where", default="", help="with --search: location text, e.g. boston or remote")
    a = ap.parse_args(argv)

    with open(a.config, "rb") as fh:
        cfg = tomllib.load(fh)
    if a.check:
        return check_boards(cfg)
    if a.export:
        return export_jobs(cfg, Path(a.export))
    if a.search is not None:
        return search(cfg, a.search, a.type, a.where)
    return run(cfg, Path(a.state), dry_run=a.dry_run, site=Path(a.site) if a.site else None)


if __name__ == "__main__":
    sys.exit(main())
