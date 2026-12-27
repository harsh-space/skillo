/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './app/**/*.{js,ts,jsx,tsx,mdx}',
    './pages/**/*.{js,ts,jsx,tsx,mdx}',
    './components/**/*.{js,ts,jsx,tsx,mdx}',
  ],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        serif: ['var(--font-serif)', '"Instrument Serif"', 'Georgia', 'serif'],
        sans: ['var(--font-sans)', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['var(--font-mono)', '"JetBrains Mono"', 'monospace'],
      },
      colors: {
        background: 'var(--bg-base)',
        surface: 'var(--surface-card)',
        elevated: 'var(--surface-elevated)',
        surfaceBorder: 'var(--border-subtle)',
        terracotta: {
          DEFAULT: '#e07b53',
          hover: '#e88e6a',
          muted: '#b96543',
          soft: 'rgba(224, 123, 83, 0.12)',
        },
        warm: {
          50: '#f5f1ec',
          100: '#e8e2da',
          200: '#cfc7bd',
          300: '#b4aba2',
          400: '#8d837a',
          500: '#6e655d',
          600: '#4a433d',
          700: '#2e2925',
          800: '#211d1a',
          900: '#171412',
          950: '#12100e',
        },
        status: {
          success: '#6fb88a',
          warning: '#e0a153',
          danger: '#d96b6b',
        },
      },
      boxShadow: {
        nav: '0 18px 48px -12px rgba(0, 0, 0, 0.72), 0 0 0 1px rgba(255, 242, 232, 0.08)',
        card: '0 24px 60px -24px rgba(0, 0, 0, 0.65)',
        pill: '0 8px 24px -8px rgba(0, 0, 0, 0.5)',
      },
      borderRadius: {
        card: '20px',
        stat: '36px',
      },
    },
  },
  plugins: [],
};
