'use client';
import { useEffect, useRef } from 'react';

// Install card in the event-card layout. The background video slot is a live
// radar sweep: new "blips" appear as it turns. Pauses when off screen.
function RadarSweep() {
  const canvas = useRef(null);
  useEffect(() => {
    const el = canvas.current;
    const ctx = el.getContext('2d');
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    let raf = 0, running = false, angle = -Math.PI / 2, last = 0;
    const blips = [];
    const size = () => {
      const r = el.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2);
      el.width = r.width * d; el.height = r.height * d; ctx.setTransform(d, 0, 0, d, 0, 0);
    };
    const draw = (t) => {
      const w = el.clientWidth, h = el.clientHeight;
      const narrow = w < 700;
      const cx = narrow ? w * .5 : w * .72, cy = narrow ? h * .72 : h * .5;
      const R = narrow ? Math.max(w, h) * .55 : Math.min(w * .42, h * .95);
      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = 'rgba(21,91,255,.16)'; ctx.lineWidth = 1;
      for (let i = 1; i <= 4; i++) { ctx.beginPath(); ctx.arc(cx, cy, R * i / 4, 0, Math.PI * 2); ctx.stroke(); }
      ctx.beginPath(); ctx.moveTo(cx - R, cy); ctx.lineTo(cx + R, cy); ctx.moveTo(cx, cy - R); ctx.lineTo(cx, cy + R); ctx.stroke();
      // sweep trail
      const trail = 0.9;
      for (let i = 0; i < 24; i++) {
        const a0 = angle - trail * (i + 1) / 24, a1 = angle - trail * i / 24;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, R, a0, a1); ctx.closePath();
        ctx.fillStyle = `rgba(21,91,255,${0.16 * (1 - i / 24)})`; ctx.fill();
      }
      ctx.strokeStyle = 'rgba(21,91,255,.55)'; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(angle) * R, cy + Math.sin(angle) * R); ctx.stroke();
      // blips fade after the sweep passes
      for (let i = blips.length - 1; i >= 0; i--) {
        const b = blips[i], age = (t - b.t) / 2600;
        if (age > 1) { blips.splice(i, 1); continue; }
        const x = cx + Math.cos(b.a) * b.r * R, y = cy + Math.sin(b.a) * b.r * R;
        ctx.fillStyle = `rgba(21,91,255,${0.9 * (1 - age)})`;
        ctx.beginPath(); ctx.arc(x, y, 4, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = `rgba(21,91,255,${0.4 * (1 - age)})`;
        ctx.beginPath(); ctx.arc(x, y, 4 + age * 14, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.fillStyle = '#155bff'; ctx.beginPath(); ctx.arc(cx, cy, 3.5, 0, Math.PI * 2); ctx.fill();
    };
    const tick = (t) => {
      const dt = last ? Math.min(t - last, 50) : 16; last = t;
      angle += dt * 0.0011;
      if (Math.random() < dt * 0.0016) blips.push({ a: angle - 0.05, r: 0.25 + Math.random() * 0.7, t });
      draw(t);
      raf = requestAnimationFrame(tick);
    };
    const play = () => { if (running || reduce) return; running = true; last = 0; raf = requestAnimationFrame(tick); };
    const pause = () => { running = false; cancelAnimationFrame(raf); };
    size();
    if (reduce) { blips.push({ a: -0.6, r: .6, t: 0 }, { a: 2.2, r: .4, t: 0 }); draw(0); }
    const onResize = () => { size(); if (!running) draw(performance.now()); };
    addEventListener('resize', onResize);
    const observer = new IntersectionObserver(([entry]) => (entry.isIntersecting ? play() : pause()));
    observer.observe(el);
    return () => { pause(); observer.disconnect(); removeEventListener('resize', onResize); };
  }, []);
  return <canvas ref={canvas} aria-hidden="true" />;
}

export default function App() {
  return (
    <main>
      <section className="summit-section" id="install" aria-label="Install Radar Helper">
        <div className="summit-card">
          <div className="card-content">
            <div>
              <div className="location">Chrome · Edge · Brave</div>
              <h2>Radar Helper<br /><span>Free · 2-minute setup</span></h2>
            </div>
            <div className="install">
              <a className="summit-button" href="radar-helper.zip" download>Download Radar Helper</a>
              <ol className="steps">
                <li>Unzip the download</li>
                <li>Open <code>chrome://extensions</code> and turn on Developer mode</li>
                <li>Click Load unpacked and pick the <code>radar-helper</code> folder</li>
                <li>Pin it, then add your info and resume once</li>
              </ol>
            </div>
          </div>
          <div className="collage" aria-hidden="true"><RadarSweep /></div>
        </div>
      </section>
    </main>
  );
}
