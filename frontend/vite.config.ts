import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // API_SPEC 10장: /api를 FastAPI로 프록시해 CORS 설정 없이 연결한다.
    proxy: { '/api': 'http://localhost:8000' },
  },
})
