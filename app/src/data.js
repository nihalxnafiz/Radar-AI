// Shared job data for every section: jobs.json is fetched once.
import { useEffect, useState } from 'react'
import '../../extension/places.js'   // defines globalThis.RadarPlaces (shared with Radar Helper)

export const Places = globalThis.RadarPlaces

let promise = null
function load() {
  if (!promise) {
    promise = fetch('jobs.json', { cache: 'no-cache' })
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then((d) => ({
        ...d,
        jobs: d.jobs.map((j) => ({
          ...j,
          types: j.types || ['unspecified'],
          _text: (j.title + ' ' + j.company).toLowerCase(),
          _loc: (j.location || '').toLowerCase(),
        })),
      }))
  }
  return promise
}

export function useJobs() {
  const [state, setState] = useState({ data: null, error: null })
  useEffect(() => {
    let live = true
    load().then((data) => live && setState({ data, error: null }),
                (error) => live && setState({ data: null, error }))
    return () => { live = false }
  }, [])
  return state
}

export const when = (j) => j.posted || j.found || 0

export function ago(t) {
  const s = Date.now() / 1000 - t
  if (s < 3600) return Math.max(1, Math.round(s / 60)) + 'm'
  if (s < 86400) return Math.round(s / 3600) + 'h'
  return Math.max(1, Math.floor(s / 86400)) + 'd'
}

export function updatedText(generated) {
  const mins = Math.round((Date.now() / 1000 - generated) / 60)
  return mins < 1 ? 'just now' : mins < 60 ? `${mins} min ago` : `${Math.round(mins / 60)} h ago`
}

// Career stage from the collector: 'internship', 'entry' (new grad / entry level) or ''.
export function matchesTab(j, tab) {
  const t = j.types || []
  if (tab === 'internship') return j.stage === 'internship' || t.includes('internship')
  if (tab === 'new-grad') return j.stage === 'entry'
  if (tab === 'part-time') return t.includes('part-time')
  return true
}

// Old links used "full-time"; that tab is now "New grad".
export const tabAlias = (t) => (t === 'full-time' ? 'new-grad' : t)

// Visa sponsorship, from what each post says (j.sponsor: 'no', 'yes' or '' = doesn't say).
// 'need' hides posts that say they won't sponsor; 'offers' keeps only posts that say they do.
export const VISA = [['', 'Visa: any'], ['need', 'Need sponsorship'], ['offers', 'Offers sponsorship']]
export const matchesVisa = (j, v) => (v === 'need' ? j.sponsor !== 'no' : v === 'offers' ? j.sponsor === 'yes' : true)

// Fields of study, in the order shown. Codes match FIELDS in radar.py.
export const FIELDS = [
  ['business', 'Business & finance'], ['marketing', 'Marketing & comms'], ['media', 'Media, design & arts'],
  ['law', 'Law, policy & nonprofit'], ['education', 'Education'], ['health', 'Health & science'],
  ['people', 'People & HR'], ['hospitality', 'Hospitality & retail'], ['engineering', 'Engineering'],
  ['tech', 'Tech & data'], ['other', 'Other'],
]

export const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : JSON.parse(v) } catch { return d } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)) } catch {} },
}

export const REPO = 'https://github.com/nihalxnafiz/Radar-AI'
