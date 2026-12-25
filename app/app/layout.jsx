import '@fontsource-variable/inter/opsz.css';
import '../src/index.css';

const icon = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Ccircle cx='16' cy='16' r='15' fill='%23155bff'/%3E%3Ccircle cx='16' cy='16' r='8.5' fill='none' stroke='white' stroke-width='2.6'/%3E%3Ccircle cx='16' cy='16' r='3' fill='white'/%3E%3C/svg%3E";

export const metadata = {
  title: 'Radar · newest jobs and internships',
  description: 'The newest jobs in every field and every city, straight from employers. Checked every 15 minutes.',
  icons: { icon },
};

export const viewport = { width: 'device-width', initialScale: 1 };

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
