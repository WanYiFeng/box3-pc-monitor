import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 前端构建产物由 pc/box3_hub_gui.py 直接托管（pc/gui/dist）。
// 开发时 `npm run dev`，后端加 --dev 参数即可联调。
export default defineConfig({
  plugins: [vue()],
  base: './',
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': 'http://127.0.0.1:8765'
    }
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    target: 'es2020',
    chunkSizeWarningLimit: 1200
  }
})
