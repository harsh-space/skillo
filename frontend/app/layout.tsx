import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Skillo — Personalized Career Roadmap Assistant',
  description:
    'Map your current skills, generate prerequisite-ordered roadmaps, and adapt in real time. Local and private — no account required.',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="font-sans antialiased bg-[#12100e] text-[#f5f1ec] min-h-screen relative overflow-x-hidden">
        <div className="relative z-10">{children}</div>
      </body>
    </html>
  );
}
