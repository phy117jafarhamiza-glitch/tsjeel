/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: { sans: ['Cairo', 'Tahoma', 'sans-serif'] },
      colors: {
        brand: { 50: '#eef5fb', 100: '#d5e6f4', 500: '#2b6cb0', 600: '#1F4E78', 700: '#173b5b' },
      },
    },
  },
  plugins: [],
}
