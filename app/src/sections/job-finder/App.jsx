'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useJobs, when, ago, matchesTab, tabAlias, FIELDS, VISA, matchesVisa, updatedText, store, Places } from '../../data.js';
import SuggestInput from './SuggestInput.jsx';

const PAGE = 30;
const TABS = [['internship', 'Internships'], ['new-grad', 'New grad'], ['part-time', 'Part-time'], ['all', 'All jobs']];
const AGES = [[1, 'Today'], [3, '3 days'], [7, 'This week'], [0, 'Anytime']];

const icon = (d) => <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>;
const features = [
  ['Fresh', 'Checked every 15 minutes', icon(<><circle cx="10" cy="10" r="7.25"/><path d="M10 5.5V10l3 2"/></>)],
  ['Every major', 'Business, arts, health, law, tech and more', icon(<><path d="M4 6h12M4 10h12M4 14h7"/></>)],
  ['Everywhere', 'Any city or country, plus LinkedIn and Indeed', icon(<><circle cx="10" cy="10" r="7.25"/><path d="M2.75 10h14.5M10 2.75c2 2.2 2.9 4.6 2.9 7.25S12 15.05 10 17.25C8 15.05 7.1 12.65 7.1 10S8 4.95 10 2.75z"/></>)],
  ['Faster', 'Radar Helper fills the basics for you', icon(<><path d="M11 2.75 4.5 11h5l-1 6.25L15.5 9h-5l.5-6.25z"/></>)],
];

function dayGroup(t) {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  if (t >= start) return 'Today';
  if (t >= start - 86400) return 'Yesterday';
  if (t >= start - 6 * 86400) return 'Earlier this week';
  return 'Older';
}

function readHash(hash = location.hash) {
  const p = new URLSearchParams(hash.slice(1));
  const tab = tabAlias(p.get('tab'));
  return {
    tab: TABS.some(([t]) => t === tab) ? tab : 'internship',
    field: FIELDS.some(([f]) => f === p.get('field')) ? p.get('field') : '',
    visa: VISA.some(([v]) => v && v === p.get('visa')) ? p.get('visa') : '',
    q: p.get('q') || '', where: p.get('where') || '',
    age: p.has('age') ? +p.get('age') || 0 : 7,
  };
}

function writeHash(s) {
  const p = new URLSearchParams();
  if (s.tab !== 'internship') p.set('tab', s.tab);
  if (s.field) p.set('field', s.field);
  if (s.visa) p.set('visa', s.visa);
  if (s.q) p.set('q', s.q);
  if (s.where) p.set('where', s.where);
  if (s.age !== 7) p.set('age', s.age);
  const h = p.toString();
  history.replaceState(null, '', h ? '#' + h : location.pathname + location.search);
}

function Elsewhere({ tab, q, where }) {
  const e = encodeURIComponent;
  const typeWord = { internship: 'internship', 'new-grad': 'entry level', 'part-time': 'part time' }[tab] || '';
  const kw = [q, typeWord].filter(Boolean).join(' ');
  const jt = { internship: 'I', 'new-grad': 'F', 'part-time': 'P' }[tab] || '';
  const level = { internship: '&f_E=1', 'new-grad': '&f_E=2' }[tab] || '';
  // Wellfound (startup jobs) uses readable addresses: /role/l/<role>/<city>, /role/<role>, /location/<city>.
  const slug = (x) => x.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const role = slug(q), city = slug((where || '').split(/[,;]/)[0]);
  const wellfound = 'https://wellfound.com/' + (role && city ? `role/l/${role}/${city}` : role ? `role/${role}` : city ? `location/${city}` : 'jobs');
  const links = [
    ['LinkedIn', `https://www.linkedin.com/jobs/search/?keywords=${e(q)}${where ? '&location=' + e(where) : ''}${jt ? '&f_JT=' + jt : ''}${level}&f_TPR=r604800&sortBy=DD`],
    ['Handshake', `https://app.joinhandshake.com/job-search?query=${e(kw)}`],
    ['Wellfound', wellfound],
    ['Indeed', `https://www.indeed.com/jobs?q=${e(kw)}&l=${e(where)}&sort=date&fromage=7`],
    ['Google', `https://www.google.com/search?ibp=htl;jobs&q=${e((kw || 'jobs') + ' jobs' + (where ? ' ' + where : ''))}`],
  ];
  return <p className="elsewhere">Didn’t find it? Same search on {links.map(([n, u]) => <a key={n} href={u} target="_blank" rel="noopener noreferrer">{n}</a>)}</p>;
}

