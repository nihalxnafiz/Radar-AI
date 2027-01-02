"""Job Radar: watches company job boards and alerts you when a matching job is posted.

Sources it understands (all are free, public job feeds):
  - Greenhouse       boards-api.greenhouse.io
  - Lever            api.lever.co
  - Ashby            api.ashbyhq.com
  - SmartRecruiters  api.smartrecruiters.com
  - Workable         www.workable.com/api/accounts (public published-jobs endpoint)
  - Pinpoint         <company>.pinpointhq.com/postings.json (public job feed)
  - Simplify-style GitHub listings.json (community internship / new-grad lists)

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
    sponsor: str = ""           # visa sponsorship: "no", "yes", or "" (the post doesn't say)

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


# ---------------------------------------------------------------- visa sponsorship
# Only what the post itself says: "no" (won't sponsor / citizens only), "yes" (offers
# sponsorship), or "" when it doesn't say. Read from the job description.
_SPONSOR_NO = re.compile(
    r"(unable|not able|cannot|can't|can ?not|will not|won't|do not|does not|don't|not in a position)"
    r"( to)?( currently)?( provide| offer| support| consider| pursue)?[\w ,/-]{0,60}?sponsor"
    r"|sponsorship[\w ,/()-]{0,40}?\b(is|are|will be|is currently)? ?(not |un)(available|provided|offered|possible)"
    r"|(ineligible|not (be )?(eligible|available)) for [\w /-]{0,30}?sponsor"
    r"|\bno (visa |immigration |employment |h-?1b )?sponsorship"
    r"|without (the need for |requiring |any )?(current or future |present or future |future )?"
    r"(visa |employer |employment |company |immigration )?sponsorship"
    r"|not (be )?eligible for (visa |immigration )?sponsorship"
    r"|(require|need)s? (visa |employer |employment |immigration |work )?sponsorship[^.]{0,80}"
    r"(not (be )?(eligible|considered)|ineligible|cannot|unable)"
    r"|u\.?s\.? citizenship (is )?required|must be (a )?u\.?s\.? citizen|(only|must be) (open to )?u\.?s\.? citizens"
    r"|(active|current|ability to obtain|eligible (to|for)|must (hold|have|obtain))[\w ]{0,20}(security )?clearance")
_SPONSOR_YES = re.compile(
    r"(visa|h-?1b|immigration|work permit) sponsorship (is |may be |will be |can be )?(available|offered|provided|possible)"
    r"|(will|can|may|able to|happy to|willing to|we|we do) (provide |offer )?(visa |h-?1b |immigration )?sponsor(ship)?\b(?! ?not)"
    r"|requiring (visa |immigration )?sponsorship are (welcome|encouraged)|sponsorship for qualified candidates"
    r"|sponsorship (is |may be )?(available|offered|provided)"
    r"|offers? (visa |h-?1b |immigration )?sponsorship|open to sponsoring")


def _plain(text: str) -> str:
    """Description HTML (sometimes escaped twice) to lowercase words."""
    import html as _html
    t = _html.unescape(_html.unescape(text or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).lower().replace("’", "'")


def sponsorship_of(text: str) -> str:
    """'no', 'yes' or '' from a job description. 'No' wins if a post says both."""
    t = _plain(text).replace("sponsorship for an export license", "an export license")
    if "sponsor" not in t and "citizen" not in t and "clearance" not in t:
        return ""
    if _SPONSOR_NO.search(t):
        return "no"
    if _SPONSOR_YES.search(t):
        return "yes"
    return ""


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
            sponsor=sponsorship_of(" ".join(str(j.get(k) or "") for k in ("descriptionPlain", "additionalPlain"))
                                   + " " + " ".join(str(x.get("content") or "") for x in j.get("lists") or [])),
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
            sponsor=sponsorship_of(j.get("descriptionPlain") or j.get("descriptionHtml") or ""),
        ))
    return jobs


def parse_workable(data: dict, company: str, board: str) -> list[Job]:
    """Workable's public endpoint for a company's published jobs."""
    jobs = []
    for j in data.get("jobs", []):
        where = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        if j.get("telecommuting") and "remote" not in where.lower():
            where = (where + " (Remote)").strip() if where else "Remote"
        jobs.append(Job(
            uid=f"workable:{board}:{j.get('shortcode')}",
            company=company,
            title=(j.get("title") or "").strip(),
            url=j.get("url") or j.get("shortlink") or "",
            location=where,
            # "experience" is e.g. "Entry level" or "Internship": it helps spot student roles.
            employment=", ".join(x for x in (j.get("employment_type"), j.get("experience")) if x),
            posted=_iso_to_unix(j.get("published_on")),
            sponsor=sponsorship_of(" ".join(str(j.get(k) or "") for k in ("description", "requirements", "benefits"))),
        ))
    return jobs


def parse_pinpoint(data: dict, company: str, board: str) -> list[Job]:
    """Pinpoint's public postings.json job feed."""
    jobs = []
    for j in data.get("data", []):
        loc = j.get("location") or {}
        where = ", ".join(x for x in (loc.get("city"), loc.get("province")) if x) or (loc.get("name") or "")
        if j.get("workplace_type") == "remote" and "remote" not in where.lower():
            where = (where + " (Remote)").strip() if where else "Remote"
        jobs.append(Job(
            uid=f"pinpoint:{board}:{j.get('id')}",
            company=company,
            title=(j.get("title") or "").strip(),
            url=j.get("url") or "",
            location=where,
            employment=j.get("employment_type_text") or j.get("employment_type") or "",
            sponsor=sponsorship_of(" ".join(str(j.get(k) or "") for k in
                                            ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits"))),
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

# Shorthand and bare city names boards use, as one clear place each.
_PLACE_ALIASES = {k.lower(): v for k, v in {
    "NYC": "New York, NY", "New York": "New York, NY", "New York City": "New York, NY", "Brooklyn": "Brooklyn, NY",
    "SF": "San Francisco, CA", "San Francisco": "San Francisco, CA", "San Fransisco": "San Francisco, CA", "South SF": "South San Francisco, CA",
    "SEA": "Seattle, WA", "Seattle": "Seattle, WA", "CHI": "Chicago, IL", "Chicago": "Chicago, IL",
    "LA": "Los Angeles, CA", "Los Angeles": "Los Angeles, CA", "Boston": "Boston, MA", "Austin": "Austin, TX",
    "Dallas": "Dallas, TX", "Denver": "Denver, CO", "Atlanta": "Atlanta, GA", "Miami": "Miami, FL",
    "DC": "Washington, DC", "Washington DC": "Washington, DC", "Palo Alto": "Palo Alto, CA",
    "London": "London, United Kingdom", "Dublin": "Dublin, Ireland", "Toronto": "Toronto, Canada",
    "Vancouver": "Vancouver, Canada", "Montreal": "Montreal, Canada", "Sydney": "Sydney, Australia",
    "Melbourne": "Melbourne, Australia", "Tokyo": "Tokyo, Japan", "Singapore": "Singapore",
    "Paris": "Paris, France", "Berlin": "Berlin, Germany", "Munich": "Munich, Germany",
    "Amsterdam": "Amsterdam, Netherlands", "Madrid": "Madrid, Spain", "Barcelona": "Barcelona, Spain",
    "Milan": "Milan, Italy", "Stockholm": "Stockholm, Sweden", "Zurich": "Zurich, Switzerland",
    "Bengaluru": "Bengaluru, India", "Bangalore": "Bengaluru, India", "Mumbai": "Mumbai, India",
    "Mexico City": "Mexico City, Mexico", "São Paulo": "São Paulo, Brazil", "Sao Paulo": "São Paulo, Brazil",
    "Tel Aviv": "Tel Aviv, Israel", "Seoul": "Seoul, South Korea",
    "King Abdullah Economic City": "King Abdullah Economic City, Saudi Arabia",
}.items()}
_COUNTRY_NAMES = {"United Kingdom", "UK", "Canada", "India", "Germany", "France", "Ireland", "Japan", "Australia",
                  "Netherlands", "Spain", "Italy", "Mexico", "Brazil", "Singapore", "Israel", "Switzerland",
                  "Sweden", "Poland", "China", "South Korea", "Philippines", "United Arab Emirates", "UAE",
                  "Austria", "Belgium", "New Zealand", "South Africa", "Portugal", "Denmark", "Norway", "Finland"}
_SHORTHAND = {"NYC", "SF", "LA", "SEA", "CHI", "DC", "SOUTH SF"}
_GERMAN_STATES = {"BW", "BY", "BE", "BB", "HB", "HH", "HE", "MV", "NI", "NW", "RP", "SL", "SN", "ST", "SH", "TH"}
_DE_CITY = {"munchen": "Munich", "münchen": "Munich", "koln": "Cologne", "köln": "Cologne"}
_JUNK_PLACES = {"tbd", "n/a", "na", "tba", "-", "various", "multiple locations", "location"}


def clean_location(loc: str) -> str:
    """Tidy what boards write into one clear form: 'NYC' -> 'New York, NY', 'Dublin' ->
    'Dublin, Ireland', 'SF, SEA, NYC' -> three places, 'Munchen, BY' -> 'Munich, Germany',
    'Brooklyn, NY (HQ)' -> 'Brooklyn, NY', 'TBD' -> ''."""
    loc = re.sub(r"\s+", " ", (loc or "").strip())
    loc = re.sub(r"(?i)\s+(?:or|/|\|)\s+", "; ", loc)                        # "Sydney or Melbourne", "London / Dublin"
    loc = re.sub(r"\b([A-Za-z ]+)/([A-Za-z ]+)\b",                           # "Dublin/London" (not "Derry/Londonderry")
                 lambda m: f"{m.group(1)}; {m.group(2)}" if m.group(1).strip().lower() in _PLACE_ALIASES
                 and m.group(2).strip().lower() in _PLACE_ALIASES else m.group(0), loc)
    loc = re.sub(r"\bNew York City, (?:NY|New York|United States)\b", "New York, NY", loc)
    if ";" in loc:
        return "; ".join(x for x in (clean_location(p) for p in loc.split(";")) if x)
    loc = re.sub(r"\bD\.C\.?(?=$|[,\s])", "DC", loc)                    # Washington, D.C.
    base = re.sub(r"\s*\((?!\+\d+ more)[^)]*\)", "", loc).strip(" ,")    # "(Rent the Runway HQ)"
    if base and not re.fullmatch(r"(?i)hybrid|remote|on-?site|in[- ]office", base):   # keep "Hybrid (NYC)"
        loc = base
    if loc.lower() in _JUNK_PLACES:
        return ""
    m = re.fullmatch(r"([A-Za-z .]+?) - ([^,]+)", loc)                     # "Germany - Berlin"
    if m and m.group(1).lower() not in _US_STATES and m.group(1) in _COUNTRY_NAMES:
        loc = f"{m.group(2).strip()}, {m.group(1)}"
    m = re.fullmatch(r"([^,]+), ([A-Z]{2})", loc)                          # "Munchen, BY" (German state codes)
    if m and m.group(2) in _GERMAN_STATES and m.group(2).lower() not in {v.lower() for v in _US_STATES.values()}:
        city = _DE_CITY.get(m.group(1).lower(), m.group(1))
        return f"{city}, Germany"
    m = re.fullmatch(r"(.+), 0?\d{1,2}", loc)                             # "King Abdullah Economic City, 02"
    if m:
        loc = m.group(1)
    loc = re.sub(r"^[^,]+ County, (?=[^,]+, [A-Z]{2}$)", "", loc)          # "Arlington County, Arlington, VA"
    if "Germany" in loc:                                                     # "München, BY, Germany"
        first, _, rest = loc.partition(",")
        loc = _DE_CITY.get(first.strip().lower(), first.strip()) + ("," + rest if rest else "")
    parts = [x.strip() for x in loc.split(",") if x.strip()]
    if len(parts) == 2 and parts[1].lower() in _US_NAMES:                    # "San Francisco, United States"
        us_city = _PLACE_ALIASES.get(parts[0].lower(), "")
        if re.search(r", [A-Z]{2}$", us_city):
            return us_city
    if len(parts) == 2 and parts[1] == "NY" and parts[0].lower() in _PLACE_ALIASES:   # "San Francisco, NY" = SF + NYC
        city = _PLACE_ALIASES[parts[0].lower()]
        if re.search(r", (?!NY)[A-Z]{2}$", city):
            return f"{city}; New York, NY"
    # A list of shorthand / big-city names: "SF, SEA, NYC, CHI", "Los Angeles, New York".
    # ("New York, New York" comes out as one place, since both give "New York, NY".)
    pieces = [x.strip() for x in loc.split(",") if x.strip()]
    if pieces and all(x.lower() in _PLACE_ALIASES for x in pieces):
        return "; ".join(dict.fromkeys(_PLACE_ALIASES[x.lower()] for x in pieces))
    # Mixed lists: "SF, Mountain View, CA, NYC" / "Seattle, WA, Arlington County, Arlington, VA".
    codes = {v for v in _US_STATES.values()}
    is_state = lambda x: x in codes or x.lower() in _US_STATES
    if len(pieces) >= 3 and (any(x.upper() in _SHORTHAND for x in pieces) or sum(map(is_state, pieces)) >= 2):
        out, i = [], 0
        while i < len(pieces):
            x = pieces[i]
            if x.lower().endswith(" county"):                    # "Arlington County, Arlington, VA"
                i += 1
                continue
            if x.upper() in _SHORTHAND:                          # "LA" here is Los Angeles, not Louisiana
                out.append(_PLACE_ALIASES[x.lower()])
                i += 1
                continue
            if i + 1 < len(pieces) and (is_state(pieces[i + 1]) or pieces[i + 1] in _COUNTRY_NAMES):
                out.append(tidy_location(f"{x}, {pieces[i + 1]}"))
                i += 2
                continue
            out.append(_PLACE_ALIASES.get(x.lower(), x))
            i += 1
        return "; ".join(dict.fromkeys(out))
    return tidy_location(loc)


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
            sponsor={"Does Not Offer Sponsorship": "no", "U.S. Citizenship is Required": "no",
                     "Offers Sponsorship": "yes"}.get(j.get("sponsorship") or "", ""),
        ))
    return jobs


BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
    "lever": "https://api.lever.co/v0/postings/{board}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{board}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{board}/postings?limit=100&offset={offset}",
    "workable": "https://www.workable.com/api/accounts/{board}?details=true",   # same request, with descriptions
    "pinpoint": "https://{board}.pinpointhq.com/postings.json",
}
PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby,
           "smartrecruiters": parse_smartrecruiters, "workable": parse_workable, "pinpoint": parse_pinpoint}


