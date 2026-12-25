import React from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/inter/opsz.css';
import './index.css';

import HeroAndNavigation from './sections/hero-and-navigation/App.jsx';
import HiringNow from './sections/hiring-now/App.jsx';
import JobFinder from './sections/job-finder/App.jsx';
import Statement from './sections/statement/App.jsx';
import RadarHelper from './sections/radar-helper/App.jsx';
import HelperInstall from './sections/helper-install/App.jsx';
import Footer from './sections/footer/App.jsx';

import './sections/hero-and-navigation/style.css';
import './sections/hiring-now/style.css';
import './sections/job-finder/style.css';
import './sections/statement/style.css';
import './sections/radar-helper/style.css';
import './sections/helper-install/style.css';
import './sections/footer/style.css';

// Sections render in page order, each inside its own <folder>-root wrapper.
const sections = [
  ['hero-and-navigation', HeroAndNavigation],
  ['hiring-now', HiringNow],
  ['job-finder', JobFinder],
  ['statement', Statement],
  ['radar-helper', RadarHelper],
  ['helper-install', HelperInstall],
  ['footer', Footer],
];

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {sections.map(([folder, Section]) => (
      <div className={`${folder}-root`} key={folder}><Section /></div>
    ))}
  </React.StrictMode>
);
