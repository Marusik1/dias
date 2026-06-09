/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#0f172a',
        fog: '#f8fafc',
        mist: '#e2e8f0',
        haze: '#cbd5f5',
        sun: '#fbbf24',
        leaf: '#10b981',
        coral: '#fb7185'
      },
      boxShadow: {
        soft: '0 10px 30px rgba(15, 23, 42, 0.08)',
        inset: 'inset 0 0 0 1px rgba(15,23,42,0.08)'
      },
      fontFamily: {
        display: ['"Space Grotesk"', '"Segoe UI"', 'system-ui', 'sans-serif']
      }
    }
  },
  plugins: []
}
