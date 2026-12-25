'use client';
import { useEffect, useRef, useState } from 'react';
import helperShot from './helper.webp';

const icon = (d) => <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{d}</svg>;
const features = [
  ['Fill', 'Name, email, phone and links in one click', icon(<><path d="M3.5 16.5h13M5 12.5l7.5-7.5 2.5 2.5L7.5 15H5v-2.5z"/></>)],
  ['Attach', 'Your resume goes in the right slot', icon(<><path d="M14.5 9.5 9.6 14.4a3.2 3.2 0 0 1-4.5-4.5l5.6-5.6a2.1 2.1 0 0 1 3 3L8.2 12.8a1 1 0 0 1-1.5-1.5L11.5 6.5"/></>)],
  ['Alert', 'A notification when new jobs match', icon(<><path d="M5 13.5V9a5 5 0 0 1 10 0v4.5l1.25 1.5H3.75L5 13.5zM8.25 17.25h3.5"/></>)],
  ['Private', 'Your info never leaves your browser', icon(<><rect x="4.25" y="8.75" width="11.5" height="8.5" rx="2"/><path d="M6.75 8.75V6.5a3.25 3.25 0 0 1 6.5 0v2.25"/></>)],
];
export default function App() {
  const card = useRef(null);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    // Opens inset; goes edge to edge while the card is in the middle of the screen.
    const update = () => {
      const box = card.current.getBoundingClientRect();
      setExpanded(window.scrollY > 0 && box.top < innerHeight * .6 && box.bottom > innerHeight * .4);
    };
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    return () => {
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', update);
    };
  }, []);
  return <main>
    <section ref={card} id="helper" className={`sana-card${expanded ? ' active' : ''}`} aria-labelledby="helper-title">
      <div className="card-content">
        <h1 id="helper-title">Radar Helper</h1>
        <p>A small browser extension that fills in the basics of job applications and attaches your resume. You check it, answer the rest, and press submit.</p>
        <a className="explore" href="#install">Get Radar Helper</a>
      </div>
      <div className="features">
        {features.map(([title, description, svg]) => <div className="feature" key={title}>
          <span className="feature-icon">{svg}</span>
          <strong>{title}</strong><span>{description}</span>
        </div>)}
      </div>
      <img className="sana-photo" src={helperShot.src ?? helperShot} width="2200" height="1240" alt="Radar Helper: the Fill tab with new jobs, and the My info tab" />
    </section>
  </main>;
}
