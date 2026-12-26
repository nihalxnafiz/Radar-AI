# Radar

**Internships and new-grad jobs for students in every major, first — plus a helper that fills in the boring parts of applications.**

- **Website:** https://nihalxnafiz.github.io/Radar-AI/ — one simple list, newest at the top,
  grouped into Today / Yesterday / This week. Tabs for Internships, New grad and Part-time,
  a field menu (Business & finance, Marketing & comms, Media, design & arts, Law, policy &
  nonprofit, Education, Health & science, People & HR, Hospitality & retail, Engineering,
  Tech & data), a search box and a location box.
- **Radar Helper (browser extension):** on a job application, click it and it fills your
  name, email, phone, links and school and attaches your resume. **You** check it, answer the
  other questions and press submit. It can also pop up a notification when new jobs that
  match what you want appear.

Everything updates by itself every 15 minutes. GitHub's own schedule only fires every few
hours, so each run starts the next one (the `next-run` job in `.github/workflows/radar.yml`,
using GitHub's built-in token). To pause it, add a repository variable `RADAR_CHAIN` = `off`
(Settings → Secrets and variables → Actions → Variables).

## Where the jobs come from

- **Company job boards** (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Pinpoint) listed in `config.toml`,
  read through each system's official public job-board API or feed. Workable boards are read gently:
  each every 6 hours, 2 per run, one request at a time. Radar uses no private or unofficial APIs.
- **SimplifyJobs lists:** thousands of Summer 2027 internships and new-grad jobs.

Boards marked `students_only = true` (banks, newsrooms, game studios, nonprofits...) only send
their internships and new-grad / entry-level roles. Every job gets two labels in `radar.py`:
a career stage (`career_stage`: internship, entry, or neither) and a field (`field_of`, the
`FIELDS` list). Both are worked out from the job title, so a few land in the wrong field.

**Visa sponsorship** (`sponsorship_of`): Radar reads each student job's description for what it
says about sponsoring work visas: "No sponsorship" (won't sponsor, citizens only, security
clearance) or "Sponsors visas". Most posts don't say, and those are shown as not stated. On the
site, "Need sponsorship" hides only posts that say they won't sponsor. Descriptions come from feeds
that include them (Lever, Ashby, Workable, Pinpoint), or are read once per job through the official
per-job APIs (Greenhouse, SmartRecruiters, Lever, Ashby) and remembered in `cache.json`. Jobs on
systems without a public API (Workday and similar) can't be checked.

LinkedIn, Handshake, Wellfound and Indeed don't allow automatic checking, so the website has
one-click links that run your same search on them.


## Where things are (for debugging)

| Path | What it is |
|---|---|
| `radar.py` | The collector: reads every job board, filters, writes `jobs.json` for the site |
| `config.toml` | Which companies and sources are watched, and the default filters |
| `tests/` | Offline tests: `python -m unittest discover tests` |
| `app/` | The website (React + Vite). Each page section is its own folder in `app/src/sections/` |
| `extension/` | Radar Helper, the Chrome extension. `places.js` is shared with the website |
| `.github/workflows/radar.yml` | The 15-minute job: test, build the site, collect jobs, publish |
| `radar-state` branch | The radar's memory: `seen.json` (when each job first appeared) and `cache.json` (last results of any board set to refresh less often). Kept off `main` on purpose, so `main` only holds real changes |

- **Did a run work?** Open the Actions tab and click a run: the summary lists jobs per source and any board that failed.
- **Check every board by hand:** `python radar.py --check`.
- **Start the memory over:** delete the `radar-state` branch. The next run starts fresh and saves the current jobs quietly (no flood of "new").
## Install Radar Helper (2 minutes, Chrome / Edge / Brave)

1. On the website, click **Get the helper → Download Radar Helper** (top right).
2. Unzip it.
3. Go to `chrome://extensions`, turn on **Developer mode** (top right).
4. Click **Load unpacked** and pick the unzipped `radar-helper` folder.
5. Pin it (puzzle icon 🧩), open it, and fill in **My info** + your resume once.

Using it: open a job's application form → click the Radar icon → **Fill this application**
(or press `Alt+Shift+F`). Filled fields get a green outline. Dropdowns (like school pickers),
yes/no questions and demographic questions are left for you. It never submits.

Alerts: in the extension's **Alerts** tab, turn on "Tell me about new jobs" and pick the
kind of job, keywords and location. It checks every 15 minutes while your browser is open.

Your info and resume are saved only in your browser on your computer.

## Add a company

In `config.toml`, add a `[[companies]]` block. Click "Apply" on one of the company's jobs
and look at the link to see which system it uses:

```
jobs.ashbyhq.com/notion             -> ats = "ashby",      board = "notion"
boards.greenhouse.io/stripe         -> ats = "greenhouse", board = "stripe"
jobs.lever.co/palantir              -> ats = "lever",      board = "palantir"
jobs.smartrecruiters.com/Visa1      -> ats = "smartrecruiters", board = "Visa1"
```

Saving `config.toml` on GitHub updates the site within a few minutes.

## The website code

The site is a Next.js app in `app/` (React, App Router). `app/app/layout.jsx` holds the page
title and fonts, and `app/app/page.jsx` lists the sections in order. Each part of the page is its own
folder in `app/src/sections/` with its own `App.jsx` and `style.css`; every stylesheet is
wrapped in `@scope (.<folder>-root)` so the sections can't affect each other. The layout is
based on the sanalabs.com sections from 21st.dev, restyled with Radar's own name and content.
GitHub Actions builds it on every run and publishes it together with `jobs.json`.
It is exported as a static site (`app/out/`), so GitHub Pages can host it for free; moving to a
host with a server later (for accounts and payments) needs no rewrite.

## Run it on your laptop (optional)

Needs Python 3.11+. No packages to install.

```
python radar.py --check                                  # can every board be reached?
python radar.py --search "robotics" --type internship --where boston
python radar.py --export app/public/jobs.json   # then: cd app && npm install && npm run dev
                                                # and open http://localhost:3000
python -m unittest discover tests
```

## Security and privacy

- **Official public APIs only.** Jobs come from each job system's documented public job-board API
  (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Pinpoint) and public lists on GitHub.
  Radar never uses private or unofficial APIs, never pretends to be a browser, and never scrapes
  sites that don't allow it (that's why LinkedIn, Handshake, Wellfound and Indeed are links, not sources).
- **No secrets in the repo, ever.** Keys (for optional alerts) go in Settings → Secrets and variables →
  Actions, where GitHub keeps them encrypted. Your personal info and resume stay in Radar Helper on
  your own computer and are never uploaded anywhere.
- **The workflow can only do its job.** Nothing gets permissions by default; the collector may only
  save the `radar-state` branch and the publisher may only publish the site. GitHub actions are pinned to
  exact versions, npm packages can't run install scripts, and the write token goes to one command only.
- **The website only loads its own files** (a Content Security Policy), and only normal web links
  are ever shown or opened, so a bad link in an outside job list can't run code.

## Good to know

- Everything in this repo is public (code and `config.toml`). Your info and resume live only
  in the extension, never in the repo. Don't put personal details in `apply-kit.md` here.
- GitHub turns off scheduled runs in repos with no activity for 60 days. The radar commits
  its memory to the `radar-state` branch as it runs, which keeps it on; if it ever stops, click **Enable workflow**
  in the Actions tab.
- Phone alerts (ntfy) still work if you ever add an `NTFY_TOPIC` secret, but you don't need them.
