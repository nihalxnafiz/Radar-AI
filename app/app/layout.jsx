import '@fontsource-variable/inter/opsz.css';
import '../src/index.css';

const icon = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='15' fill='%23155bff'/%3E%3Ccircle cx='16' cy='16' r='8.5' fill='none' stroke='white' stroke-width='2.6'/%3E%3Ccircle cx='16' cy='16' r='3' fill='white'/%3E%3C/svg%3E";

export const metadata = {
  title: 'Radar · internships and new-grad jobs for every major',
  description: 'The newest internships and new-grad jobs for students in every major, straight from employers. Checked every 15 minutes.',
  icons: { icon },
};

export const viewport = { width: 'device-width', initialScale: 1 };

// Security: the browser may only load code, data, fonts and images from this site itself,
// so nothing in a job posting can pull in outside scripts or send data elsewhere.
// ('unsafe-inline' is needed for the small startup scripts Next.js puts in the page.)
const CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'none'",
  "upgrade-insecure-requests",
].join('; ');

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <head>
        <meta httpEquiv="Content-Security-Policy" content={CSP} />
        <meta name="referrer" content="strict-origin-when-cross-origin" />
      </head>
      <body>{children}</body>
    </html>
  );
}
