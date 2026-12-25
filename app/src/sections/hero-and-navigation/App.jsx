'use client';
import {useEffect, useRef, useState} from 'react';
import {REPO} from '../../data.js';

// Menu destinations. "#tab=…" links switch the job list's tab and scroll to it.
const destinations = {
  jobs: [['Internships', '#tab=internship'], ['New grad', '#tab=new-grad'], ['Part-time', '#tab=part-time'], ['All jobs', '#tab=all']],
  helper: [['Download Radar Helper', 'radar-helper.zip'], ['How to install', '#install']],
};
export function RadarMark({size = 20, light = false}) {
  const bg = light ? '#fff' : '#155bff', fg = light ? '#155bff' : '#fff';
  return <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden="true"><circle cx="16" cy="16" r="15" fill={bg}/><circle cx="16" cy="16" r="8.5" fill="none" stroke={fg} strokeWidth="2.6"/><circle cx="16" cy="16" r="3" fill={fg}/><path d="M16 16 L27 7" stroke={fg} strokeWidth="2.4" strokeLinecap="round"/></svg>;
}
function Chevron(){return <svg className="chevron" viewBox="0 0 32 32" aria-hidden="true"><path d="M22.494 12.436c-.415-.415-1.058-.402-1.433-.013l-5.196 5.504-5.17-5.504c-.375-.402-1.045-.388-1.433.027-.362.375-.348.991.040 1.406l5.263 5.571c.696.763 1.929.763 2.625 0l5.263-5.571c.348-.375.375-1.071.040-1.42z"/></svg>}
function Links({type, onPick}){return destinations[type].map(([label,href])=><a key={href} href={href} download={href.endsWith('.zip')?'':undefined} onClick={onPick}>{label}</a>)}
function Dropdown({type}){
  const [open,setOpen]=useState(false);
  const ref=useRef(null);
  useEffect(()=>{const close=e=>{if(!ref.current?.contains(e.target))setOpen(false)};document.addEventListener('pointerdown',close);return()=>document.removeEventListener('pointerdown',close)},[]);
  const label=type==='helper'?'Get the helper':'Jobs';
  return <div ref={ref} className={`dropdown ${type==='helper'?'intro':'products'} ${open?'open':''}`} onKeyDown={e=>{if(e.key==='Escape'){setOpen(false);e.currentTarget.querySelector('button').focus()}}} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setOpen(false)}}>
    <button className="trigger" aria-expanded={open} aria-haspopup="true" onClick={e=>{if(e.detail===0||matchMedia('(hover: none)').matches)setOpen(!open)}}>{label}<Chevron/></button>
    <div className="dropdown-panel"><Links type={type} onPick={()=>setOpen(false)}/></div>
  </div>
}
export default function App(){
  const [mobile,setMobile]=useState(false);
  const [products,setProducts]=useState(false);
  useEffect(()=>{document.body.style.overflow=mobile?'hidden':'';return()=>{document.body.style.overflow=''}},[mobile]);
  useEffect(()=>{const reset=()=>{if(innerWidth>950)setMobile(false)};addEventListener('resize',reset);return()=>removeEventListener('resize',reset)},[]);
  const close=()=>setMobile(false);
  return <main className="reconstruction">
    <header className={`site-header ${mobile?'mobile-open':''}`} onKeyDown={e=>{if(e.key==='Escape')setMobile(false)}}>
      <div className="header-inner">
        <a className="wordmark" href="#top" aria-label="Radar home"><RadarMark/><span>Radar</span></a>
        <nav aria-label="Main navigation"><Dropdown type="jobs"/><a href="#helper">Radar Helper</a><a href={REPO} target="_blank" rel="noreferrer">GitHub</a></nav>
        <Dropdown type="helper"/>
        <button className={`mobile-toggle ${mobile?'active':''}`} aria-label={mobile?'Close menu':'Open menu'} aria-expanded={mobile} onClick={()=>setMobile(!mobile)}>
          <svg className="menu-icon" viewBox="0 0 32 32" aria-hidden="true"><path d="M1.186 10.359c-.664 0-1.186-.516-1.186-1.172S.522 8 1.186 8h29.611c.664 0 1.202.531 1.202 1.188s-.538 1.172-1.202 1.172H1.186zM1.186 17.172C.522 17.172 0 16.656 0 16c0-.672.522-1.203 1.186-1.203h29.611c.664 0 1.202.531 1.202 1.203 0 .656-.538 1.172-1.202 1.172H1.186zM1.186 24C.522 24 0 23.469 0 22.797c0-.656.522-1.172 1.186-1.172h29.611c.664 0 1.202.516 1.202 1.172 0 .672-.538 1.203-1.202 1.203H1.186z"/></svg>
          <svg className="close-icon" viewBox="0 0 32 32" aria-hidden="true"><path d="M27.608 25.701c.515.515.515 1.378 0 1.907s-1.408.515-1.922 0L16 17.92l-9.686 9.688c-.515.515-1.392.515-1.922 0s-.515-1.393 0-1.907L14.078 16 4.392 6.312c-.515-.515-.515-1.377 0-1.907.515-.545 1.408-.53 1.922 0L16 14.093l9.686-9.688c.53-.545 1.392-.53 1.922 0 .53.515.515 1.393 0 1.907L17.922 16l9.686 9.703z"/></svg>
        </button>
      </div>
      <nav className="mobile-navigation" aria-label="Mobile navigation" hidden={!mobile}>
        <div className="mobile-item"><button className={products?'expanded':''} aria-expanded={products} onClick={()=>setProducts(!products)}>Jobs<Chevron/></button>{products&&<div className="mobile-products"><Links type="jobs" onPick={close}/></div>}</div>
        <a className="mobile-item" href="#helper" onClick={close}>Radar Helper</a><a className="mobile-item" href="#install" onClick={close}>Install the helper</a><a className="mobile-item" href={REPO} target="_blank" rel="noreferrer">GitHub</a>
      </nav>
    </header>
    <section className="hero" id="top"><div className="hero-inner"><h1>Internships and new-grad jobs, first.</h1><p>For students in every major, from business, nursing and journalism to art, law and engineering. Checked every 15 minutes.</p></div></section>
  </main>
}
