"""Offline tests: run with  python -m unittest discover tests"""
import json
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import radar  # noqa: E402

NOW_ISO = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

GREENHOUSE = {"jobs": [
    {"id": 1, "title": "Software Engineering Intern, Summer 2027", "absolute_url": "https://gh/1",
     "location": {"name": "New York, NY"}, "updated_at": NOW_ISO},
    {"id": 2, "title": "Senior Software Engineer", "absolute_url": "https://gh/2",
     "location": {"name": "Remote"}, "updated_at": NOW_ISO},
    {"id": 3, "title": "Software Engineering Intern, Fall 2026", "absolute_url": "https://gh/3",
     "location": {"name": "Boston, MA"}, "updated_at": NOW_ISO},
    {"id": 4, "title": "Internal Tools Engineer", "absolute_url": "https://gh/4",
     "location": {"name": "Boston, MA"}, "updated_at": NOW_ISO},
]}
LEVER = [
    {"id": "a", "text": "Robotics Software Intern", "hostedUrl": "https://lv/a",
     "categories": {"commitment": "Intern", "location": "Boston"}, "createdAt": time.time() * 1000},
    {"id": "b", "text": "Robotics Technician", "hostedUrl": "https://lv/b",
     "categories": {"commitment": "Part-time", "location": "Boston"}, "createdAt": time.time() * 1000},
]
ASHBY = {"jobs": [
    {"id": "x", "title": "Software Engineer", "jobUrl": "https://ab/x", "location": "SF",
     "employmentType": "Intern", "publishedAt": NOW_ISO, "isListed": True},
    {"id": "y", "title": "Hidden Intern", "jobUrl": "https://ab/y", "location": "SF",
     "employmentType": "Intern", "publishedAt": NOW_ISO, "isListed": False},
    {"id": "z", "title": "Software Engineer Intern 2027", "jobUrl": "https://ab/z", "location": "SF",
     "employmentType": "Intern", "publishedAt": NOW_ISO, "isListed": True},
]}
LISTINGS = [
    {"id": "s1", "company_name": "Acme", "title": "ML Intern", "url": "https://s/1",
     "locations": ["Remote"], "terms": ["Summer 2027"], "active": True, "is_visible": True,
     "date_posted": int(time.time())},
    {"id": "s2", "company_name": "Old Co", "title": "ML Intern", "url": "https://s/2",
     "locations": ["Remote"], "terms": ["Summer 2027"], "active": True, "is_visible": True,
     "date_posted": int(time.time()) - 90 * 86400},
    {"id": "s3", "company_name": "Closed Co", "title": "SWE Intern", "url": "https://s/3",
     "locations": ["Remote"], "terms": ["Summer 2027"], "active": False, "is_visible": True,
     "date_posted": int(time.time())},
]

FILTERS = {
    "job_types": ["internship"],
    "role_keywords": ["software", "robotics", "ml", "engineer"],
    "exclude_keywords": ["senior"],
    "terms": ["summer 2027"],
    "require_term": False,
    "locations": [],
    "max_age_days": 14,
}


def all_jobs():
    return (radar.parse_greenhouse(GREENHOUSE, "GH Co", "ghco")
            + radar.parse_lever(LEVER, "Lever Co", "lvco")
            + radar.parse_ashby(ASHBY, "Ashby Co", "abco")
            + radar.parse_listings(LISTINGS, "simplify"))


class TestParsers(unittest.TestCase):
    def test_counts_and_hidden_jobs(self):
        self.assertEqual(len(radar.parse_greenhouse(GREENHOUSE, "c", "b")), 4)
        self.assertEqual(len(radar.parse_ashby(ASHBY, "c", "b")), 2)          # unlisted dropped
        self.assertEqual(len(radar.parse_listings(LISTINGS, "s")), 2)         # inactive dropped

    def test_lever_fields(self):
        j = radar.parse_lever(LEVER, "Lever Co", "lvco")[0]
        self.assertEqual((j.uid, j.employment, j.location), ("lever:lvco:a", "Intern", "Boston"))


