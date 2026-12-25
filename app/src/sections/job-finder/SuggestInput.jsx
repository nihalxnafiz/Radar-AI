'use client';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Places } from '../../data.js';

// Every country and every city/town with 15,000+ people (GeoNames), loaded the first
// time someone opens the location box.
let worldPromise = null;
function loadWorld() {
  if (!worldPromise) {
    worldPromise = fetch('world-places.json').then((r) => r.json())
      .then((d) => [...d.countries, ...d.cities]).catch(() => []);
  }
  return worldPromise;
}

// Type-ahead search box. Suggestions come from the jobs in the current tab and
// time range, so each count is exactly what you'll see after picking it.
const STOP = /\b(intern(ship)?s?|co-?op|summer|fall|autumn|winter|spring|new grad(uate)?|20\d\d|part[- ]time|full[- ]time|contract|temporary|i{1,3}|iv|level \d|entry[- ]level|early career|university grad(uate)?|student|sy|ay)\b/gi;
const CANON = { 'new york city, ny': 'New York, NY', 'nyc': 'New York, NY', 'new york': 'New York, NY', 'new york city': 'New York, NY',
  'new york, united states': 'New York, NY', 'new york city, united states': 'New York, NY',
  'sf': 'San Francisco, CA', 'san francisco': 'San Francisco, CA', 'la': 'Los Angeles, CA',
  'los angeles': 'Los Angeles, CA', 'dc': 'Washington, DC', 'washington dc': 'Washington, DC' };