_WORKABLE_LOCK = threading.Lock()
_WORKABLE_GAP = 2.0          # seconds between Workable requests


def fetch_company(c: dict) -> list[Job]:
    ats = c["ats"].lower()
    board = urllib.parse.quote(c["board"])
    if ats == "pinpoint" and not re.fullmatch(r"[a-z0-9-]+", c["board"]):
        # The board name becomes part of the web address's host, so only plain names.
        raise ValueError(f"bad Pinpoint board name: {c['board']!r}")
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
    elif ats == "workable":
        # One Workable request at a time, a little apart, so Radar never floods it.
        with _WORKABLE_LOCK:
            data = get_json(BOARD_URLS[ats].format(board=board))
            time.sleep(_WORKABLE_GAP)
        jobs = parse_workable(data, name, c["board"])
    else:
        jobs = PARSERS[ats](get_json(BOARD_URLS[ats].format(board=board)), name, c["board"])
    for j in jobs:
        j.source = f"{name} ({ats})"
    if c.get("students_only"):
        # Big employers: keep just their internships and new-grad / entry-level roles.
        jobs = [j for j in jobs if career_stage(j)]
    return jobs


def fetch_list(src: dict) -> list[Job]:
    jobs = parse_listings(get_json(src["url"]), src.get("name", "list"), src.get("employment", "Intern"))
    if src.get("new_grad"):          # a whole list of new-grad roles
        for j in jobs:
            j.employment = (j.employment + ", New grad").strip(", ")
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


