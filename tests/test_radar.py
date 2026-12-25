"""Offline tests: run with  python -m unittest discover tests"""
import json
import sys
import tempfile
import time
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
        job = radar.Job(uid="x:1", company="C", title="Software Intern Summer 2027", url="u")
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
        job = radar.Job(uid="x:1", company="C", title="Software Intern Summer 2027", url="u")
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
        known = radar.Job(uid="ashby:abco:new", company="C", title="Software Intern Summer 2027", url="u")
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
ADZUNA = {"results": [
    {"id": "77", "title": "Data Intern", "company": {"display_name": "Acme"},
     "location": {"display_name": "Boston, MA"}, "redirect_url": "https://adz/77",
     "created": NOW_ISO, "contract_time": "part_time", "contract_type": "contract"},
]}


class TestNewSources(unittest.TestCase):
    def test_smartrecruiters(self):
        a, b = radar.parse_smartrecruiters(SMARTRECRUITERS, "Cafe Co", "CafeCo")
        self.assertEqual((a.uid, a.url), ("smartrecruiters:CafeCo:1", "https://jobs.smartrecruiters.com/CafeCo/1"))
        self.assertEqual(radar.job_type_of(a), {"part-time"})
        self.assertIn("Remote", b.location)
        self.assertTrue(radar.matches(a, {"job_types": ["part-time"], "locations": ["boston"]})[0])

    def test_adzuna(self):
        (j,) = radar.parse_adzuna(ADZUNA, "test")
        self.assertEqual((j.uid, j.company, j.url), ("adzuna:77", "Acme", "https://adz/77"))
        self.assertEqual(radar.job_type_of(j), {"internship", "part-time", "contract"})

    def test_adzuna_skipped_without_keys(self):
        with mock.patch.dict(radar.os.environ, {}, clear=True):
            self.assertEqual(radar.fetch_search({"what": "x"}), [])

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


WORKDAY = {"total": 3, "jobPostings": [
    {"title": "Registered Nurse", "externalPath": "/job/US-MA-Boston/Registered-Nurse_R1", "locationsText": "Boston, MA",
     "postedOn": "Posted Today", "bulletFields": ["R1"]},
    {"title": "Data Analyst", "externalPath": "/job/US-CA-Santa-Clara/Data-Analyst_R2", "locationsText": "3 Locations",
     "postedOn": "Posted 5 Days Ago", "bulletFields": ["R2"]},
    {"title": "Store Team Member", "externalPath": "/job/x/Store_R3",
     "locationsText": "1100 SW 57th St, Topeka,KS 66609-1261", "postedOn": "Posted Yesterday"}]}


