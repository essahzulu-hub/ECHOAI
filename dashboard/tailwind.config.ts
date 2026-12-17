import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        echo: {
          blue: '#2F80ED',
          bg: '#F7F8FA',
          ink: '#111827',
        },
      },
    },
  },
  plugins: [],
};
export default config;