export default function App() {
  const { data, error } = useJobs();
  // Start from the defaults (what the server pre-renders), then apply the #hash once loaded.
  const [s, setS] = useState(() => readHash(''));
  const [shown, setShown] = useState(PAGE);
  const lastVisit = useRef(store.get('radar.lastVisit', 0)).current;
  const sectionRef = useRef(null);
  const qRef = useRef(null);
  const update = (patch) => { setS((prev) => ({ ...prev, ...patch })); setShown(PAGE); };

  const loaded = useRef(false);
  useEffect(() => { setS(readHash()); }, []);
  useEffect(() => { if (loaded.current) writeHash(s); else loaded.current = true; }, [s]);
  useEffect(() => {
    // Menu links like "#tab=part-time" switch the tab and bring the list into view.
    const onHash = () => {
      if (!location.hash.includes('=')) return;
      setS(readHash()); setShown(PAGE);
      sectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => { if (data) store.set('radar.lastVisit', Math.floor(Date.now() / 1000)); }, [data]);
  const arrivedWithSearch = useRef(typeof location !== 'undefined' && location.hash.includes('=')).current;
  useEffect(() => {
    if (data && arrivedWithSearch) sectionRef.current?.scrollIntoView({ block: 'start' });
  }, [data]);

  const jobs = data ? data.jobs : [];
  // The four filters, as tests. The list uses all four. Each control counts jobs with every
  // *other* filter applied, so a number always matches what you see after clicking it.
  const min = s.age ? Date.now() / 1000 - s.age * 86400 : 0;
  const places = useMemo(() => Places.parse(s.where), [s.where]);
  const words = useMemo(() => s.q.toLowerCase().split(/\s+/).filter(Boolean), [s.q]);
  const inPlace = (j) => !places.length || Places.matches(j.location, places);
  const hasWords = (j) => words.every((w) => j._text.includes(w));
  const inField = (j) => !s.field || (j.field || 'other') === s.field;
  const inVisa = (j) => matchesVisa(j, s.visa);

  // Tab + time range: the starting point for everything below.
  const pool = useMemo(() => jobs.filter((j) => matchesTab(j, s.tab) && (!min || when(j) >= min)),
    [jobs, s.tab, s.age]);
  // Field menu: jobs matching location, keywords and visa choice, counted per field.
  const fieldCounts = useMemo(() => {
    const n = {};
    for (const j of pool) if (inPlace(j) && hasWords(j) && inVisa(j)) n[j.field || 'other'] = (n[j.field || 'other'] || 0) + 1;
    return n;
  }, [pool, places, words, s.visa]);
  // Visa menu: jobs matching location, keywords and field, counted per choice.
  const visaCounts = useMemo(() => {
    const n = { '': 0, need: 0, offers: 0 };
    for (const j of pool) if (inPlace(j) && hasWords(j) && inField(j)) {
      n[''] += 1; if (j.sponsor !== 'no') n.need += 1; if (j.sponsor === 'yes') n.offers += 1;
    }
    return n;
  }, [pool, places, words, s.field]);
  // Role dropdown counts: everything but keywords. Place dropdown counts: everything but location.
  const rolePool = useMemo(() => pool.filter((j) => inField(j) && inVisa(j) && inPlace(j)), [pool, s.field, s.visa, places]);
  const placePool = useMemo(() => pool.filter((j) => inField(j) && inVisa(j) && hasWords(j)), [pool, s.field, s.visa, words]);
  const list = useMemo(() => rolePool.filter(hasWords).sort((a, b) => when(b) - when(a)), [rolePool, words]);

  const groups = [];
  for (const j of list.slice(0, shown)) {
    const g = dayGroup(when(j));
    if (!groups.length || groups[groups.length - 1][0] !== g) groups.push([g, []]);
    groups[groups.length - 1][1].push(j);
  }
  const safe = (u) => (/^https?:\/\//i.test(u || '') ? u : '#');

  return <main>
    <section className="learn-section" id="jobs" ref={sectionRef} aria-labelledby="learn-title">
      <div className="intro">
        <h1 id="learn-title">Find your first role</h1>
        <p>The newest internships and new-grad jobs for students in every major, from business and nursing to art, law and engineering, straight from employers’ own job pages.</p>
        <button className="button explore" onClick={() => qRef.current?.focus()}>Search jobs</button>
      </div>
      <div className="features">
        {features.map(([title, description, svg]) => <div className="feature" key={title}>
          <span className="feature-icon">{svg}</span>
          <strong>{title}</strong><span>{description}</span>
        </div>)}
      </div>

      {/* The product shot: the live job search itself. */}
      <div className="finder" role="region" aria-label="Job search">
        <div className="finder-bar"><span /><span /><span /></div>
        <div className="finder-body">
          <div className="tabrow">
            <div className="tabs" role="tablist">
              {TABS.map(([t, label]) => <button key={t} role="tab" aria-selected={s.tab === t} onClick={() => update({ tab: t })}>{label}</button>)}
            </div>
            <div className="menus">
            {/* Field of study: one compact menu. Counts follow the location and keyword boxes. */}
            <label className="field-pick">
              <span className="sr-only">Field of study</span>
              <select value={s.field} onChange={(e) => update({ field: e.target.value })} data-on={s.field ? '' : undefined}>
                <option value="">All fields ({Object.values(fieldCounts).reduce((x, y) => x + y, 0).toLocaleString()})</option>
                {FIELDS.filter(([f]) => f === s.field || fieldCounts[f]).map(([f, label]) =>
                  <option key={f} value={f}>{label} ({(fieldCounts[f] || 0).toLocaleString()})</option>)}
              </select>
            </label>
            {/* Visa sponsorship: only what each post itself says. */}
            <label className="field-pick">
              <span className="sr-only">Visa sponsorship</span>
              <select value={s.visa} onChange={(e) => update({ visa: e.target.value })} data-on={s.visa ? '' : undefined}>
                {VISA.map(([v, label]) => <option key={v} value={v}>{label} ({visaCounts[v].toLocaleString()})</option>)}
              </select>
            </label>
            </div>
          </div>
          <div className="search">
            <SuggestInput inputRef={qRef} kind="role" value={s.q} pool={rolePool} vocab={jobs}
              placeholder="Job title or keyword, e.g. marketing, nurse, editor, finance"
              onChange={(q) => update({ q: q.trim() })} />
            <SuggestInput kind="place" value={s.where} pool={placePool} vocab={jobs}
              placeholder="Location, e.g. London, United Kingdom or New York, NY"
              onChange={(w) => update({ where: w.trim().replace(/,$/, '').trim() })} />
          </div>
          <div className="when">
            {AGES.map(([a, label]) => <button key={a} aria-pressed={s.age === a} onClick={() => update({ age: a })}>{label}</button>)}
            <span className="count">{data ? `${list.length.toLocaleString()} jobs` : ''}</span>
          </div>

          {error ? <div className="empty">Couldn’t load jobs right now. Refresh in a minute.</div>
            : !data ? <div className="empty">Loading the newest jobs…</div>
            : !list.length ? <div className="empty">{s.where ? <>No jobs in {s.where} on Radar yet.<br />Try <b>Anytime</b>, another tab, or the same search on LinkedIn or Indeed below.</> : <>Nothing here yet.<br />Try a wider time range, fewer words, another field, or another tab.</>}</div>
            : <div className="results">
              {groups.map(([g, items]) => <section className="group" key={g}>
                <h2>{g}</h2>
                {items.map((j) => <div className="job" key={j.id}>
                  <div className="job-main">
                    <a className="job-title" href={safe(j.url)} target="_blank" rel="noopener noreferrer">
                      {lastVisit > 0 && when(j) > lastVisit && <span className="dot" title="New since your last visit" />}{j.title}
                    </a>
                    <div className="job-meta">{j.company}{j.location ? ' · ' + j.location : ''}
                      {j.sponsor === 'no' && <span className="visa no" title="The post says it won't sponsor a work visa">No sponsorship</span>}
                      {j.sponsor === 'yes' && <span className="visa yes" title="The post says it sponsors work visas">Sponsors visas</span>}
                    </div>
                  </div>
                  <span className="age" title={new Date(when(j) * 1000).toLocaleString()}>{ago(when(j))}</span>
                  <a className="apply" href={safe(j.url)} target="_blank" rel="noopener noreferrer">Apply</a>
                </div>)}
              </section>)}
              {list.length > shown && <button className="more" onClick={() => setShown(shown + PAGE)}>Show more</button>}
            </div>}
          <Elsewhere tab={s.tab} q={s.q} where={s.where} />
        </div>
      </div>
    </section>
    {data && <a className="workday" href="#jobs">{data.jobs.length.toLocaleString()} open jobs · updated {updatedText(data.generated)}</a>}
  </main>;
}