def _has_keyword(job: "Job", word: str) -> bool:
    """A keyword from config.toml. Written in CAPITALS (like "IT"), it must appear in
    capitals in the title, so "IT Intern" counts but "make it happen" doesn't.
    Any other keyword matches in any case."""
    if word.isupper():
        return re.search(r"(?<![A-Za-z])" + re.escape(word) + r"(?![A-Za-z])", job.title) is not None
    return _has_word(job.text(), word)


def job_type_of(job: Job) -> set[str]:
    t = job.text()
    found = {kind for kind, words in TYPE_WORDS.items() if any(_has_word(t, w) for w in words)}
    return found


# ---------------------------------------------------------------- students
# Radar is built for students: every job gets a career stage (internship / new grad /
# entry level) and a field, so a student in any major can find their kind of role.
_ENTRY = re.compile(
    r"new[ -]?grad|graduate|recent grad|entry[- ]level|early[- ]career|university|campus|college|"
    r"junior|\bjr\b|apprentice|trainee|fellow|teacher|rotation|rotational|associate|assistant|coordinator|"
    r"\b(i|1)\b\s*(?:$|[,(\-–])|level (i|1)\b|\bstage\b|stagiaire|werkstudent|working student|"
    r"residency|scholar|analyst program|leadership program|development program")
