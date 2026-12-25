'use client';
import { useEffect, useMemo, useState } from 'react';
import { useJobs } from '../../data.js';

// Companies with the most open jobs right now, shown as text wordmarks.
// Same shuffle-and-fade rhythm as the original logo grid.
const shuffle = values => {
  const result = [...values];
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
};

// Household names first, in this order, when they have open jobs right now.
const FEATURED = ['Apple', 'Microsoft', 'Google', 'Amazon', 'Meta', 'Netflix', 'Stripe', 'NVIDIA', 'Tesla',
  'SpaceX', 'OpenAI', 'Airbnb', 'Spotify', 'Uber', 'Lyft', 'Disney', 'Nike', 'Starbucks', 'Salesforce', 'Adobe',
  'Samsung', 'Sony', 'Intel', 'Oracle', 'IBM', 'Walmart', 'Target', 'Costco', 'Visa', 'Mastercard', 'PayPal',
  'LinkedIn', 'Pinterest', 'Snap', 'Duolingo', 'Notion', 'Canva', 'Bosch', 'Accor', 'Pfizer',
  'Johnson & Johnson', 'Goldman Sachs', 'JPMorgan', 'Morgan Stanley', 'Accenture', 'Deloitte', 'Boeing',
  'Qualcomm', 'Capital One', 'Peloton', 'Ubisoft', 'Hearst', 'Equinox', 'One Medical'];

function companyNames(jobs, n = 18) {
  const counts = new Map();
  for (const j of jobs) {
    const name = (j.company || '').trim();
    if (name) counts.set(name, (counts.get(name) || 0) + 1);
  }
  const famous = FEATURED.filter((name) => counts.has(name));
  // Not enough famous names hiring right now? Fill up with whoever has the most jobs.
  const rest = [...counts.entries()].filter(([name]) => !famous.includes(name) && name.length <= 16)
    .sort((a, b) => b[1] - a[1]).map(([name]) => name);
  return [...famous, ...rest].slice(0, n);
}

export function CustomerLogos() {
  const { data } = useJobs();
  const names = useMemo(() => (data ? companyNames(data.jobs) : []), [data]);
  const [slots, setSlots] = useState([]);
  const [fading, setFading] = useState(null);

  useEffect(() => {
    if (names.length < 8) { setSlots(names); return; }
    const INITIAL = names.slice(0, 7);
    let shown = [...INITIAL];
    setSlots(shown);
    let count = window.innerWidth <= 949 ? 3 : 7;
    let positions = [];
    let replacements = [];
    let timer;
    let fadeTimer;
    const resetBags = () => {
      positions = shuffle(Array.from({ length: count }, (_, i) => i));
      replacements = shuffle(names.filter(key => !shown.slice(0, count).includes(key)));
    };
    const tick = () => {
      if (!positions.length) positions = shuffle(Array.from({ length: count }, (_, i) => i));
      if (!replacements.length) replacements = shuffle(names.filter(key => !shown.slice(0, count).includes(key)));
      const index = positions.pop();
      const key = replacements.pop();
      setFading(index);
      fadeTimer = window.setTimeout(() => {
        // A name occupies only one slot, even after several shuffled rounds.
        shown = shown.map((current, i) => i === index ? key : current === key ? null : current);
        setSlots([...shown]);
        setFading(null);
      }, 1000);
    };
    const start = () => { window.clearInterval(timer); timer = window.setInterval(tick, 2000); };
    const resize = () => {
      const nextCount = window.innerWidth <= 949 ? 3 : 7;
      if (nextCount === count) return;
      count = nextCount;
      window.clearTimeout(fadeTimer);
      shown = [...INITIAL];
      setSlots(shown);
      setFading(null);
      resetBags();
      start();
    };
    const visibility = () => document.hidden ? window.clearInterval(timer) : start();
    resetBags();
    start();
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', visibility);
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(fadeTimer);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [names]);

  return <section className="customer-logos" aria-label="Companies hiring right now">
    <p className="logos-caption">Open roles right now at</p>
    <div className="logo-columns">
      <div className="partner-logo-grid" id="partner-grid">
        {(slots.length ? slots : Array.from({ length: 7 }, () => null)).map((key, index) => <div className={`slot${fading === index ? ' hidden' : ''}`} key={index}>
          {key && <a className="logo" href={`#tab=all&age=0&q=${encodeURIComponent(key)}`} title={`See jobs at ${key}`}><span className="wordmark-text">{key}</span></a>}
        </div>)}
      </div>
    </div>
  </section>;
}

export default function App() { return <main><CustomerLogos /></main>; }
