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
import time
import tomllib
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import urllib.request
from dataclasses import dataclass, field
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


def parse_adzuna(data: dict, search_name: str) -> list[Job]:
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
            location=(j.get("location") or {}).get("display_name", ""),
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


def fetch_company(c: dict) -> list[Job]:
    ats = c["ats"].lower()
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
                                 src.get("name", src.get("what", "search")))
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


def collect(cfg: dict) -> tuple[list[Job], list[str]]:
    jobs, errors = [], []
    # Company boards are fetched 8 at a time (there are dozens); results keep config order.
    def one(c):
        try:
            return fetch_company(c), None
        except NET_ERRORS as e:
            return [], f"{c.get('name', c.get('board'))} ({c.get('ats')}): {e}"
    with ThreadPoolExecutor(max_workers=8) as pool:
        for found, err in pool.map(one, cfg.get("companies", [])):
            jobs += found
            if err:
                errors.append(err)
    for s in cfg.get("lists", []):
        try:
            jobs += fetch_list(s)
        except NET_ERRORS as e:
            errors.append(f"list {s.get('name')}: {e}")
    for s in cfg.get("searches", []):
        try:
            jobs += fetch_search(s)
        except NET_ERRORS as e:
            errors.append(f"search {s.get('name')}: {e}")
    # The same job can appear twice (e.g. two overlapping searches).
    unique = {}
    for j in jobs:
        unique.setdefault(j.uid, j)
    return list(unique.values()), errors


def source_key(uid: str) -> str:
    """'greenhouse:stripe:123' -> 'greenhouse:stripe'. Used to spot newly added sources."""
    return uid.rsplit(":", 1)[0]


def run(cfg: dict, seen_path: Path, dry_run: bool = False, site: Path | None = None) -> int:
    jobs, errors = collect(cfg)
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