class TestWorkday(unittest.TestCase):
    def test_parse(self):
        base, api = radar.workday_api("https://acme.wd5.myworkdayjobs.com/en-US/AcmeCareers")
        self.assertEqual(api, "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/AcmeCareers/jobs")
        a, b, c = radar.parse_workday(WORKDAY, "Acme", base, now=1_000_000.0)
        self.assertEqual((a.uid, a.url), ("workday:acme:R1", base + "/job/US-MA-Boston/Registered-Nurse_R1"))
        self.assertEqual((a.posted, b.posted, c.posted), (1_000_000.0, 1_000_000.0 - 5 * 86400, 1_000_000.0 - 86400))
        self.assertEqual((b.location, c.location, c.uid), ("Santa Clara, CA (+2 more)", "Topeka, KS", "workday:acme:R3"))

    def test_locations(self):
        for text, path, want in [("Japan - Tokyo", "", "Tokyo, Japan"), ("USA - Hazelwood, MO", "", "Hazelwood, MO"),
                                 ("US, New Mexico, Albuquerque", "", "Albuquerque, NM"), ("Oak Bluffs-MA", "", "Oak Bluffs, MA"),
                                 ("2 Locations", "/job/Bangalore-India/x", "Bangalore, India (+1 more)"),
                                 ("Winston-Salem, NC", "", "Winston-Salem, NC")]:
            self.assertEqual(radar._workday_location(text, path), want)

    def test_cache_reuses_until_due_and_survives_failures(self):
        cfg = {"companies": [{"name": "Acme", "ats": "workday", "url": "https://acme.wd5.myworkdayjobs.com/Acme"}]}
        job = radar.Job(uid="workday:acme:1", company="Acme", title="Nurse", url="u")
        cache = {}
        with mock.patch.object(radar, "fetch_company", return_value=[job]) as f:
            radar.collect(cfg, cache)
            jobs, errors = radar.collect(cfg, cache)       # within the hour: not fetched again
        self.assertEqual((f.call_count, [j.title for j in jobs], errors), (1, ["Nurse"], []))
        for v in cache.values():
            v["fetched"] -= 3601                           # an hour later the board is due, and it fails
        with mock.patch.object(radar, "fetch_company", side_effect=urllib_error()):
            jobs, errors = radar.collect(cfg, cache)
        self.assertEqual([j.title for j in jobs], ["Nurse"])
        self.assertIn("last good results", errors[0])


    def test_slow_boards_are_spread_across_runs(self):
        cfg = {"companies": [{"name": f"W{i}", "ats": "workday", "url": f"https://w{i}.wd1.myworkdayjobs.com/S"}
                             for i in range(5)]}
        calls, cache = [], {}
        def fake(c):
            calls.append(c["name"])
            return [radar.Job(uid=c["name"], company=c["name"], title="t", url="u")]
        with mock.patch.object(radar, "fetch_company", side_effect=fake):
            first, _ = radar.collect(cfg, cache)
            second, _ = radar.collect(cfg, cache)
            radar.collect(cfg, cache)
        self.assertEqual(calls, ["W0", "W1", "W2", "W3", "W4"])   # 3, then 2, then none (all fresh)
        self.assertEqual((len(first), len(second)), (3, 5))

    def test_adzuna_locations(self):
        loc = lambda *area: {"area": list(area), "display_name": area[-1]}
        self.assertEqual(radar._adzuna_location(loc("US", "Texas", "Travis County", "Austin"), "us"), "Austin, TX")
        self.assertEqual(radar._adzuna_location(loc("UK", "London", "Hackney"), "gb"), "Hackney, United Kingdom")
        self.assertEqual(radar._adzuna_location(loc("Canada", "Ontario", "Toronto"), "ca"), "Toronto, Ontario, Canada")
        self.assertEqual(radar._adzuna_location(loc("India", "Karnataka", "Bangalore"), "in"), "Bangalore, India")

    def test_adzuna_searches_cached_and_skipped_without_keys(self):
        cfg = {"searches": [{"name": f"S{i}", "country": "gb"} for i in range(3)]}
        calls, cache = [], {}
        def fake(s):
            calls.append(s["name"])
            return [radar.Job(uid=s["name"], company="c", title="t", url="u")]
        with mock.patch.object(radar, "fetch_search", side_effect=fake):
            with mock.patch.dict("os.environ", {}, clear=True):
                radar.collect(cfg, cache)                       # no keys: nothing asked, nothing cached
            with mock.patch.dict("os.environ", {"ADZUNA_APP_ID": "x", "ADZUNA_APP_KEY": "y"}):
                radar.collect(cfg, cache)
                radar.collect(cfg, cache)
                jobs, _ = radar.collect(cfg, cache)
        self.assertEqual((calls, len(jobs)), (["S0", "S1", "S2"], 3))    # 2 per run, then all fresh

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

def urllib_error():
    import urllib.error
    return urllib.error.URLError("HTTP 429")


class TestConfig(unittest.TestCase):
    def test_shipped_config_loads(self):
        import tomllib
        cfg = tomllib.loads((Path(radar.HERE) / "config.toml").read_text())
        self.assertIn("internship", cfg["filters"]["job_types"])
        for c in cfg["companies"]:
            if c["ats"] == "workday":
                radar.workday_api(c["url"])            # a usable Workday address
            else:
                self.assertIn(c["ats"], radar.PARSERS)
                self.assertTrue(c["board"])


if __name__ == "__main__":
    unittest.main()
