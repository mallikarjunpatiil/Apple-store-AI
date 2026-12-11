/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        blue: {
          50: '#F0F7FF',
          100: '#E0EFFF',
          200: '#BAE0FF',
          300: '#7CC4FF',
          400: '#36A3FF',
          500: '#0077ED',
          600: '#0071E3',
          700: '#005BB5',
          800: '#004A94',
          900: '#003B75',
        },
      },
    },
  },
  plugins: [],
}