function roleOf(title) {
  let t = title.replace(/\(.*?\)|\[.*?\]/g, ' ').split(/\s[-–—|:\/]\s|,/)[0];
  t = t.replace(STOP, ' ').replace(/[^\p{L}\p{N}&+#.' ]+/gu, ' ').replace(/\s+/g, ' ').trim().replace(/(\s+\d+)+$/, '');
  return t.length >= 3 && t.split(' ').length <= 5 ? t : '';
}
function tally(map, label, alt = '') {
  const key = label.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();   // "Sao Paulo" = "São Paulo"
  const e = map.get(key);
  if (e) { e.n++; if (alt && !e.alt.includes(alt.toLowerCase())) e.alt += ' ' + alt.toLowerCase(); }
  else map.set(key, { label, n: 1, alt: alt.toLowerCase() });
}
function buildItems(pool, kind, minRole = 2) {
  const out = new Map(), companies = new Map();
  for (const j of pool) {
    if (kind === 'role') {
      const r = roleOf(j.title || ''); if (r) tally(out, r);
      if (j.company) tally(companies, j.company.trim());
      continue;
    }
    const seen = new Set();
    for (const part of String(j.location || '').replace(/\s*\(\+\d+ more\)/, '').split(/;|\||\/|\n|\s+or\s+|\s+and\s+/i)) {
      if (/remote/i.test(part)) { if (!seen.has('remote')) { seen.add('remote'); tally(out, 'Remote'); } continue; }
      for (const p of Places.parse(part)) {
        const raw = p.label.trim();
        const label = CANON[raw.toLowerCase()] || raw;
        if (label.length < 3 && !p.state) continue;
        if (/^(us|usa|ca|uk|canada|united states)-/i.test(label) || label.length > 40) continue;   // "CA-Toronto"-style codes
        if (!seen.has(label.toLowerCase())) { seen.add(label.toLowerCase()); tally(out, label, label === raw ? '' : raw); }
        // Also offer the whole country ("Japan", "United Kingdom").
        const c = p.country || (p.state ? 'United States' : '');
        if (c && p.city && !seen.has(c.toLowerCase())) { seen.add(c.toLowerCase()); tally(out, c); }
      }
    }
  }
  if (kind === 'role') {
    return [...[...out.values()].filter((x) => x.n >= minRole).map((x) => ({ ...x, kind: 'Role' })),
            ...[...companies.values()].map((x) => ({ ...x, kind: 'Company' }))];
  }
  // "New York" + "New York, NY" (or "London" + "London, United Kingdom") -> one entry
  // when that city name only appears with one state or country.
  const withState = new Map();
  for (const x of out.values()) {
    const m = x.label.match(/^(.+?), (.+)$/);
    if (m) { const c = norm(m[1]); withState.set(c, withState.has(c) ? null : x); }
  }
  const qualified = new Set([...out.values()].map((x) => (x.label.match(/^(.+?), /) || [])[1]).filter(Boolean).map(norm));
  for (const [city, x] of withState) {
    const plain = out.get(city);
    if (x && plain) { x.n += plain.n; x.alt = (x.alt + ' ' + plain.alt).trim(); out.delete(city); }
  }
  // "London" alone when there are "London, United Kingdom" and "London, Canada": keep only those.
  for (const key of [...out.keys()]) if (qualified.has(key)) out.delete(key);
  return [...out.values()].map((x) => ({ ...x, kind: '' }));
}
function exactCount(it, pool, kind) {
  if (kind === 'place') {
    const places = Places.parse(it.label);
    return pool.reduce((n, j) => n + (Places.matches(j.location, places) ? 1 : 0), 0);
  }
  const words = it.label.toLowerCase().split(/\s+/).filter(Boolean);
  return pool.reduce((n, j) => n + (words.every((w) => j._text.includes(w)) ? 1 : 0), 0);
}
// Lowercase and drop accents, so "sao paulo" finds "São Paulo".
const norm = (x) => x.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const words = (x) => norm(x).split(/[^\p{L}\p{N}+#.]+/u).filter(Boolean);
function score(label, alt, t, tw) {
  const l = norm(label);
  if (l === t) return 0;                                   // exactly what you typed
  if (l.startsWith(t)) return 1;
  const i = l.indexOf(t);
  if (i > 0 && /[^a-z0-9]/.test(l[i - 1])) return 2;       // starts at a word
  if (alt && alt.split(' ').some((a) => a.startsWith(t))) return 2;   // "nyc" -> New York, NY
  const lw = words(label);
  if (tw.length && tw.every((w) => lw.some((x) => x.startsWith(w)))) return 3;   // words in any order
  if (i > 0) return 4;
  return -1;
}
function rank(items, typed, pool, kind, limit = 8, world = null) {
  const t = norm(typed).trim().replace(/\s+/g, ' ');
  if (!t) {
    // Nothing typed yet: the most common choices among the jobs that fit your filters.
    // Ties (common with narrow filters) go to the titles that are most common overall.
    const overall = new Map(items.map((it) => [it.label.toLowerCase(), it.n]));
    const pop = (it) => overall.get(it.label.toLowerCase()) || 0;
    return buildItems(pool, kind, 1).filter((it) => kind === 'place' || it.kind === 'Role')
      .sort((a, b) => b.n - a.n || pop(b) - pop(a)).slice(0, 6)
      .map((it) => ({ ...it, score: 1, n: exactCount(it, pool, kind) }))
      .filter((it) => it.n > 0).sort((a, b) => b.n - a.n);
  }
  const tw = words(t);
  const out = [];
  for (const it of items) {
    const sc = score(it.label, it.alt, t, tw);
    if (sc >= 0 && !(kind === 'place' && sc === 4)) out.push([sc, -it.n, it]);   // places: no mid-word matches
  }
  out.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  // Walk down the candidates until enough of them have jobs under the current filters.
  const found = [];
  for (let k = 0; k < out.length && k < 300 && found.length < limit * 2; k++) {
    const [sc, , it] = out[k];
    const n = exactCount(it, pool, kind);
    if (n > 0) found.push({ ...it, score: sc, n });
  }
  let list = found.sort((a, b) => a.score - b.score || b.n - a.n).slice(0, limit);
  // Places anywhere in the world, even with no jobs yet (biggest first).
  if (world && list.length < limit) {
    const have = new Set(items.map((it) => it.label.toLowerCase()));
    const extra = [];
    for (const label of world) {
      if (extra.length >= 12) break;
      const l = label.toLowerCase();
      if (have.has(l) || have.has((CANON[l] || '').toLowerCase())) continue;   // "New York City, NY" = "New York, NY"
      const sc = score(label, '', t, tw);
      if (sc >= 0 && sc <= 2) extra.push({ label, kind: '', alt: '', score: sc });
    }
    const withJobs = [], none = [];
    for (const it of extra) {
      const n = exactCount(it, pool, kind);
      (n > 0 ? withJobs : none).push({ ...it, n, zero: n === 0 });
    }
    list = [...list, ...withJobs].sort((a, b) => a.score - b.score || b.n - a.n).slice(0, limit);
    list = [...list, ...none.sort((a, b) => a.score - b.score).slice(0, Math.max(0, Math.min(3, limit - list.length)))];
  }
  // Always offer to search exactly what was typed (roles), or when nothing else matched.
  const hasExact = list.some((it) => norm(it.label) === t);
  const strong = list.some((it) => it.score <= 1);
  if (!hasExact && ((kind === 'role' && !strong) || !list.length)) {
    const free = { label: typed.trim(), kind: 'Search', alt: '', free: true };
    free.n = exactCount(free, pool, kind);
    if (free.n > 0) list.unshift(free);
    else if (!list.length) list.push({ ...free, kind: '', empty: true });
  }
  return list.slice(0, limit);
}
// What's being typed in the location box, as [{q, start}] to try in order. If the piece
// before the last comma is a city with no state/country yet, "London, Uni" is one place.
function placeFragments(v) {
  const cut = v.lastIndexOf(',');
  const lastStart = cut < 0 ? 0 : cut + 1 + (v.slice(cut + 1).length - v.slice(cut + 1).trimStart().length);
  const last = { q: v.slice(lastStart), start: lastStart };
  if (cut < 0) return [last];
  const before = v.slice(0, cut);
  const prev = Places.parse(before).pop();
  if (prev && prev.city && !prev.state && !prev.country) {
    const c2 = before.lastIndexOf(',');
    const s2 = c2 < 0 ? 0 : c2 + 1 + (before.slice(c2 + 1).length - before.slice(c2 + 1).trimStart().length);
    return [{ q: v.slice(s2), start: s2 }, last];
  }
  return [last];
}
const real = (list) => list.some((it) => !it.free && !it.empty);
function Highlight({ label, typed }) {
  const t = typed.trim();
  const i = t ? norm(label).indexOf(norm(t)) : -1;
  if (i < 0) return label;
  return <>{label.slice(0, i)}<b>{label.slice(i, i + t.length)}</b>{label.slice(i + t.length)}</>;
}

export default function SuggestInput({ kind, value, pool, vocab, placeholder, onChange, inputRef }) {
  const [text, setText] = useState(value);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const id = 'suggest' + useId().replace(/:/g, '');   // same on the server and in the browser
  const ownRef = useRef(null);
  const ref = inputRef || ownRef;
  const listRef = useRef(null);

  useEffect(() => { if (document.activeElement !== ref.current) setText(value); }, [value]);
  // Names come from ALL jobs (so a narrow filter still has plenty of titles to suggest);
  // counts come from the jobs that fit your current filters. Built once, when first opened.
  const source = vocab || pool;
  const [items, setItems] = useState(null);
  const [world, setWorld] = useState(null);
  useEffect(() => { if (open && kind === 'place' && !world) loadWorld().then(setWorld); }, [open, kind, world]);
  useEffect(() => { setItems(null); }, [source, kind]);
  useEffect(() => { if (open && !items) setItems(buildItems(source, kind)); }, [open, items, source, kind]);
  const { shown, typed, start } = useMemo(() => {
    if (!open) return { shown: [], typed: '', start: 0 };
    const frags = kind === 'place' ? placeFragments(text) : [{ q: text, start: 0 }];
    let best = null;
    for (const f of frags) {
      const list = rank(items || [], f.q, pool, kind, 8, world);
      if (real(list)) return { shown: list, typed: f.q, start: f.start };
      if (!best) best = { shown: list, typed: f.q, start: f.start };
    }
    // Nothing real matched: fall back to the last piece alone (its "Search"/hint row).
    const f = frags[frags.length - 1];
    return frags.length > 1 ? { shown: rank(items || [], f.q, pool, kind, 8, world), typed: f.q, start: f.start } : best;
  }, [open, items, text, pool, kind, world]);
  const visible = open && shown.length > 0;

  useEffect(() => { listRef.current?.children[active]?.scrollIntoView({ block: 'nearest' }); }, [active]);
  const change = (v) => { setText(v); onChange(v); setOpen(true); setActive(-1); };
  const choose = (it) => {
    // No comma is added after a place: type one yourself to add another.
    const v = kind === 'place' ? text.slice(0, start) + it.label : it.label;
    setText(v); onChange(v); setOpen(false); setActive(-1); ref.current?.focus();
  };
  const onKey = (e) => {
    if (!visible) { if (e.key === 'ArrowDown') { setOpen(true); e.preventDefault(); } return; }
    if (e.key === 'ArrowDown') { setActive((active + 1) % shown.length); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { setActive((active - 1 + shown.length) % shown.length); e.preventDefault(); }
    else if (e.key === 'Enter' && active >= 0) { if (!shown[active].empty) choose(shown[active]); e.preventDefault(); }
    else if (e.key === 'Escape') setOpen(false);
  };

  return <div className="field">
    <input ref={ref} type="search" value={text} placeholder={placeholder} aria-label={placeholder.split(',')[0]}
      autoComplete="off" autoCorrect="off" autoCapitalize="off" spellCheck={false} data-1p-ignore="" data-lpignore="true" data-bwignore="" data-form-type="other" role="combobox" aria-autocomplete="list" aria-expanded={visible} aria-controls={id}
      aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
      onChange={(e) => change(e.target.value)} onFocus={() => setOpen(true)}
      onBlur={() => setTimeout(() => setOpen(false), 120)} onKeyDown={onKey} />
    <ul className="suggest" id={id} role="listbox" ref={listRef} hidden={!visible}>
      {shown.map((it, i) => <li key={it.label + it.kind} id={`${id}-${i}`} role="option" aria-selected={i === active}
        className={it.empty ? 'empty-row' : undefined}
        onMouseDown={(e) => { e.preventDefault(); if (!it.empty) choose(it); }}>
        <span className="s-text">{it.empty ? <>No jobs for “{it.label}” with these filters. Try <b>Anytime</b>, another tab, or fewer words.</>
          : it.free ? <>Search “<b>{it.label}</b>”</> : <Highlight label={it.label} typed={typed} />}</span>
        {it.kind && <span className="s-kind">{it.kind}</span>}
        {!it.empty && <span className="s-n">{it.zero ? 'no jobs yet' : `${it.n.toLocaleString()} job${it.n === 1 ? '' : 's'}`}</span>}
      </li>)}
    </ul>
  </div>;
}