_SENIOR = re.compile(
    r"senior|\bsr\b|staff|principal|\blead\b|manager|director|head of|\bhead\b|\bvp\b|vice president|"
    r"chief|\bii\b|\biii\b|\biv\b|\b[2-5]\b\s*(?:$|[,(\-–])|expert|experienced|general counsel|"
    r"partner|architect|supervisor|professor|postdoc|attending")
_ALWAYS_ENTRY = re.compile(r"associate product manager|rotational|graduate (scheme|program|programme)|new[ -]?grad")


def career_stage(job: Job) -> str:
    """'internship', 'entry' (new grad / entry level) or '' (needs experience)."""
    if "internship" in job_type_of(job):
        return "internship"
    title = job.title.lower()
    emp = job.employment.lower()
    if "new grad" in emp or "entry level" in emp or _ALWAYS_ENTRY.search(title):
        return "entry"
    if "part-time" in job_type_of(job) and not _SENIOR.search(title):
        return ""          # part-time jobs have their own tab
    return "entry" if _ENTRY.search(title) and not _SENIOR.search(title) else ""


# (code, label, words in the title). First match wins, so the order matters:
# "Software Engineer, Finance" is tech, "Government Editor" is media, "Legal Intern" is law.
FIELDS = [
    ("tech", "Tech & data", r"software|developer|programm|swe\b|front[- ]?end|back[- ]?end|full[- ]?stack|devops|"
     r"site reliability|\bsre\b|cyber|security engineer|infosec|cloud|network engineer|machine learning|"
     r"\bml\b|\bai\b|artificial intelligence|data scien|data engineer|data analy|analytics|\bdata\b|database|"
     r"applied scientist|research engineer|computer|web|mobile|\bios\b|android|quant|algorithm|"
     r"technical program|solutions engineer|sales engineer|qa engineer|test automation|robotics|embedded|firmware|"
     r"compiler|technical staff|technical intern|information technology|application development|digital solutions|\bgis\b|"
     r"geographic information|autonomy|autonomous|perception|formal methods|large model|world models|simulation|"
     r"systems integration|semiconductor|\bchips?\b|silicon|asic|fpga|\bsta\b|synthesis|adas|r&d|physicist|electronics|"
     r"microelectronic|mask technology|grid|radio frequency|\brf\b|cryogenic|automation|developpeur|développeur|"
     r"informatique|entwickl|desarroll|applied research|research intern|onedrive|knowledge & reasoning|"
     r"research scientist|recsys|telepresence|video generation|multimedia lab|"
     # IT and support roles (IT itself is matched in capitals, in field_of)
     r"\btechnology\b|genai|\bqa\b|quality assurance|help ?desk|technical support|application support|"
     r"business systems|information systems|systems administrat|systems analyst|digital transformation|software testing"),
    ("media", "Media, design & arts", r"journalis|editor|editorial|reporter|writer|writing|newsroom|news\b|"
     r"video|producer|production|\bphoto(graph\w*)?\b|design|designer|\bart\b|artist|animat|illustrat|music|\bfilm|creative|"
     r"game design|level design|narrative|audio|podcast|broadcast|studio|fashion|copy ?writ|ux\b|\bui\b|"
     r"visual|3d|motion|content creator|publishing|museum|curator|archiv|theat"),
    ("law", "Law, policy & nonprofit", r"legal|\blaw\b|paralegal|counsel|attorney|lawyer|policy|government|"
     r"public affairs|advocacy|legislat|nonprofit|non-profit|fundrais|philanthrop|development and outreach|"
     r"grants?\b|human rights|compliance|regulatory|civic|international affairs|public interest|campaign"),
    ("education", "Education", r"teach|tutor|education|school|curriculum|instruct|academic|classroom|"
     r"learning specialist|literacy|admissions|student success|enrollment|camp counselor|lecturer|paraprofessional"),
    ("health", "Health & science", r"nurs|\brn\b|\blpn\b|clinic|patient|medical|health|pharm|physician|therap|"
     r"counsel+or|psycholog|social work|caregiver|care (aide|assistant|coordinator)|dental|veterin|lab\b|laborator|"
     r"biolog|biotech|chemist|scien|research associate|genetic|molecular|life sciences|ecolog|environment|"
     r"sustainab|conservation|wildlife|nutrition|dietit|fitness|wellness|public health|epidemiol|spa\b|pilates|"
     r"yoga|care advocate|phlebotom|genomic|research|predoctoral|postdoc|behavior technician|behavioral|\brbt\b|"
     r"autism|mental health|caregiver|\bpca\b|home care|senior care"),
    ("people", "People & HR", r"recruit|talent|people (ops|operations|partner|team)|human resources|\bhr\b|"
     r"payroll|compensation|benefits|workplace|candidate experience|onboarding|learning and development|\bl&d\b"),
    ("hospitality", "Hospitality & retail", r"hospitality|hotel|front desk|front office|guest|concierge|chef|cook|"
     r"kitchen|culinary|barista|server|bartend|restaurant|catering|banquet|housekeep|food|beverage|retail|store|"
     r"boutique|stylist|cashier|merchandis|reservation|travel|tourism|event staff|f&b|réception|cuisine|"
     r"restauration|serveur|serveuse|hôtel|hotelier|gouvernant|hospedagem|anfitri|resident experience|"
     r"guest service|coach\b|receptionist|sales associate|warehouse|fulfillment|fleet|service associate|baker|pastry|pâtiss|sommelier"),
    ("marketing", "Marketing & communications", r"marketing|brand|communications|\bcomms\b|public relations|"
     r"\bpr\b|social media|content|growth|\bseo\b|events?\b|community|advertis|media (buy|plan)|influencer|"
     r"lifecycle|crm\b|demand gen|partnership marketing|press|campaign|audience|insights|media intelligence|"
     r"social commerce|communication|chargé\(e\) de communication|planneur|strategic planner"),
    ("business", "Business & finance", r"financ|accounting|accountant|audit|\btax\b|bank|investment|investor|"
     r"capital|trading|trader|econom|strategy|strategist|consult|operations|\bops\b|supply chain|procurement|"
     r"purchasing|logistics|sales|account executive|account manager|business|customer|client|partnerships|"
     r"real estate|actuar|risk|treasury|wealth|insurance|underwrit|credit|analyst|administrative|executive assistant|"
     r"office|planner|buyer|product|project|program|deployment strategist|stress testing|controller|"
     r"graduate programme|leadership|management trainee|people intelligence|backoffice|back office|"
     r"regional planning|aviation|color coordinator|contabilidad|comptab"),
    ("engineering", "Engineering", r"engineer|mechanical|electrical|civil|chemical|manufactur|hardware|aerospace|"
     r"industrial|process|quality|technician|automotive|structural|materials|energy|construction|architect|"
     r"maintenance|mechanic|electrician|welder|cnc|assembly|production associate|photonic|optic|image sensor|thin film"),
]
_FIELD_RX = [(code, re.compile(rx)) for code, _, rx in FIELDS]
_IT = re.compile(r"(?<![A-Za-z])IT(?![A-Za-z])")     # "IT Intern", not "make it happen"


