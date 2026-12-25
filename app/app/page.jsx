// The home page. Each section lives in src/sections/<folder>/ with its own
// App.jsx and style.css (scoped with @scope), wrapped in a <folder>-root div.
import HeroAndNavigation from '../src/sections/hero-and-navigation/App.jsx';
import HiringNow from '../src/sections/hiring-now/App.jsx';
import JobFinder from '../src/sections/job-finder/App.jsx';
import Statement from '../src/sections/statement/App.jsx';
import RadarHelper from '../src/sections/radar-helper/App.jsx';
import HelperInstall from '../src/sections/helper-install/App.jsx';
import Footer from '../src/sections/footer/App.jsx';

import '../src/sections/hero-and-navigation/style.css';
import '../src/sections/hiring-now/style.css';
import '../src/sections/job-finder/style.css';
import '../src/sections/statement/style.css';
import '../src/sections/radar-helper/style.css';
import '../src/sections/helper-install/style.css';
import '../src/sections/footer/style.css';

const sections = [
  ['hero-and-navigation', HeroAndNavigation],
  ['hiring-now', HiringNow],
  ['job-finder', JobFinder],
  ['statement', Statement],
  ['radar-helper', RadarHelper],
  ['helper-install', HelperInstall],
  ['footer', Footer],
];

export default function Home() {
  return sections.map(([folder, Section]) => (
    <div className={`${folder}-root`} key={folder}><Section /></div>
  ));
}
