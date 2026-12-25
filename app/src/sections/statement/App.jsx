'use client';
import { useJobs, updatedText, when } from '../../data.js';
import { RadarMark } from '../hero-and-navigation/App.jsx';

// Statement card in the testimonial layout. Facts only: live numbers from jobs.json.
function SeeToday({ mobile = false }) {
  return <a className={`watch-video ${mobile ? 'mobile-button' : 'desktop-button'}`} href="#tab=all&age=1">See today’s jobs</a>;
}
export default function App() {
  const { data } = useJobs();
  const total = data ? data.jobs.length : null;
  const today = data ? data.jobs.filter((j) => when(j) >= Date.now() / 1000 - 86400).length : null;
  return <main className="testimonial-section">
    <section className="spotify-testimonial" aria-label="How fresh Radar is">
      <div className="testimonial-content">
        <div className="quote-logo"><span className="mark-light"><RadarMark size={32} light /></span><span className="mark-dark"><RadarMark size={32} /></span></div>
        <p className="quote">The best time to apply is right after a job is posted. Radar puts the newest on top.</p>
        <p className="attribution">
          <strong>{total != null ? `${total.toLocaleString()} open jobs` : 'Open jobs'}{today != null ? `, ${today.toLocaleString()} posted in the last 24 hours` : ''}</strong><br />
          <span>{data ? `Checked every 15 minutes · last update ${updatedText(data.generated)}` : 'Checked every 15 minutes'}</span>
        </p>
        <SeeToday />
      </div>
      <div className="mobile-portrait" aria-hidden="true"><div className="radar-art" /></div>
      <SeeToday mobile />
    </section>
  </main>;
}