def field_of(job: Job) -> str:
    """Which field a job belongs to (a code from FIELDS), or 'other'."""
    if _IT.search(job.title):       # checked on the original title, before lowercasing
        return "tech"
    title = job.title.lower()
    for code, rx in _FIELD_RX:
        if rx.search(title):
            return code
    return "other"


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
    if roles and not any(_has_keyword(job, r) for r in roles):
        return False, ""

    # 3. Words that rule a job out
    if any(_has_keyword(job, x) for x in f.get("exclude_keywords", [])):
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
    return f"{c['ats'].lower()}:{c['board']}"


def refresh_minutes(c: dict) -> int:
    """How often a board is re-read, in minutes (every_minutes in config.toml; 0 = every run).
    Workable limits how often it can be asked, so its boards default to every 6 hours."""
    return int(c.get("every_minutes", 360 if c.get("ats", "").lower() == "workable" else 0))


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


_DETAIL = [
    # (pattern on uid or url, official public per-job API address)
    (re.compile(r"^greenhouse:([\w-]+):(\d+)$"), "https://boards-api.greenhouse.io/v1/boards/{0}/jobs/{1}"),
    (re.compile(r"^https://(?:job-)?boards\.greenhouse\.io/([\w-]+)/jobs/(\d+)"), "https://boards-api.greenhouse.io/v1/boards/{0}/jobs/{1}"),
    (re.compile(r"^smartrecruiters:([\w-]+):(\d+)$"), "https://api.smartrecruiters.com/v1/companies/{0}/postings/{1}"),
    (re.compile(r"^https://jobs\.smartrecruiters\.com/([\w-]+)/(\d+)"), "https://api.smartrecruiters.com/v1/companies/{0}/postings/{1}"),
    (re.compile(r"^https://jobs\.lever\.co/([\w.-]+)/([0-9a-f-]{36})"), "https://api.lever.co/v0/postings/{0}/{1}"),
]