class TestFilters(unittest.TestCase):
    def results(self, f=FILTERS):
        return {j.uid: radar.matches(j, f) for j in all_jobs()}

    def test_default_filters(self):
        r = self.results()
        self.assertEqual(r["greenhouse:ghco:1"], (True, ""))                  # exact term
        self.assertFalse(r["greenhouse:ghco:2"][0])                           # not an internship
        self.assertFalse(r["greenhouse:ghco:3"][0])                           # wrong term
        self.assertFalse(r["greenhouse:ghco:4"][0])                           # "Internal" is not "intern"
        self.assertEqual(r["lever:lvco:a"], (True, "term not stated in post"))
        self.assertFalse(r["lever:lvco:b"][0])                                # part-time, not wanted
        self.assertEqual(r["ashby:abco:x"], (True, "term not stated in post"))  # intern via employmentType
        self.assertEqual(r["ashby:abco:z"], (True, "season not stated in post"))
        self.assertEqual(r["list:simplify:s1"], (True, ""))
        self.assertFalse(r["list:simplify:s2"][0])                            # too old

    def test_part_time_and_location(self):
        f = dict(FILTERS, job_types=["part-time"], terms=[], locations=["boston"])
        r = self.results(f)
        self.assertTrue(r["lever:lvco:b"][0])
        self.assertFalse(r["lever:lvco:a"][0])

    def test_require_term(self):
        r = self.results(dict(FILTERS, require_term=True))
        self.assertFalse(r["lever:lvco:a"][0])
        self.assertTrue(r["greenhouse:ghco:1"][0])


