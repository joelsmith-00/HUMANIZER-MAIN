/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        background: 'rgb(var(--background) / <alpha-value>)',
        surface: 'rgb(var(--surface) / <alpha-value>)',
        'surface-elevated': 'rgb(var(--surface-elevated) / <alpha-value>)',
        line: 'rgb(var(--line) / <alpha-value>)',
        'line-strong': 'rgb(var(--line-strong) / <alpha-value>)',
        copy: 'rgb(var(--copy) / <alpha-value>)',
        muted: 'rgb(var(--muted) / <alpha-value>)',
        subtle: 'rgb(var(--subtle) / <alpha-value>)',
        accent: 'rgb(var(--accent) / <alpha-value>)',
        'accent-bright': 'rgb(var(--accent-bright) / <alpha-value>)',
        success: 'rgb(var(--success) / <alpha-value>)',
        warning: 'rgb(var(--warning) / <alpha-value>)',
        danger: 'rgb(var(--danger) / <alpha-value>)',
        ink: 'rgb(var(--background) / <alpha-value>)',
        panel: 'rgb(var(--surface) / <alpha-value>)',
        mint: 'rgb(var(--accent) / <alpha-value>)',
        mist: 'rgb(var(--muted) / <alpha-value>)',
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['Plus Jakarta Sans', 'Inter', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      borderRadius: {
        control: 'var(--radius-control)',
        panel: 'var(--radius-panel)',
        sheet: 'var(--radius-sheet)',
      },
      spacing: {
        'studio-1': 'var(--space-1)',
        'studio-2': 'var(--space-2)',
        'studio-3': 'var(--space-3)',
        'studio-4': 'var(--space-4)',
        'studio-6': 'var(--space-6)',
        'studio-8': 'var(--space-8)',
      },
      boxShadow: {
        control: 'var(--shadow-control)',
        panel: 'var(--shadow-panel)',
        dock: 'var(--shadow-dock)',
        glow: 'var(--shadow-glow)',
        soft: 'var(--shadow-panel)',
      },
    },
  },
  plugins: [],
}