_READ_FROM_FEED = ("lever:", "ashby:", "workable:", "pinpoint:")
_ASHBY_JOB = re.compile(r"^https://jobs\.ashbyhq\.com/([\w.%-]+)/([0-9a-f-]{36})")


def detail_url(job: Job) -> str | None:
    """Where to read one job's description, for feeds that list jobs without it."""
    for rx, api in _DETAIL:
        m = rx.match(job.uid) or rx.match(job.url or "")
        if m:
            return api.format(*m.groups())
    return None


def _detail_text(data) -> str:
    if not isinstance(data, dict):
        return ""
    if "content" in data:                                       # Greenhouse
        return str(data.get("content") or "")
    if "jobAd" in data:                                         # SmartRecruiters
        sec = (data.get("jobAd") or {}).get("sections") or {}
        return " ".join(str((v or {}).get("text") or "") for v in sec.values() if isinstance(v, dict))
    return " ".join(str(data.get(k) or "") for k in ("descriptionPlain", "additionalPlain")) + " " + \
        " ".join(str(x.get("content") or "") for x in data.get("lists") or [])  # Lever


def label_sponsorship(jobs: list[Job], cache: dict, limit: int, max_age_days: int = 60) -> list[str]:
    """Fill in Job.sponsor for student jobs whose feed has no description: read each
    description once (at most `limit` per run, newest first, skipping posts too old for
    the website) and remember the answer in the cache."""
    known = cache.setdefault(SPONSOR_KEY, {})
    cutoff = time.time() - max_age_days * 86400
    # Jobs from feeds that include descriptions were already read; the rest need a lookup.
    need = [j for j in jobs if not j.sponsor and j.uid not in known and not j.uid.startswith(_READ_FROM_FEED)
            and career_stage(j) and (not j.posted or j.posted >= cutoff)]
    todo = [j for j in need if detail_url(j)]
    todo.sort(key=lambda j: j.posted or 0, reverse=True)

    def one(j):
        try:
            return j.uid, sponsorship_of(_detail_text(get_json(detail_url(j)))), None
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 410):
                return j.uid, "", None           # gone or moved: don't ask again
            return j.uid, None, f"description {j.company}: {e}"
        except NET_ERRORS as e:
            return j.uid, None, f"description {j.company}: {e}"
    errors = []
    # Ashby has no per-job address, but one board request has every job's description.
    ashby = {}
    for j in need:
        m = _ASHBY_JOB.match(j.url or "")
        if m:
            ashby.setdefault(m.group(1), []).append((j.uid, m.group(2)))
    boards = sorted(ashby, key=lambda b: -len(ashby[b]))[:max(0, limit - len(todo))] if limit > len(todo) else []

    def board(b):
        try:
            data = get_json(BOARD_URLS["ashby"].format(board=urllib.parse.quote(urllib.parse.unquote(b))))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 410):
                return {uid: "" for uid, _ in ashby[b]}, None
            return {}, f"descriptions {b} (ashby): {e}"
        except NET_ERRORS as e:
            return {}, f"descriptions {b} (ashby): {e}"
        text = {x.get("id"): x.get("descriptionPlain") or x.get("descriptionHtml") or "" for x in data.get("jobs", [])}
        return {uid: sponsorship_of(text.get(jid, "")) for uid, jid in ashby[b]}, None

    with ThreadPoolExecutor(max_workers=6) as pool:
        for labels, err in pool.map(board, boards):
            known.update(labels)
            if err and len(errors) < 5:
                errors.append(err)
        for uid, label, err in pool.map(one, todo[:limit]):
            if label is not None:
                known[uid] = label          # "" too, so it isn't read again
            elif len(errors) < 5:
                errors.append(err)
    live = {j.uid for j in jobs}
    for uid in [u for u in known if u not in live]:
        del known[uid]                      # forget jobs that closed
    for j in jobs:
        j.sponsor = j.sponsor or known.get(j.uid, "")
    return errors


