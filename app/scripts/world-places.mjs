// Builds public/world-places.json: every country, and every city/town with 15,000+ people.
// City data: GeoNames (CC BY 4.0) via the all-the-cities package. Countries: countries-list (MIT).
import { createRequire } from 'node:module';
import { writeFileSync, mkdirSync } from 'node:fs';
const require = createRequire(import.meta.url);
const cities = require('all-the-cities');
const { countries } = require('countries-list');
require('../../extension/places.js');
const P = globalThis.RadarPlaces;

const MIN_POP = 15000;
const CITY_STATES = new Set(['SG', 'HK', 'MO', 'MC', 'VA', 'GI', 'LU']);
// Use Radar's own country names where they differ ("Türkiye" -> "Turkey").
const countryName = (code) => {
  const n = countries[code]?.name;
  if (!n) return '';
  if (code === 'GE') return 'Georgia';
  return P.countryOf(n) || n;
};

const best = new Map();   // label -> population
for (const c of cities) {
  const capital = c.featureCode === 'PPLC';
  if (c.population < MIN_POP && !capital) continue;
  const country = countryName(c.country);
  if (!country) continue;
  let label;
  if (c.country === 'US') label = /^[A-Z]{2}$/.test(c.adminCode) ? `${c.name}, ${c.adminCode}` : '';
  else if (CITY_STATES.has(c.country) && (c.name === country || capital)) label = country;
  else label = `${c.name}, ${country}`;
  if (!label) continue;
  if ((best.get(label) || 0) < c.population) best.set(label, c.population);
}
const list = [...best.entries()].sort((a, b) => b[1] - a[1]).map(([label]) => label);   // biggest first
const countryList = [...new Set(Object.keys(countries).map(countryName).filter(Boolean))].sort();
mkdirSync(new URL('../public/', import.meta.url), { recursive: true });
writeFileSync(new URL('../public/world-places.json', import.meta.url),
  JSON.stringify({ source: 'GeoNames (CC BY 4.0), countries-list (MIT)', countries: countryList, cities: list }));
console.log(`world-places.json: ${countryList.length} countries, ${list.length} cities`);
