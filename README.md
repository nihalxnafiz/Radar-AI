# Job Radar

Watches company job boards every 15 minutes and sends a notification to your
phone when a new job matches what you want: job type (internship, part-time,
full-time), role, term (like Summer 2027) and location.

It also builds a **search website** (free, on GitHub Pages) where you can
search every job it collects by role, job type (internship, part-time,
full-time, contract), location, remote, term and date posted, and then
open the same search on LinkedIn, Handshake, Indeed and other sites in one click.

It does **not** apply for you. It gets you there first, and `apply-kit.md`
helps you finish the application in about 5 minutes.

## What it watches

- **Company boards directly:** any company on Greenhouse, Lever, Ashby or
  SmartRecruiters (many startups and big employers use these). You hear about
  a job as soon as it's posted.
- **The SimplifyJobs lists:** community lists covering thousands of
  Summer 2027 internships and full-time new-grad jobs.
- **Adzuna (optional, free key):** a job search that collects listings from
  thousands of job sites. Best for part-time and local jobs. See step 6.

**LinkedIn, Handshake and Indeed** don't allow automatic checking (it breaks
their terms and can get your account suspended), so the radar doesn't scrape
them. Instead, the website's **"Search this on other sites"** panel opens
your exact search on each of them. Turn on their own job alerts there too.

## Setup (about 15 minutes, all free)

1. **Get the phone app.** Install **ntfy** (iPhone or Android). Tap **+** and
   subscribe to a topic with a long random name that only you know, for example
   `nafi-radar-7q2k9x`. Anyone who knows the name can read your alerts, so
   don't share it.
2. **Make a GitHub repository.** On github.com, click **New repository**.
   Make it **public**: public repos get free unlimited Actions minutes. Checking
   every 15 minutes in a private repo uses about 2,900 minutes a month, which
   is more than the free 2,000. (Nothing private is stored in the repo; your
   ntfy topic stays secret, see step 4.)
3. **Upload these files.** Upload everything in this folder, keeping the
   `.github/workflows/radar.yml` path. Uploading through the website works,
   or use `git push`.
4. **Add your ntfy topic as a secret.** In the repo: **Settings → Secrets and
   variables → Actions → New repository secret**. Name: `NTFY_TOPIC`. Value:
   your topic name from step 1.
   (Optional: add `DISCORD_WEBHOOK` too to also get Discord messages.)
5. **Turn on the website.** In the repo: **Settings → Pages → Build and
   deployment → Source: GitHub Actions**.
6. **(Optional) Add Adzuna** for part-time and local jobs from many job sites:
   sign up free at developer.adzuna.com, then add two more secrets,
   `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. Edit the `[[searches]]` in
   `config.toml` to choose what it searches for.
7. **Turn it on and test.** Go to the **Actions** tab, enable workflows if
   asked, click **Job Radar → Run workflow**. The first run saves all
   jobs that are already open, without alerting. After that, every new match
   sends an alert. When it finishes, your website is at
   `https://YOUR-USERNAME.github.io/REPO-NAME/`.

## The search website

- Type a role, skill or company. Use quotes for a phrase (`"data analyst"`)
  and a minus to hide words (`-senior`).
- Pick job types, a location (several work: `boston, cambridge`), **Remote
  only**, and how recently it was posted. **More filters** has term
  (e.g. Summer 2027), source, and words to hide.
- **☆ Save** jobs to come back to them; **New** marks jobs posted since your
  last visit. Both are remembered in your browser.
- The page address keeps your search, so you can bookmark or share it.
- **Get phone alerts for this search** turns your current search into
  settings for `config.toml`, with a button that opens the file on GitHub.

## Change what you get alerted for

Edit `config.toml`. Everything is explained inside it:

- `job_types`: `"internship"`, `"part-time"`, `"full-time"`
- `role_keywords`: words in the job title, like `"software"` or `"robotics"`
- `exclude_keywords`: words that rule a job out, like `"senior"`
- `terms`: like `"summer 2027"`
- `locations`: like `"boston"`, `"remote"`
- `[[companies]]`: add any company. Click "Apply" on one of its jobs and look
  at the link to see which system it uses and its board name. A newly added
  company is saved quietly on its first check, so it won't flood your phone.
- `[[lists]]` and `[[searches]]`: the big lists and the optional Adzuna searches.

The website shows *every* job from your sources. `[filters]` only decides
which ones send a phone alert.

## Run it on your laptop (optional)

Needs Python 3.11 or newer. No packages to install.

```
python radar.py --check      # test that every company board can be reached
python radar.py --dry-run    # show matching jobs right now; sends and saves nothing
python radar.py              # real run: alerts on new matches (set NTFY_TOPIC first)
python radar.py --search "robotics" --type internship --where boston   # quick search
python radar.py --export web/jobs.json   # then open the website locally (below)
python -m unittest discover tests   # run the tests
```

To try the website on your laptop: run the export line above, then
`python -m http.server -d web` and open http://localhost:8000.

## Good to know

- GitHub's 15-minute schedule can run 5 to 15 minutes late at busy times.
- Alerts marked **"Check: term not stated"** are jobs that match but don't say
  their term. Open them to confirm.
- If a company board fails in `--check`, its `ats` or `board` name is wrong.
- Don't add LinkedIn or Handshake to the radar. They ban automated checking
  and can suspend your account. Use the website's links and their own alerts.
- GitHub turns off scheduled workflows in repos with no activity for 60 days.
  The radar commits `state/seen.json` as it runs, which normally keeps it on;
  if it ever stops, click **Enable workflow** in the Actions tab.