SPONSOR_KEY = "_sponsorship"


def collect(cfg: dict, cache: dict | None = None) -> tuple[list[Job], list[str]]:
    """Read every source. With a cache (dict kept between runs), boards with
    every_minutes reuse their last results until due, and a board that fails
    falls back to its last good results instead of disappearing."""
    jobs, errors = [], []
    now = time.time()
    companies = cfg.get("companies", [])

    # Boards with every_minutes are spread out: each run refreshes only the few that
    # have waited longest; the rest show their last results.
    allowed = None
    if cache is not None:
        # Forget saved results of sources that were removed from config.toml.
        live = {company_key(c) for c in companies} | {SPONSOR_KEY}
        for k in [k for k in cache if k not in live]:
            del cache[k]
        allowed = _pick_due(companies, cache, now, company_key, int(cfg.get("slow_boards_per_run", 3)))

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
    # The same job can appear twice (e.g. on a company board and on a list).
    unique = {}
    for j in jobs:
        # Only normal web links: a 'javascript:' or 'data:' link from an outside list never reaches the site.
        if not re.match(r"https?://", j.url or "", re.I):
            continue
        j.location = clean_location(j.location)
        unique.setdefault(j.uid, j)
    jobs = list(unique.values())
    if cache is not None:
        errors += label_sponsorship(jobs, cache, int(cfg.get("descriptions_per_run", 250)),
                                    int(cfg.get("export_max_age_days", 60)))
    return jobs, errors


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

    print(f"Checked {len(jobs)} posts from {len(cfg.get('companies', []))} boards and "
          f"{len(cfg.get('lists', []))} lists. "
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
    print("\n".join(lines))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    md = [f"### Radar run: {len(jobs):,} jobs, {first_seen:,} new, {len(errors)} failed", ""]
    if errors:
        md += ["**Failed sources**", ""] + [f"- {e}" for e in errors] + [""]
    md += ["| Jobs | Source |", "|---:|---|"] + [f"| {n:,} | {name} |" for name, n in sorted(by_source.items(), key=lambda kv: -kv[1])]
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")


def check_boards(cfg: dict) -> int:
    bad = 0
    for c in cfg.get("companies", []):
        try:
            n = len(fetch_company(c))
            print(f"  OK   {c['name']:<20} {c['ats']}:{c['board']}  ({n} open jobs)")
        except Exception as e:  # noqa: BLE001 - report every failure
            bad += 1
            print(f"  FAIL {c.get('name'):<20} {c.get('ats')}:{c.get('board')}  {e}")
    for s in cfg.get("lists", []):
        try:
            print(f"  OK   list {s['name']}  ({len(fetch_list(s))} listings)")
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"  FAIL list {s.get('name')}  {e}")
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
            "stage": career_stage(j), "field": field_of(j), "sponsor": j.sponsor,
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