class TestRun(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(radar.os.environ, {"NTFY_TOPIC": "test-topic"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_alert_service_just_records_jobs(self):
        cfg = {"filters": FILTERS, "companies": [], "lists": []}
        job = radar.Job(uid="x:1", company="C", title="Software Intern Summer 2027", url="https://u")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(radar.os.environ, {}, clear=True):
            state = Path(d) / "seen.json"
            state.write_text(json.dumps({"x:0": 1.0}))
            site = Path(d) / "jobs.json"
            with mock.patch.object(radar, "collect", return_value=([job], [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state, site=site)
                alert.assert_not_called()
            self.assertIn("x:1", json.loads(state.read_text()))
            (row,) = json.loads(site.read_text())["jobs"]
            self.assertIsInstance(row["found"], int)

    def test_first_run_saves_quietly_then_alerts_only_new(self):
        cfg = {"filters": FILTERS, "companies": [], "lists": []}
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "seen.json"
            first = all_jobs()
            with mock.patch.object(radar, "collect", return_value=(first, [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state)
                alert.assert_not_called()                                     # no flood on run 1
            self.assertEqual(len(json.loads(state.read_text())), len(first))

            new_job = radar.Job(uid="ashby:abco:new", company="Ashby Co",
                                title="Software Engineering Intern - Summer 2027", url="https://ab/new")
            with mock.patch.object(radar, "collect", return_value=(first + [new_job], [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state)
                alert.assert_called_once()
                self.assertEqual(alert.call_args[0][0].uid, "ashby:abco:new")

            with mock.patch.object(radar, "collect", return_value=(first + [new_job], [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state)
                alert.assert_not_called()                                     # never alerts twice

    def test_failed_alert_is_retried(self):
        cfg = {"filters": FILTERS, "companies": [], "lists": []}
        job = radar.Job(uid="x:1", company="C", title="Software Intern Summer 2027", url="https://u")
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "seen.json"
            state.write_text(json.dumps({"x:0": time.time()}))                # source "x" already known
            with mock.patch.object(radar, "collect", return_value=([job], [])), \
                 mock.patch.object(radar, "alert", side_effect=radar.urllib.error.URLError("down")):
                radar.run(cfg, state)
            self.assertNotIn("x:1", json.loads(state.read_text()))
            with mock.patch.object(radar, "collect", return_value=([job], [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state)
                alert.assert_called_once()


    def test_newly_added_source_is_saved_quietly(self):
        cfg = {"filters": FILTERS, "companies": [], "lists": []}
        known = radar.Job(uid="ashby:abco:new", company="C", title="Software Intern Summer 2027", url="https://u")
        added = radar.Job(uid="lever:brandnew:1", company="D", title="Software Intern Summer 2027", url="v")
        with tempfile.TemporaryDirectory() as d:
            state = Path(d) / "seen.json"
            state.write_text(json.dumps({"ashby:abco:old": time.time()}))
            with mock.patch.object(radar, "collect", return_value=([known, added], [])), \
                 mock.patch.object(radar, "alert") as alert:
                radar.run(cfg, state)
                self.assertEqual([c[0][0].uid for c in alert.call_args_list], ["ashby:abco:new"])
            self.assertIn("lever:brandnew:1", json.loads(state.read_text()))


SMARTRECRUITERS = {"totalFound": 2, "content": [
    {"id": "1", "name": "Barista", "releasedDate": NOW_ISO, "typeOfEmployment": {"label": "Part-time"},
     "location": {"city": "Boston", "region": "MA", "country": "us", "remote": False,
                  "fullLocation": "Boston, MA, United States"}},
    {"id": "2", "name": "Support Rep", "releasedDate": NOW_ISO, "typeOfEmployment": {"label": "Full-time"},
     "location": {"city": "Austin", "country": "us", "remote": True}},
]}
class TestNewSources(unittest.TestCase):
    def test_smartrecruiters(self):
        a, b = radar.parse_smartrecruiters(SMARTRECRUITERS, "Cafe Co", "CafeCo")
        self.assertEqual((a.uid, a.url), ("smartrecruiters:CafeCo:1", "https://jobs.smartrecruiters.com/CafeCo/1"))
        self.assertEqual(radar.job_type_of(a), {"part-time"})
        self.assertIn("Remote", b.location)
        self.assertTrue(radar.matches(a, {"job_types": ["part-time"], "locations": ["boston"]})[0])

    def test_underscore_types_and_new_grad_list(self):
        j = radar.Job(uid="u", company="c", title="Engineer", url="", employment="full_time")
        self.assertEqual(radar.job_type_of(j), {"full-time"})
        (g,) = radar.parse_listings(LISTINGS[:1], "ng", employment="Full-time")
        self.assertEqual(radar.job_types_for_display(g), ["full-time", "internship"])  # title says Intern

    def test_export(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(radar, "collect", return_value=(all_jobs(), ["Bad Co: down"])):
            out = Path(d) / "site" / "jobs.json"
            radar.export_jobs({"filters": FILTERS}, out)
            data = json.loads(out.read_text())
        ids = {j["id"] for j in data["jobs"]}
        self.assertIn("greenhouse:ghco:2", ids)          # non-matching jobs are exported too
        self.assertNotIn("list:simplify:s2", ids)        # 90 days old, past the 60-day cutoff
        self.assertEqual(data["errors"], ["Bad Co: down"])
        senior = next(j for j in data["jobs"] if j["id"] == "greenhouse:ghco:2")
        self.assertEqual(senior["types"], ["unspecified"])


class TestCacheAndLocations(unittest.TestCase):
    def test_cache_reuses_until_due_and_survives_failures(self):
        cfg = {"companies": [{"name": "Acme", "ats": "greenhouse", "board": "acme", "every_minutes": 60}]}
        job = radar.Job(uid="greenhouse:acme:1", company="Acme", title="Nurse", url="https://u")
        cache = {}
        with mock.patch.object(radar, "fetch_company", return_value=[job]) as f:
            radar.collect(cfg, cache)
            jobs, errors = radar.collect(cfg, cache)       # within the hour: not fetched again
        self.assertEqual((f.call_count, [j.title for j in jobs], errors), (1, ["Nurse"], []))
        for k, v in cache.items():
            if k != radar.SPONSOR_KEY:
                v["fetched"] -= 3601                       # an hour later the board is due, and it fails
        with mock.patch.object(radar, "fetch_company", side_effect=urllib_error()):
            jobs, errors = radar.collect(cfg, cache)
        self.assertEqual([j.title for j in jobs], ["Nurse"])
        self.assertIn("last good results", errors[0])


    def test_slow_boards_are_spread_across_runs(self):
        cfg = {"companies": [{"name": f"W{i}", "ats": "greenhouse", "board": f"w{i}", "every_minutes": 60}
                             for i in range(5)]}
        calls, cache = [], {}
        def fake(c):
            calls.append(c["name"])
            return [radar.Job(uid=c["name"], company=c["name"], title="t", url="https://u")]
        with mock.patch.object(radar, "fetch_company", side_effect=fake):
            first, _ = radar.collect(cfg, cache)
            second, _ = radar.collect(cfg, cache)
            radar.collect(cfg, cache)
        self.assertEqual(sorted(calls), ["W0", "W1", "W2", "W3", "W4"])   # 3, then 2, then none (all fresh); read in parallel
        self.assertEqual((len(first), len(second)), (3, 5))

    def test_us_locations_tidied(self):
        for raw, want in [("New York, New York, United States", "New York, NY"), ("California - San Francisco", "San Francisco, CA"),
                          ("Kansas City, Missouri", "Kansas City, MO"), ("Tbilisi, Georgia", "Tbilisi, Georgia"),
                          ("Atlanta, Georgia, USA", "Atlanta, GA"), ("Purchase New York (+1 more)", "Purchase, NY (+1 more)"),
                          ("Fort Washington", "Fort Washington"), ("London, United Kingdom", "London, United Kingdom"),
                          ("San Francisco, New York, Seattle", "San Francisco, New York, Seattle"),
                          ("United States New York New York City (+1 more)", "New York City, NY (+1 more)"),
                          ("JPN - Tokyo, Japan", "Tokyo, Japan"),
                          ("New York, New York, United States; Austin, Texas", "New York, NY; Austin, TX")]:
            self.assertEqual(radar.tidy_location(raw), want)

    def test_locations_cleaned(self):
        for raw, want in [("NYC", "New York, NY"), ("SF, SEA, NYC, CHI", "San Francisco, CA; Seattle, WA; New York, NY; Chicago, IL"),
                          ("Dublin", "Dublin, Ireland"), ("Brooklyn, NY (Rent the Runway HQ)", "Brooklyn, NY"),
                          ("Munchen, BY", "Munich, Germany"), ("Germany - Berlin", "Berlin, Germany"),
                          ("Washington, D.C.", "Washington, DC"), ("TBD", ""), ("N/A", ""), ("Hybrid (NYC)", "Hybrid (NYC)"),
                          ("Los Angeles, New York", "Los Angeles, CA; New York, NY"), ("New York, New York", "New York, NY"),
                          ("SF, LA, Sunnyvale, CA", "San Francisco, CA; Los Angeles, CA; Sunnyvale, CA"),
                          ("New Orleans, LA, Austin, TX", "New Orleans, LA; Austin, TX"),
                          ("Arlington County, Arlington, VA", "Arlington, VA"),
                          ("New York, NY, London, United Kingdom", "New York, NY; London, United Kingdom"),
                          ("Bengaluru, Karnataka, India", "Bengaluru, Karnataka, India"), ("Paris, TX", "Paris, TX"),
                          ("Dublin, OH", "Dublin, OH"), ("Austin, TX (+2 more)", "Austin, TX (+2 more)")]:
            self.assertEqual(radar.clean_location(raw), want, raw)

def urllib_error():
    import urllib.error
    return urllib.error.URLError("HTTP 429")


class TestStudents(unittest.TestCase):
    def job(self, title, employment=""):
        return radar.Job(uid="x", company="c", title=title, url="https://x", employment=employment)

    def test_career_stage(self):
        cases = {
            "Legal Intern": "internship", "Concept Art Intern - Summer 2027": "internship",
            "Software Engineer, New Grad": "entry", "Associate Product Manager": "entry",
            "Assistant Editor, Visuals": "entry", "Marketing Coordinator": "entry",
            "Registered Nurse - New Graduate": "entry", "Brex Rotational Program": "entry",
            "Analyst I, Early Career": "entry", "Teacher (2026-27)": "entry",
            "Senior Engineer (New Graduate | 0-2 Years)": "entry",
            "Senior Accountant": "", "Associate General Counsel": "", "Software Engineer II": "",
            "Account Executive": "", "Assistant Manager": "", "Lead Teacher": "",
        }
        for title, want in cases.items():
            self.assertEqual(radar.career_stage(self.job(title)), want, title)
        # A whole list of new-grad roles counts as entry level.
        self.assertEqual(radar.career_stage(self.job("Product Designer", "Full-time, New grad")), "entry")

    def test_field_of(self):
        cases = {
            "Software Engineer, Finance": "tech", "Data Analyst Intern": "tech",
            "Legal Intern": "law", "Policy Fellow": "law", "Math Tutor": "education",
            "Registered Nurse - New Graduate": "health", "Recruiting Coordinator": "people",
            "Banqueting Intern": "hospitality", "Assistant Editor, Visuals": "media",
            "Concept Art Intern": "media", "Assistant Government Editor": "media", "Brand Marketing Intern": "marketing",
            "2027 Economist Intern": "business", "Capital Markets Intern": "business",
            "Mechanical Engineering Intern": "engineering", "Intern": "other",
        }
        for title, want in cases.items():
            self.assertEqual(radar.field_of(self.job(title)), want, title)
        # Every code is one the website knows.
        self.assertEqual([c for c, _, _ in radar.FIELDS],
                         ["tech", "media", "law", "education", "health", "people", "hospitality", "marketing", "business", "engineering"])

    def test_students_only_board_and_export(self):
        jobs = [self.job("Finance Intern"), self.job("Managing Director, Credit"), self.job("Associate Editor")]
        with mock.patch.object(radar, "get_json", return_value={}), \
             mock.patch.dict(radar.PARSERS, {"greenhouse": lambda d, n, b: list(jobs)}):
            kept = radar.fetch_company({"ats": "greenhouse", "board": "x", "students_only": True})
            every = radar.fetch_company({"ats": "greenhouse", "board": "x"})
        self.assertEqual([j.title for j in kept], ["Finance Intern", "Associate Editor"])
        self.assertEqual(len(every), 3)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "jobs.json"
            radar.write_export({}, kept, [], out)
            rows = {r["title"]: r for r in json.loads(out.read_text())["jobs"]}
        self.assertEqual((rows["Finance Intern"]["stage"], rows["Finance Intern"]["field"]), ("internship", "business"))
        self.assertEqual((rows["Associate Editor"]["stage"], rows["Associate Editor"]["field"]), ("entry", "media"))


class TestITRoles(unittest.TestCase):
    """IT and other tech internships beyond software engineering, with the real config."""
    IT_TITLES = [
        "Summer 2027 IT Intern-New York, NY",
        "Technology, GenAI & Automation - Intern",
        "Information Technology, Emerging Talent Intern (Summer)",
        "QA Intern",
        "Application Support Intern",
        "Business Systems Intern",
        "Help Desk Intern",
        "Computer Aide Temp Summer Intern",
        "Digital Transformation Office Intern",
    ]

    def setUp(self):
        with open(Path(radar.__file__).with_name("config.toml"), "rb") as fh:
            self.filters = tomllib.load(fh)["filters"]

    def job(self, title):
        return radar.Job(uid="x", company="c", title=title, url="https://x")

    def test_it_titles_alert_and_are_tech(self):
        for title in self.IT_TITLES:
            self.assertTrue(radar.matches(self.job(title), self.filters)[0], title)
            self.assertEqual(radar.field_of(self.job(title)), "tech", title)

    def test_not_tech(self):
        for title in ["Sales Intern", "Marketing Intern", "Digital Marketing Intern", "Make It Happen Intern"]:
            self.assertFalse(radar.matches(self.job(title), self.filters)[0], title)
        self.assertEqual(radar.field_of(self.job("Make It Happen Intern")), "other")   # "it", not "IT"
        self.assertEqual(radar.field_of(self.job("Digital Marketing Intern")), "marketing")
        self.assertEqual(radar.field_of(self.job("iOS Intern")), "tech")

    def test_capital_keywords(self):
        self.assertTrue(radar._has_keyword(self.job("IT Support Intern"), "IT"))
        self.assertFalse(radar._has_keyword(self.job("Make it count Intern"), "IT"))
        self.assertFalse(radar._has_keyword(self.job("ITALIAN Tutor"), "IT"))
        self.assertTrue(radar._has_keyword(self.job("Qa Intern"), "qa"))      # lowercase keyword: any case


class TestWorkablePinpoint(unittest.TestCase):
    def test_workable(self):
        data = {"name": "Grayce", "jobs": [
            {"title": "Future Graduates - Business Pathway", "shortcode": "AB12", "employment_type": "Full-time",
             "experience": "Entry level", "url": "https://apply.workable.com/j/AB12", "published_on": "2026-12-01",
             "city": "London", "state": "England", "country": "United Kingdom", "telecommuting": False},
            {"title": "Marketing", "shortcode": "CD34", "experience": "Internship", "url": "https://apply.workable.com/j/CD34",
             "telecommuting": True}]}
        a, b = radar.parse_workable(data, "Grayce", "grayce")
        self.assertEqual((a.uid, a.url, a.location), ("workable:grayce:AB12", "https://apply.workable.com/j/AB12", "London, England, United Kingdom"))
        self.assertEqual(radar.career_stage(a), "entry")          # from "experience": "Entry level"
        self.assertEqual((b.location, radar.career_stage(b)), ("Remote", "internship"))
        self.assertTrue(a.posted)

    def test_pinpoint(self):
        data = {"data": [{"id": "9", "title": "Graduate Design Technician", "url": "https://networkplus.pinpointhq.com/en/postings/9",
                          "employment_type_text": "Full Time", "workplace_type": "onsite",
                          "location": {"city": "Leeds", "province": "West Yorkshire", "name": "Leeds office"}}]}
        (j,) = radar.parse_pinpoint(data, "Network Plus", "networkplus")
        self.assertEqual((j.uid, j.location, radar.career_stage(j)), ("pinpoint:networkplus:9", "Leeds, West Yorkshire", "entry"))

    def test_workable_is_read_gently(self):
        self.assertEqual(radar.refresh_minutes({"ats": "workable", "board": "x"}), 360)
        self.assertEqual(radar.refresh_minutes({"ats": "workable", "board": "x", "every_minutes": 30}), 30)
        self.assertEqual(radar.refresh_minutes({"ats": "greenhouse", "board": "x"}), 0)

    def test_pinpoint_board_name_must_be_plain(self):
        # The name becomes the web address's host: "evil.com/x?" or "a.b" must never be fetched.
        with mock.patch.object(radar, "get_json") as get:
            for bad in ["evil.com/x?", "a.b", "x@y", "UPPER"]:
                with self.assertRaises(ValueError):
                    radar.fetch_company({"ats": "pinpoint", "board": bad})
            get.assert_not_called()


class TestSponsorship(unittest.TestCase):
    def test_reads_what_the_post_says(self):
        cases = {
            "Visa sponsorship is not available for this role.": "no",
            "This position is ineligible for visa sponsorship.": "no",
            "visa or work permit sponsorship is not provided.": "no",
            "we are unable to offer any type of employment-based immigration sponsorship for this program": "no",
            "must be authorized to work in the U.S. without employer sponsorship now or in the future": "no",
            "This position is not available for visa sponsorship now or in the future.": "no",
            "not eligible for employer-sponsored work authorization": "no",
            "U.S. citizenship is required.": "no",
            "Active security clearance or eligibility to obtain a US security clearance": "no",
            "<p>We are unable to sponsor H-1B visas</p>": "no",
            "&lt;p&gt;We do not offer sponsorship&lt;/p&gt;": "no",          # Greenhouse escapes its HTML
            "we do sponsor and take over sponsorship of employment visas": "yes",
            "Candidates requiring visa sponsorship are welcome to apply": "yes",
            "Visa sponsorship available where applicable.": "yes",
            "we sponsor work visas for full-time positions": "yes",
            # Not about visas, or not a clear answer: the post "doesn't say".
            "export laws without sponsorship for an export license.": "",
            "Lucid may but is not obligated to sponsor foreign national employees": "",
            "company-sponsored team events and a gym": "",
            "Great team, great pay.": "",
        }
        for text, want in cases.items():
            self.assertEqual(radar.sponsorship_of(text), want, text)

    def test_descriptions_read_once_and_remembered(self):
        jobs = [radar.Job(uid="greenhouse:acme:1", company="Acme", title="Finance Intern", url="https://x"),
                radar.Job(uid="greenhouse:acme:2", company="Acme", title="Senior Director", url="https://x"),  # not a student job
                radar.Job(uid="lever:acme:3", company="Acme", title="Design Intern", url="https://x", sponsor="yes")]
        cache = {}
        with mock.patch.object(radar, "get_json", return_value={"content": "We cannot sponsor visas."}) as get:
            radar.label_sponsorship(jobs, cache, 50)
            radar.label_sponsorship(jobs, cache, 50)       # second run: nothing read again
        self.assertEqual(get.call_count, 1)
        get.assert_called_with("https://boards-api.greenhouse.io/v1/boards/acme/jobs/1")
        self.assertEqual([j.sponsor for j in jobs], ["no", "", "yes"])
        self.assertEqual(cache[radar.SPONSOR_KEY], {"greenhouse:acme:1": "no"})
        # A Lever job was already read from its own feed: never looked up again.
        lever = radar.Job(uid="lever:acme:9", company="Acme", title="Design Intern", url="https://jobs.lever.co/acme/" + "a" * 8 + "-aaaa-aaaa-aaaa-" + "a" * 12)
        with mock.patch.object(radar, "get_json") as get:
            radar.label_sponsorship(jobs + [lever], cache, 50)
        get.assert_not_called()
        radar.label_sponsorship(jobs[1:], cache, 50)      # job 1 closed: forgotten
        self.assertEqual(cache[radar.SPONSOR_KEY], {})

    def test_detail_urls_only_official_apis(self):
        J = lambda uid, url="": radar.Job(uid=uid, company="c", title="t", url=url)
        self.assertEqual(radar.detail_url(J("list:x:1", "https://job-boards.greenhouse.io/acme/jobs/42?gh_src=x")),
                         "https://boards-api.greenhouse.io/v1/boards/acme/jobs/42")
        self.assertEqual(radar.detail_url(J("smartrecruiters:Bosch:7")), "https://api.smartrecruiters.com/v1/companies/Bosch/postings/7")
        self.assertIsNone(radar.detail_url(J("list:x:2", "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1")))
        self.assertIsNone(radar.detail_url(J("list:x:3", "https://evil.com/boards.greenhouse.io/acme/jobs/1")))


class TestConfig(unittest.TestCase):
    def test_shipped_config_loads(self):
        import tomllib
        cfg = tomllib.loads((Path(radar.HERE) / "config.toml").read_text())
        self.assertIn("internship", cfg["filters"]["job_types"])
        for c in cfg["companies"]:
            self.assertIn(c["ats"], radar.PARSERS)    # only the official public board APIs
            self.assertTrue(c["board"])


if __name__ == "__main__":
    unittest.main()
