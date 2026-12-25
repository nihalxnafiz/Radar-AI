import path from 'node:path';

// Built as a static site (out/) so GitHub Pages can host it. On GitHub Pages the site
// lives under /Radar-AI, so the workflow sets BASE_PATH=/Radar-AI; locally it is "/".
const basePath = process.env.BASE_PATH || '';

/** @type {import('next').NextConfig} */
export default {
  output: 'export',
  basePath,
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  env: {
    NEXT_PUBLIC_SITE_VERSION: new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC',
  },
  // The site shares ../extension/places.js with Radar Helper, so the build root is the repo.
  turbopack: { root: path.resolve(import.meta.dirname, '..') },
  outputFileTracingRoot: path.resolve(import.meta.dirname, '..'),
};
